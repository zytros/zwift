"""Show a file in the system file manager, or open it in its default app."""
import os
import shutil
import subprocess
import sys
from pathlib import Path


def open_file(path: Path) -> None:
    """Open a file in the app the system uses for it, e.g. an image viewer.

    Raises OSError if nothing could be launched.
    """
    path = Path(path).resolve()
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
        return
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
        return
    opener = shutil.which("xdg-open")
    if not opener:
        raise OSError("No app found to open the file (xdg-open is missing)")
    subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reveal_in_file_manager(path: Path) -> None:
    """Open the folder containing `path`, with the file selected where the platform allows it.

    Raises OSError if no file manager could be launched.
    """
    path = Path(path).resolve()
    folder = path if path.is_dir() else path.parent

    if sys.platform == "win32":
        if path.is_file():
            subprocess.Popen(["explorer", f"/select,{path}"])
        else:
            os.startfile(folder)  # type: ignore[attr-defined]
        return
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(folder)])
        return

    # Linux/BSD: the freedesktop FileManager1 D-Bus interface highlights the file
    # (Nautilus, Dolphin, Nemo, Thunar...). Fall back to opening the folder.
    if path.is_file() and shutil.which("dbus-send"):
        try:
            result = subprocess.run(
                ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                 "--type=method_call", "/org/freedesktop/FileManager1",
                 "org.freedesktop.FileManager1.ShowItems", f"array:string:{path.as_uri()}", "string:"],
                capture_output=True, timeout=3,
            )
            if result.returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    opener = shutil.which("xdg-open")
    if not opener:
        raise OSError("No file manager found (xdg-open is missing)")
    subprocess.Popen([opener, str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
