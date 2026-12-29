"""Run the native Computer Use payload carried by this wheel."""

import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import cast


@dataclass(frozen=True)
class PayloadPin:
    archive: str
    binary: str
    sha256: str


def parse_payload_pin(path: Path) -> PayloadPin:
    raw = cast(dict[str, object], json.loads(path.read_text(encoding="utf-8")))
    archive = raw.get("archive")
    binary = raw.get("binary")
    sha256 = raw.get("sha256")
    if not isinstance(archive, str) or not isinstance(binary, str) or not isinstance(sha256, str):
        raise RuntimeError(f"Invalid payload pin metadata in {path}")
    return PayloadPin(archive=archive, binary=binary, sha256=sha256)


PACKAGE = Path(__file__).parent
PIN = parse_payload_pin(PACKAGE / "payload.json")
ARCHIVE = PACKAGE / PIN.archive


def native_binary() -> Path:
    with ARCHIVE.open("rb") as archive:
        if hashlib.file_digest(archive, "sha256").hexdigest() != PIN.sha256:
            raise RuntimeError("Computer Use archive failed SHA-256 verification")
        archive.seek(0)
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        parent = cache / "clud-computer-use"
        target = parent / PIN.sha256
        binary = target / PIN.binary
        if binary.is_file():
            return binary
        parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as temporary:
            stage = Path(temporary) / "payload"
            stage.mkdir()
            if ARCHIVE.suffix == ".zip":
                with zipfile.ZipFile(archive) as bundle:
                    bundle.extractall(stage)
            else:
                with tarfile.open(fileobj=archive, mode="r:gz") as bundle:
                    bundle.extractall(stage, filter="data")
            if not (stage / PIN.binary).is_file():
                raise RuntimeError("Computer Use archive is missing its executable")
            try:
                stage.rename(target)
            except OSError:
                if not binary.is_file():
                    raise
        return binary


def archive_path() -> None:
    """Provide the intact archive to clud's checksum-pinned installer."""
    print(ARCHIVE.absolute())


def main() -> None:
    binary = native_binary()
    argv = [str(binary), *sys.argv[1:]]
    if os.name == "nt":
        raise SystemExit(subprocess.call(argv))
    os.execv(binary, argv)
