"""Exercise a Win64 release on the selected D3D12 device and save device.json."""

import argparse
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


def check(root, user, folder, adapter):
    version = client.version(client.verify(root))
    result = bench.measure(root, user, folder, "Island", adapter=adapter)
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
        if stream.read(24)[16:] != struct.pack(">II", 1920, 1080):
            raise ValueError("Expected 1920x1080 capture")
    return dict(
        version=version,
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
    opts = parser.parse_args()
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
        report.update(check(opts.package.resolve(), user, folder, opts.adapter))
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
