$ErrorActionPreference = 'Stop'

$configPath = Join-Path $PSScriptRoot '..\atm2-config.json'
$config = Get-Content -Path $configPath -Raw | ConvertFrom-Json

$atm = $config.atm2

if (-not $atm.apiToken -or $atm.apiToken -match '<paste-your-atm2-bearer-token-here>') {
    Write-Host 'ATM2 config is not populated. Update atm2-config.json with the real bearer token.'
    exit 1
}

Write-Host 'ATM2 configuration loaded successfully.'
Write-Host "Base URL: $($atm.baseUrl)"
Write-Host "Space ID: $($atm.spaceId)"
Write-Host "Space Name: $($atm.spaceName)"
Write-Host "Folder: $($atm.folderPath)"
Write-Host "Quick Look Plan ID: $($atm.quickLookPlanId)"

$global:ATM2_CONFIG = $atm
