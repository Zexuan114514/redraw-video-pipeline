"""Render exposure packages and validate the encoded candidate."""

import subprocess
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .media import ffprobe, file_digest, mp4_atom_order, write_json
from .project import color, frame_name, identifier, local_path


def fit_layer(image: Image.Image, bounds: tuple[int, int, int, int],
              size: tuple[int, int], *, reference: Image.Image | None = None) -> Image.Image:
    reference = image if reference is None else reference
    crop = reference.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    x0, y0, x1, y1 = bounds
    if crop is None or x1 <= x0 or y1 <= y0:
        raise ValueError(f"Invalid placement: alpha crop {crop}, destination {bounds}")
    fitted = image.crop(crop).resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS)
    result = Image.new("RGBA", size)
    result.alpha_composite(fitted, (x0, y0))
    return result


def compose(root: Path, size: tuple[int, int], background: tuple[int, int, int],
            assets: dict, exposures: list, frames: Path) -> None:
    @lru_cache(maxsize=24)
    def image_for(state: str) -> Image.Image:
        asset = assets[state]
        if asset["mode"] == "solid":
            return Image.new("RGBA", size, (*color(asset["rgb"]), 255))
        with Image.open(local_path(root, asset["file"])) as image:
            return image.convert("RGBA")

    @lru_cache(maxsize=24)
    def layer_for(state: str, bounds: tuple) -> Image.Image:
        image = image_for(state)
        return fit_layer(image, bounds, size) if bounds else image

    for index, rows in enumerate(exposures):
        canvas = Image.new("RGBA", size, (*background, 255))
        for row in rows:
            canvas.alpha_composite(layer_for(row["state"], tuple(row.get("bounds", ()))))
        canvas.convert("RGB").save(frames / frame_name(index), compress_level=2)
        if (index + 1) % 250 == 0:
            print(f"Composed {index + 1}/{len(exposures)} frames", flush=True)


def encode(frames: Path, fps: Fraction, frame_count: int, source: Path, use_audio: bool,
           audio_offset: Fraction, start: int, destination: Path, *, preset: str = "slow",
           show_progress: bool = False) -> list[str]:
    duration = Fraction(frame_count, 1) / fps
    track_tick = fps.numerator * max(1, (1000 + fps.numerator - 1) // fps.numerator)
    command = ["ffmpeg", "-v", "error", "-xerror"]
    if show_progress:
        command += ["-stats_period", "10", "-progress", "pipe:1"]
    command += ["-framerate", str(fps), "-start_number", "0", "-i", str(frames / "frame_%06d.png")]
    if use_audio:
        command += ["-i", str(source)]
    command += ["-map", "0:v:0", "-map_metadata", "-1", "-map_chapters", "-1",
                "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                "-c:v", "libx264", "-preset", preset, "-crf", "17", "-video_track_timescale", str(track_tick),
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:"
                          "matrix_coefficients=1:video_full_range_flag=0"]
    if use_audio:
        sample_rate = 48000
        offset = round((audio_offset - Fraction(start, 1) / fps) * sample_rate)
        duration_samples = round(duration * sample_rate)
        shift = f"adelay={offset}S:all=1" if offset >= 0 else f"atrim=start_sample={-offset},asetpts=PTS-STARTPTS"
        filters = f"aresample={sample_rate},asetpts=PTS-STARTPTS,{shift},apad,atrim=end_sample={duration_samples}"
        command += ["-map", "1:a:0", "-af", filters, "-c:a", "aac", "-ar", str(sample_rate), "-b:a", "192k"]
    command += ["-t", f"{float(duration):.12f}", "-movflags", "+faststart", str(destination)]
    subprocess.run(command, check=True)
    return command


def verify(path: Path, size: tuple[int, int], fps: Fraction, count: int, use_audio: bool) -> dict:
    probe = ffprobe(path, "-show_streams", "-show_format")
    video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
    audio = next((stream for stream in probe["streams"] if stream["codec_type"] == "audio"), None)
    decoded = ffprobe(path, "-select_streams", "v:0", "-show_frames",
                      "-show_entries", "frame=best_effort_timestamp")
    ticks = [int(frame["best_effort_timestamp"]) for frame in decoded["frames"]]
    time_base = Fraction(video["time_base"])
    expected = Fraction(count, 1) / fps
    atoms = mp4_atom_order(path)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], check=True)
    checks = {
        "decoded": True,
        "exact_video_pts": len(ticks) == count and all(t * time_base == Fraction(i, 1) / fps
                                                      for i, t in enumerate(ticks)),
        "video_format": (video["codec_name"], video["width"], video["height"], video["pix_fmt"],
                         Fraction(video["avg_frame_rate"])) == ("h264", *size, "yuv420p", fps),
        "video_duration": int(video["duration_ts"]) * time_base == expected,
        "color_metadata": tuple(video.get(key) for key in
                                ("color_space", "color_primaries", "color_transfer", "color_range"))
                          == ("bt709", "bt709", "bt709", "tv"),
        "audio_format_and_duration": ((audio["codec_name"] == "aac" and
                                       audio["sample_rate"] == "48000" and audio["start_pts"] == 0 and
                                       abs(float(audio["duration"]) - float(expected)) <= 0.002)
                                      if use_audio and audio else not use_audio and audio is None),
        "faststart": "moov" in atoms and "mdat" in atoms and atoms.index("moov") < atoms.index("mdat"),
    }
    return {"passed": all(checks.values()), "checks": checks, "sha256": file_digest(path),
            "decoded_frames": len(ticks), "video_duration": str(expected), "probe": probe}


def render(root: Path, config: dict, timing: dict, assets: dict, exposures: list,
           start: int, name: str) -> Path:
    destination = local_path(root, f"build/{identifier(name)}")
    destination.mkdir(parents=True, exist_ok=False)
    frames = destination / "frames"
    frames.mkdir()
    fps, size = Fraction(timing["fps"]), tuple(timing["size"])
    names = {row["state"] for rows in exposures for row in rows}
    paths = {assets[state]["file"] for state in names if assets[state]["mode"] != "solid"}
    hashes = {path: file_digest(local_path(root, path)) for path in sorted(paths)}
    selected_assets = {state: assets[state] for state in sorted(names)}
    timeline = [{
        "output_frame": index, "project_frame": start + index, "pts": str(Fraction(index, 1) / fps),
        "source_frame": timing["source_frame_for_output"][start + index], "layers": rows,
    } for index, rows in enumerate(exposures)]
    write_json(destination / "manifest.json", {
        "project": config, "fps": str(fps), "size": size, "source_sha256": timing["source_sha256"],
        "assets": selected_assets, "asset_sha256": hashes, "timeline": timeline,
    })
    compose(root, size, color(config["background_rgb"]), selected_assets, exposures, frames)
    source = local_path(root, config["source"])
    use_audio = config["audio"] == "source" and timing["source_has_audio"]
    staging = destination / "encoding.mp4"
    command = encode(frames, fps, len(exposures), source, use_audio,
                     Fraction(timing["audio_offset"] or 0), start, staging)
    write_json(destination / "encode_command.json", command)
    qc = verify(staging, size, fps, len(exposures), use_audio)
    qc["checks"]["render_inputs_unchanged"] = (
        file_digest(source) == timing["source_sha256"]
        and all(file_digest(local_path(root, path)) == digest for path, digest in hashes.items())
    )
    qc["passed"] = all(qc["checks"].values())
    write_json(destination / "technical_qc.json", qc)
    if not qc["passed"]:
        raise ValueError(f"Candidate failed checks: {[key for key, passed in qc['checks'].items() if not passed]}")
    result = destination / "candidate.mp4"
    staging.rename(result)
    return result
