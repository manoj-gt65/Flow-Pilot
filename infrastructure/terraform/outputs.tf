output "resource_group_name" {
  value = azurerm_resource_group.flowpilot.name
}

output "cluster_name" {
  value = azurerm_kubernetes_cluster.flowpilot.name
}

output "cluster_fqdn" {
  value = azurerm_kubernetes_cluster.flowpilot.fqdn
}

output "kubeconfig_command" {
  value = "az aks get-credentials --resource-group ${azurerm_resource_group.flowpilot.name} --name ${azurerm_kubernetes_cluster.flowpilot.name}"
}

