from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from huggingface_hub import hf_hub_download
from modelscope.hub.file_download import model_file_download


REPO = "Comfy-Org/Wan_2.2_ComfyUI_Repackaged"
BASE = Path(r"F:\ai\video\models")
LOG_DIR = Path(r"F:\ai\video\logs")
TMP_DIR = BASE / "_hf_downloads_wan22_14b"
MS_TMP_DIR = BASE / "_modelscope_wan22_14b"

ITEMS = [
    {
        "label": "low-noise fp16",
        "filename": "split_files/diffusion_models/wan2.2_i2v_low_noise_14B_fp16.safetensors",
        "dest": BASE / "diffusion_models" / "wan2.2_i2v_low_noise_14B_fp16.safetensors",
        "expected": 28_577_914_792,
    },
]


def log(message: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = f"{datetime.now().isoformat(timespec='seconds')} {message}"
    print(line, flush=True)
    with (LOG_DIR / "wan22_14b_download.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def curl_resume(filename: str, dest: Path, expected: int, token: str) -> bool:
    part = dest.with_suffix(dest.suffix + ".part")
    part.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/{REPO}/resolve/main/{filename}"
    before = file_size(part)
    log(f"curl resume start part={before / 1024**3:.3f} GiB dest={dest.name}")
    cmd = [
        "curl.exe",
        "-L",
        "--fail",
        "--continue-at",
        "-",
        "--retry",
        "20",
        "--retry-delay",
        "20",
        "--retry-all-errors",
        "--connect-timeout",
        "60",
        "--speed-limit",
        "1024",
        "--speed-time",
        "600",
        "-H",
        "Authorization: Bearer " + token,
        "-o",
        str(part),
        url,
    ]
    proc = subprocess.run(cmd, text=True)
    after = file_size(part)
    log(
        "curl resume exit "
        f"code={proc.returncode} part={after / 1024**3:.3f} GiB "
        f"delta={(after - before) / 1024**2:.1f} MiB"
    )
    if after == expected:
        if dest.exists():
            dest.unlink()
        part.replace(dest)
        log(f"curl completed and moved {dest} size={file_size(dest) / 1024**3:.3f} GiB")
        return True
    return False


def hf_download(filename: str, dest: Path, expected: int, token: str) -> bool:
    before = time.monotonic()
    log(f"hf_hub_download start {filename}")
    path = Path(
        hf_hub_download(
            repo_id=REPO,
            filename=filename,
            local_dir=TMP_DIR,
            token=token,
            resume_download=True,
        )
    )
    elapsed = time.monotonic() - before
    got = file_size(path)
    log(f"hf_hub_download returned {path} size={got / 1024**3:.3f} GiB elapsed={elapsed / 60:.1f} min")
    if got != expected:
        log(f"hf_hub_download size mismatch got={got} expected={expected}")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    shutil.move(str(path), str(dest))
    log(f"hf_hub_download moved {dest} size={file_size(dest) / 1024**3:.3f} GiB")
    return True


def modelscope_download(filename: str, dest: Path, expected: int) -> bool:
    before = time.monotonic()
    log(f"modelscope download start {filename}")
    path = Path(
        model_file_download(
            model_id=REPO,
            file_path=filename,
            local_dir=str(MS_TMP_DIR),
        )
    )
    elapsed = time.monotonic() - before
    got = file_size(path)
    log(f"modelscope returned {path} size={got / 1024**3:.3f} GiB elapsed={elapsed / 60:.1f} min")
    if got != expected:
        log(f"modelscope size mismatch got={got} expected={expected}")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    shutil.move(str(path), str(dest))
    log(f"modelscope moved {dest} size={file_size(dest) / 1024**3:.3f} GiB")
    return True


def main() -> int:
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_HUB_TOKEN")
    if not token:
        log("ERROR HF_TOKEN is missing")
        return 2

    log("wan22 14b overnight downloader started")
    for item in ITEMS:
        label = item["label"]
        filename = item["filename"]
        dest = item["dest"]
        expected = item["expected"]
        if file_size(dest) == expected:
            log(f"SKIP complete {label}: {dest}")
            continue

        deadline = time.monotonic() + 14 * 60 * 60
        attempt = 0
        while time.monotonic() < deadline:
            attempt += 1
            log(f"attempt {attempt} for {label}")
            try:
                if modelscope_download(filename, dest, expected):
                    break
                if curl_resume(filename, dest, expected, token):
                    break
                if attempt % 6 == 0:
                    log("periodic hf_hub_download fallback")
                    if hf_download(filename, dest, expected, token):
                        break
            except Exception as exc:
                log(f"attempt {attempt} error: {type(exc).__name__}: {exc}")
            if file_size(dest) == expected:
                break
            log("sleeping 120s before retry")
            time.sleep(120)

        if file_size(dest) != expected:
            log(f"INCOMPLETE {label}: dest={file_size(dest)} expected={expected}")
            return 1

    log("wan22 14b overnight downloader finished successfully")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
