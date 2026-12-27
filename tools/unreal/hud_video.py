"""Join the menu and live HUD clips from one showcase without re-encoding."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import ue


def encoder():
    exe = os.environ.get("TW_FFMPEG") or shutil.which("ffmpeg")
    if not exe or not Path(exe).is_file():
        raise RuntimeError("Set TW_FFMPEG to the FFmpeg executable")
    path = Path(exe).resolve()
    if path.parent.name == "bin" and path.parent.parent.name.lower() == "chocolatey":
        real = path.parents[1] / "lib/ffmpeg/tools/ffmpeg/bin/ffmpeg.exe"
        if real.is_file():
            path = real
    return path


def join(menu, live):
    root = ue.OUT / "runs"
    if menu == live or not all(
        re.fullmatch(r"\d{8}T\d{6}-\d{6}Z", key) for key in (menu, live)
    ):
        raise ValueError("Expected two distinct automation IDs (MENU_ID, RUN_ID)")
    exe = encoder()
    probe = exe.with_name("ffprobe" + exe.suffix)
    if not probe.is_file():
        raise RuntimeError("ffprobe must be installed beside FFmpeg")

    def inspect(path):
        raw = subprocess.check_output(
            [
                probe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,width,height,r_frame_rate,nb_frames",
                "-of",
                "json",
                path,
            ]
        )
        stream = json.loads(raw)["streams"][0]
        count = int(stream.pop("nb_frames"))
        if count <= 0 or stream["r_frame_rate"] != "30/1":
            raise ValueError(f"Invalid HUD recording: {path}")
        return stream, count

    first, second = (root / key / "HUD.mp4" for key in (menu, live))
    fmt, a = inspect(first)
    other, b = inspect(second)
    if fmt != other:
        raise ValueError("Incompatible HUD recordings")
    target = second.with_name("Showcase.mp4")
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        output = Path(temp) / target.name
        manifest = Path(temp) / "clips.txt"
        manifest.write_text(
            f"file '../../{menu}/HUD.mp4'\nfile '../../{live}/HUD.mp4'\n",
            encoding="ascii",
        )
        ff = [exe, "-nostdin", "-v", "error", "-xerror"]
        subprocess.run(
            [
                *ff,
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                manifest,
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                output,
            ],
            check=True,
        )
        subprocess.run([*ff, "-i", output, "-f", "null", "-"], check=True)
        if inspect(output) != (fmt, a + b):
            raise ValueError("Unexpected video format or missing frames")
        output.replace(target)
    print(json.dumps(dict(video=str(target), frames=a + b, **fmt)), flush=True)


if __name__ == "__main__":
    join(*sys.argv[1:])
