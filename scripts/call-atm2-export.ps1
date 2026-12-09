param(
    [string]$ConfigPath = "$(Join-Path $PSScriptRoot '..\atm2-config.json')",
    [string]$SpaceId,
    [string]$TestPlanId,
    [string]$BaseUrl,
    [switch]$SkipApiCall
)

$ErrorActionPreference = 'Stop'

$config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
$atm = $config.atm2

if (-not $BaseUrl) { $BaseUrl = $atm.baseUrl }
if (-not $SpaceId) { $SpaceId = $atm.spaceId }
if (-not $TestPlanId) { $TestPlanId = $atm.quickLookPlanId }
if ($BaseUrl -match '^http://') { $BaseUrl = $BaseUrl -replace '^http://', 'https://' }

$token = $atm.apiToken
$endpoint = "$BaseUrl/spaces/$SpaceId/TestPlans/ExportTestPlanDetailsInJSONFormat/$TestPlanId"

Write-Host "Calling endpoint: $endpoint"

if (-not $SkipApiCall) {
    try {
        $response = Invoke-RestMethod -Uri $endpoint -Method Get -Headers @{ Authorization = "Bearer $token"; Accept = 'application/json' } -ContentType 'application/json'
        $response | ConvertTo-Json -Depth 100 | Out-File -FilePath (Join-Path $PSScriptRoot '..\export-plan-template.json') -Encoding UTF8
        Write-Host 'Export plan JSON saved to export-plan-template.json'
        return
    }
    catch {
        Write-Warning "Export call failed: $($_.Exception.Message)"
        Write-Host 'Falling back to the request template so you can review the exact endpoint contract.'
    }
}

$payload = [pscustomobject]@{
    endpoint = $endpoint
    method = 'GET'
    headers = @{
        Authorization = 'Bearer <token>'
        Accept = 'application/json'
    }
    note = 'The ATM REST contract expects the exported JSON for the selected reference plan to be used as the base template for Create/Update Test Plan calls.'
}

$payload | ConvertTo-Json -Depth 10 | Out-File -FilePath (Join-Path $PSScriptRoot '..\export-plan-template.json') -Encoding UTF8
Write-Host 'Export endpoint request template saved.'
