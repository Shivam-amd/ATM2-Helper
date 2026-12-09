param(
    [string]$ExcelPath,
    [string[]]$PriorPlanIds,
    [string]$NewPlanName,
    [string]$ConfigPath = "$(Join-Path $PSScriptRoot '..\atm2-config.json')"
)

$ErrorActionPreference = 'Stop'

Write-Host 'ATM2 helper start'
Write-Host '---'

& (Join-Path $PSScriptRoot 'validate-atm2-config.ps1')

if (-not $ExcelPath) {
    Write-Host 'No Excel file provided. This helper is ready for the next step: provide -ExcelPath to prepare the list of test cases.'
    exit 0
}

& (Join-Path $PSScriptRoot 'search-prior-test-plans.ps1') -ConfigPath $ConfigPath -ExcelPath $ExcelPath -PriorPlanIds $PriorPlanIds

if ($NewPlanName) {
    $testCases = $global:ATM2_TEST_CASES
    if ($testCases -and $testCases.Count -gt 0) {
        & (Join-Path $PSScriptRoot 'build-new-test-plan.ps1') -ConfigPath $ConfigPath -NewPlanName $NewPlanName -TestCases $testCases
    }
}

Write-Host '---'
Write-Host 'ATM2 helper completed.'
Write-Host 'Next step: once the real ATM2 base URL is confirmed, replace the template payload with the exported JSON and call CreateTestPlanUsingJSON.'
