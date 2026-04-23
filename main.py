import os
import sys
import yaml
import json
import traceback
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import datetime, timezone
import psycopg2
from psycopg2.extras import execute_values

# Global Configuration
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "akamai_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "akamai_password")
DB_NAME = os.getenv("DB_NAME", "billing_db")
ALERT_WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL")
OPENAPI_SPEC_URL = os.getenv("OPENAPI_SPEC_URL", "https://raw.githubusercontent.com/linode/linode-api-openapi/main/openapi.json")

def load_accounts_config():
    try:
        with open("accounts.yaml", "r") as f:
            config = yaml.safe_load(f)
            return config.get('accounts', [])
    except Exception as e:
        print(f"Warning: Could not load accounts.yaml: {e}")
        return []

def create_session(token):
    session = requests.Session()
    if token:
        session.headers.update({"Authorization": f"Bearer {token}"})
    
    retry = Retry(
        total=5,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"]
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session

def send_alert(message):
    if not ALERT_WEBHOOK_URL:
        print("ALERT_WEBHOOK_URL not configured. Printing alert to stdout:")
        print(message)
        return
    try:
        requests.post(ALERT_WEBHOOK_URL, json={"text": message}, timeout=10)
        print("Alert sent to webhook.")
    except Exception as e:
        print(f"Failed to send alert to webhook: {e}")

def resolve_ref(spec, ref_str):
    if not ref_str.startswith('#/'):
        return {}
    parts = ref_str.split('/')[1:]
    current = spec
    for part in parts:
        current = current.get(part, {})
    return current

def get_openapi_spec():
    print(f"Fetching OpenAPI spec from {OPENAPI_SPEC_URL}")
    response = requests.get(OPENAPI_SPEC_URL)
    response.raise_for_status()
    return response.json()

def discover_collection_endpoints(spec):
    endpoints = []
    paths = spec.get('paths', {})
    for path, methods in paths.items():
        if 'get' not in methods:
            continue
        
        # Check if the path seems like a collection (skip any path containing a parameter like {id}, but allow {apiVersion})
        if '{' in path.replace('{apiVersion}', ''):
            continue
            
        get_op = methods['get']
        # Look at responses -> 200 -> content -> application/json -> schema
        try:
            schema = get_op.get('responses', {}).get('200', {}).get('content', {}).get('application/json', {}).get('schema', {})
            properties = schema.get('properties', {})
            
            # Linode API collections usually have 'data' property which is an array
            if 'data' in properties and schema.get('type') == 'object':
                items = properties['data'].get('items', {})
                
                # Resolve $ref if present
                if '$ref' in items:
                    item_props = resolve_ref(spec, items['$ref']).get('properties', {})
                else:
                    item_props = items.get('properties', {})
                
                # Check for id and a pricing identifier
                if 'id' in item_props:
                    pricing_fields = [f for f in ['type', 'plan', 'class'] if f in item_props]
                    if pricing_fields:
                        endpoints.append({
                            'path': path.replace('{apiVersion}', 'v4'),
                            'pricing_field': pricing_fields[0]
                        })
        except Exception as e:
            print(f"Error parsing schema for path {path}: {e}")
            continue
            
    return endpoints

def fetch_paginated(session, endpoint):
    url = f"https://api.linode.com{endpoint}"
    results = []
    page = 1
    
    while True:
        try:
            print(f"Fetching {url} (page {page})")
            response = session.get(url, params={"page": page})
            
            if response.status_code in [401, 403, 404, 400]:
                print(f"Skipping {url} due to status {response.status_code}")
                break
            
            response.raise_for_status()
            data = response.json()
            
            items = data.get('data', [])
            results.extend(items)
            
            pages = data.get('pages', 1)
            if page >= pages:
                break
            page += 1
        except requests.exceptions.RequestException as e:
            print(f"Error fetching {url}: {e}")
            break
            
    return results

def get_pricing_catalog(session):
    print("Fetching pricing catalog...")
    catalog = fetch_paginated(session, "/v4/linode/types")
    pricing = {}
    for item in catalog:
        type_id = item.get('id')
        hourly = item.get('price', {}).get('hourly')
        if type_id and hourly is not None:
            pricing[type_id] = hourly
    return pricing

def get_network_transfer(session):
    print("Fetching network transfer metrics...")
    url = "https://api.linode.com/v4/account/transfer"
    try:
        response = session.get(url)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"Error fetching network transfer: {e}")
        return None

def connect_db():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        dbname=DB_NAME
    )

def get_linode_stats(session, linode_id):
    url = f"https://api.linode.com/v4/linode/instances/{linode_id}/stats"
    try:
        response = session.get(url)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"Error fetching stats for Linode {linode_id}: {e}")
        return None

def process_account(account, spec, timestamp, metrics_to_insert):
    account_name = account.get('name')
    department = account.get('department', 'Unassigned')
    team = account.get('team', 'Unassigned')
    token_env = account.get('token_env')
    
    token = os.getenv(token_env) if token_env else None
    if not token:
        print(f"Account {account_name} skipping: Missing token for env var {token_env}")
        return
        
    print(f"\n--- Processing Account: {account_name} ({department}/{team}) ---")
    session = create_session(token)
    
    pricing_catalog = get_pricing_catalog(session)
    endpoints = discover_collection_endpoints(spec)
    
    for ep in endpoints:
        path = ep['path']
        pricing_field = ep['pricing_field']
        
        items = fetch_paginated(session, path)
        for item in items:
            resource_id = str(item.get('id'))
            type_id = item.get(pricing_field)
            
            if resource_id and type_id and type_id in pricing_catalog:
                hourly_cost = pricing_catalog[type_id]
                category = path.strip('/v4/').strip('/')
                
                # Capture generic tags natively returned by the Linode API
                tags = item.get('tags', [])
                tags_json = json.dumps(tags)
                
                # Extract x_Cluster from tags
                x_cluster = 'Unassigned'
                for tag in tags:
                    if tag.startswith('lke'):
                        x_cluster = tag
                        break
                
                metrics_to_insert.append((
                    timestamp, # ChargePeriodStart
                    timestamp, # ChargePeriodEnd
                    account_name, # SubAccountName
                    department, # x_Department
                    team, # x_Team
                    x_cluster, # x_Cluster
                    category, # ResourceType
                    resource_id, # ResourceId
                    "Usage", # ChargeCategory
                    1.0, # UsageQuantity
                    "Hour", # UsageUnit
                    hourly_cost, # BilledCost
                    hourly_cost, # EffectiveCost
                    tags_json # Tags
                ))

                # Fetch stats if it's a linode instance
                if category == 'linode/instances':
                    stats = get_linode_stats(session, resource_id)
                    if stats and 'data' in stats:
                        cpu_data = stats['data'].get('cpu', [])
                        if cpu_data and len(cpu_data) > 0:
                            # cpu_data is a list of [timestamp, value]
                            latest_cpu = cpu_data[-1][1] if cpu_data[-1] else 0
                            metrics_to_insert.append((
                                timestamp, timestamp, account_name, department, team, x_cluster,
                                "linode/instances/cpu", resource_id, "Usage", latest_cpu, "CPU%", 0.0, 0.0, tags_json
                            ))

    # Network Transfer
    transfer_data = get_network_transfer(session)
    if transfer_data:
        quota = transfer_data.get('quota', 0)
        used = transfer_data.get('used', 0)
        
        metrics_to_insert.append((
            timestamp, timestamp, account_name, department, team, 'Unassigned',
            "account/transfer/quota", "global", "Usage", quota, "GB", 0.0, 0.0, '[]'
        ))
        metrics_to_insert.append((
            timestamp, timestamp, account_name, department, team, 'Unassigned',
            "account/transfer/used", "global", "Usage", used, "GB", 0.0, 0.0, '[]'
        ))

def main():
    accounts = load_accounts_config()
    if not accounts:
        print("No accounts configured in accounts.yaml. Exiting.")
        return

    timestamp = datetime.now(timezone.utc)
    metrics_to_insert = []
    
    try:
        spec = get_openapi_spec()
    except Exception as e:
        print(f"Failed to fetch or parse OpenAPI spec: {e}")
        sys.exit(1)
        
    for account in accounts:
        process_account(account, spec, timestamp, metrics_to_insert)

    if not metrics_to_insert:
        print("No metrics to insert across all accounts.")
        return

    print(f"\nInserting {len(metrics_to_insert)} metrics into database...")
    insert_query = """
        INSERT INTO focus_cost_data (ChargePeriodStart, ChargePeriodEnd, SubAccountName, x_Department, x_Team, x_Cluster, ResourceType, ResourceId, ChargeCategory, UsageQuantity, UsageUnit, BilledCost, EffectiveCost, Tags)
        VALUES %s
        ON CONFLICT (ChargePeriodStart, SubAccountName, ResourceType, ResourceId, ChargeCategory, UsageUnit) DO NOTHING;
    """
    
    try:
        with connect_db() as conn:
            with conn.cursor() as cur:
                execute_values(cur, insert_query, metrics_to_insert)
            conn.commit()
        print("Database insert complete.")
    except Exception as e:
        print(f"Database error: {e}")
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        error_msg = f"Critical Failure in Akamai Cloud Billing Crawler:\n```\n{traceback.format_exc()}\n```"
        send_alert(error_msg)
        sys.exit(1)
