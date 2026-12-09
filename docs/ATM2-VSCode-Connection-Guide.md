# Connecting to ATM2 from VS Code

> Status: DRAFT for review. Not yet published to Confluence.
> Source: ATM APIs Access & Guidelines (Confluence, space SI) plus hands-on verification in the ATM2-Helper project.

## 1. Summary

ATM2 exposes a REST API (Swagger documented) that can be called from VS Code in several ways. All of them need the same three things:

1. A machine on the AMD network or VPN.
2. The correct environment URL.
3. A user token for that environment, sent as `Authorization: Bearer <token>`.

## 2. Prerequisites

| Requirement | Detail |
|---|---|
| Network | AMD corporate network or VPN. ATM2 hosts are not reachable from outside. |
| Environment URL | UAT: `https://atlvswlfcycle01/atmserver` (use for testing). Production: `https://atm/atmserver`. The read-only production API has its own URL, listed on the "ATM2 Environments & Supporting Browsers" page and accepts GET only. |
| User token | ATM2 application > profile icon > Personal Settings > request a token. Generate a separate token for UAT and for production. See "APIs Token Authentication". |
| API key (optional) | `X-API-Key` only selects application/team rate limits. It does not authenticate you or grant space access. |
| Space access | Reading is broadly available. Writing needs the right role in the target space. |

## 3. Methods

### Method A: Direct REST calls from the VS Code terminal (verified)

Best for quick checks and scripting. Prompt for the token so it is not stored in shell history:

```powershell
$token = Read-Host 'ATM2 user token' -AsSecureString
$auth  = 'Bearer ' + ([System.Net.NetworkCredential]::new('', $token)).Password
Invoke-WebRequest -Method Get -Uri 'https://atm/atmserver/Settings/FunctionalArea' `
  -Headers @{ Authorization = $auth } -UseBasicParsing | Select-Object -ExpandProperty StatusCode
```

Expected result: `200`.

Read a test plan (read-only export):

```powershell
$h = @{ Authorization = $auth; Accept = 'application/json' }
Invoke-RestMethod -Uri 'https://atm/atmserver/spaces/<spaceId>/TestPlans/ExportTestPlanDetailsInJSONFormat/<testPlanId>' -Headers $h
```

Verified in this project: space 108, plan 293309 returned 200 with plan details.

### Method B: Project helper scripts and `.env` (verified)

The ATM2-Helper project reads its settings from `.env` and `atm2-config.json`.

`.env` (canonical names):

```env
ATM_API_URL=https://atm/atmserver
ATM_API_KEY=<user token>
ATM_SPACE_ID=<space id>
```

Note: despite the name, `ATM_API_KEY` holds the user Bearer token, not an `X-API-Key`.

Scripts:

- `scripts/validate-atm2-config.ps1` validates the config.
- `scripts/call-atm2-export.ps1` read-only export of a test plan.
- `scripts/call-atm2-create-plan.ps1` create or update a plan (POST).

Keep `.env` and `atm2-config.json` out of source control.

### Method C: Swagger UI in the browser (verified)

Open `https://atm/atmserver/swagger/index.html` (production) or `https://atlvswlfcycle01/atmserver/swagger/index.html` (UAT), use Authorize with the Bearer token, and try endpoints. Useful to confirm the exact request shape before scripting it. VS Code's Simple Browser can host the page.

### Method D: ATM MCP server via `mcp.json` (not verified in this project)

The project README lists ATM MCP endpoints for use with an MCP client. Configure in VS Code user `mcp.json` (`Code\User\mcp.json`):

```json
{
  "servers": {
    "ATM2Production": {
      "type": "http",
      "url": "https://atm-mcp.amd.com/mcp/atm2",
      "headers": { "Authorization": "Bearer ${input:atm2_token}" }
    }
  },
  "inputs": [
    { "id": "atm2_token", "type": "promptString", "description": "ATM2 user token", "password": true }
  ]
}
```

Then run **MCP: List Servers** from the Command Palette and start the server. Confirm the URL and availability with the ATM team before relying on it.

Do not confuse this with the Atlassian (Jira/Confluence) MCP server. That one reads Jira and Confluence and does not talk to ATM2.

## 4. Choosing a method

| Need | Method |
|---|---|
| One-off check that access works | A |
| Repeatable automation (export, create, update plans) | B |
| Explore endpoints and schemas | C |
| Let an AI assistant query ATM2 directly | D |

## 5. Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| Name resolution or connection failure | Not on AMD network/VPN, or terminal not using the same proxy as the browser | Connect to VPN; check `nslookup atm` and `Test-NetConnection atm -Port 443`; match browser proxy settings |
| 401 | Token expired, wrong environment, or malformed header | Regenerate the token in the same environment; header must be `Authorization: Bearer <token>` |
| 403 | Missing permission in the space | Request the needed role from the space administrator |
| 404 | Wrong URL or entity ID | Check the path against Swagger |
| 400 on export | Invalid or non-exportable plan ID for that space | Verify the plan ID exists in the space (observed with plan 302769 in space 108 while 293309 worked) |
| 429 | Rate limit | Wait for `retryAfterSeconds`; see "API Rate Limits" |
| Swagger works in browser but terminal fails | Browser and terminal are on different network or proxy paths | Run from a terminal on the VPN-connected machine |
| Garbled terminal output in VS Code | A bash-style heredoc (`python - <<'PY'`) was pasted into PowerShell and left the shell waiting | Close that terminal and open a new one |

## 6. Security

- Never paste tokens into chat, tickets, or committed files. Rotate any token that was exposed.
- Prefer `Read-Host -AsSecureString` or `${input:...}` prompts over hard-coded values.
- Use UAT tokens and UAT data for testing before touching production.
- Tokens are per environment and can expire; regenerate rather than reuse.

## 7. References

- ATM APIs Access & Guidelines (Confluence, space SI)
- APIs Token Authentication
- API Rate Limits
- ATM2 Environments & Supporting Browsers
- Swagger: `https://atm/atmserver/swagger/index.html`
