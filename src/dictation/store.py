"""Downloading speech models and finding them on disk."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from src.dictation.catalog import FLEX_PAGE, FLEX_REPO, MODELS, ModelSpec

logger = logging.getLogger("locivox.dictation.store")

Progress = Callable[[int, int], None]
RETRY_AFTER = (2, 5, 15)  # seconds. Hugging Face sometimes answers "too many requests"


class ModelUnavailable(RuntimeError):
    """The model is not on this computer and could not be fetched."""


class ModelStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, spec: ModelSpec) -> Path:
        return self.root / spec.id

    def installed(self, spec: ModelSpec) -> bool:
        if spec.parts:
            return all(self.installed(MODELS[part]) for part in spec.parts)
        # The marker is written last, so an interrupted download never counts.
        return (self.path(spec) / ".complete").exists()

    def install(self, spec: ModelSpec, progress: Optional[Progress] = None) -> Path:
        if spec.parts:  # shared with the languages that use them alone
            for part in spec.parts:
                self.install(MODELS[part], progress)
            return self.root
        folder = self.path(spec)
        if self.installed(spec):
            return folder
        folder.mkdir(parents=True, exist_ok=True)
        free_mb = shutil.disk_usage(folder).free // (1024 * 1024)
        if free_mb < spec.download_mb * 1.5:
            raise ModelUnavailable(
                f"{spec.name} needs about {spec.download_mb} MB and only {free_mb} MB is free"
            )
        if spec.engine == "flex":
            self._install_flex(folder)
        elif spec.engine == "faster-whisper":
            from faster_whisper import download_model

            download_model("large-v3-turbo", output_dir=str(folder))
        else:
            for name, url in spec.files:
                try:
                    _fetch(url, folder / name, progress)
                except (OSError, ValueError) as e:
                    raise ModelUnavailable(f"Could not download {spec.name}: {e}") from e
        (folder / ".complete").touch()
        return folder

    def remove(self, spec: ModelSpec) -> None:
        if self.path(spec).is_dir():
            shutil.rmtree(self.path(spec))

    @staticmethod
    def _install_flex(folder: Path) -> None:
        try:
            from huggingface_hub import snapshot_download
        except ImportError as e:
            raise ModelUnavailable(
                "Flex needs extra packages: pip install -r requirements-flex.txt"
            ) from e
        try:
            snapshot_download(
                FLEX_REPO,
                local_dir=str(folder),
                allow_patterns=["flex/*", "*.py", "requirements.txt", "LICENSE*"],
            )
        except Exception as e:
            raise ModelUnavailable(
                f"Could not download Flex. Accept its terms at {FLEX_PAGE}, run "
                f"'hf auth login', then try again. ({type(e).__name__})"
            ) from e


def _fetch(url: str, target: Path, progress: Optional[Progress]) -> None:
    """Download a file, trying again if the server is busy or the connection drops."""
    if target.exists():
        return
    for wait in RETRY_AFTER:
        try:
            return _fetch_once(url, target, progress)
        except (OSError, ValueError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code != 429 and e.code < 500:
                raise  # it would only fail again
            logger.warning("Trying again in %s s: %s", wait, e)
            time.sleep(wait)
    _fetch_once(url, target, progress)


def _fetch_once(url: str, target: Path, progress: Optional[Progress]) -> None:
    """Download to a temporary name, check it, then move it into place."""
    expected = _expected_sha256(url)
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    logger.info("Downloading %s", url)
    request = urllib.request.Request(url, headers={"User-Agent": "locivox"})
    with urllib.request.urlopen(request, timeout=60) as response, open(part, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            out.write(block)
            digest.update(block)
            done += len(block)
            if progress:
                progress(done, total)
    if total and done != total:
        part.unlink()
        raise ValueError(f"download of {target.name} was cut short")
    if expected and digest.hexdigest() != expected:
        part.unlink()
        raise ValueError(f"{target.name} is damaged (checksum does not match)")
    os.replace(part, target)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _expected_sha256(url: str) -> Optional[str]:
    """Hugging Face names a large file's SHA-256 on the response before its redirect."""
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "locivox"})
    try:
        headers = urllib.request.build_opener(_NoRedirect).open(request, timeout=30).headers
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            raise
        headers = e.headers
    tag = (headers.get("X-Linked-Etag") or "").strip('"')
    return tag if re.fullmatch(r"[0-9a-f]{64}", tag) else None
