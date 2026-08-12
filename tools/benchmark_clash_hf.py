from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path


PIPE = Path(r"\\.\pipe\verge-mihomo")
CONFIG = Path(
    r"C:\Users\Administrator\AppData\Roaming\io.github.clash-verge-rev.clash-verge-rev\clash-verge.yaml"
)
GROUP = "🔰 手动选择"
HF_PROBE_URL = (
    "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/"
    "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors?download=true"
)


def secret() -> str:
    match = re.search(r"(?m)^secret:\s*['\"]?([^'\"\r\n]*)", CONFIG.read_text(encoding="utf-8"))
    return match.group(1).strip() if match else ""


def dechunk(data: bytes) -> bytes:
    result = bytearray()
    position = 0
    while position < len(data):
        line_end = data.index(b"\r\n", position)
        size = int(data[position:line_end].split(b";", 1)[0], 16)
        position = line_end + 2
        if size == 0:
            break
        result.extend(data[position : position + size])
        position += size + 2
    return bytes(result)


def pipe_request(method: str, path: str, payload: dict | None = None) -> dict:
    body = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = [
        f"{method} {path} HTTP/1.1",
        "Host: localhost",
        f"Authorization: Bearer {secret()}",
        "Connection: close",
    ]
    if body:
        headers.extend(("Content-Type: application/json", f"Content-Length: {len(body)}"))
    request = ("\r\n".join(headers) + "\r\n\r\n").encode("utf-8") + body
    with PIPE.open("r+b", buffering=0) as stream:
        stream.write(request)
        response = bytearray()
        while chunk := stream.read(65536):
            response.extend(chunk)
    raw_headers, raw_body = bytes(response).split(b"\r\n\r\n", 1)
    status = int(raw_headers.split(b" ", 2)[1])
    if b"transfer-encoding: chunked" in raw_headers.lower():
        raw_body = dechunk(raw_body)
    if status < 200 or status >= 300:
        raise RuntimeError(f"Mihomo API returned HTTP {status}: {raw_body[:500]!r}")
    return json.loads(raw_body) if raw_body.strip() else {}


def proxy_delay(name: str, target: str, timeout_ms: int) -> tuple[str, int | None, str | None]:
    path = "/proxies/{}/delay?url={}&timeout={}".format(
        urllib.parse.quote(name, safe=""), urllib.parse.quote(target, safe=""), timeout_ms
    )
    try:
        result = pipe_request("GET", path)
        return name, int(result["delay"]), None
    except Exception as exc:
        return name, None, f"{type(exc).__name__}: {exc}"


def select(group: str, name: str) -> None:
    pipe_request("PUT", "/proxies/" + urllib.parse.quote(group, safe=""), {"name": name})


def throughput_probe(node: str, group: str, original: str, probe_bytes: int, max_time: int) -> dict:
    probe = Path(r"F:\ai\video\temp") / f"h3_proxy_probe_{int(time.time() * 1000)}.bin"
    start = 5_000_000_000
    end = start + probe_bytes - 1
    result: dict = {"node": node, "bytes": 0, "seconds": None, "MiB_s": 0.0, "http": None}
    try:
        select(group, node)
        time.sleep(0.7)
        command = [
            "curl.exe",
            "-sS",
            "-L",
            "-f",
            "--range",
            f"{start}-{end}",
            "--max-filesize",
            str(probe_bytes + 1024),
            "--connect-timeout",
            "10",
            "--max-time",
            str(max_time),
            "-o",
            str(probe),
            "-w",
            "%{http_code} %{size_download} %{time_total} %{speed_download}",
            HF_PROBE_URL,
        ]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=max_time + 10)
        fields = completed.stdout.strip().split()
        if len(fields) == 4:
            result["http"] = int(fields[0])
            result["bytes"] = int(float(fields[1]))
            result["seconds"] = round(float(fields[2]), 3)
            result["MiB_s"] = round(float(fields[3]) / 1024**2, 3)
        if completed.returncode != 0:
            result["error"] = completed.stderr.strip()[-300:]
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            select(group, original)
        finally:
            probe.unlink(missing_ok=True)
    return result


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Benchmark Hugging Face routes without leaving Clash changed")
    parser.add_argument("--latency-only", action="store_true")
    parser.add_argument("--top", type=int, default=8)
    parser.add_argument("--probe-mib", type=int, default=4)
    args = parser.parse_args()

    proxies = pipe_request("GET", "/proxies")["proxies"]
    group = proxies[GROUP]
    original = group["now"]
    candidates = [
        name
        for name in group["all"]
        if re.search(r"^(香港|台湾|日本|新加坡)", name)
        and not re.search(r"限速5M|机上Wifi", name)
    ]
    latency_target = "https://huggingface.co/favicon.ico"
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        latency = list(pool.map(lambda name: proxy_delay(name, latency_target, 8000), candidates))
    good = sorted((item for item in latency if item[1] is not None), key=lambda item: item[1])
    print(json.dumps({"original": original, "fastest_latency": good[:30]}, ensure_ascii=False), flush=True)
    if args.latency_only:
        return 0

    fastest = [name for name, _, _ in good[:5]]
    preferred = [name for name, _, _ in good if re.search(r"高带宽|IPLC|BGP", name)]
    tomorin = [name for name, _, _ in good if "Tomorin" in name and name != original]
    taiwan = [name for name, _, _ in good if name.startswith("台湾") and "高带宽" in name]
    test_nodes: list[str] = []
    for name in [original, *fastest, *taiwan[:2], *tomorin[:1], *preferred, *(name for name, _, _ in good)]:
        if name not in test_nodes:
            test_nodes.append(name)
        if len(test_nodes) >= args.top:
            break

    results = []
    try:
        for node in test_nodes:
            result = throughput_probe(node, GROUP, original, args.probe_mib * 1024**2, 45)
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        select(GROUP, original)
    print(json.dumps({"restored": original, "throughput": results}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
