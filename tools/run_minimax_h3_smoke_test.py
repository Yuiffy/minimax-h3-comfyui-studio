from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


DEFAULT_WORKFLOW = Path(__file__).resolve().parent.parent / "workflows" / "minimax_h3_t2v_smoke_api.json"
DEFAULT_OUTPUT = Path(r"F:\ai\video\outputs")


def request_json(url: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def output_paths(history: dict, output_root: Path) -> list[Path]:
    paths: list[Path] = []
    for node_output in history.get("outputs", {}).values():
        for kind in ("videos", "images", "audio"):
            for item in node_output.get(kind, []):
                if item.get("type") != "output" or not item.get("filename"):
                    continue
                paths.append(output_root / item.get("subfolder", "") / item["filename"])
    return paths


def verify_media(path: Path) -> None:
    import av

    with av.open(str(path)) as container:
        video_streams = list(container.streams.video)
        audio_streams = list(container.streams.audio)
        if not video_streams:
            raise RuntimeError(f"no video stream in {path}")
        if not audio_streams:
            raise RuntimeError(f"no audio stream in {path}")
        print(
            "MEDIA_OK",
            path,
            f"video={video_streams[0].codec_context.name}",
            f"audio={audio_streams[0].codec_context.name}",
            f"duration={float(container.duration or 0) / 1_000_000:.3f}s",
            flush=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Queue and verify the local MiniMax H3 ComfyUI smoke test")
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--workflow", type=Path, default=DEFAULT_WORKFLOW)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--timeout", type=int, default=7200)
    args = parser.parse_args()

    workflow = json.loads(args.workflow.read_text(encoding="utf-8"))
    client_id = str(uuid.uuid4())
    try:
        queued = request_json(args.server.rstrip("/") + "/prompt", {"prompt": workflow, "client_id": client_id})
    except urllib.error.HTTPError as exc:
        print(exc.read().decode("utf-8", errors="replace"), file=sys.stderr)
        raise

    prompt_id = queued["prompt_id"]
    print(f"QUEUED prompt_id={prompt_id}", flush=True)
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        history_response = request_json(args.server.rstrip("/") + "/history/" + prompt_id)
        history = history_response.get(prompt_id)
        if history is None:
            time.sleep(5)
            continue
        status = history.get("status", {})
        if status.get("completed"):
            paths = output_paths(history, args.output_root)
            if not paths:
                raise RuntimeError("ComfyUI completed without an output file")
            for path in paths:
                if not path.is_file() or path.stat().st_size == 0:
                    raise RuntimeError(f"missing or empty output: {path}")
                if path.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}:
                    verify_media(path)
            print("SMOKE_TEST_OK", flush=True)
            return 0
        messages = status.get("messages", [])
        for message in messages:
            if isinstance(message, list) and message and message[0] == "execution_error":
                raise RuntimeError(json.dumps(message[1], ensure_ascii=False))
        time.sleep(5)
    raise TimeoutError(f"prompt {prompt_id} did not finish within {args.timeout}s")


if __name__ == "__main__":
    raise SystemExit(main())
