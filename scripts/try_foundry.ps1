<#
Prueba con Foundry usando el inicio de sesion del modulo Az de PowerShell (Windows).
La sesion y el token viven solo en este proceso: no se escribe ningun archivo y al terminar se borran.

    .\scripts\try_foundry.ps1
    .\scripts\try_foundry.ps1 -Tenant <id>

Requiere el modulo Az.Accounts (Install-Module Az.Accounts -Scope CurrentUser).
#>
param([string]$Tenant = "")
$ErrorActionPreference = "Stop"
if (-not (Get-Module -ListAvailable Az.Accounts)) { throw "Falta el modulo Az.Accounts." }
Disable-AzContextAutosave -Scope Process | Out-Null

$python = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"
try {
    $login = @{}
    if ($Tenant) { $login.Tenant = $Tenant }
    Connect-AzAccount @login | Out-Null
    Write-Host "Sesion iniciada como $((Get-AzContext).Account.Id)" -ForegroundColor Green

    $token = Get-AzAccessToken -ResourceUrl "https://ai.azure.com" -AsSecureString
    $env:FOUNDRY_TOKEN = [System.Net.NetworkCredential]::new("", $token.Token).Password
    & $python (Join-Path $PSScriptRoot "try_foundry.py")
}
finally {
    Remove-Item Env:FOUNDRY_TOKEN -ErrorAction SilentlyContinue
    Clear-AzContext -Scope Process -Force -ErrorAction SilentlyContinue | Out-Null
}
