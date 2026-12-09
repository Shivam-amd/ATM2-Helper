param(
    [string]$ConfigPath = "$(Join-Path $PSScriptRoot '..\atm2-config.json')",
    [string]$SpaceId,
    [string]$PlanPayloadPath,
    [string]$BaseUrl,
    [string]$ExistingPlanId,
    [switch]$UpdateExistingPlan,
    [switch]$SkipApiCall
)

$ErrorActionPreference = 'Stop'

$config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
$atm = $config.atm2

if (-not $BaseUrl) { $BaseUrl = $atm.baseUrl }
if (-not $SpaceId) { $SpaceId = $atm.spaceId }
if (-not $PlanPayloadPath) { $PlanPayloadPath = (Join-Path $PSScriptRoot '..\generated-new-plan-template.json') }

if ($UpdateExistingPlan -and -not $ExistingPlanId) {
    throw 'Please provide -ExistingPlanId when using -UpdateExistingPlan.'
}

$operation = if ($UpdateExistingPlan) { 'Update' } else { 'Create' }
$uri = if ($UpdateExistingPlan) { "$BaseUrl/spaces/$SpaceId/TestPlans/UpdateTestPlanUsingJSON" } else { "$BaseUrl/spaces/$SpaceId/TestPlans/CreateTestPlanUsingJSON" }

Write-Host "$operation endpoint target: $uri"
Write-Host 'The ATM contract allows using the exported JSON from a similar plan as the request body, then overriding the selected historical configuration and Test Case list.'

if (-not $SkipApiCall -and (Test-Path $PlanPayloadPath)) {
    try {
        $requestBody = Get-Content -Path $PlanPayloadPath -Raw
        $payloadJson = $requestBody | ConvertFrom-Json -Depth 100
        if ($UpdateExistingPlan) {
            $payloadJson.TestPlanId = [int]$ExistingPlanId
        }
        $response = Invoke-RestMethod -Uri $uri -Method Post -Headers @{ Authorization = "Bearer $($atm.apiToken)"; Accept = 'application/json'; 'Content-Type' = 'application/json' } -Body ($payloadJson | ConvertTo-Json -Depth 100)
        $response | ConvertTo-Json -Depth 100 | Out-File -FilePath (Join-Path $PSScriptRoot '..\create-plan-result.json') -Encoding UTF8
        Write-Host 'Live create/update call succeeded and the response was saved to create-plan-result.json'
        return
    }
    catch {
        Write-Warning "Create/update call failed: $($_.Exception.Message)"
        Write-Host 'Falling back to the request template to preserve the exact contract for review.'
    }
}

$payload = [pscustomobject]@{
    endpoint = $uri
    method = 'POST'
    headers = @{
        Authorization = 'Bearer <token>'
        Accept = 'application/json'
        'Content-Type' = 'application/json'
    }
    requestBodyPath = $PlanPayloadPath
    notes = @(
        'Use the exported JSON from a similar plan as the base body.',
        'For Manual Test Plans, automated-only fields can be null/0/empty and are safely ignored.',
        'Set FolderId and/or SubFolderPath if a specific placement is needed.',
        'UpdateExistingPlan should use POST /spaces/{spaceId}/TestPlans/UpdateTestPlanUsingJSON with the target TestPlanId.'
    )
}

$payload | ConvertTo-Json -Depth 10 | Out-File -FilePath (Join-Path $PSScriptRoot '..\create-plan-template.json') -Encoding UTF8
Write-Host 'Create-plan request template saved.'
