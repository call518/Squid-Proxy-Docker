"""HTTPS GET with requests via http(s)_proxy env. Prints the status or ERROR <type>."""

import os

import requests

try:
    print(requests.get(os.environ["TARGET_URL"], timeout=30).status_code)
except Exception as e:  # report any failure as a single line for the test runner
    print(f"ERROR {type(e).__name__}")
