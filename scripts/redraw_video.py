"""Create, inspect and render a reusable redraw-video project."""

import argparse
import subprocess
from pathlib import Path

from redraw_pipeline.project import (
    ingest, initialize, load_assets, load_exposures, load_timing, read_project,
)
from redraw_pipeline.render import render


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path, help="Project directory")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Create a project and copy in a local source")
    init.add_argument("--source", required=True, type=Path)
    init.add_argument("--fps", help="Working frame rate, such as 24 or 24000/1001")
    init.add_argument("--size", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"))
    commands.add_parser("ingest", help="Probe the source and extract every original frame")
    validate = commands.add_parser("validate", help="Check assets, package ownership and exposure coverage")
    build = commands.add_parser("render", help="Compose, encode and check a candidate")
    build.add_argument("--name", required=True, help="New build name within the project")
    for command in (validate, build):
        command.add_argument("--range", type=int, nargs=2, metavar=("START", "END"),
                             help="Half-open project-frame range, defaults to full film")
    args = parser.parse_args()
    root = args.project.resolve()
    try:
        if args.command == "init":
            initialize(root, args.source.resolve(), args.fps, args.size)
            print(f"Project initialized: {root}")
            return
        config = read_project(root)
        if args.command == "ingest":
            timing = ingest(root, config)
            print(f"Source frames: {len(timing['source_pts'])}, "
                  f"project frames: {len(timing['source_frame_for_output'])}, fps: {timing['fps']}")
            return
        timing = load_timing(root, config)
        count = len(timing["source_frame_for_output"])
        start, end = args.range or (0, count)
        if not 0 <= start < end <= count:
            raise ValueError(f"Range [{start}, {end}) is outside [0, {count})")
        size = tuple(timing["size"])
        assets = load_assets(root, size)
        exposures = load_exposures(root, count, assets, size, start, end)
        if args.command == "validate":
            print(f"Validated {len(assets)} assets and {len(exposures)} frames [{start}, {end})")
            return
        print(f"Verified candidate: {render(root, config, timing, assets, exposures, start, args.name)}")
    except (OSError, TypeError, ValueError, KeyError, StopIteration, ZeroDivisionError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"redraw_video: {error}\n")


if __name__ == "__main__":
    main()
