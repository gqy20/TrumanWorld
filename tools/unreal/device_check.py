"""Exercise a Win64 release on the selected D3D12 device and save device.json."""

import argparse
import csv
import math
import shutil
import json
import os
import platform
import re
import struct
import subprocess
from pathlib import Path
from uuid import uuid4

import client
import director_benchmark as bench
import package_demo


def hardware(log, requested):
    chosen = re.search(r"Chosen D3D12 Adapter Id = (\d+)", log)
    level = re.search(r"Creating D3D12 RHI with Max Feature Level (SM\d+)", log)
    # Enumeration lists every adapter. Only the final RHI block identifies the render device.
    info = log.rpartition("LogRHI: RHI Adapter Info:")[2]
    name = re.search(r"LogRHI:\s+Name: (.+)", info)
    driver = re.search(r"LogRHI:\s+Driver Version: (\S+)", info)
    if not (chosen and level and name and driver):
        raise ValueError("Missing D3D12 adapter or driver evidence")
    adapter = int(chosen[1])
    if requested is not None and requested != adapter:
        raise ValueError(f"Requested adapter {requested}, UE selected {adapter}")
    if "Microsoft Basic Render Driver" in name[1]:
        raise ValueError("Software rendering cannot validate a GPU")
    return dict(
        adapter=adapter,
        gpu=name[1].strip(),
        driver=driver[1],
        rhi="D3D12",
        feature_level=level[1],
    )


def shipping_metrics(folder, resolution, expected):
    from recording import interval_metrics

    rhi, gpu, driver, size = (folder / "gpu.txt").read_text(encoding="utf8").splitlines()
    if (rhi != "D3D12" or not driver or not gpu or "Microsoft Basic Render Driver" in gpu
            or (expected and gpu != expected) or size != resolution):
        raise ValueError(f"Unexpected render device: {rhi} {gpu} {driver} {size}")
    with (folder / "baseline.csv").open(encoding="utf8") as stream:
        rows = list(csv.DictReader(stream))
    times = [float(row["ms"]) for row in rows]
    if ([int(row["frame"]) for row in rows] != list(range(360))
            or not all(math.isfinite(t) and t > 0 for t in times)):
        raise ValueError("Incomplete Shipping frame timings")
    return dict(gpu=gpu, driver=driver, rhi=rhi, resolution=size, **interval_metrics(times))


def check(root, user, folder, adapter, resolution="1920x1080", expected=None, quality="high"):
    version = client.version(client.verify(root))
    if package_demo.is_shipping(root):
        import packaged_play
        import ue

        if adapter is not None and not expected:
            raise ValueError("Shipping adapter selection requires --expect-gpu with the full device name")
        folder.mkdir(parents=True)
        ue.RUN, ue.CURRENT = folder, "device"
        shutil.copyfile(root / "scene.json", folder / "scene.json")
        fps = 30 if resolution == "2560x1440" else 60
        args = [package_demo.game_executable(root), package_demo.ENTRY,
                *packaged_play.graphics(resolution, quality, fps, shipping=True),
                "-RenderOffscreen", "-unattended", "-nosound", "-NoVSync",
                f"-UserDir={user}", f"-TWEvidence={folder.name}",
                "-TWSnapshot", "-TWDirector", "-TWDeviceCheck"]
        if adapter is not None:
            args.append(f"-graphicsadapter={adapter}")
        ue.execute("device", args, timeout=180, cwd=root / "TrumanWorldUE")
        level = packaged_play.QUALITY.index(quality)
        if package_demo.check_ready(folder, "snapshot") != (level, level, fps):
            raise ValueError("Unexpected Shipping quality or frame cap")
        return dict(version=version, quality=quality, fps_limit=fps,
                    **shipping_metrics(folder, resolution, expected))
    result = bench.measure(root, user, folder, "Island", adapter=adapter, resolution=resolution)
    device = hardware(
        (folder / "director.log").read_text(encoding="utf-8", errors="replace"), adapter
    )
    skins = result["skins"]
    if len(skins) != 6 or any(s["lods"] != 4 or s["morphs"] != 6 for s in skins):
        raise ValueError(
            "Expected six residents with four cached LODs and six morph targets each"
        )
    image = folder / "baseline.png"
    with image.open("rb") as stream:
        if stream.read(24)[16:] != struct.pack(">II", *map(int, resolution.split("x"))):
            raise ValueError(f"Expected {resolution} capture")
    return dict(
        version=version, resolution=resolution,
        screenshot=image.name,
        sha256=client.checksum(image),
        **device,
        **result,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = (
        client.ROOT
        if client.ROOT.joinpath(client.RELEASE).is_file()
        else package_demo.ARCHIVE / "Windows"
    )
    parser.add_argument("--package", type=Path, default=default)
    parser.add_argument(
        "--adapter", type=int, help="D3D12 index from this machine's UE log"
    )
    parser.add_argument("--resolution", choices=("1920x1080", "2560x1440"), default="1920x1080")
    parser.add_argument("--expect-gpu", help="Exact Shipping RHI adapter name")
    parser.add_argument("--quality", choices=("low", "medium", "high", "epic"), help="Shipping only")
    opts = parser.parse_args()
    if opts.quality and not package_demo.is_shipping(opts.package):
        parser.error("--quality requires a Shipping build")
    if opts.adapter is not None and not 0 <= opts.adapter < 2**31:
        parser.error("adapter must be a nonnegative 32-bit signed integer")
    user = package_demo.user_dir()
    folder = user / "Saved/Automation/runs" / uuid4().hex
    output = folder / "device.json"
    print(output, flush=True)
    os.environ.pop("TRUMANWORLD_DEMO_ADMIN_PASSWORD", None)
    report = dict(
        run=folder.name, os=platform.version(), requested_adapter=opts.adapter, ok=False
    )
    try:
        report.update(check(opts.package.resolve(), user, folder, opts.adapter, opts.resolution,
                            opts.expect_gpu, opts.quality or "high"))
        report["ok"] = True
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        subprocess.TimeoutExpired,
    ) as exc:
        report["error"] = str(exc)[:700]
    folder.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
