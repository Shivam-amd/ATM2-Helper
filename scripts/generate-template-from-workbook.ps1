param(
    [string]$WorkbookPath = 'C:\Users\skumar22\Documents\ATM2-Helper\TurinPI-100B_Patch 3_ESBQA-38550_Test_plan.xlsx',
    [string]$OutputPath = 'C:\Users\skumar22\Documents\ATM2-Helper\generated-new-plan-template.json',
    [string]$PlanName = 'TurinPI-100B Patch 3 ESBQA-38550'
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $WorkbookPath)) {
    throw "Workbook not found: $WorkbookPath"
}

$excel = New-Object -ComObject Excel.Application
$excel.Visible = $false
$excel.DisplayAlerts = $false

try {
    $workbook = $excel.Workbooks.Open($WorkbookPath)
    $sheet = $workbook.Worksheets.Item(1)
    $usedRange = $sheet.UsedRange

    $headers = @()
    for ($c = 1; $c -le $usedRange.Columns.Count; $c++) {
        $headers += [string]$usedRange.Cells.Item(1, $c).Text
    }

    $idx = [array]::IndexOf($headers, 'Test Case')
    if ($idx -lt 0) {
        throw "Column 'Test Case' was not found in the workbook."
    }

    $cases = @()
    for ($r = 2; $r -le $usedRange.Rows.Count; $r++) {
        $cellValue = [string]$usedRange.Cells.Item($r, $idx + 1).Text
        if ($cellValue -and $cellValue.Trim()) {
            $cases += $cellValue.Trim()
        }
    }

    $payload = [ordered]@{
        Name = $PlanName
        TestPlanType = 'Manual'
        Status = 'Drafted'
        FolderPath = 'Coverage Maps/Test Plans'
        SubFolderPath = ''
        FolderId = 0
        ParentCoverageMapId = 0
        TestCases = @()
    }

    foreach ($caseName in $cases) {
        $payload.TestCases += [ordered]@{
            Name = $caseName
            Type = 'Manual'
            Status = 'Not Run'
            TestCaseName = $caseName
            TestCaseId = $null
        }
    }

    $payload | ConvertTo-Json -Depth 100 | Set-Content -Path $OutputPath -Encoding UTF8
    Write-Host "Generated $($cases.Count) test cases from workbook."
    Write-Host "Plan name: $PlanName"
    Write-Host "Output: $OutputPath"
}
finally {
    if ($excel) {
        $workbook.Close($false)
        $excel.Quit()
        [System.Runtime.InteropServices.Marshal]::ReleaseComObject($excel) | Out-Null
    }
}
