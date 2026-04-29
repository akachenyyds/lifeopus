"""Dida365 OAuth2 authorization script.

Run this ONCE to get an access token. The token will be printed
to stdout — copy it into your .env file as DIDA_ACCESS_TOKEN.

Usage:
    python scripts/dida_oauth.py

Prerequisites:
    1. Register an app at https://developer.dida365.com/manage
    2. Set redirect_uri to http://localhost:9876/callback
    3. Put DIDA_CLIENT_ID and DIDA_CLIENT_SECRET in your .env
"""

import http.server
import os
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

import httpx

CLIENT_ID = os.getenv("DIDA_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("DIDA_CLIENT_SECRET", "")
REDIRECT_URI = "http://localhost:9876/callback"
AUTH_URL = "https://dida365.com/oauth/authorize"
TOKEN_URL = "https://dida365.com/oauth/token"

if not CLIENT_ID or not CLIENT_SECRET:
    print("❌ Error: DIDA_CLIENT_ID and DIDA_CLIENT_SECRET must be set in .env")
    print()
    print("Steps:")
    print("  1. Go to https://developer.dida365.com/manage")
    print("  2. Create a new app")
    print("  3. Set redirect URI to: http://localhost:9876/callback")
    print("  4. Add to .env:")
    print("     DIDA_CLIENT_ID=your_client_id")
    print("     DIDA_CLIENT_SECRET=your_client_secret")
    sys.exit(1)

# Global to store the auth code
_auth_code = None
_server_done = threading.Event()


class OAuthCallbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        global _auth_code
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if "code" in params:
            _auth_code = params["code"][0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h1>&#x2705; Authorization successful!</h1>"
                b"<p>You can close this window now.</p></body></html>"
            )
            _server_done.set()
        else:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Missing authorization code")

    def log_message(self, format, *args):
        pass  # Suppress HTTP server logs


def main():
    global _auth_code

    # Step 1: Open browser for authorization
    auth_params = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "scope": "tasks:write tasks:read",
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": "lifeops_auth",
    })
    auth_url = f"{AUTH_URL}?{auth_params}"

    print("🔐 Opening browser for Dida365 authorization...")
    print(f"   URL: {auth_url}")
    print()
    webbrowser.open(auth_url)

    # Step 2: Start local server to receive callback
    server = http.server.HTTPServer(("localhost", 9876), OAuthCallbackHandler)
    server_thread = threading.Thread(target=server.serve_forever)
    server_thread.daemon = True
    server_thread.start()

    print("⏳ Waiting for authorization callback on http://localhost:9876/callback ...")
    _server_done.wait(timeout=120)
    server.shutdown()

    if not _auth_code:
        print("❌ Timeout: No authorization code received.")
        sys.exit(1)

    print(f"✅ Got authorization code: {_auth_code[:8]}...")

    # Step 3: Exchange code for access token
    print("🔄 Exchanging code for access token...")
    resp = httpx.post(
        TOKEN_URL,
        data={
            "code": _auth_code,
            "grant_type": "authorization_code",
            "redirect_uri": REDIRECT_URI,
        },
        auth=(CLIENT_ID, CLIENT_SECRET),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    if resp.status_code != 200:
        print(f"❌ Token exchange failed: {resp.status_code}")
        print(f"   Response: {resp.text}")
        sys.exit(1)

    token_data = resp.json()
    access_token = token_data.get("access_token", "")

    if not access_token:
        print(f"❌ No access_token in response: {token_data}")
        sys.exit(1)

    print()
    print("=" * 60)
    print("✅ SUCCESS! Add this line to your .env file:")
    print()
    print(f"DIDA_ACCESS_TOKEN={access_token}")
    print()
    print("=" * 60)

    # Verify the token
    print()
    print("🔍 Verifying token...")
    from backend.app.integrations.dida_client import DidaClient

    client = DidaClient(access_token=access_token)
    status = client.check_connection()
    if status["connected"]:
        print(f"✅ Connected! Found {status['project_count']} projects.")
    else:
        print(f"⚠️  Connection check failed: {status['error']}")
    client.close()


if __name__ == "__main__":
    main()
