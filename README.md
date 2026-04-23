# Akamai Usage Visualizer (FinOps)

A forward-looking, FinOps-compliant cost and usage visualizer for Akamai Connected Cloud (Linode). This project fetches live infrastructure metrics and usage statistics across multiple Linode accounts, aligns the data with the **FinOps Open Cost and Usage Specification (FOCUS)**, and visualizes it in a dynamic Grafana dashboard.

## Features

- 🔍 **Multi-Dimensional Explorer**: Instantly slice and dice your cloud spend by Department, Team, Resource Type, or LKE Cluster.
- 📊 **FOCUS Compliant**: Data is stored using standard FOCUS taxonomy (`ChargePeriodStart`, `BilledCost`, `UsageQuantity`), ensuring interoperability with enterprise FinOps tools.
- 🚀 **LKE Cluster Tracking**: Automatically detects Linode Kubernetes Engine nodes and groups their costs into discrete clusters.
- 📈 **Granular Usage Utilization**: Tracks actual CPU utilization alongside estimated costs.
- 🔒 **Enterprise Secure**: All tokens and passwords are injected via strict Kubernetes Secrets or environment variables.

## Architecture

This project consists of three main components:
1. **The Python Crawler (`main.py`)**: A lightweight Python script that queries the Linode API to discover active resources, match them against the pricing catalog, and fetch utilization stats.
2. **PostgreSQL Database**: Stores the time-series data using the FOCUS schema (`focus_cost_data`).
3. **Grafana**: Provides the interactive FinOps visualization layer.

---

## Local Deployment (Docker Compose)

The easiest way to test the visualizer is locally via Docker Compose.

### 1. Setup Environment
Copy the example environment file and fill in your passwords and Linode Personal Access Tokens (PATs):
```bash
cp .env.example .env
```
*(Edit `.env` and add your tokens)*

### 2. Configure Accounts
Map your Linode accounts to internal departments and teams.
```bash
cp accounts.example.yaml accounts.yaml
```
*(Edit `accounts.yaml` to match your organizational structure)*

### 3. Launch
```bash
docker compose up -d --build
```
Access Grafana at `http://localhost:3000` (Default login: `admin` / what you set in `.env`).

---

## Production Deployment (Kubernetes)

For a permanent, automated deployment, we provide native Kubernetes manifests designed to run on a Linode Kubernetes Engine (LKE) cluster.

### 1. Provision an LKE Cluster (Optional Automation)
You can use the provided Terraform scripts to spin up an LKE cluster:
```bash
cd terraform
terraform init
terraform apply -var="linode_token=YOUR_ADMIN_PAT"
terraform output -raw kubeconfig > kubeconfig.yaml
export KUBECONFIG=kubeconfig.yaml
```

### 2. Build and Push the Crawler Image
```bash
docker build -t your-docker-hub-username/akamai-usage-visualizer-crawler:latest .
docker push your-docker-hub-username/akamai-usage-visualizer-crawler:latest
```
*(Remember to update the image name in `k8s/crawler-cronjob.yaml`)*

### 3. Apply Configuration and Secrets
```bash
cp k8s/config.example.yaml k8s/config.yaml
cp k8s/secrets.example.yaml k8s/secrets.yaml
```
**Important:** Edit both files to insert your real Linode PATs and desired database passwords.

```bash
kubectl apply -f k8s/secrets.yaml
kubectl apply -f k8s/config.yaml
```

### 4. Deploy the Stack
```bash
kubectl apply -f k8s/postgres.yaml
kubectl apply -f k8s/grafana.yaml
kubectl apply -f k8s/crawler-cronjob.yaml
```

The crawler will automatically run as a Kubernetes `CronJob` at the top of every hour.

### 5. Access the Dashboard
Wait for the LoadBalancer to provision an external IP:
```bash
kubectl get svc grafana
```
Visit `http://<EXTERNAL-IP>` in your browser. Import the provided `grafana/dashboards/finops_explorer.json` dashboard to view your data!

## License
MIT License. See `LICENSE` for details.
