from __future__ import annotations

import concurrent.futures
import hashlib
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path


REPO = "Comfy-Org/MiniMax-H3"
COMFY = Path(os.environ.get("H3_COMFYUI_ROOT", r"F:\ai\video\comfyui\ComfyUI_windows_portable\ComfyUI"))
LOG = Path(os.environ.get("H3_DOWNLOAD_LOG", str(COMFY / "minimax_h3_download.log")))

FILES = (
    (
        "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        20_970_379_616,
        "e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a",
    ),
    (
        "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        15_687_142_551,
        "35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6",
    ),
    (
        "vae/minimax_h3_video_vae_fp16.safetensors",
        5_207_808_496,
        "7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522",
    ),
    (
        "vae/minimax_h3_audio_vae_fp32.safetensors",
        605_254_808,
        "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48",
    ),
    (
        "diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        20_970_379_616,
        "9255f52b6677845ad238f20dfaafa94727053694127ab7f255c048f0f9365779",
    ),
)

_log_lock = threading.Lock()


def log(message: str) -> None:
    line = f"{datetime.now().isoformat(timespec='seconds')} {message}"
    with _log_lock:
        print(line, flush=True)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(16 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def valid(path: Path, expected_size: int, expected_sha256: str) -> bool:
    if not path.is_file() or path.stat().st_size != expected_size:
        return False
    log(f"HASH start {path.name}")
    actual = sha256(path)
    if actual == expected_sha256:
        log(f"HASH ok {path.name} sha256={actual}")
        return True
    bad = path.with_name(path.name + ".bad-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    path.replace(bad)
    log(f"HASH mismatch {path.name}; preserved as {bad.name}; got={actual}")
    return False


def download(repo_path: str, expected_size: int, expected_sha256: str) -> str:
    destination = COMFY / "models" / Path(repo_path)
    partial = destination.with_name(destination.name + ".part")
    destination.parent.mkdir(parents=True, exist_ok=True)

    if valid(destination, expected_size, expected_sha256):
        return f"SKIP verified {destination}"
    if partial.exists() and partial.stat().st_size > expected_size:
        bad = partial.with_name(partial.name + ".oversize-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        partial.replace(bad)
        log(f"PARTIAL oversize preserved as {bad}")

    url = f"https://huggingface.co/{REPO}/resolve/main/{repo_path}?download=true"
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_HUB_TOKEN")
    for attempt in range(1, 31):
        have = partial.stat().st_size if partial.exists() else 0
        log(
            f"GET attempt={attempt} file={destination.name} "
            f"have={have / 1024**3:.3f}GiB expected={expected_size / 1024**3:.3f}GiB"
        )
        command = [
            "curl.exe",
            "-L",
            "--fail",
            "--continue-at",
            "-",
            "--retry",
            "12",
            "--retry-delay",
            "5",
            "--retry-all-errors",
            "--connect-timeout",
            "30",
            "--speed-limit",
            "1024",
            "--speed-time",
            "300",
            *(["--config", "-"] if token else []),
            "-o",
            str(partial),
            url,
        ]
        config = f'header = "Authorization: Bearer {token}"\n' if token else None
        result = subprocess.run(command, input=config, text=True)
        have = partial.stat().st_size if partial.exists() else 0
        log(f"GET exit={result.returncode} file={destination.name} bytes={have}")
        if have == expected_size:
            partial.replace(destination)
            if valid(destination, expected_size, expected_sha256):
                return f"DONE {destination}"
        elif have > expected_size:
            bad = partial.with_name(partial.name + ".oversize-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
            partial.replace(bad)
            log(f"PARTIAL oversize preserved as {bad}")
        time.sleep(min(60, attempt * 5))
    raise RuntimeError(f"download did not complete: {repo_path}")


def main() -> int:
    total = sum(item[1] for item in FILES)
    log(f"MiniMax H3 download started: {total / 1024**3:.3f} GiB to {COMFY / 'models'}")
    failures: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(FILES)) as pool:
        futures = [pool.submit(download, *item) for item in FILES]
        for future in concurrent.futures.as_completed(futures):
            try:
                log(future.result())
            except Exception as exc:
                failures.append(f"{type(exc).__name__}: {exc}")
                log(f"ERROR {failures[-1]}")
    if failures:
        log("MiniMax H3 download FAILED: " + " | ".join(failures))
        return 1
    log("MiniMax H3 download completed and SHA256 verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
