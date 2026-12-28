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


def settings(showcase=False):
    resolution = os.getenv("RESOLUTION") or ("2560x1440" if showcase else "1920x1080")
    quality = os.getenv("QUALITY") or ("epic" if showcase else "high")
    fps = os.getenv("FPS") or "30"
    if resolution not in (
        "1280x720",
        "1600x900",
        "1920x1080",
        "2560x1440",
        "3840x2160",
    ):
        raise ValueError("Unsupported RESOLUTION")
    if quality not in ("low", "medium", "high", "epic") or fps not in ("30", "60"):
        raise ValueError("Unsupported QUALITY or FPS")
    width, height = map(int, resolution.split("x"))
    return width, height, quality, int(fps)


def render_args(showcase, *, benchmark=False):
    width, height, quality, fps = settings(showcase)
    level = ("low", "medium", "high", "epic").index(quality)
    groups = (
        "ViewDistance",
        "AntiAliasing",
        "Shadow",
        "PostProcess",
        "Texture",
        "Effects",
        "Foliage",
        "Shading",
        "GlobalIllumination",
        "Reflection",
    )
    commands = [f"sg.{key}Quality {level}" for key in groups]
    commands += ["r.ScreenPercentage 100", f"t.MaxFPS {fps}"]
    return [
        "-TWShowcase" if showcase else "-TWPlaytest",
        "-TWFrameTimes" if benchmark else "-TWRecordHUD",
        "-RenderOffscreen",
        "-ForceRes",
        f"-ResX={width}",
        f"-ResY={height}",
        "-ExecCmds=" + ",".join(commands),
        *(["-TWRecord60"] if fps == 60 and not benchmark else []),
    ]


def join(menu, live):
    root = ue.OUT / "runs"
    if menu == live or not all(
        re.fullmatch(r"\d{8}T\d{6}-\d{6}Z", key) for key in (menu, live)
    ):
        raise ValueError("Expected two distinct automation IDs (MENU_ID, RUN_ID)")
    combine([menu, live], root / live / "Showcase.mp4")


def combine(keys, target):
    if not keys or any(not re.fullmatch(r"\d{8}T\d{6}-\d{6}Z", key) for key in keys):
        raise ValueError("Invalid HUD session list")
    root = ue.OUT / "runs"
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
                "stream=codec_name,width,height,r_frame_rate,nb_frames,duration",
                "-of",
                "json",
                path,
            ]
        )
        stream = json.loads(raw)["streams"][0]
        count = int(stream.pop("nb_frames"))
        if count <= 0 or stream["r_frame_rate"] not in ("30/1", "60/1"):
            raise ValueError(f"Invalid HUD recording: {path}")
        seconds = float(stream.pop("duration"))
        return stream, count, seconds

    fmt = None
    count = 0
    duration = 0.0
    offsets = {}
    for key in keys:
        stream, frames, seconds = inspect(root / key / "HUD.mp4")
        if fmt is not None and fmt != stream:
            raise ValueError("Incompatible HUD recordings")
        fmt = stream
        offsets[key] = duration
        duration += seconds
        count += frames
    with tempfile.TemporaryDirectory(dir=root) as temp:
        output = Path(temp) / target.name
        manifest = Path(temp) / "clips.txt"
        manifest.write_text(
            "".join(f"file '../{key}/HUD.mp4'\n" for key in keys), encoding="ascii"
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
        if inspect(output)[:2] != (fmt, count):
            raise ValueError("Unexpected video format or missing frames")
        output.replace(target)
    print(json.dumps(dict(video=str(target), frames=count, **fmt)), flush=True)
    return offsets


if __name__ == "__main__":
    join(*sys.argv[1:])
