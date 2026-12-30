import io
import subprocess
import urllib.error
import zipfile

import pytest

from src.dictation import version


def zipped(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, text in files.items():
            archive.writestr(f"locivox-x/{name}", text)
    return data.getvalue()


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "start-dictation.bat").write_text("old")
    (tmp_path / "my notes.txt").write_text("mine")
    return tmp_path


def test_update_replaces_the_program_and_nothing_else(folder, monkeypatch):
    commands = []
    monkeypatch.setattr(subprocess, "run", lambda command, **_: commands.append(command))
    new = zipped({"start-dictation.bat": "new", "src/dictation/version.py": ""})
    monkeypatch.setattr(version, "download", lambda: new)
    version.update(folder)
    assert (folder / "start-dictation.bat").read_text() == "new"
    assert (folder / "src/dictation/version.py").exists()
    assert (folder / "my notes.txt").read_text() == "mine"
    assert "pip" in commands[0]


def test_git_copy_is_pulled_and_the_persons_changes_are_kept(tmp_path, monkeypatch):
    real, commands = subprocess.run, []

    def run(command, **options):
        commands.append(command)
        return real(command, **options) if command[0] == "git" else None

    def git(folder, *command):
        identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
        real(["git", *identity, *command], cwd=folder, check=True, capture_output=True)

    def publish(text):
        (source / "program.txt").write_text(text)
        git(source, "add", ".")
        git(source, "commit", "-m", text)

    source, copy = tmp_path / "source", tmp_path / "copy"
    source.mkdir()
    git(source, "init")
    publish("old")
    git(tmp_path, "clone", str(source), str(copy))
    publish("new")
    monkeypatch.setattr(subprocess, "run", run)
    version.update(copy)
    assert (copy / "program.txt").read_text() == "new"
    assert "pip" in commands[-1]

    (copy / "program.txt").write_text("mine")
    publish("newer")
    with pytest.raises(subprocess.CalledProcessError):
        version.update(copy)
    assert (copy / "program.txt").read_text() == "mine"


def test_branches_without_dictation_are_passed_over(monkeypatch):
    main, ours = zipped({"README.md": ""}), zipped({"src/dictation/version.py": ""})
    answers = {"main": main, "claude/project-thread-ofdxs0": ours}

    def urlopen(url, timeout):
        branch = url.split("/heads/")[1][: -len(".zip")]
        if answers[branch] is None:
            raise urllib.error.HTTPError(url, 404, "gone", {}, None)
        return io.BytesIO(answers[branch])

    monkeypatch.setattr(version.urllib.request, "urlopen", urlopen)
    assert version.download() == ours
    answers["main"] = None
    assert version.download() == ours


def test_version_is_filled_in_by_git():
    attributes = (version.ROOT / ".gitattributes").read_text()
    assert "src/dictation/version.py export-subst" in attributes
    assert version.version()
