terraform {
  required_providers {
    linode = {
      source  = "linode/linode"
      version = "~> 2.0"
    }
  }
}

provider "linode" {
  token = var.linode_token
}

resource "linode_lke_cluster" "demo_cluster" {
  label       = "finops-demo-cluster"
  k8s_version = "1.29"
  region      = "us-east"

  pool {
    type  = "g6-standard-2"
    count = 1
  }
}

output "kubeconfig" {
  value     = linode_lke_cluster.demo_cluster.kubeconfig
  sensitive = true
}
