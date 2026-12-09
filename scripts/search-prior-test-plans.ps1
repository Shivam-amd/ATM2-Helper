param(
    [string]$ConfigPath = "$(Join-Path $PSScriptRoot '..\atm2-config.json')",
    [string]$ExcelPath,
    [string[]]$PriorPlanIds,
    [string]$TestCaseColumn = "Test Case"
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $ConfigPath)) {
    throw "Config file not found: $ConfigPath"
}

$config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
$atm = $config.atm2

if (-not $atm.apiToken -or $atm.apiToken -match '<paste-your-atm2-bearer-token-here>') {
    throw 'ATM2 config is not populated. Update atm2-config.json with the real bearer token.'
}

if (-not $ExcelPath) {
    throw 'Please provide -ExcelPath to the Excel file containing the Test Case column.'
}

if (-not (Test-Path $ExcelPath)) {
    throw "Excel file not found: $ExcelPath"
}

# Read Excel using the installed Excel COM provider when available.
# This is a very simple first-pass implementation for CSV/XLSX files.
function Get-TestCaseNamesFromExcel {
    param([string]$Path, [string]$ColumnName)

    $ext = [System.IO.Path]::GetExtension($Path).ToLowerInvariant()

    if ($ext -eq '.csv') {
        $rows = Import-Csv -Path $Path
    }
    elseif ($ext -in @('.xlsx', '.xls')) {
        try {
            $excel = New-Object -ComObject Excel.Application
            $excel.Visible = $false
            $workbook = $excel.Workbooks.Open($Path)
            $sheet = $workbook.Worksheets.Item(1)
            $usedRange = $sheet.UsedRange
            $rows = @()

            $headerRow = $usedRange.Rows.Item(1)
            $headers = @()
            for ($col = 1; $col -le $headerRow.Cells.Count; $col++) {
                $value = [string]$headerRow.Cells.Item(1, $col).Text
                $headers += $value
            }

            $colIndex = [array]::IndexOf($headers, $ColumnName)
            if ($colIndex -lt 0) {
                throw "Column '$ColumnName' was not found in the Excel file."
            }

            for ($row = 2; $row -le $usedRange.Rows.Count; $row++) {
                $cellValue = $usedRange.Cells.Item($row, $colIndex + 1)
                $val = [string]$cellValue.Text
                if ($val -and $val.Trim()) {
                    $rows += [pscustomobject]@{ TestCase = $val.Trim() }
                }
            }

            $workbook.Close($false)
            $excel.Quit()
            [System.Runtime.InteropServices.Marshal]::ReleaseComObject($excel) | Out-Null
            return $rows
        }
        catch {
            throw "Failed to read Excel file using COM automation. Ensure Excel is installed and the file is valid: $($_.Exception.Message)"
        }
    }
    else {
        throw "Unsupported file type: $ext. Use .csv, .xlsx, or .xls."
    }

    $columnExists = $rows[0].PSObject.Properties.Name -contains $ColumnName
    if (-not $columnExists) {
        throw "Column '$ColumnName' was not found in the file."
    }

    return $rows | Select-Object -ExpandProperty $ColumnName
}

$testCases = @(Get-TestCaseNamesFromExcel -Path $ExcelPath -ColumnName $TestCaseColumn)

Write-Host "Detected $($testCases.Count) test cases from $ExcelPath"
Write-Host "Sample cases:"
$testCases | Select-Object -First 10 | ForEach-Object { Write-Host " - $_" }

Write-Host ""
Write-Host "This script is a pre-flight search helper. It does not create a plan yet; it identifies test cases and prepares search inputs for historic ATM2 plan review."
Write-Host "Recommended next steps:"
Write-Host "  1. Search the Coverage Maps/Test Plans folder for the matching Test Case names."
Write-Host "  2. Prioritize the Quick Look plan 302769 and any user-provided prior plan IDs."
Write-Host "  3. Reuse the latest valid configuration from the most relevant historical plan."
Write-Host "  4. Export that plan via ExportTestPlanDetailsInJSONFormat and build the new plan JSON."

$global:ATM2_TEST_CASES = $testCases
$global:ATM2_PRIOR_PLAN_IDS = @($PriorPlanIds)
