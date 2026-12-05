"""Local H3 Studio queue backed by the native Tela CLI."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from aiohttp import web

IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
AUDIO = {".wav", ".mp3", ".flac", ".ogg", ".m4a"}
MEDIA = IMAGE | VIDEO | AUDIO
MODELS = {mode: f"minimax-h3-{mode}-nvfp4.safetensors" for mode in ("image", "fl2va", "ref2va")}
BASE_WEIGHTS = {
    "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
    "vae/minimax_h3_video_vae_int8_convrot.safetensors",
    "vae/minimax_h3_audio_vae_fp32.safetensors",
}
TURBO = "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
ASSETS = Path(__file__).resolve().parent / "tela_web"
MAX_UPLOAD = 256 * 1024**2


def identifier(value: str) -> str:
    return str(uuid.UUID(value))


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, data: dict) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def spec(data: dict, media_root: Path) -> dict:
    def number(key, default, low, high):
        value = data.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer in {low}–{high}")
        return value

    def asset(value, extensions):
        if not isinstance(value, str):
            raise ValueError("Invalid media ID")
        suffix = Path(value).suffix
        if suffix not in extensions or value != identifier(Path(value).stem) + suffix:
            raise ValueError("Invalid media ID or file type")
        if not (media_root / value).is_file():
            raise ValueError(f"Uploaded media not found: {value}")
        return value

    prompt = data.get("prompt")
    negative = data.get("negative", "")
    if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= 30000:
        raise ValueError("Prompt must contain 1–30000 characters")
    if not isinstance(negative, str) or len(negative) > 30000:
        raise ValueError("Negative prompt may contain up to 30000 characters")
    mode = data.get("mode", "fl2va")
    if mode not in MODELS:
        raise ValueError("Select image, fl2va or ref2va")
    width, height = number("width", 512, 128, 4096), number("height", 288, 128, 4096)
    if width % 32 or height % 32 or width * height > (16_900_000 if mode == "image" else 1_100_000):
        raise ValueError("Dimensions must be multiples of 32 and fit the selected model's canvas")
    frames = number("frames", 1 if mode == "image" else 56, 1, 362)
    if (mode == "image" and frames != 1) or (mode != "image" and (frames < 5 or frames % 17 != 5)):
        raise ValueError("Images use one frame. Video frame counts follow 17k+5.")
    references = data.get("refs", [])
    if not isinstance(references, list) or len(references) > 11:
        raise ValueError("Supply up to nine images, one guide video and one audio file")
    refs = []
    for item in references:
        if not isinstance(item, dict):
            raise ValueError("Each reference needs a media ID and optional size")
        name = asset(item.get("id"), IMAGE if mode == "image" else MEDIA)
        suffix = Path(name).suffix
        size = item.get("size", "")
        if not isinstance(size, str) or (size and (suffix in AUDIO or not re.fullmatch(r"(?:0\.[0-9]{1,4}|1(?:\.0{1,4})?)mp", size) or float(size[:-2]) <= 0)):
            raise ValueError("Reference size must be a positive value up to 1mp")
        if not size and suffix in IMAGE:
            size = "0.23mp"
        refs.append({"id": name, "size": size})
    suffixes = [Path(item["id"]).suffix for item in refs]
    if any(sum(s in group for s in suffixes) > limit for group, limit in ((IMAGE, 9), (VIDEO, 1), (AUDIO, 1))):
        raise ValueError("Supply up to nine images, one guide video and one audio file")
    if (mode == "fl2va" and refs) or (mode == "ref2va" and not refs):
        raise ValueError("Use the reference mode for references")
    anchors = {side: asset(data[side], IMAGE) for side in ("first_frame", "last_frame") if data.get(side)}
    if anchors and mode != "fl2va":
        raise ValueError("Keyframes require FL2VA")
    audio = data.get("audio", "none" if mode == "image" else "generate")
    if audio not in ("generate", "none", "forced") or (mode == "image" and audio != "none"):
        raise ValueError("Select a valid audio mode")
    if audio == "forced" and not any(s in VIDEO for s in suffixes):
        raise ValueError("Forced audio needs a guide video. A separate audio file can override its soundtrack.")
    profile = data.get("profile", {"image": "pdd", "fl2va": "turbo", "ref2va": "base"}[mode])
    if profile not in {"image": {"pdd"}, "fl2va": {"turbo", "base"}, "ref2va": {"base"}}[mode]:
        raise ValueError("Profile unavailable for this mode")
    steps = number("steps", {"pdd": 0, "turbo": 8, "base": 25}[profile], 0, 50)
    if (profile == "pdd" and steps != 0) or (profile == "turbo" and steps != 8) or (profile == "base" and steps < 4):
        raise ValueError("Use native image steps, 8 Turbo steps, or 4–50 base steps")
    cfg = data.get("cfg", 1)
    if type(cfg) not in (int, float) or not math.isfinite(cfg) or not 1 <= cfg <= 8 or (profile != "base" and cfg != 1):
        raise ValueError("Guidance must be 1 in Image/Turbo and 1–8 in Base")
    return dict(mode=mode, prompt=prompt, negative=negative, width=width, height=height, frames=frames,
                seed=number("seed", 0, -1, 2**53 - 1), steps=steps, cfg=cfg, audio=audio, refs=refs,
                profile=profile, crf=number("crf", 16, 0, 51), **anchors)


class Studio:
    def __init__(self, exe: Path, models: Path, data: Path, vram: str):
        self.exe, self.models, self.data, self.vram = exe.resolve(), models.resolve(), data.resolve(), vram
        self.media, self.jobs = self.data / "media", self.data / "jobs"
        for directory in (self.media, self.jobs, self.data / "cache"):
            directory.mkdir(parents=True, exist_ok=True)
        self.queue = asyncio.Queue()
        self.process = None

    def status(self):
        missing = sorted(p for p in BASE_WEIGHTS if not (self.models / p).is_file())
        if not self.exe.is_file():
            missing.append("tela executable")
        modes = {mode: (self.models / "diffusion_models" / filename).is_file() for mode, filename in MODELS.items()}
        modes["image"] = modes["image"] and any(
            (self.models / "vae" / name).is_file() for name in
            ("ostris_h3_image_vae_fp16.safetensors", "minimax_h3_image_vae_fp16.safetensors"))
        return {"backend": "tela", "ready": not missing and all(modes.values()), "modes": modes,
                "missing": missing, "vram": self.vram}

    def result(self, directory, job):
        return {**job, "url": f"/api/jobs/{directory.name}/output"} if job["status"] == "success" else job

    async def lifecycle(self, _app):
        for record in sorted(self.jobs.glob("*/job.json"), key=lambda p: p.stat().st_mtime):
            job = read(record)
            if job["status"] == "running":
                save(record, {**job, "status": "failed", "error": "Studio stopped during rendering"})
            elif job["status"] == "queued":
                self.queue.put_nowait(record.parent)
        worker = asyncio.create_task(self.consume())
        try:
            yield
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    async def consume(self):
        while True:
            directory = await self.queue.get()
            record = directory / "job.json"
            job = read(record)
            save(record, {**job, "status": "running"})
            try:
                result = await self.render(directory, job["request"])
                save(record, {**job, "status": "success", "result": result})
            except Exception as exc:
                save(record, {**job, "status": "failed", "error": str(exc)})
            finally:
                self.queue.task_done()

    async def render(self, directory: Path, params: dict) -> dict:
        mode = params["mode"]
        still = mode == "image"
        target = "output.png" if still else "output.mp4"
        (directory / "prompt.txt").write_text(params["prompt"], encoding="utf-8")
        args = ["render", "--models", str(self.models), "--checkpoint", MODELS[mode],
                "--quant", "dit=nvfp4", "--preview", "off", "--vram-budget", self.vram,
                "--size", f"{params['width']}x{params['height']}", "--frames", str(params["frames"]),
                "--prompt", "@prompt.txt", "--seed", str(params["seed"]), "--lora", "none", "-o", target]
        if not still:
            args += ["--audio", params["audio"], "--crf", str(params["crf"]),
                     "--sampler", "euler", "--shift", "12/3", "--steps", str(params["steps"]),
                     "--cfg", str(params["cfg"])]
            if params["profile"] == "turbo":
                args += ["--lora", TURBO + ":1.0:branch"]
        if params["negative"]:
            (directory / "negative.txt").write_text(params["negative"], encoding="utf-8")
            args += ["--prompt-neg", "@negative.txt"]
        for side in ("first_frame", "last_frame"):
            if side in params:
                args += ["--" + side.replace("_", "-"), str(self.media / params[side])]
        for item in params["refs"]:
            args += ["--ref", str(self.media / item["id"]) + (":" + item["size"] if item["size"] else "")]
        env = {**os.environ, "TELA_CACHE": str(self.data / "cache"), "TELA_OUTPUT_DIR": str(directory),
               "TEMP": str(self.data / "cache"), "TMP": str(self.data / "cache")}
        (directory / "command.json").write_text(json.dumps(args, ensure_ascii=False, indent=2), encoding="utf-8")
        with (directory / "render.log").open("wb") as log:
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            self.process = await asyncio.create_subprocess_exec(str(self.exe), *args, cwd=directory,
                                                                env=env, stdout=log, stderr=log, creationflags=flags)
            try:
                code = await self.process.wait()
            except asyncio.CancelledError:
                if self.process.returncode is None:
                    self.process.kill()
                    await self.process.wait()
                raise
            finally:
                self.process = None
        output = directory / target
        if code or not output.is_file() or not output.stat().st_size:
            with (directory / "render.log").open("rb") as log:
                log.seek(max(0, os.fstat(log.fileno()).st_size - 3500))
                detail = log.read().decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Tela exited with code {code}. {detail}")
        return {"file": target, "bytes": output.stat().st_size}


def make_app(studio: Studio, port: int) -> web.Application:
    @web.middleware
    async def local_only(request, handler):
        allowed = {f"http://{name}:{port}" for name in ("127.0.0.1", "localhost")}
        if f"http://{request.host}" not in allowed or (request.headers.get("Origin") and request.headers["Origin"] not in allowed):
            raise web.HTTPForbidden()
        return await handler(request)

    app = web.Application(middlewares=[local_only], client_max_size=128 * 1024)
    app.cleanup_ctx.append(studio.lifecycle)
    routes = web.RouteTableDef()

    @routes.get("/")
    @routes.get("/h3_easy/app")
    async def index(_request):
        return web.FileResponse(ASSETS / "index.html")

    @routes.get("/health")
    async def health(_request):
        return web.json_response(studio.status())

    @routes.post("/api/media")
    async def upload(request):
        suffix = Path(request.query.get("filename", "")).suffix.lower()
        if suffix not in MEDIA or request.content_type != "application/octet-stream":
            raise web.HTTPBadRequest(text="Unsupported media file or content type")
        name = str(uuid.uuid4()) + suffix
        path = studio.media / name
        size = 0
        try:
            with path.open("xb") as stream:
                async for chunk in request.content.iter_chunked(256 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=size)
                    stream.write(chunk)
            if not size:
                raise web.HTTPBadRequest(text="Empty media file")
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return web.json_response({"id": name}, status=201)

    @routes.post("/api/jobs")
    async def submit(request):
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            job_id = identifier(data.get("id") or str(uuid.uuid4()))
            params = spec(data, studio.media)
        except (TypeError, ValueError, AttributeError) as exc:
            raise web.HTTPBadRequest(text=str(exc))
        directory = studio.jobs / job_id
        record = directory / "job.json"
        if record.exists():
            prior = read(record)
            if prior["request"] != params:
                raise web.HTTPConflict(text="Job ID already belongs to a different request")
            return web.json_response(studio.result(directory, prior))
        health = studio.status()
        if health["missing"] or not health["modes"][params["mode"]] or (
                params["profile"] == "turbo" and not (studio.models / "loras" / TURBO).is_file()):
            raise web.HTTPServiceUnavailable(text="Tela weights for this mode are not ready. Check /health.")
        directory.mkdir(exist_ok=True)
        job = {"id": job_id, "status": "queued", "request": params}
        save(record, job)
        studio.queue.put_nowait(directory)
        return web.json_response(job, status=202)

    @routes.get("/api/jobs")
    async def jobs(_request):
        latest = sorted(studio.jobs.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:60]
        return web.json_response([studio.result(p.parent, read(p)) for p in latest])

    def locate(request):
        try:
            directory = studio.jobs / identifier(request.match_info["id"])
        except ValueError:
            raise web.HTTPNotFound()
        record = directory / "job.json"
        if not record.exists():
            raise web.HTTPNotFound()
        return directory, read(record)

    @routes.get("/api/jobs/{id}")
    async def job(request):
        return web.json_response(studio.result(*locate(request)))

    @routes.get("/api/jobs/{id}/output")
    async def output(request):
        directory, job = locate(request)
        if job["status"] != "success":
            raise web.HTTPNotFound()
        return web.FileResponse(directory / job["result"]["file"])

    app.add_routes(routes)
    app.router.add_static("/static", ASSETS)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--vram", default="12gb")
    parser.add_argument("--port", type=int, default=8188)
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    web.run_app(make_app(Studio(args.exe, args.models, args.data, args.vram), args.port),
                host="127.0.0.1", port=args.port)
