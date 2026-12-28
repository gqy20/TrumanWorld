"""Build review media from INT-023 observations without modifying the recording."""

import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

from hud_video import encoder

LABELS = {
    "blocked": "受阻",
    "confusion": "困惑",
    "discovery": "发现",
    "attempt": "尝试",
    "explore": "探索",
}


def _stamp(ms):
    minutes, rest = divmod(ms, 60_000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{rest // 1000:02},{rest % 1000:03}"


def _timeline(folder, duration):
    limit = round(duration * 1000)
    observations = []
    for line in (
        (folder / "observations.jsonl").read_text(encoding="utf-8-sig").splitlines()
    ):
        if not line.strip():
            continue
        row = json.loads(line)
        when = float(row["time"])
        kind = row["type"]
        if kind not in LABELS or not math.isfinite(when) or when < 0:
            raise ValueError("Invalid playtest observation")
        text = " ".join(row["text"].split()).translate(
            str.maketrans("{}<>\\", "｛｝＜＞＼")
        )
        if not text:
            raise ValueError("Empty playtest observation")
        observations.append(
            dict(step=int(row["step"]), time=when, type=kind, text=text)
        )
    observations.sort(key=lambda item: item["time"])
    cues = []
    for item in observations:
        start = round(item["time"] * 1000)
        if start >= limit:
            continue
        label = f"【{LABELS[item['type']]}】{item['text']}"
        if cues and start == cues[-1]["start"]:
            cues[-1]["text"] += "  " + label
            continue
        if cues:
            cues[-1]["end"] = min(cues[-1]["end"], start)
        cues.append(dict(start=start, end=min(limit, start + 4500), text=label))
    if not cues:
        cues.append(
            dict(start=0, end=min(limit, 3000), text="本段录像没有同步观察记录")
        )
    subtitles = "".join(
        f"{i}\n{_stamp(c['start'])} --> {_stamp(c['end'])}\n{c['text']}\n\n"
        for i, c in enumerate(cues, 1)
    )
    clips = []
    for item in sorted(observations, key=lambda o: list(LABELS).index(o["type"])):
        when = item["time"]
        if when >= duration:
            continue
        start, end = max(0, when - 4), min(duration, when + 6)
        if any(start < clip["end"] and end > clip["start"] for clip in clips):
            continue
        clips.append(dict(step=item["step"], type=item["type"], start=start, end=end))
        if len(clips) == 3:
            break
    if not clips:
        clips.append(dict(type="overview", start=0, end=min(duration, 10)))
    clips.sort(key=lambda clip: clip["start"])
    for i, clip in enumerate(clips, 1):
        clip["file"] = f"clips/key-{i:02}.mp4"
    return subtitles, dict(duration=duration, observations=observations, clips=clips)


def _inspect(probe, path):
    data = subprocess.check_output(
        [
            probe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,duration,nb_frames",
            "-of",
            "json",
            path,
        ]
    )
    streams = json.loads(data)["streams"]
    if not streams or int(streams[0].get("nb_frames", 0)) <= 0:
        raise ValueError(f"No video frames in {path}")
    stream = streams[0]
    duration = float(stream.pop("duration"))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Invalid video duration in {path}")
    return stream, duration


def render(folder: Path):
    """Return the timeline after all outputs pass a full video decode."""
    folder = folder.resolve()
    source = folder / "gameplay.mp4"
    exe = encoder()
    probe = exe.with_name("ffprobe" + exe.suffix)
    if not probe.is_file():
        raise RuntimeError("ffprobe must be installed beside FFmpeg")
    original, duration = _inspect(probe, source)
    subtitles, timeline = _timeline(folder, duration)
    ff = [exe, "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output"]
    encode = [
        "-map",
        "0:v:0",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-fps_mode",
        "passthrough",
        "-movflags",
        "+faststart",
    ]
    font = "Microsoft YaHei" if os.name == "nt" else "Noto Sans CJK SC"
    style = f"FontName={font},FontSize=16,Outline=1.2,Shadow=0,MarginV=18"
    # Keep the filter filename relative so drive letters and punctuation never enter its syntax.
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        work = Path(temp)
        (work / "subtitles.srt").write_text(subtitles, encoding="utf-8")
        movie = work / "commentary.mp4"
        subprocess.run(
            [
                *ff,
                "-i",
                source,
                "-vf",
                f"subtitles=subtitles.srt:force_style='{style}'",
                *encode,
                movie,
            ],
            cwd=work,
            check=True,
        )
        fmt, length = _inspect(probe, movie)
        if fmt != original or abs(length - duration) > 0.1:
            raise ValueError("Commentary frame count, size or duration changed")
        (work / "clips").mkdir()
        outputs = [movie]
        for clip in timeline["clips"]:
            path = work / clip["file"]
            span = clip["end"] - clip["start"]
            subprocess.run(
                [
                    *ff,
                    "-ss",
                    str(clip["start"]),
                    "-i",
                    movie,
                    "-t",
                    str(span),
                    *encode,
                    path,
                ],
                check=True,
            )
            _, length = _inspect(probe, path)
            if abs(length - span) > 0.15:
                raise ValueError("Key clip duration changed")
            outputs.append(path)
        for path in outputs:
            subprocess.run(
                [*ff, "-i", path, "-map", "0:v:0", "-f", "null", "-"], check=True
            )
        (work / "timeline.json").write_text(
            json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        clips = folder / "clips"
        if clips.resolve().parent != folder or clips.resolve() != clips:
            raise ValueError("Unexpected clips directory")
        clips.mkdir(exist_ok=True)
        for path in [*outputs, work / "subtitles.srt", work / "timeline.json"]:
            path.replace(folder / path.relative_to(work))
    return timeline
