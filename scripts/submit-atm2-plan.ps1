param(
    [string]$ConfigPath = "$(Join-Path $PSScriptRoot '..\atm2-config.json')",
    [string]$SpaceId,
    [string]$BaseUrl,
    [string]$PayloadPath = "$(Join-Path $PSScriptRoot '..\create-plan-live-payload.json')",
    [int]$ExistingPlanId,
    [switch]$UpdateExistingPlan,
    [switch]$SkipApiCall
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $ConfigPath)) {
    throw "Config not found: $ConfigPath"
}

$config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
$atm = $config.atm2

if (-not $BaseUrl) { $BaseUrl = $atm.baseUrl }
if (-not $SpaceId) { $SpaceId = $atm.spaceId }
if (-not $atm.apiToken -or $atm.apiToken -match '<paste-your-atm2-bearer-token-here>') {
    throw 'ATM2 config is missing a valid bearer token. Update atm2-config.json before live submission.'
}

if (-not (Test-Path $PayloadPath)) {
    throw "Payload file not found: $PayloadPath"
}

if ($UpdateExistingPlan -and -not $ExistingPlanId) {
    throw 'Please provide -ExistingPlanId when using -UpdateExistingPlan.'
}

$payload = Get-Content -Path $PayloadPath -Raw | ConvertFrom-Json -Depth 200
if ($UpdateExistingPlan) {
    $payload.TestPlanId = $ExistingPlanId
}

$operation = if ($UpdateExistingPlan) { 'Update' } else { 'Create' }
$uri = if ($UpdateExistingPlan) { "$BaseUrl/spaces/$SpaceId/TestPlans/UpdateTestPlanUsingJSON" } else { "$BaseUrl/spaces/$SpaceId/TestPlans/CreateTestPlanUsingJSON" }

Write-Host "ATM2 $operation request"
Write-Host "Endpoint: $uri"
Write-Host "Plan name: $($payload.Name)"
Write-Host "Test case count: $($payload.TestCases.Count)"

if ($SkipApiCall) {
    $payload | ConvertTo-Json -Depth 100 | Out-File -FilePath (Join-Path (Split-Path $PSScriptRoot -Parent) 'create-plan-live-payload-final.json') -Encoding UTF8
    Write-Host 'Prepared payload saved to create-plan-live-payload-final.json. No live call was made.'
    return
}

try {
    $response = Invoke-RestMethod -Uri $uri -Method Post -Headers @{
        Authorization = "Bearer $($atm.apiToken)"
        Accept = 'application/json'
        'Content-Type' = 'application/json'
    } -Body ($payload | ConvertTo-Json -Depth 200)

    $response | ConvertTo-Json -Depth 200 | Out-File -FilePath (Join-Path (Split-Path $PSScriptRoot -Parent) 'create-plan-result.json') -Encoding UTF8
    Write-Host 'ATM2 call succeeded.'
    Write-Host "Result saved to: $(Join-Path (Split-Path $PSScriptRoot -Parent) 'create-plan-result.json')"
}
catch {
    Write-Warning "ATM2 call failed: $($_.Exception.Message)"
    $payload | ConvertTo-Json -Depth 200 | Out-File -FilePath (Join-Path (Split-Path $PSScriptRoot -Parent) 'create-plan-live-payload-final.json') -Encoding UTF8
    Write-Host 'The payload was retained for review in create-plan-live-payload-final.json.'
}
