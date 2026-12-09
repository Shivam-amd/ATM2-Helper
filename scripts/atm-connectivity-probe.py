#!/usr/bin/env python3
"""ATM connectivity probe mirroring fw_qa_agents/common/atm.py."""

import json
import os
import sys
import urllib.error
import urllib.request

BASE_URL = os.environ.get('ATM_API_URL', 'https://atm/atmserver')
TOKEN = os.environ.get('ATM_API_KEY') or os.environ.get('ATM_TOKEN') or ''
SPACE_ID = os.environ.get('ATM_SPACE_ID', '108')


def request(url: str):
    headers = {
        'Authorization': f'Bearer {TOKEN}',
        'Accept': 'application/json',
    }
    req = urllib.request.Request(url, headers=headers, method='GET')
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read(500)
        print(f'STATUS={resp.status}')
        print(f'FINAL_URL={resp.geturl()}')
        print(f'BODY_PREFIX={body.decode("utf-8", errors="replace")[:200]}')


if not TOKEN:
    print('ATM_API_KEY/ATM_TOKEN is not set')
    sys.exit(1)

url = f'{BASE_URL.rstrip("/")}/spaces/{SPACE_ID}/SpaceComponentTree'
print(f'BASE_URL={BASE_URL}')
print(f'URL={url}')

try:
    request(url)
except urllib.error.HTTPError as exc:
    print(f'RESULT=HTTP_ERROR')
    print(f'HTTP_STATUS={exc.code}')
    try:
        body = exc.read().decode('utf-8', errors='replace')
        print(f'ERROR_BODY={body[:500]}')
    except Exception:
        print('ERROR_BODY=<unavailable>')
except Exception as exc:
    print('RESULT=FAILED')
    print(f'ERROR={type(exc).__name__}: {exc}')
