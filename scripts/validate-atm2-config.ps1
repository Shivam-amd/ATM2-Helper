$ErrorActionPreference = 'Stop'

$configPath = Join-Path $PSScriptRoot '..\atm2-config.json'
if (-not (Test-Path $configPath)) {
    throw "Missing config file: $configPath"
}

$config = Get-Content -Path $configPath -Raw | ConvertFrom-Json
$atm = $config.atm2

$required = @('apiToken','baseUrl','spaceId','spaceName','folderPath','quickLookPlanId')
$missing = @()
foreach ($key in $required) {
    if (-not $atm.$key -or ($key -eq 'apiToken' -and $atm.apiToken -match '<paste-your-atm2-bearer-token-here>')) {
        $missing += $key
    }
}

if ($missing.Count -gt 0) {
    Write-Host "Missing or unconfigured values: $($missing -join ', ')"
    exit 1
}

Write-Host 'ATM2 config validation passed.'
Write-Host "Base URL: $($atm.baseUrl)"
Write-Host "Space ID: $($atm.spaceId)"
Write-Host "Folder: $($atm.folderPath)"
Write-Host "Quick Look Plan: $($atm.quickLookPlanId)"
