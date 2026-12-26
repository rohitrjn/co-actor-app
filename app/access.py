"""Who may use the app: this Mac always, and a phone on the same Wi-Fi if phone mode is on.

Phone mode is off unless COACTOR_PHONE=1 is set (the "Start for phone" file does that). A phone gets in
with a private key carried by the QR code, and then keeps it in a cookie.
"""

import os
import secrets
import socket
from urllib.parse import urlsplit

from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.requests import Request

from . import db

PHONE = os.environ.get("COACTOR_PHONE") == "1"
COOKIE = "coactor_key"
THIS_MAC = ("127.0.0.1", "localhost")
LOCKED = """<!doctype html><meta name="viewport" content="width=device-width"><title>Co-actor</title>
<body style="font:1.1rem/1.5 system-ui;margin:2rem"><h1>Scan the code again</h1>
<p>This phone isn't connected yet. Open the phone page on your Mac and scan the code there.</p>"""


def wifi_address() -> str | None:
    """This Mac's address on the local network. Nothing is sent: UDP connect only picks a route."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))
            return sock.getsockname()[0]
        except OSError:
            return None


def allowed_hosts() -> list[str]:
    address = wifi_address() if PHONE else None
    return [*THIS_MAC, *([address] if address else [])]


def key() -> str:
    if not (saved := db.meta("phone_key")):
        saved = secrets.token_urlsafe(24)
        db.set_meta("phone_key", saved)
    return saved


def is_this_mac(request: Request) -> bool:
    return request.client is not None and request.client.host in ("127.0.0.1", "::1")


async def guard(request: Request, call_next):
    # Another website open in the same browser must not be able to post here.
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return HTMLResponse("Blocked: this request came from another website.", 403)
    if is_this_mac(request):
        return await call_next(request)
    if not PHONE:
        return HTMLResponse(LOCKED, 403)

    def matches(value: str | None) -> bool:
        return bool(value) and secrets.compare_digest(value.encode(), key().encode())

    if request.method == "GET" and matches(request.query_params.get("key")):
        response = RedirectResponse("/", 303)  # drops the key from the address bar
        response.set_cookie(COOKIE, key(), max_age=180 * 86400, httponly=True, samesite="lax")
        return response
    if matches(request.cookies.get(COOKIE)):
        return await call_next(request)
    return HTMLResponse(LOCKED, 403)
