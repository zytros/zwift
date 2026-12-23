"""Phone remote: a small web server on the home network.

The phone opens http://<computer>:<port>/?t=<token> and gets a page with big
buttons and the live ride numbers. The server runs in its own daemon thread and
never touches Tk: button presses go into a queue the Tk thread drains, and the
Tk thread publishes a plain dict snapshot of the screen for the page to show.

The token is a secret kept in the user's config directory, so a bookmarked or
home-screen link keeps working across restarts. Requests without it get 403.
"""
import hmac
import json
import os
import queue
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

DEFAULT_PORT = 8765
PORT_ATTEMPTS = 10  # if the port is taken, try the next few
PAGE_PATH = Path(__file__).with_name("page.html")

# Commands the page may send. Navigation works on every screen, like the
# Zwift Click; the others act on the ride screen.
NAV_COMMANDS = {"left", "up", "right", "down", "ok"}
RIDE_COMMANDS = {"start_pause", "plus", "minus", "skip", "end"}
COMMANDS = NAV_COMMANDS | RIDE_COMMANDS
MAX_BODY = 1024


def config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "d500-trainer" / "remote.json"


def new_token() -> str:
    return secrets.token_urlsafe(12)


def load_token(path: Optional[Path] = None) -> str:
    """The saved remote token, creating and saving one on first use."""
    path = Path(path) if path else config_path()
    try:
        token = json.loads(path.read_text()).get("token")
        if isinstance(token, str) and len(token) >= 12:
            return token
    except (OSError, ValueError, AttributeError):
        pass
    token = new_token()
    save_token(token, path)
    return token


def save_token(token: str, path: Optional[Path] = None) -> None:
    path = Path(path) if path else config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"token": token}, f)
    except OSError as e:
        print(f"Could not save the phone remote token: {e}")


def lan_ip() -> str:
    """This computer's address on the home network.

    Connecting a UDP socket sends nothing; it only makes the OS pick the
    interface it would route through, whose address is the one the phone needs.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class RemoteServer:
    def __init__(self, token: str, port: int = DEFAULT_PORT, host: str = "0.0.0.0"):
        self.token = token
        self.host = host
        self.port = port
        self._commands: "queue.Queue[str]" = queue.Queue()
        self._state: Dict[str, Any] = {"screen": "home", "ride": None}
        self._state_lock = threading.Lock()
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.error: Optional[str] = None

    # --- Lifecycle (Tk thread) ---------------------------------------------------
    def start(self) -> bool:
        handler = _make_handler(self)
        last_error = None
        for port in range(self.port, self.port + PORT_ATTEMPTS):
            try:
                self._httpd = ThreadingHTTPServer((self.host, port), handler)
                break
            except OSError as e:
                last_error = e
        if self._httpd is None:
            self.error = f"Could not open a port: {last_error}"
            print(f"Phone remote: {self.error}")
            return False
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.25},
                                        name="phone-remote", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def url(self, ip: Optional[str] = None) -> str:
        return f"http://{ip or lan_ip()}:{self.port}/?t={self.token}"

    # --- Tk thread side ------------------------------------------------------------
    def publish(self, state: Dict[str, Any]) -> None:
        """Replace the snapshot the phone page shows."""
        with self._state_lock:
            self._state = state

    def pop_commands(self) -> List[str]:
        out = []
        while True:
            try:
                out.append(self._commands.get_nowait())
            except queue.Empty:
                return out

    # --- Server thread side -------------------------------------------------------
    def state(self) -> Dict[str, Any]:
        with self._state_lock:
            return self._state

    def authorized(self, token: Optional[str]) -> bool:
        return token is not None and hmac.compare_digest(token.encode(), self.token.encode())

    def push(self, command: str) -> bool:
        if command not in COMMANDS:
            return False
        self._commands.put(command)
        return True


def _make_handler(remote: RemoteServer):
    class Handler(BaseHTTPRequestHandler):
        server_version = "D500Remote"

        def log_message(self, format, *args):  # keep the console quiet
            pass

        def _token(self) -> Optional[str]:
            values = parse_qs(urlparse(self.path).query).get("t")
            return values[0] if values else None

        def _send(self, status: int, body: bytes = b"", content_type: str = "text/plain; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _json(self, data: Any):
            self._send(200, json.dumps(data).encode(), "application/json")

        def do_GET(self):
            path = urlparse(self.path).path
            if not remote.authorized(self._token()):
                self._send(403, b"Scan the QR code on the computer (Phone remote) to open the remote.")
            elif path == "/":
                self._send(200, PAGE_PATH.read_bytes(), "text/html; charset=utf-8")
            elif path == "/state":
                self._json(remote.state())
            else:
                self._send(404, b"Not found")

        def do_POST(self):
            path = urlparse(self.path).path
            if not remote.authorized(self._token()):
                self._send(403, b"Forbidden")
                return
            if path != "/press":
                self._send(404, b"Not found")
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= MAX_BODY:
                    raise ValueError("bad length")
                command = json.loads(self.rfile.read(length)).get("command")
            except (ValueError, AttributeError):
                self._send(400, b"Bad request")
                return
            if remote.push(command):
                self._send(204)
            else:
                self._send(400, b"Unknown command")

    return Handler
