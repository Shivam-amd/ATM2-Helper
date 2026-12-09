# Troubleshooting

| Symptom | Cause and action |
|---|---|
| "Failed to fetch" or cannot reach the server | The server is not running. Start `Start-ATM2-Helper.bat` and keep its window open. |
| Connection chip red, status 401 | The token expired. Update `ATM_API_KEY` in `.env` and restart the server. |
| Connection chip red, status 0 | VPN or network is down. |
| Assistant says plan details are "not indexed" | That folder was not scanned. Scan the release folder in step 3. |
| No configurations for a test case | No finished plan in the chosen folder has it. Widen the scope or remove the path filter. |
| "Prior configurations exist but none match the Excel columns" | The Excel-column filter rejected them. Untick the filter or adjust the sheet. |
| Plan skipped: "already exists in the target folder" | A plan with that name is already in the target folder or sub-folder. Rename it. |
| Plan failed with 403 | The token lacks the TestPlanAdmin permission. |
| Excel will not open | A label-protected workbook needs desktop Excel and can take several minutes. |
| Answers are very slow | LLM gateway latency. Wait, or use "Test LLM connection" in the assistant header. |
| Changed Python code has no effect | Restart `server.py`. Files in `ui/static` are served live. |
| Scan seems stuck | About 1.5 plans per second; a large folder takes long. Check the progress text; choose a narrower folder. |
