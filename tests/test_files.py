import subprocess
from types import SimpleNamespace
import pytest
from src.ui import files


@pytest.fixture
def ride(tmp_path):
    p = tmp_path / "rides" / "ride.tcx"
    p.parent.mkdir()
    p.write_text("<x/>")
    return p


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(files.sys, "platform", "linux")
    launched = []
    monkeypatch.setattr(files.subprocess, "Popen", lambda args, **kw: launched.append(args))
    return launched


def test_linux_highlights_file_via_dbus(ride, linux, monkeypatch):
    calls = []
    monkeypatch.setattr(files.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(files.subprocess, "run",
                        lambda args, **kw: calls.append(args) or SimpleNamespace(returncode=0))
    files.reveal_in_file_manager(ride)
    assert calls and "org.freedesktop.FileManager1.ShowItems" in calls[0]
    assert f"array:string:{ride.resolve().as_uri()}" in calls[0]
    assert linux == []  # no fallback needed


def test_linux_falls_back_to_opening_folder(ride, linux, monkeypatch):
    monkeypatch.setattr(files.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(files.subprocess, "run", lambda args, **kw: SimpleNamespace(returncode=1))
    files.reveal_in_file_manager(ride)
    assert linux == [["/usr/bin/xdg-open", str(ride.parent.resolve())]]


def test_linux_without_any_opener_raises(ride, linux, monkeypatch):
    monkeypatch.setattr(files.shutil, "which", lambda name: None)
    with pytest.raises(OSError):
        files.reveal_in_file_manager(ride)


def test_macos_reveals_file(ride, monkeypatch):
    monkeypatch.setattr(files.sys, "platform", "darwin")
    launched = []
    monkeypatch.setattr(files.subprocess, "Popen", lambda args, **kw: launched.append(args))
    files.reveal_in_file_manager(ride)
    assert launched == [["open", "-R", str(ride.resolve())]]
