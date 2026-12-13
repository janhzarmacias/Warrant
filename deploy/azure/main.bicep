// Referencia de Warrant en Azure Container Apps. Se despliega en dos pasadas (ver deploy.ps1):
// deployApps=false crea registro, bóveda, identidad, red de observabilidad y base; true crea las apps.
targetScope = 'resourceGroup'

param location string = resourceGroup().location
@minLength(3)
@maxLength(12)
param prefix string = 'warrant'
param deployApps bool = false
@secure()
param dbPassword string
@description('Inquilino de Microsoft Entra ID')
param tenantId string = subscription().tenantId
@description('Id de aplicación (cliente) de la API registrada en Entra ID')
param apiClientId string = ''
param publisherEmail string = 'admin@example.com'
param imageTag string = 'latest'

var suffix = take(uniqueString(resourceGroup().id), 6)
var vaultName = '${prefix}-kv-${suffix}'
var issuer = '${environment().authentication.loginEndpoint}${tenantId}/v2.0'
var jwksUrl = '${environment().authentication.loginEndpoint}${tenantId}/discovery/v2.0/keys'
var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var kvSecretsUserRole = '4633458b-17de-408a-b874-0445c86b69e6'

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-id'
  location: location
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: '${prefix}acr${suffix}'
  location: location
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: vaultName
  location: location
  properties: {
    tenantId: tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    softDeleteRetentionInDays: 7
  }
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, identity.id, acrPullRole)
  scope: registry
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', acrPullRole)
  }
}

resource secretsUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, identity.id, kvSecretsUserRole)
  scope: vault
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', kvSecretsUserRole)
  }
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs'
  location: location
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 30 }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${prefix}-insights'
  location: location
  kind: 'web'
  properties: { Application_Type: 'web', WorkspaceResourceId: logs.id }
}

resource environmentApps 'Microsoft.App/managedEnvironments@2024-10-02-preview' = {
  name: '${prefix}-env'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
    appInsightsConfiguration: { connectionString: insights.properties.ConnectionString }
    openTelemetryConfiguration: { tracesConfiguration: { destinations: ['appInsights'] } }
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: '${prefix}-pg-${suffix}'
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: 'warrant'
    administratorLoginPassword: dbPassword
    storage: { storageSizeGB: 32 }
  }
  resource database 'databases' = { name: 'warrant' }
  // Referencia: permite a servicios de Azure. En producción, red privada.
  resource firewall 'firewallRules' = {
    name: 'azure-services'
    properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
  }
}

// --- aplicaciones ---
var databaseUrl = 'postgresql+psycopg://warrant:${dbPassword}@${postgres.properties.fullyQualifiedDomainName}:5432/warrant?sslmode=require'
var image = '${registry.properties.loginServer}/warrant:${imageTag}'
var gatewayImage = '${registry.properties.loginServer}/warrant-gateway:${imageTag}'
var registries = [{ server: registry.properties.loginServer, identity: identity.id }]
var userIdentity = { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
var vaultSecrets = [for name in ['warrant-key', 'warrant-public', 'agent-token', 'entra-jwks']: {
  name: name
  keyVaultUrl: 'https://${vaultName}${environment().suffixes.keyvaultDns}/secrets/${name}'
  identity: identity.id
}]
var secrets = concat(vaultSecrets, [{ name: 'database-url', value: databaseUrl }])

var commonEnv = [
  { name: 'DATABASE_URL', secretRef: 'database-url' }
  { name: 'WARRANT_KEY_FILE', value: '/secrets/warrant-key.pem' }
  { name: 'KEYCLOAK_ISSUER', value: issuer }
  { name: 'KEYCLOAK_JWKS_URL', value: jwksUrl }
  { name: 'OIDC_AUDIENCE', value: apiClientId }
  { name: 'OTEL_EXPORTER_OTLP_PROTOCOL', value: 'grpc' }
  { name: 'GATEWAY_URL', value: 'http://${prefix}-gateway' }
  { name: 'GATEWAY_AGENT_TOKEN', secretRef: 'agent-token' }
  { name: 'ORDERS_MCP_URL', value: 'http://${prefix}-orders/mcp' }
]
var keyVolume = [{ name: 'keys', storageType: 'Secret', secrets: [{ secretRef: 'warrant-key', path: 'warrant-key.pem' }] }]
var keyMount = [{ volumeName: 'keys', mountPath: '/secrets' }]

var services = [
  { name: 'api', external: true, port: 9000, command: ['uvicorn', '--factory', 'warrant.api.app:create_app', '--host', '0.0.0.0', '--port', '9000'] }
  { name: 'approvals', external: true, port: 9002, command: ['uvicorn', '--factory', 'warrant.approvals_main:app', '--host', '0.0.0.0', '--port', '9002'] }
  { name: 'orders', external: false, port: 9001, command: ['python', '-m', 'warrant.mcp_orders'] }
]

resource apps 'Microsoft.App/containerApps@2024-03-01' = [for service in services: if (deployApps) {
  name: '${prefix}-${service.name}'
  location: location
  identity: userIdentity
  properties: {
    managedEnvironmentId: environmentApps.id
    configuration: {
      ingress: { external: service.external, targetPort: service.port, allowInsecure: !service.external }
      registries: registries
      secrets: secrets
    }
    template: {
      containers: [{
        name: service.name
        image: image
        command: service.command
        env: concat(commonEnv, [
          { name: 'HOST', value: '0.0.0.0' }
          { name: 'ORDERS_ALLOWED_HOSTS', value: '${prefix}-orders' }
        ])
        volumeMounts: keyMount
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
      }]
      volumes: keyVolume
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
  dependsOn: [acrPull, secretsUser]
}]

resource gateway 'Microsoft.App/containerApps@2024-03-01' = if (deployApps) {
  name: '${prefix}-gateway'
  location: location
  identity: userIdentity
  properties: {
    managedEnvironmentId: environmentApps.id
    configuration: {
      ingress: { external: false, targetPort: 8080, allowInsecure: true }
      registries: registries
      secrets: vaultSecrets
    }
    template: {
      containers: [{
        name: 'gateway'
        image: gatewayImage
        env: [
          { name: 'AGENT_GATEWAY_CONFIG', value: '/app/config/warrant.yaml' }
          { name: 'AGENT_GATEWAY_DELEGATION_ISSUER', value: 'warrant-local' }
          { name: 'AGENT_GATEWAY_DELEGATION_PUBLIC_KEY_FILE', value: '/secrets/warrant-public.pem' }
          { name: 'AGENT_GATEWAY_OIDC_ISSUER', value: issuer }
          { name: 'AGENT_GATEWAY_OIDC_AUDIENCE', value: apiClientId }
          { name: 'AGENT_GATEWAY_OIDC_JWKS_FILE', value: '/secrets/entra-jwks.json' }
        ]
        volumeMounts: [{ volumeName: 'public', mountPath: '/secrets' }]
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
      }]
      volumes: [{
        name: 'public'
        storageType: 'Secret'
        secrets: [{ secretRef: 'warrant-public', path: 'warrant-public.pem' }, { secretRef: 'entra-jwks', path: 'entra-jwks.json' }]
      }]
      // Una réplica: el Gateway usa SQLite. Su estado vive en el contenedor y se pierde al reiniciar.
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
  dependsOn: [acrPull, secretsUser]
}

// Carga los datos sintéticos una vez: az containerapp job start -n <prefix>-seed
resource seedJob 'Microsoft.App/jobs@2024-03-01' = if (deployApps) {
  name: '${prefix}-seed'
  location: location
  identity: userIdentity
  properties: {
    environmentId: environmentApps.id
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 300
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: registries
      secrets: secrets
    }
    template: {
      containers: [{
        name: 'seed'
        image: image
        command: ['python', '-m', 'warrant.seed']
        env: concat(commonEnv, [{ name: 'WARRANT_PUBLIC_DIR', value: '/tmp/public' }])
        volumeMounts: keyMount
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
      }]
      volumes: keyVolume
    }
  }
  dependsOn: [acrPull, secretsUser]
}

resource apim 'Microsoft.ApiManagement/service@2023-05-01-preview' = if (deployApps) {
  name: '${prefix}-apim-${suffix}'
  location: location
  sku: { name: 'Consumption', capacity: 0 }
  properties: { publisherEmail: publisherEmail, publisherName: 'Warrant' }

  resource api 'apis' = {
    name: 'cases'
    properties: {
      displayName: 'Casos'
      path: 'warrant'
      protocols: ['https']
      subscriptionRequired: false
      serviceUrl: deployApps ? 'https://${apps[0]!.properties.configuration.ingress.fqdn}' : ''
    }
    resource create 'operations' = {
      name: 'create'
      properties: { displayName: 'Crear caso', method: 'POST', urlTemplate: '/cases' }
    }
    resource read 'operations' = {
      name: 'read'
      properties: {
        displayName: 'Leer caso'
        method: 'GET'
        urlTemplate: '/cases/{id}'
        templateParameters: [{ name: 'id', type: 'string', required: true }]
      }
    }
    resource policy 'policies' = {
      name: 'policy'
      properties: {
        format: 'rawxml'
        value: '<policies><inbound><base /><validate-jwt header-name="Authorization" failed-validation-httpcode="401"><openid-config url="${issuer}/.well-known/openid-configuration" /><audiences><audience>${apiClientId}</audience></audiences></validate-jwt></inbound><backend><base /></backend><outbound><base /></outbound><on-error><base /></on-error></policies>'
      }
    }
  }
}

output registryName string = registry.name
output vaultName string = vault.name
output apiUrl string = deployApps ? '${apim!.properties.gatewayUrl}/warrant' : ''
