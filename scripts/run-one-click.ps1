param(
    [string]$ExcelPath,
    [string]$NewPlanName,
    [string[]]$PriorPlanIds,
    [string]$ConfigPath = "$(Join-Path $PSScriptRoot '..\atm2-config.json')"
)

$ErrorActionPreference = 'Stop'

Write-Host 'ATM2 One-Click Helper'
Write-Host '---'

# Validate config
& (Join-Path $PSScriptRoot 'validate-atm2-config.ps1')

# Parse Excel cases if provided
if ($ExcelPath) {
    & (Join-Path $PSScriptRoot 'search-prior-test-plans.ps1') -ConfigPath $ConfigPath -ExcelPath $ExcelPath -PriorPlanIds $PriorPlanIds
}

# Build template if a plan name is provided
if ($NewPlanName) {
    $cases = @()
    if ($global:ATM2_TEST_CASES) {
        $cases = $global:ATM2_TEST_CASES
    }

    if (-not $cases -or $cases.Count -eq 0) {
        $cases = @('TC-001', 'TC-002')
    }

    & (Join-Path $PSScriptRoot 'build-new-test-plan.ps1') -ConfigPath $ConfigPath -NewPlanName $NewPlanName -TestCases $cases
}

Write-Host '---'
Write-Host 'One-click setup complete.'
Write-Host 'To finish the live ATM2 API integration, replace the working API root and payload contract once the real ATM2 REST endpoint is confirmed.'
