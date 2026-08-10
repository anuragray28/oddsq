"""Example Python client for PMN API.

Usage:
    export PMN_API_KEY="pmn_..."
    python examples/api_client_python.py
"""

import json
import os
import urllib.request

API_BASE = os.environ.get("PMN_API_BASE", "http://127.0.0.1:8000")
API_KEY = os.environ.get("PMN_API_KEY", "")


def fetch_signals(limit: int = 10):
    headers = {"Accept": "application/json"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"
    req = urllib.request.Request(f"{API_BASE}/api/v1/signals?limit={limit}", headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_homepage():
    headers = {"Accept": "application/json"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"
    req = urllib.request.Request(f"{API_BASE}/api/v1/homepage", headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


if __name__ == "__main__":
    print("Signals:")
    print(json.dumps(fetch_signals(3), indent=2))
    print("\nHomepage:")
    print(json.dumps(fetch_homepage(), indent=2))
