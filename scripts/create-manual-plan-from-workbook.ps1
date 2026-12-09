param(
    [string]$WorkbookPath = 'C:\Users\skumar22\Documents\ATM2-Helper\TurinPI-100B_Patch 3_ESBQA-38550_Test_plan.xlsx',
    [string]$TemplatePath = 'C:\Users\skumar22\Documents\ATM2-Helper\generated-new-plan-template.json',
    [string]$ConfigPath = 'C:\Users\skumar22\Documents\ATM2-Helper\atm2-config.json',
    [string]$SpaceId,
    [string]$BaseUrl,
    [string]$PlanName = 'TurinPI-100B Patch 3 ESBQA-38550',
    [switch]$UpdateExistingPlan,
    [int]$ExistingPlanId,
    [switch]$SkipApiCall
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $ConfigPath)) {
    throw "Config file not found: $ConfigPath"
}

$config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
$atm = $config.atm2

if (-not $BaseUrl) { $BaseUrl = $atm.baseUrl }
if (-not $SpaceId) { $SpaceId = $atm.spaceId }
if (-not $atm.apiToken -or $atm.apiToken -match '<paste-your-atm2-bearer-token-here>') {
    throw 'ATM2 config is not populated. Update atm2-config.json with the real bearer token.'
}

if (-not (Test-Path $TemplatePath)) {
    throw "Template file not found: $TemplatePath. Generate it from the workbook first."
}

if ($UpdateExistingPlan -and -not $ExistingPlanId) {
    throw 'Please provide -ExistingPlanId when using -UpdateExistingPlan.'
}

$template = Get-Content -Path $TemplatePath -Raw | ConvertFrom-Json -Depth 100
if ($PlanName) { $template.Name = $PlanName }

if ($UpdateExistingPlan) {
    $uri = "$BaseUrl/spaces/$SpaceId/TestPlans/UpdateTestPlanUsingJSON"
    $template.TestPlanId = $ExistingPlanId
    $operationName = 'Update'
}
else {
    $uri = "$BaseUrl/spaces/$SpaceId/TestPlans/CreateTestPlanUsingJSON"
    $operationName = 'Create'
}

$rootPath = Split-Path $PSScriptRoot -Parent
$outputPayloadPath = Join-Path $rootPath 'create-plan-live-payload.json'

Write-Host "Operation: $operationName"
Write-Host "Endpoint: $uri"
Write-Host "Plan name: $($template.Name)"
Write-Host "Test case count: $($template.TestCases.Count)"

if ($SkipApiCall) {
    $template | ConvertTo-Json -Depth 100 | Out-File -FilePath $outputPayloadPath -Encoding UTF8
    Write-Host "Prepared payload saved to $outputPayloadPath. No live API call was performed."
    return
}

try {
    $response = Invoke-RestMethod -Uri $uri -Method Post -Headers @{
        Authorization = "Bearer $($atm.apiToken)"
        Accept = 'application/json'
        'Content-Type' = 'application/json'
    } -Body ($template | ConvertTo-Json -Depth 100)

    $response | ConvertTo-Json -Depth 100 | Out-File -FilePath (Join-Path $rootPath 'create-plan-result.json') -Encoding UTF8
    Write-Host 'Create/update call succeeded.'
    Write-Host "Result saved to: $(Join-Path $rootPath 'create-plan-result.json')"
}
catch {
    Write-Warning "The live ATM call failed: $($_.Exception.Message)"
    $template | ConvertTo-Json -Depth 100 | Out-File -FilePath $outputPayloadPath -Encoding UTF8
    Write-Host "The payload was retained for review in $outputPayloadPath."
}
