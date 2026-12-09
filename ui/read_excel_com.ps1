param([Parameter(Mandatory = $true)][string]$Path)
# Reads every sheet of a (possibly label-protected) workbook through Excel, read-only, and prints JSON to stdout.
# Nothing is written to disk.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$before = @(Get-Process EXCEL -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$xl = $null; $wb = $null
try {
    $xl = New-Object -ComObject Excel.Application
    $xl.Visible = $false
    $xl.DisplayAlerts = $false
    $wb = $xl.Workbooks.Open($Path, 0, $true)
    $sheets = @()
    foreach ($ws in $wb.Worksheets) {
        $ur = $ws.UsedRange
        $rows = [Math]::Min($ur.Rows.Count, 3000)
        $cols = [Math]::Min($ur.Columns.Count, 60)
        $v = $ur.Value2
        $data = New-Object System.Collections.Generic.List[object]
        for ($r = 1; $r -le $rows; $r++) {
            $row = New-Object object[] $cols
            for ($c = 1; $c -le $cols; $c++) {
                $cell = if ($ur.Cells.Count -eq 1) { $v } else { $v[$r, $c] }
                $row[$c - 1] = if ($null -eq $cell) { '' } else { [string]$cell }
            }
            $data.Add($row)
        }
        $strike = New-Object System.Collections.Generic.List[string]
        for ($r = 1; $r -le $rows; $r++) {
            $hit = @()
            if ($ur.Rows.Item($r).Font.Strikethrough -ne $false) {   # $true or mixed: look at the cells
                for ($c = 1; $c -le $cols; $c++) {
                    if ($ur.Cells.Item($r, $c).Font.Strikethrough -eq $true) { $hit += $c }
                }
            }
            $strike.Add(($hit -join ','))
        }
        $sheets += [ordered]@{ name = $ws.Name; rows = $data; strike = $strike }
    }
    [ordered]@{ sheets = $sheets } | ConvertTo-Json -Depth 6 -Compress
} finally {
    if ($wb) { try { $wb.Close($false) } catch { } }
    if ($xl) { try { $xl.Quit() } catch { }; [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl) }
    Start-Sleep -Milliseconds 500
    Get-Process EXCEL -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | ForEach-Object { try { $_.Kill() } catch { } }
}
