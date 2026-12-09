#!/usr/bin/env python3
"""Diagnose whether this terminal can reach the ATM Swagger/API host."""

import json
import os
import socket
import ssl
import sys
import urllib.request
import urllib.error
from pathlib import Path


def load_env(path: Path):
    values = {}
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line or line.strip().startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            values[k.strip()] = v.strip()
    return values


def main():
    env = load_env(Path(r'c:\Users\skumar22\Documents\ATM2-Helper\.env'))
    base = env.get('ATM_API_URL') or env.get('ATM2_BASE_URL') or 'https://atm/atmserver'
    token = env.get('ATM_API_KEY') or env.get('ATM_TOKEN') or env.get('ATM2_API_KEY') or ''
    site = 'https://atm/atmserver/swagger/index.html'
    print('=== ATM environment diagnostics ===')
    print(f'ATM_API_URL={base}')
    print(f'TOKEN_PRESENT={bool(token)}')
    print('')

    print('CHECK 1: DNS lookup for atm')
    try:
        info = socket.getaddrinfo('atm', 443, proto=socket.IPPROTO_TCP)
        print('DNS_RESULT=OK')
        print(f'ADDRESS={info[0][4][0]}')
    except Exception as exc:
        print('DNS_RESULT=FAILED')
        print(f'ERROR={type(exc).__name__}: {exc}')
    print('')

    print('CHECK 2: HTTPS HEAD to Swagger page')
    req = urllib.request.Request(site, method='HEAD')
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f'HTTP_STATUS={resp.status}')
            print(f'CONTENT_TYPE={resp.headers.get("Content-Type", "") }')
    except Exception as exc:
        print('HTTP_RESULT=FAILED')
        print(f'ERROR={type(exc).__name__}: {exc}')
    print('')

    print('CHECK 3: HTTPS API call with bearer token')
    if not token:
        print('API_RESULT=NO_TOKEN')
        return 1
    api_url = f'{base.rstrip("/")}/TestCases/1234?includeSteps=true&includeTags=true&manualOnly=false&pickReleasedRev=false'
    headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json', 'Content-Type': 'application/json'}
    req = urllib.request.Request(api_url, headers=headers, method='GET')
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read(200).decode('utf-8', errors='replace')
            print(f'HTTP_STATUS={resp.status}')
            print(f'CONTENT_TYPE={resp.headers.get("Content-Type", "")}')
            print(f'BODY_PREFIX={body[:200]}')
            print('API_RESULT=SUCCESS')
    except urllib.error.HTTPError as exc:
        body = exc.read(500).decode('utf-8', errors='replace')
        print(f'HTTP_RESULT=HTTP_ERROR')
        print(f'HTTP_STATUS={exc.code}')
        print(f'ERROR_BODY={body[:500]}')
    except Exception as exc:
        print('HTTP_RESULT=FAILED')
        print(f'ERROR={type(exc).__name__}: {exc}')
    print('')

    print('=== Diagnosis summary ===')
    print('If DNS fails, this is a host-resolution issue.')
    print('If Swagger HEAD fails but browser works, this is a proxy/corporate-network reachability issue.')
    print('If Swagger works but API fails, the issue is likely auth/session context or a different ATM route in this environment.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
