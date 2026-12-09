import json
from pathlib import Path
import openpyxl

workbook_path = Path(r'C:\Users\skumar22\Documents\ATM2-Helper\TurinPI-100B_Patch 3_ESBQA-38550_Test_plan.xlsx')
out_path = Path(r'C:\Users\skumar22\Documents\ATM2-Helper\create-plan-live-payload.json')
plan_name = 'TurinPI-100B Patch 3 ESBQA-38550'

wb = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
ws = wb[wb.sheetnames[0]]
headers = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
idx = headers.index('Test Case')
cases = []
for row in ws.iter_rows(min_row=2, values_only=True):
    value = row[idx] if idx < len(row) else None
    if value is not None and str(value).strip():
        cases.append(str(value).strip())

payload = {
    'Name': plan_name,
    'TestPlanType': 'Manual',
    'Status': 'Drafted',
    'FolderPath': 'Coverage Maps/Test Plans',
    'SubFolderPath': '',
    'FolderId': 0,
    'ParentCoverageMapId': 0,
    'TestCases': [
        {
            'Name': case_name,
            'Type': 'Manual',
            'Status': 'Not Run',
            'TestCaseName': case_name,
            'TestCaseId': None,
        }
        for case_name in cases
    ],
}

with out_path.open('w', encoding='utf-8') as f:
    json.dump(payload, f, indent=2)
    f.write('\n')

print(f'Generated {len(cases)} cases for {plan_name}')
print(f'Output: {out_path}')
