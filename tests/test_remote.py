import json
import os
import urllib.error
import urllib.request

import pytest

from src.remote.server import RemoteServer, load_token, save_token

TOKEN = "secret-token-1234"


@pytest.fixture
def server():
    srv = RemoteServer(TOKEN, port=0, host="127.0.0.1")
    assert srv.start()
    yield srv
    srv.stop()


def request(srv, path, token=TOKEN, body=None):
    url = f"http://127.0.0.1:{srv.port}{path}" + (f"?t={token}" if token else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_page_and_state_need_the_token(server):
    assert request(server, "/", token=None)[0] == 403
    assert request(server, "/state", token="wrong-token-0000")[0] == 403
    status, body = request(server, "/")
    assert status == 200 and b"<html" in body


def test_state_shows_what_the_app_published(server):
    server.publish({"screen": "dashboard", "ride": {"power": 210}})
    status, body = request(server, "/state")
    assert status == 200
    assert json.loads(body) == {"screen": "dashboard", "ride": {"power": 210}}


def test_presses_are_queued_for_the_tk_thread(server):
    assert request(server, "/press", body={"command": "plus"})[0] == 204
    assert request(server, "/press", body={"command": "ok"})[0] == 204
    assert server.pop_commands() == ["plus", "ok"]
    assert server.pop_commands() == []


def test_unknown_or_unauthorised_presses_are_refused(server):
    assert request(server, "/press", body={"command": "rm -rf"})[0] == 400
    assert request(server, "/press", body=["plus"])[0] == 400
    assert request(server, "/press", token="wrong-token-0000", body={"command": "plus"})[0] == 403
    assert server.pop_commands() == []


def test_busy_port_falls_back_to_the_next_one(server):
    other = RemoteServer(TOKEN, port=server.port, host="127.0.0.1")
    try:
        assert other.start()
        assert other.port != server.port
    finally:
        other.stop()


def test_token_is_created_once_and_kept_private(tmp_path):
    path = tmp_path / "remote.json"
    token = load_token(path)
    assert len(token) >= 12
    assert load_token(path) == token
    assert oct(os.stat(path).st_mode & 0o777) == "0o600"
    save_token("another-token-5678", path)
    assert load_token(path) == "another-token-5678"


def test_corrupt_token_file_gets_a_new_token(tmp_path):
    path = tmp_path / "remote.json"
    path.write_text("not json")
    assert len(load_token(path)) >= 12
