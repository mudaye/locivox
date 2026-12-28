"""start-dictation.bat has to find Python on computers where `py` or PATH is broken."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows launcher")

LAUNCHER = Path(__file__).parents[2] / "start-dictation.bat"


@pytest.fixture
def computer(tmp_path):
    """A computer with no Python, and a `py` that knows of none."""
    commands = tmp_path / "commands"
    commands.mkdir()
    (commands / "py.cmd").write_text("@echo No Installed Pythons Found!\n@exit /b 103\n")
    system = Path(os.environ["SystemRoot"]) / "System32"
    env = {**os.environ, "PATH": f"{commands};{system}"}
    for name in ("LOCALAPPDATA", "ProgramFiles", "ProgramData", "USERPROFILE", "SystemDrive"):
        folder = tmp_path / f"{name} (test)"  # spaces and brackets trip up batch files
        folder.mkdir()
        env[name] = str(folder)
    return env


def check(env):
    result = subprocess.run(
        [os.environ["ComSpec"], "/c", str(LAUNCHER), "check"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.returncode, result.stdout + result.stderr


def test_finds_python_on_path_when_py_is_broken(computer):
    computer["PATH"] += f";{sys.base_prefix}"
    code, output = check(computer)
    assert (code, output.strip()) == (0, "Using Python: python")


def test_finds_python_that_is_not_on_path(computer):
    import _winapi

    folder = Path(computer["LOCALAPPDATA"]) / "Programs" / "Python"
    folder.mkdir(parents=True)
    _winapi.CreateJunction(sys.base_prefix, str(folder / "Python311"))
    code, output = check(computer)
    assert code == 0, output
    assert output.strip() == f'Using Python: "{folder / "Python311" / "python.exe"}"'


def test_says_what_to_do_when_there_is_no_python(computer):
    code, output = check(computer)
    assert code == 1
    assert "https://www.python.org/downloads/windows/" in output
    assert "No Installed Pythons Found" not in output


def test_updater_survives_replacing_itself_and_then_starts(tmp_path):
    (tmp_path / "update-dictation.bat").write_bytes(
        (LAUNCHER.parent / "update-dictation.bat").read_bytes()
    )
    (tmp_path / "start-dictation.bat").write_text("@echo off\necho STARTED\n")
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(tmp_path / "venv-dictation")],
        check=True,
    )
    (tmp_path / "venv-dictation" / "ready.txt").write_text("ok")
    package = tmp_path / "src" / "dictation"
    package.mkdir(parents=True)
    (package / "__main__.py").write_text(
        "import sys\n"
        "print('UPDATED', sys.argv[1:])\n"
        "open('update-dictation.bat', 'w').write('echo BROKEN\\n' * 200)\n"
    )
    result = subprocess.run(
        [os.environ["ComSpec"], "/c", str(tmp_path / "update-dictation.bat")],
        capture_output=True,
        text=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
    )
    assert result.stdout.split("\n")[0] == "UPDATED ['update']", result.stdout + result.stderr
    assert result.stdout.strip().endswith("STARTED")
    assert "BROKEN" not in result.stdout


def test_launcher_starts_locivox_again_when_it_asks_for_it(tmp_path):
    (tmp_path / "start-dictation.bat").write_bytes(LAUNCHER.read_bytes())
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(tmp_path / "venv-dictation")],
        check=True,
    )
    (tmp_path / "venv-dictation" / "ready.txt").write_text("ok")
    package = tmp_path / "src" / "dictation"
    package.mkdir(parents=True)
    (package / "__main__.py").write_text(
        "import os, sys\n"
        "first = not os.path.exists('ran')\n"
        "open('ran', 'w').close()\n"
        "print('STARTED', flush=True)\n"
        "sys.exit(75 if first and os.environ['LOCIVOX_CAN_RESTART'] else 0)\n"
    )
    result = subprocess.run(
        [os.environ["ComSpec"], "/c", str(tmp_path / "start-dictation.bat")],
        capture_output=True,
        text=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
    )
    assert (result.returncode, result.stdout.split()) == (0, ["STARTED", "STARTED"])
