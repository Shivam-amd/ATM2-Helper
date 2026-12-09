param(
    [string]$ConfigPath = "$(Join-Path $PSScriptRoot '..\atm2-config.json')",
    [string]$ReferencePlanId = '302769',
    [string]$NewPlanName,
    [string[]]$TestCases,
    [string]$FolderPath = 'Coverage Maps/Test Plans',
    [string]$SubFolderPath,
    [string]$PlanType = 'Manual',
    [int]$FolderId,
    [int]$ParentCoverageMapId,
    [string]$TemplateJsonPath = (Join-Path $PSScriptRoot '..\export-plan-template.json')
)

$ErrorActionPreference = 'Stop'

if (-not $NewPlanName) { throw 'Please provide -NewPlanName.' }
if (-not $TestCases -or $TestCases.Count -eq 0) { throw 'Please provide at least one test case in -TestCases.' }

$config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
$atm = $config.atm2

if (-not $atm.apiToken -or $atm.apiToken -match '<paste-your-atm2-bearer-token-here>') {
    throw 'ATM2 config is not populated. Update atm2-config.json with the real bearer token.'
}

$basePayload = [ordered]@{
    Name = $NewPlanName
    TestPlanType = $PlanType
    Status = 'Drafted'
    FolderPath = $FolderPath
    SubFolderPath = $SubFolderPath
    FolderId = $FolderId
    ParentCoverageMapId = $ParentCoverageMapId
    TestCases = @()
}

foreach ($testCase in $TestCases) {
    $basePayload.TestCases += [ordered]@{
        Name = $testCase
        Type = 'Manual'
        Status = 'Not Run'
        TestCaseName = $testCase
        TestCaseId = $null
    }
}

if (Test-Path $TemplateJsonPath) {
    $reference = Get-Content -Path $TemplateJsonPath -Raw | ConvertFrom-Json -Depth 100
    if ($reference -and $reference.PSObject.Properties.Name -contains 'Name') {
        $basePayload.Name = if ($NewPlanName) { $NewPlanName } else { $reference.Name }
        $basePayload.TestPlanType = if ($reference.TestPlanType) { $reference.TestPlanType } else { $PlanType }
        $basePayload.Status = if ($reference.Status) { $reference.Status } else { 'Drafted' }
        if (-not $FolderId -and $reference.FolderId) { $basePayload.FolderId = $reference.FolderId }
        if (-not $ParentCoverageMapId -and $reference.ParentCoverageMapId) { $basePayload.ParentCoverageMapId = $reference.ParentCoverageMapId }
        if (-not $SubFolderPath -and $reference.SubFolderPath) { $basePayload.SubFolderPath = $reference.SubFolderPath }
    }
}

Write-Host 'Prepared a new plan payload template for the ATM Create/Update Test Plan API.'
Write-Host 'Important: for Manual plans, automated-only fields may be null/0/empty and are safely ignored by the service.'
Write-Host "Reference plan ID: $ReferencePlanId"
Write-Host "New plan name: $NewPlanName"
Write-Host "Test cases: $($TestCases.Count)"
Write-Host "Folder placement: $FolderPath"; if ($SubFolderPath) { Write-Host "SubFolderPath: $SubFolderPath" }

$outputPath = Join-Path $PSScriptRoot '..\generated-new-plan-template.json'
$basePayload | ConvertTo-Json -Depth 100 | Out-File -FilePath $outputPath -Encoding UTF8
Write-Host "Payload template saved to: $outputPath"

$global:ATM2_NEW_PLAN_TEMPLATE = $basePayload
