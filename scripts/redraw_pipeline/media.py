"""Media probing, fingerprints and container checks shared by the compositors."""

import hashlib
import json
import subprocess
from pathlib import Path


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def file_digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def ffprobe(path: Path, *arguments: str) -> dict:
    output = subprocess.check_output(["ffprobe", "-v", "error", *arguments, "-of", "json", str(path)])
    return json.loads(output)


def audio_packets(path: Path) -> list[dict]:
    report = ffprobe(path, "-select_streams", "a:0", "-show_packets", "-show_data_hash", "sha256")
    return [{key: value for key, value in packet.items() if key not in {"pos", "stream_index"}}
            for packet in report.get("packets", [])]


def mp4_atom_order(path: Path) -> list[str]:
    atoms = []
    length = path.stat().st_size
    with path.open("rb") as handle:
        while handle.tell() < length:
            start = handle.tell()
            header = handle.read(8)
            if len(header) != 8:
                raise ValueError("Truncated MP4 atom")
            size = int.from_bytes(header[:4], "big")
            minimum = 8
            if size == 1:
                extra = handle.read(8)
                size = int.from_bytes(extra, "big")
                minimum = 16
            elif size == 0:
                size = length - start
            if size < minimum or start + size > length:
                raise ValueError(f"Invalid MP4 atom at byte {start}")
            atoms.append(header[4:].decode("ascii", errors="replace"))
            handle.seek(start + size)
    return atoms
