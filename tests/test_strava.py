import json
import os
import stat
import threading
import time
import urllib.parse
import urllib.request
import pytest
from src.strava import client as strava
from src.strava.client import StravaClient, StravaError, DuplicateActivity


@pytest.fixture
def client(tmp_path):
    c = StravaClient(tmp_path / "strava.json")
    c.set_app("12345", "s3cret")
    return c


def test_config_file_is_private_and_persisted(client):
    mode = stat.S_IMODE(os.stat(client.path).st_mode)
    assert mode == 0o600
    again = StravaClient(client.path)
    assert again.has_app and not again.is_connected


def test_access_token_refreshes_when_expired(client, monkeypatch):
    client.config.update(access_token="old", refresh_token="r1", expires_at=int(time.time()) - 10)
    calls = []

    def fake_request(method, url, data=None, headers=None, timeout=30):
        calls.append((url, urllib.parse.parse_qs(data.decode())))
        return {"access_token": "new", "refresh_token": "r2", "expires_at": int(time.time()) + 3600}

    monkeypatch.setattr(client, "_request", fake_request)
    assert client.access_token() == "new"
    assert calls[0][0] == strava.TOKEN_URL
    assert calls[0][1]["grant_type"] == ["refresh_token"] and calls[0][1]["refresh_token"] == ["r1"]
    assert json.loads(client.path.read_text())["refresh_token"] == "r2"

    calls.clear()
    assert client.access_token() == "new"  # still valid: no second refresh
    assert calls == []


def connected(client):
    client.config.update(access_token="tok", refresh_token="r", expires_at=int(time.time()) + 3600)
    return client


def test_upload_polls_until_activity(client, monkeypatch):
    connected(client)
    responses = [{"id": 7, "status": "processing"}, {"id": 7, "status": "processing"},
                 {"id": 7, "activity_id": 99}]
    seen = []

    def fake_request(method, url, data=None, headers=None, timeout=30):
        seen.append((method, url, data, headers))
        return responses.pop(0)

    monkeypatch.setattr(client, "_request", fake_request)
    activity = client.upload(b"<tcx/>", "ride.tcx", "My ride", "desc", "ext-1", poll_interval=0)
    assert activity == 99

    method, url, body, headers = seen[0]
    assert method == "POST" and url.endswith("/uploads")
    assert headers["Authorization"] == "Bearer tok"
    assert b'name="trainer"\r\n\r\n1' in body
    assert b'name="data_type"\r\n\r\ntcx' in body
    assert b'filename="ride.tcx"' in body and b"<tcx/>" in body
    assert seen[1][1].endswith("/uploads/7")


def test_upload_duplicate(client, monkeypatch):
    connected(client)
    monkeypatch.setattr(client, "_request",
                        lambda *a, **k: {"id": 1, "error": "ride.tcx duplicate of activity 5"})
    with pytest.raises(DuplicateActivity):
        client.upload(b"x", "ride.tcx", "n")


def test_upload_requires_connection(client):
    with pytest.raises(StravaError):
        client.upload(b"x", "ride.tcx", "n")


def _fake_browser(query_for_state):
    """Instead of opening a browser, call the local callback like Strava's redirect would."""
    def open_browser(url):
        state = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["state"][0]
        callback = (f"http://{strava.CALLBACK_HOST}:{strava.CALLBACK_PORT}{strava.CALLBACK_PATH}?"
                    + urllib.parse.urlencode(query_for_state(state)))
        threading.Thread(target=lambda: urllib.request.urlopen(callback, timeout=5).read(), daemon=True).start()
        return True
    return open_browser


def test_login_exchanges_code(client, monkeypatch):
    exchanged = {}

    def fake_request(method, url, data=None, headers=None, timeout=30):
        exchanged.update(urllib.parse.parse_qs(data.decode()))
        return {"access_token": "a", "refresh_token": "r", "expires_at": 2_000_000_000,
                "athlete": {"firstname": "Test", "lastname": "Rider"}}

    monkeypatch.setattr(client, "_request", fake_request)
    name = client.login(timeout=5, open_browser=_fake_browser(
        lambda state: {"state": state, "code": "abc", "scope": "read,activity:write"}))
    assert name == "Test Rider"
    assert exchanged["code"] == ["abc"] and exchanged["grant_type"] == ["authorization_code"]
    assert client.is_connected


def test_login_rejects_wrong_state(client):
    with pytest.raises(StravaError, match="did not match"):
        client.login(timeout=5, open_browser=_fake_browser(
            lambda state: {"state": "forged", "code": "abc", "scope": "activity:write"}))


def test_login_requires_upload_scope(client):
    with pytest.raises(StravaError, match="without upload permission"):
        client.login(timeout=5, open_browser=_fake_browser(
            lambda state: {"state": state, "code": "abc", "scope": "read"}))
