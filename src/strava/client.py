"""Minimal Strava API client: OAuth login via a local callback, token refresh, uploads.

Uses only the standard library. Credentials and tokens are kept in a JSON file
under the user's config directory, readable only by the user.
"""
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Callable, Optional

AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"
API_URL = "https://www.strava.com/api/v3"
SCOPE = "activity:write"
CALLBACK_HOST = "127.0.0.1"   # Strava whitelists localhost / 127.0.0.1 as redirect hosts
CALLBACK_PORT = 8765
CALLBACK_PATH = "/exchange_token"


class StravaError(Exception):
    pass


class DuplicateActivity(StravaError):
    """Strava already has this ride (same start time and data)."""


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "d500-trainer" / "strava.json"


class StravaClient:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else config_path()
        self.config: dict = {}
        if self.path.exists():
            try:
                self.config = json.loads(self.path.read_text())
            except (OSError, ValueError):
                self.config = {}

    # --- Config ------------------------------------------------------------------
    @property
    def has_app(self) -> bool:
        return bool(self.config.get("client_id") and self.config.get("client_secret"))

    @property
    def is_connected(self) -> bool:
        return bool(self.config.get("refresh_token"))

    @property
    def athlete_name(self) -> str:
        return self.config.get("athlete", "")

    def set_app(self, client_id: str, client_secret: str):
        self.config.update(client_id=client_id.strip(), client_secret=client_secret.strip())
        self._save()

    def disconnect(self):
        for key in ("access_token", "refresh_token", "expires_at", "athlete"):
            self.config.pop(key, None)
        self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        # Create with owner-only permissions: the file holds a client secret and tokens.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.config, f, indent=2)
        os.replace(tmp, self.path)

    # --- HTTP ----------------------------------------------------------------------
    def _request(self, method: str, url: str, data: Optional[bytes] = None,
                 headers: Optional[dict] = None, timeout: float = 30) -> dict:
        req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read())
                detail = body.get("message", "")
                errors = body.get("errors")
                if errors:
                    detail += f" {errors}"
            except ValueError:
                detail = e.reason
            raise StravaError(f"Strava returned {e.code}: {detail}".strip()) from None
        except urllib.error.URLError as e:
            raise StravaError(f"Could not reach Strava: {e.reason}") from None

    def _token_request(self, **params) -> None:
        params.update(client_id=self.config["client_id"], client_secret=self.config["client_secret"])
        body = urllib.parse.urlencode(params).encode()
        data = self._request("POST", TOKEN_URL, body,
                             {"Content-Type": "application/x-www-form-urlencoded"})
        self.config.update(access_token=data["access_token"], refresh_token=data["refresh_token"],
                           expires_at=int(data["expires_at"]))
        athlete = data.get("athlete")
        if athlete:
            self.config["athlete"] = f"{athlete.get('firstname', '')} {athlete.get('lastname', '')}".strip()
        self._save()

    def access_token(self) -> str:
        """A valid access token, refreshing it if it expires within a minute."""
        if not self.is_connected:
            raise StravaError("Not connected to Strava")
        if self.config.get("expires_at", 0) - 60 < time.time():
            self._token_request(grant_type="refresh_token", refresh_token=self.config["refresh_token"])
        return self.config["access_token"]

    # --- OAuth login -------------------------------------------------------------
    def authorize_url(self, state: str) -> str:
        return AUTHORIZE_URL + "?" + urllib.parse.urlencode({
            "client_id": self.config["client_id"],
            "response_type": "code",
            "redirect_uri": f"http://{CALLBACK_HOST}:{CALLBACK_PORT}{CALLBACK_PATH}",
            "approval_prompt": "auto",
            "scope": SCOPE,
            "state": state,
        })

    def login(self, timeout: float = 180, open_browser: Callable[[str], bool] = webbrowser.open) -> str:
        """Open the Strava consent page and wait for the redirect. Blocks; run off the UI thread."""
        if not self.has_app:
            raise StravaError("Strava API app not configured")
        state = secrets.token_urlsafe(16)
        result: dict = {}
        done = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 (http.server API)
                url = urllib.parse.urlparse(self.path)
                if url.path != CALLBACK_PATH:
                    self.send_error(404)
                    return
                query = urllib.parse.parse_qs(url.query)
                if query.get("state", [""])[0] != state:
                    result["error"] = "Login response did not match this request"
                elif "error" in query:
                    result["error"] = "Access was denied on Strava"
                elif SCOPE not in query.get("scope", [""])[0]:
                    result["error"] = "Strava access was granted without upload permission"
                else:
                    result["code"] = query.get("code", [""])[0]
                ok = "code" in result
                body = (f"<html><body style='font-family:sans-serif;background:#0b0d12;color:#f2f4f8;"
                        f"text-align:center;padding-top:15%'><h2>"
                        f"{'Connected to Strava' if ok else 'Strava login failed'}</h2>"
                        f"<p>{'You can close this tab and return to the app.' if ok else result['error']}</p>"
                        f"</body></html>").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                done.set()

            def log_message(self, *args):
                pass

        try:
            server = HTTPServer((CALLBACK_HOST, CALLBACK_PORT), Handler)
        except OSError as e:
            raise StravaError(f"Could not start the login callback on port {CALLBACK_PORT}: {e}") from None
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            open_browser(self.authorize_url(state))
            if not done.wait(timeout):
                raise StravaError("Timed out waiting for the Strava login")
        finally:
            server.shutdown()
            server.server_close()

        if "error" in result:
            raise StravaError(result["error"])
        self._token_request(grant_type="authorization_code", code=result["code"])
        return self.athlete_name

    # --- Upload ------------------------------------------------------------------
    def upload(self, file_bytes: bytes, filename: str, name: str, description: str = "",
               external_id: str = "", poll_interval: float = 2.0, timeout: float = 90) -> int:
        """Upload a TCX ride as an indoor activity and wait for it. Returns the activity id."""
        fields = {"data_type": "tcx", "name": name, "description": description, "trainer": "1"}
        if external_id:
            fields["external_id"] = external_id
        body, content_type = _multipart(fields, "file", filename, file_bytes)
        headers = {"Authorization": f"Bearer {self.access_token()}", "Content-Type": content_type}
        upload = self._request("POST", f"{API_URL}/uploads", body, headers, timeout=60)

        deadline = time.monotonic() + timeout
        while True:
            if upload.get("error"):
                message = upload["error"]
                if "duplicate" in message.lower():
                    raise DuplicateActivity(message)
                raise StravaError(message)
            if upload.get("activity_id"):
                return int(upload["activity_id"])
            if time.monotonic() > deadline:
                raise StravaError("Strava is still processing the upload; check your feed shortly")
            time.sleep(poll_interval)
            upload = self._request("GET", f"{API_URL}/uploads/{upload['id']}",
                                   headers={"Authorization": f"Bearer {self.access_token()}"})


def activity_url(activity_id: int) -> str:
    return f"https://www.strava.com/activities/{activity_id}"


def _multipart(fields: dict, file_field: str, filename: str, content: bytes) -> tuple[bytes, str]:
    boundary = "----d500trainer" + secrets.token_hex(12)
    parts = []
    for key, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
                  f'filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode())
    parts.append(content)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"
