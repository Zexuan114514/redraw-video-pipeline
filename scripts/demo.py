"""Build a 48-frame example from synthetic video, audio and redraw assets."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from redraw_pipeline.media import write_json


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="New project directory")
    root = parser.parse_args().project.resolve()
    if root.exists():
        parser.error(f"Choose a new project directory: {root}")
    cli = [sys.executable, str(Path(__file__).with_name("redraw_video.py")), "--project", str(root)]

    with TemporaryDirectory(prefix="redraw-demo-") as temporary:
        source = Path(temporary) / "reference.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
            "-c:v", "libx264", "-c:a", "aac", str(source),
        ], check=True)
        subprocess.run(cli + ["init", "--source", str(source)], check=True)
    subprocess.run(cli + ["ingest"], check=True)

    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    draw.ellipse((0, 0, 63, 63), fill="#F8CA66")
    draw.ellipse((40, 22, 47, 29), fill="#223453")
    image.save(root / "assets" / "dot.png")
    write_json(root / "assets.json", {
        "backdrop": {"mode": "solid", "rgb": [34, 52, 83]},
        "dot": {"mode": "fit", "file": "assets/dot.png"},
    })
    write_json(root / "packages" / "shot01.json", {
        "start": 0, "end": 48,
        "required_layers": [{"layer": "dot", "start": 0, "end": 48}],
        "exposures": [
            {"start": 0, "end": 48, "layer": "bg", "z": 0, "state": "backdrop"},
            {"start": 0, "end": 24, "layer": "dot", "z": 10, "state": "dot", "bounds": [50, 58, 114, 122]},
            {"start": 24, "end": 48, "layer": "dot", "z": 10, "state": "dot", "bounds": [206, 58, 270, 122]},
        ],
    })
    subprocess.run(cli + ["validate"], check=True)
    subprocess.run(cli + ["render", "--name", "demo"], check=True)


if __name__ == "__main__":
    main()
