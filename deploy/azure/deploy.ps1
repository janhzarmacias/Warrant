<#
Despliega la referencia en Azure. GENERA COSTO (ver README.md). Requiere Azure CLI con sesión iniciada,
el entorno virtual del proyecto y Agent Gateway en su rama warrant-0.2.
    ./deploy/azure/deploy.ps1 -ResourceGroup warrant-rg -ApiClientId <guid>
#>
param(
    [Parameter(Mandatory)] [string] $ResourceGroup,
    [Parameter(Mandatory)] [string] $ApiClientId,
    [string] $Location = "eastus2",
    [string] $GatewayDir = "$PSScriptRoot/../../../Agent-Gateway/repo"
)
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot/../.."
$work = Join-Path ([IO.Path]::GetTempPath()) ("warrant-deploy-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $work | Out-Null

function Invoke-Az { $out = & az @args; if ($LASTEXITCODE) { throw "az $($args[0]) $($args[1]) falló" }; $out }
function New-Secret([int] $bytes) {
    $buffer = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    ([Convert]::ToBase64String($buffer) -replace '[+/=]', 'x')
}

$tenant = Invoke-Az account show --query tenantId -o tsv
Invoke-Az group create -n $ResourceGroup -l $Location -o none
$dbPassword = (New-Secret 24) + "aA1"

$base = Invoke-Az deployment group create -g $ResourceGroup -f "$PSScriptRoot/main.bicep" `
    -p dbPassword=$dbPassword deployApps=false --query properties.outputs -o json | ConvertFrom-Json
$acr = $base.registryName.value
$vault = $base.vaultName.value

# Quien despliega necesita poder escribir secretos en la bóveda.
$me = Invoke-Az ad signed-in-user show --query id -o tsv
$vaultId = Invoke-Az keyvault show -n $vault --query id -o tsv
Invoke-Az role assignment create --assignee $me --role "Key Vault Secrets Officer" --scope $vaultId -o none
Start-Sleep -Seconds 60   # la asignación de rol tarda en aplicarse

$agentToken = New-Secret 32
$python = "$root/.venv/Scripts/python.exe"
& $python -c "import sys; from pathlib import Path; from warrant.identity import TokenIssuer as T; d=Path(sys.argv[1]); d.joinpath('public.pem').write_bytes(T.from_file(d/'key.pem').public_pem())" $work
if ($LASTEXITCODE) { throw "no se pudo generar la clave" }
Invoke-RestMethod "https://login.microsoftonline.com/$tenant/discovery/v2.0/keys" | ConvertTo-Json -Depth 5 |
    Set-Content -Encoding ascii "$work/jwks.json"
Set-Content -NoNewline -Encoding ascii "$work/agent.txt" $agentToken

try {
    foreach ($item in @(@("warrant-key", "key.pem"), @("warrant-public", "public.pem"),
                        @("entra-jwks", "jwks.json"), @("agent-token", "agent.txt"))) {
        Invoke-Az keyvault secret set --vault-name $vault -n $item[0] --file "$work/$($item[1])" -o none
    }

    Invoke-Az acr build -r $acr -t warrant:latest $root -o none
    Invoke-Az acr build -r $acr -t agent-gateway:latest $GatewayDir -o none
    # La política lleva el resumen del token real, no el de demo.
    $sha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash(
            [Text.Encoding]::ASCII.GetBytes($agentToken))).Replace("-", "").ToLower()
    (Get-Content "$root/policies/gateway.yaml" -Raw) -replace 'token_sha256: \w+', "token_sha256: $sha" |
        Set-Content -Encoding ascii "$work/warrant.yaml"
    Copy-Item "$PSScriptRoot/gateway.Dockerfile" "$work/Dockerfile"
    Remove-Item "$work/key.pem", "$work/agent.txt"
    Invoke-Az acr build -r $acr -t warrant-gateway:latest --build-arg "BASE=$acr.azurecr.io/agent-gateway:latest" $work -o none

    $apps = Invoke-Az deployment group create -g $ResourceGroup -f "$PSScriptRoot/main.bicep" `
        -p dbPassword=$dbPassword deployApps=true apiClientId=$ApiClientId --query properties.outputs -o json |
        ConvertFrom-Json
    Invoke-Az containerapp job start -g $ResourceGroup -n warrant-seed -o none
    "API detrás de API Management: $($apps.apiUrl.value)"
}
finally {
    foreach ($file in "key.pem", "agent.txt", "public.pem", "jwks.json", "warrant.yaml", "Dockerfile") {
        $path = Join-Path $work $file
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path }
    }
}
