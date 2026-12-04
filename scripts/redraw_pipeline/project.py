"""Project inputs, source-frame extraction and exposure validation."""

import re
import shutil
import subprocess
from bisect import bisect_right
from fractions import Fraction
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .media import ffprobe, file_digest, read_json, write_json


def local_path(root: Path, value: str) -> Path:
    path = (root / value).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Path is outside project: {value}")
    return path


def frame_name(index: int) -> str:
    return f"frame_{index:06d}.png"


def identifier(value: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", value):
        raise ValueError(f"Invalid name: {value}")
    return value


def positive_rate(value) -> Fraction:
    rate = Fraction(str(value))
    if rate <= 0:
        raise ValueError("Frame rate must be positive")
    return rate


def dimensions(size) -> tuple[int, int]:
    if len(size) != 2 or any(type(value) is not int or value < 2 or value % 2 for value in size):
        raise ValueError("Canvas must have two positive even dimensions for yuv420p")
    return tuple(size)


def color(value) -> tuple[int, int, int]:
    if len(value) != 3 or any(type(channel) is not int or not 0 <= channel <= 255 for channel in value):
        raise ValueError(f"Invalid RGB color: {value}")
    return tuple(value)


def initialize(root: Path, media: Path, fps: str | None, size: list[int] | None) -> None:
    if not media.is_file():
        raise FileNotFoundError(media)
    if fps:
        positive_rate(fps)
    if size:
        dimensions(size)
    root.mkdir(parents=True, exist_ok=False)
    for folder in ("source", "references", "assets", "packages", "qa"):
        (root / folder).mkdir()
    relative = (Path("source") / media.name).as_posix()
    shutil.copy2(media, root / relative)
    write_json(root / "project.json", {
        "schema": "redraw-1", "source": relative, "source_url": None,
        "size": size, "fps": fps, "background_rgb": [0, 0, 0], "audio": "source",
    })
    write_json(root / "assets.json", {})


def read_project(root: Path) -> dict:
    config = read_json(root / "project.json")
    if config["schema"] != "redraw-1" or config["audio"] not in {"source", "none"}:
        raise ValueError("Unsupported project schema or audio setting")
    local_path(root, config["source"])
    color(config["background_rgb"])
    if config["size"] is not None:
        dimensions(config["size"])
    if config["fps"] is not None:
        positive_rate(config["fps"])
    return config


def make_timing(config: dict, probe: dict, decoded: dict) -> dict:
    video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
    audio = next((stream for stream in probe["streams"] if stream["codec_type"] == "audio"), None)
    tick = Fraction(video["time_base"])
    frames = decoded["frames"]
    pts = [int(frame["best_effort_timestamp"]) for frame in frames]
    if not pts or any(right <= left for left, right in zip(pts, pts[1:])):
        raise ValueError("Source needs strictly increasing presentation timestamps")
    starts = [(value - pts[0]) * tick for value in pts]
    nominal = Fraction(video.get("avg_frame_rate", "0/1").replace("0/0", "0/1"))
    cfr = nominal > 0 and all(abs(t - Fraction(i, 1) / nominal) <= tick / 2
                              for i, t in enumerate(starts))
    if config["fps"] is None and not cfr:
        raise ValueError("Source is not confirmed CFR. Set project.json fps to an explicit working rate.")
    fps = positive_rate(config["fps"]) if config["fps"] is not None else nominal
    last_ticks = frames[-1].get("duration") or frames[-1].get("pkt_duration") or 0
    tail = int(last_ticks) * tick
    if tail <= 0:
        tail = starts[-1] - starts[-2] if len(starts) > 1 else Fraction(1, 1) / fps
    source_end = Fraction(len(pts), 1) / nominal if cfr else starts[-1] + tail
    exact_starts = [Fraction(i, 1) / nominal for i in range(len(pts))] if cfr else starts
    count = ceil(source_end * fps)
    audio_start = None
    if audio is not None:
        audio_start = (Fraction(int(audio["start_pts"])) * Fraction(audio["time_base"])
                       if audio.get("start_pts") not in (None, "N/A")
                       else Fraction(audio.get("start_time", "0").replace("N/A", "0")))
    # Rate conversion selects the source drawing visible at the start of each output frame.
    mapping = [bisect_right(exact_starts, Fraction(i, 1) / fps) - 1 for i in range(count)]
    return {
        "source_time_base": str(tick), "source_pts": pts, "source_last_duration": str(tail),
        "source_duration": str(source_end), "source_is_cfr": cfr,
        "source_size": [video["width"], video["height"]], "source_has_audio": audio is not None,
        "audio_offset": str(audio_start - pts[0] * tick) if audio_start is not None else None,
        "size": list(dimensions(config["size"] or [video["width"], video["height"]])),
        "fps": str(fps), "source_frame_for_output": mapping,
    }


def ingest(root: Path, config: dict) -> dict:
    source = local_path(root, config["source"])
    destination = root / "analysis"
    if destination.exists():
        raise ValueError(f"Analysis already exists: {destination}")
    fingerprint = file_digest(source)
    probe = ffprobe(source, "-show_streams", "-show_format")
    decoded = ffprobe(source, "-select_streams", "v:0", "-show_frames", "-show_entries",
                      "frame=best_effort_timestamp,duration,pkt_duration")
    timing = make_timing(config, probe, decoded)
    with TemporaryDirectory(dir=root, prefix=".ingest-") as scratch:
        staged = Path(scratch) / "analysis"
        frames = staged / "source_frames"
        frames.mkdir(parents=True)
        subprocess.run([
            "ffmpeg", "-v", "error", "-xerror", "-noautorotate", "-i", str(source),
            "-map", "0:v:0", "-an", "-fps_mode", "passthrough", "-start_number", "0",
            str(frames / "frame_%06d.png"),
        ], check=True)
        expected = {frame_name(i) for i in range(len(timing["source_pts"]))}
        if {file.name for file in frames.glob("frame_*.png")} != expected or file_digest(source) != fingerprint:
            raise ValueError("Decoded source inventory does not match probe")
        timing.update(source=config["source"], source_sha256=fingerprint, settings={
            key: config[key] for key in ("size", "fps")
        })
        write_json(staged / "timing.json", timing)
        write_json(staged / "probe.json", probe)
        staged.rename(destination)
    return timing


def load_timing(root: Path, config: dict) -> dict:
    timing = read_json(root / "analysis/timing.json")
    if (timing["source"] != config["source"]
            or timing["settings"] != {key: config[key] for key in ("size", "fps")}
            or timing["source_sha256"] != file_digest(local_path(root, config["source"]))):
        raise ValueError("Source or timing settings changed after ingest")
    return timing


def load_assets(root: Path, size: tuple[int, int]) -> dict:
    assets = read_json(root / "assets.json")
    for name, asset in assets.items():
        identifier(name)
        mode = asset["mode"]
        if mode == "solid":
            color(asset["rgb"])
            continue
        if mode not in {"screen", "fit"}:
            raise ValueError(f"Unknown asset mode for {name}: {mode}")
        path = local_path(root, asset["file"])
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            if (image.format != "PNG" or image.mode not in {"RGB", "RGBA"}
                    or (mode == "screen" and image.size != size)):
                raise ValueError(f"Invalid PNG mode or canvas for {name}")
            if mode == "fit" and image.convert("RGBA").getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox() is None:
                raise ValueError(f"Empty alpha for {name}")
    return assets


def interval(row: dict, start: int, end: int) -> range:
    a, b = row["start"], row["end"]
    if type(a) is not int or type(b) is not int or not start <= a < b <= end:
        raise ValueError(f"Invalid half-open interval: {row}")
    return range(a, b)


def load_exposures(root: Path, count: int, assets: dict, size: tuple[int, int], start: int, end: int) -> list:
    layers = [{} for _ in range(count)]
    packages = [read_json(path) for path in sorted((root / "packages").glob("*.json"))]
    covered = set()
    for package in packages:
        owned = interval(package, 0, count)
        if covered.intersection(owned):
            raise ValueError(f"Package intervals overlap at {owned.start}")
        covered.update(owned)
        for row in package["exposures"]:
            frames = interval(row, owned.start, owned.stop)
            name, state, z = identifier(row["layer"]), row["state"], row["z"]
            if state not in assets or type(z) is not int:
                raise ValueError(f"Invalid state or layer order: {row}")
            bounds = row.get("bounds")
            mode = assets[state]["mode"]
            if mode == "fit":
                if (not isinstance(bounds, list) or len(bounds) != 4
                        or any(type(n) is not int for n in bounds)
                        or not 0 <= bounds[0] < bounds[2] <= size[0]
                        or not 0 <= bounds[1] < bounds[3] <= size[1]):
                    raise ValueError(f"Invalid fit bounds: {row}")
            elif bounds is not None:
                raise ValueError(f"Only fit assets take bounds: {row}")
            for index in frames:
                if name in layers[index]:
                    raise ValueError(f"Two exposures for layer {name} at frame {index}")
                layers[index][name] = row
        for row in package.get("required_layers", []):
            for index in interval(row, owned.start, owned.stop):
                if start <= index < end and row["layer"] not in layers[index]:
                    raise ValueError(f"Required layer {row['layer']} missing at frame {index}")
    result = []
    for index in range(start, end):
        rows = sorted(layers[index].values(), key=lambda item: item["z"])
        if not rows or len({row["z"] for row in rows}) != len(rows):
            raise ValueError(f"Empty or ambiguous layer order at frame {index}")
        result.append(rows)
    return result
