from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path


TARGET = Path(os.environ.get("H3_COMFYUI_ROOT", r"F:\ai\video\comfyui\ComfyUI_windows_portable\ComfyUI")) / "models" / "upscale_models"
MODELS = {
    "RealESRGAN_x2plus.pth": (
        "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth",
        67_061_725,
        "49fafd45f8fd7aa8d31ab2a22d14d91b536c34494a5cfe31eb5d89c2fa266abb",
    ),
    "RealESRGAN_x4plus.pth": (
        "https://huggingface.co/amd/realesrgan-x4plus/resolve/main/RealESRGAN_x4plus.pth?download=true",
        67_040_989,
        "4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1",
    ),
    "realesr-animevideov3.pth": (
        "https://huggingface.co/leonelhs/realesrgan/resolve/main/realesr-animevideov3.pth?download=true",
        2_504_012,
        "b8a8376811077954d82ca3fcf476f1ac3da3e8a68a4f4d71363008000a18b75d",
    ),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, (url, expected_size, expected_hash) in MODELS.items():
        destination = TARGET / name
        partial = destination.with_suffix(destination.suffix + ".part")
        if destination.is_file() and destination.stat().st_size == expected_size:
            actual_hash = sha256(destination)
            if actual_hash == expected_hash:
                print(f"MODEL_OK {name} bytes={expected_size} sha256={actual_hash}")
                continue
        # A killed/concurrent curl can leave a resumed file longer than the
        # published artifact. It is never safe to append to that file.
        if partial.is_file() and partial.stat().st_size >= expected_size:
            partial.unlink()
        command = [
            "curl.exe", "-L", "--fail", "--retry", "20", "--retry-all-errors", "--retry-delay", "2",
            "--continue-at", "-", "--output", str(partial), url,
        ]
        subprocess.run(command, check=True)
        actual_size = partial.stat().st_size
        if actual_size != expected_size:
            raise RuntimeError(f"{name}: expected {expected_size} bytes, got {actual_size}")
        actual_hash = sha256(partial)
        if actual_hash != expected_hash:
            raise RuntimeError(f"{name}: SHA-256 mismatch: {actual_hash}")
        os.replace(partial, destination)
        print(f"MODEL_OK {name} bytes={actual_size} sha256={actual_hash}")


if __name__ == "__main__":
    main()
