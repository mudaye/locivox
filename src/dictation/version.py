"""Which version of Locivox this is, and replacing it with the newest one."""

from __future__ import annotations

import io
import logging
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from importlib import metadata
from pathlib import Path

logger = logging.getLogger("locivox.dictation.version")

ROOT = Path(__file__).resolve().parents[2]
# GitHub fills this in when it makes a zip file: the date and id of the change.
STAMP = "$Format:%cs %h$"

REPOSITORY = "https://github.com/mudaye/locivox"
# Updates come from main. The other is used only while main has no dictation in it.
BRANCHES = ("main", "claude/project-thread-ofdxs0")


def version() -> str:
    if not STAMP.startswith("$"):
        return STAMP
    if not (ROOT / ".git").exists():  # installed with pip
        try:
            return metadata.version("locivox")
        except metadata.PackageNotFoundError:
            return "unknown"
    try:
        command = ["git", "-C", str(ROOT), "log", "-1", "--format=%cs %h"]
        found = subprocess.run(command, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        found = ""
    return found or "unknown"


def download() -> bytes:
    """The newest version, as a zip file."""
    for branch in BRANCHES:
        url = f"{REPOSITORY}/archive/refs/heads/{branch}.zip"
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if any(name.endswith("/src/dictation/version.py") for name in archive.namelist()):
                return data
    raise RuntimeError("No version of Locivox with dictation was found")


def update(root: Path = ROOT) -> None:
    """Replace the program files. Settings, models and recordings live elsewhere."""
    if (root / ".git").exists():
        # Stays on the person's branch, and stops rather than touch changes of their own.
        subprocess.run(["git", "pull", "--ff-only"], cwd=root, check=True)
    elif not (root / "start-dictation.bat").exists():
        raise RuntimeError("Locivox was installed as a package. Update it with pip.")
    else:
        with tempfile.TemporaryDirectory() as temporary:
            with zipfile.ZipFile(io.BytesIO(download())) as archive:
                archive.extractall(temporary)
            (new,) = Path(temporary).iterdir()
            # Files are added or replaced, never removed, in case the person keeps some here.
            shutil.copytree(new, root, dirs_exist_ok=True)
    requirements = str(root / "requirements-dictation.txt")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", requirements], check=True)
