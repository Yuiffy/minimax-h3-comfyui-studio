from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import statistics
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import av
import execution
import folder_paths
import nodes
from aiohttp import web

from .h3_images import IMAGE_EXTENSIONS, save_uploaded_image


COOKIE_NAME = "h3_easy_session"
SESSION_SECONDS = 12 * 60 * 60
PASSWORD_ITERATIONS = 310_000
AUTH_ROOT = Path(os.environ.get("H3_AUTH_DIRECTORY", str(Path(__file__).resolve().parents[2] / "secrets")))
DB_PATH = AUTH_ROOT / "h3_easy_auth.sqlite3"
INITIAL_ADMIN_PASSWORD_PATH = AUTH_ROOT / "h3_easy_admin_initial_password.txt"
ALLOWED_NODE_TYPES = {
    "UNETLoader",
    "CLIPLoader",
    "VAELoader",
    "LoadImage",
    "H3EasyReferenceMedia",
    "H3OpenAICompatiblePromptOptimizer",
    "H3EasyReferenceToVideo",
    "MiniMaxH3ImageToVideo",
    "RandomNoise",
    "BasicGuider",
    "KSamplerSelect",
    "BasicScheduler",
    "SamplerCustomAdvanced",
    "VAEDecode",
    "VAEDecodeAudio",
    "CreateVideo",
    "SaveVideo",
}
ALLOWED_MODELS = {
    "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "minimax_h3_video_vae_fp16.safetensors",
    "minimax_h3_audio_vae_fp32.safetensors",
}
MAX_JOB_DIMENSION = 1344
MAX_JOB_PIXELS = 1_100_000
MAX_JOB_LENGTH = 736  # About 30 seconds on H3's 17k+5 frame grid.
MAX_JOB_STEPS = 16
MAX_SAFE_GENERATION_WORK = 2_100_000_000
FALLBACK_JOB_MS = 180_000
MISSING_JOB_GRACE_MS = 2 * 60 * 1000
UPSCALE_MODELS = {
    "general_2x": "RealESRGAN_x2plus.pth",
    "general_4x": "RealESRGAN_x4plus.pth",
    "anime_4x": "realesr-animevideov3.pth",
}
STANDARD_OUTPUT_SIZES = {
    "1080p": {
        "16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080),
        "4:3": (1440, 1080), "3:4": (1080, 1440),
    },
    "1440p": {
        "16:9": (2560, 1440), "9:16": (1440, 2560), "1:1": (1440, 1440),
        "4:3": (1920, 1440), "3:4": (1440, 1920),
    },
    "4k": {
        "16:9": (3840, 2160), "9:16": (2160, 3840), "1:1": (2160, 2160),
        "4:3": (2880, 2160), "3:4": (2160, 2880),
    },
}
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
PUBLIC_PATHS = {
    "/h3_easy/app",
    "/h3_easy/app/",
    "/h3_easy/api/session",
    "/h3_easy/api/login",
    "/h3_easy/api/register",
}
PUBLIC_PREFIXES = ("/extensions/ComfyUI-H3-Easy/app/",)
_db_lock = threading.RLock()
_login_attempts: dict[str, list[float]] = {}
_register_attempts: dict[str, list[float]] = {}
_optimize_attempts: dict[str, list[float]] = {}
_optimization_tasks: dict[str, asyncio.Task] = {}
_optimization_lock: asyncio.Lock | None = None
_registered = False


def _now_ms() -> int:
    return int(time.time() * 1000)


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def _password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)


def _new_password() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%"
    return "".join(secrets.choice(alphabet) for _ in range(20))


def _initialize_database() -> None:
    AUTH_ROOT.mkdir(parents=True, exist_ok=True)
    with _db_lock, _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                password_hash BLOB NOT NULL,
                password_salt BLOB NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'user')),
                active INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_token TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                last_seen INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS media (
                stored_name TEXT PRIMARY KEY,
                owner_user_id INTEGER NOT NULL REFERENCES users(id),
                original_name TEXT NOT NULL,
                kind TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS jobs (
                prompt_id TEXT PRIMARY KEY,
                owner_user_id INTEGER NOT NULL REFERENCES users(id),
                created_at INTEGER NOT NULL,
                job_json TEXT NOT NULL,
                status TEXT NOT NULL,
                result_json TEXT,
                submission_json TEXT,
                updated_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS jobs_owner_created_idx ON jobs(owner_user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS sessions_expires_idx ON sessions(expires_at);
            """
        )
        job_columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(jobs)")}
        for column, definition in (
            ("started_at", "started_at INTEGER"),
            ("finished_at", "finished_at INTEGER"),
            ("cancel_requested_at", "cancel_requested_at INTEGER"),
            ("submission_json", "submission_json TEXT"),
        ):
            if column not in job_columns:
                connection.execute(f"ALTER TABLE jobs ADD COLUMN {definition}")
        connection.execute("CREATE INDEX IF NOT EXISTS jobs_status_created_idx ON jobs(status, created_at DESC)")
        connection.execute("PRAGMA optimize")
        admin = connection.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        if admin is None:
            password = os.environ.get("H3_ADMIN_INITIAL_PASSWORD", "").strip() or _new_password()
            salt = secrets.token_bytes(16)
            connection.execute(
                "INSERT INTO users(username, display_name, password_hash, password_salt, role, active, created_at) VALUES(?,?,?,?,?,?,?)",
                ("admin", "管理员", _password_hash(password, salt), salt, "admin", 1, _now_ms()),
            )
            INITIAL_ADMIN_PASSWORD_PATH.write_text(
                "H3 创作台初始管理员\nusername=admin\npassword=" + password + "\n",
                encoding="utf-8",
            )


def _public_user(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "username": str(row["username"]),
        "display_name": str(row["display_name"]),
        "role": str(row["role"]),
        "active": bool(row["active"]),
    }


def _admin_user() -> dict[str, Any]:
    with _db_lock, _connect() as connection:
        row = connection.execute("SELECT * FROM users WHERE role = 'admin' AND active = 1 ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise RuntimeError("H3 管理员账号不存在")
    return {**_public_user(row), "csrf_token": "loopback", "loopback": True}


def _is_loopback(request: web.Request) -> bool:
    remote = (request.remote or "").split("%", 1)[0]
    host = request.headers.get("Host", "").strip().lower()
    if host.startswith("["):
        hostname = host[1:].split("]", 1)[0]
    else:
        hostname = host.rsplit(":", 1)[0] if ":" in host else host
    return remote in {"127.0.0.1", "::1"} and hostname in {"127.0.0.1", "::1", "localhost"}


def _session_user(request: web.Request) -> dict[str, Any] | None:
    token = request.cookies.get(COOKIE_NAME, "")
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now_ms()
    with _db_lock, _connect() as connection:
        row = connection.execute(
            """
            SELECT u.*, s.csrf_token, s.expires_at
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ? AND u.active = 1
            """,
            (token_hash, now),
        ).fetchone()
        if row is None:
            return None
        connection.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, token_hash))
    return {**_public_user(row), "csrf_token": row["csrf_token"], "loopback": False, "token_hash": token_hash}


def _request_user(request: web.Request) -> dict[str, Any]:
    user = request.get("h3_user")
    if not user:
        raise web.HTTPUnauthorized(text="请先登录 H3 创作台")
    return user


def _require_csrf(request: web.Request, user: dict[str, Any]) -> None:
    if user.get("loopback"):
        return
    provided = request.headers.get("X-H3-CSRF", "")
    if not provided or not hmac.compare_digest(provided, str(user.get("csrf_token", ""))):
        raise web.HTTPForbidden(text="请求校验失败，请刷新页面后重试")


def _require_admin(request: web.Request) -> dict[str, Any]:
    user = _request_user(request)
    if user["role"] != "admin":
        raise web.HTTPForbidden(text="仅管理员可以执行此操作")
    return user


@web.middleware
async def h3_privacy_middleware(request: web.Request, handler):
    path = request.path
    if _is_loopback(request):
        request["h3_user"] = _admin_user()
        return await handler(request)

    user = _session_user(request)
    if user:
        request["h3_user"] = user

    if path in PUBLIC_PATHS or any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES):
        return await handler(request)
    if path.startswith("/h3_easy/api/"):
        if not user:
            return web.json_response({"error": "请先登录"}, status=401)
        return await handler(request)
    if user and user["role"] == "admin":
        return await handler(request)
    if path.startswith("/api/h3_easy/api/"):
        return web.json_response({"error": "请使用 H3 创作台"}, status=403)
    return web.Response(
        status=403,
        text="此 ComfyUI 服务已启用 H3 隐私模式。普通用户请访问 /h3_easy/app；完整节点界面仅管理员可用。",
        content_type="text/plain",
        charset="utf-8",
    )


def _set_session_cookie(response: web.StreamResponse, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=False,
        samesite="Strict",
        path="/",
    )


def _rate_limit(request: web.Request, attempts: dict[str, list[float]], limit: int, message: str) -> None:
    key = request.remote or "unknown"
    now = time.time()
    recent = [stamp for stamp in attempts.get(key, []) if now - stamp < 600]
    if len(recent) >= limit:
        raise web.HTTPTooManyRequests(text=message)
    recent.append(now)
    attempts[key] = recent


def _rate_limit_login(request: web.Request) -> None:
    _rate_limit(request, _login_attempts, 10, "登录尝试过多，请十分钟后再试")


def _rate_limit_register(request: web.Request) -> None:
    _rate_limit(request, _register_attempts, 5, "注册次数过多，请十分钟后再试")


def _rate_limit_optimize(request: web.Request) -> None:
    _rate_limit(request, _optimize_attempts, 30, "Prompt 润色请求过多，请十分钟后再试")


def _authenticate(username: str, password: str) -> dict[str, Any] | None:
    with _db_lock, _connect() as connection:
        row = connection.execute("SELECT * FROM users WHERE username = ? AND active = 1", (username,)).fetchone()
    if row is None:
        _password_hash(password, b"\0" * 16)
        return None
    candidate = _password_hash(password, bytes(row["password_salt"]))
    if not hmac.compare_digest(candidate, bytes(row["password_hash"])):
        return None
    return _public_user(row)


def _create_session(user_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = _now_ms()
    with _db_lock, _connect() as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        connection.execute(
            "INSERT INTO sessions(token_hash, user_id, csrf_token, created_at, expires_at, last_seen) VALUES(?,?,?,?,?,?)",
            (token_hash, user_id, csrf, now, now + SESSION_SECONDS * 1000, now),
        )
    return token, csrf


def _validate_password(password: str) -> None:
    if len(password) < 10 or len(password) > 200:
        raise ValueError("密码长度需为 10–200 个字符")


def _create_user(username: str, display_name: str, password: str, role: str = "user") -> dict[str, Any]:
    username = username.strip()
    display_name = display_name.strip() or username
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError("用户名需为 3–32 位字母、数字、点、下划线或连字符")
    if len(display_name) > 50:
        raise ValueError("显示名称最多 50 个字符")
    _validate_password(password)
    if role not in {"admin", "user"}:
        raise ValueError("角色无效")
    salt = secrets.token_bytes(16)
    with _db_lock, _connect() as connection:
        try:
            cursor = connection.execute(
                "INSERT INTO users(username, display_name, password_hash, password_salt, role, active, created_at) VALUES(?,?,?,?,?,?,?)",
                (username, display_name, _password_hash(password, salt), salt, role, 1, _now_ms()),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("用户名已存在") from exc
        row = connection.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _public_user(row)


def _reset_password(user_id: int, password: str) -> None:
    _validate_password(password)
    salt = secrets.token_bytes(16)
    with _db_lock, _connect() as connection:
        cursor = connection.execute(
            "UPDATE users SET password_hash = ?, password_salt = ? WHERE id = ?",
            (_password_hash(password, salt), salt, user_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("用户不存在")
        connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def _safe_media_path(name: str, output: bool = False) -> Path:
    root = Path(folder_paths.get_output_directory() if output else folder_paths.get_input_directory()).resolve()
    candidate = (root / str(name).replace("\\", "/").lstrip("/")).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise web.HTTPForbidden(text="文件路径无效") from exc
    if not candidate.is_file():
        raise web.HTTPNotFound(text="文件不存在")
    return candidate


def _kind_from_filename(filename: str) -> str | None:
    suffix = Path(filename).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpeg", ".mpg"}:
        return "video"
    if suffix in {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"}:
        return "audio"
    return None


def _media_metadata(path: Path, kind: str) -> dict[str, Any]:
    metadata: dict[str, Any] = {"kind": kind}
    if kind not in {"video", "audio"}:
        return metadata
    with av.open(str(path), mode="r") as container:
        if container.duration is not None:
            metadata["duration"] = round(float(container.duration / av.time_base), 3)
        if kind == "video":
            video_stream = next(iter(container.streams.video), None)
            if video_stream is not None:
                metadata["width"] = int(video_stream.width)
                metadata["height"] = int(video_stream.height)
            metadata["has_audio"] = any(stream.codec_context is not None for stream in container.streams.audio)
    return metadata


def _record_media(stored_name: str, owner_id: int, original_name: str, kind: str) -> None:
    with _db_lock, _connect() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO media(stored_name, owner_user_id, original_name, kind, created_at) VALUES(?,?,?,?,?)",
            (stored_name, owner_id, original_name, kind, _now_ms()),
        )


def _media_owned(name: str, user: dict[str, Any]) -> bool:
    with _db_lock, _connect() as connection:
        row = connection.execute("SELECT owner_user_id FROM media WHERE stored_name = ?", (name,)).fetchone()
    return row is not None and (user["role"] == "admin" or int(row["owner_user_id"]) == int(user["id"]))


def _optimizer_manifest(data: dict[str, Any], user: dict[str, Any]) -> str:
    mode = "first_last" if data.get("mode") == "first_last" else "reference"
    if mode == "first_last":
        frames = data.get("frames") or {}
        first = frames.get("first") if isinstance(frames, dict) else None
        last = frames.get("last") if isinstance(frames, dict) else None
        if not isinstance(first, dict) or not first.get("name") or not _media_owned(str(first["name"]), user):
            raise ValueError("首尾帧模式缺少可访问的首帧")
        if last and (not isinstance(last, dict) or not last.get("name") or not _media_owned(str(last["name"]), user)):
            raise ValueError("尾帧不属于当前用户")
        return "\n".join(
            [
                "MODE: first_last",
                "first_frame: supplied through the dedicated first_frame model input",
                f"last_frame: {'supplied through the dedicated last_frame model input' if last else 'not supplied'}",
                "Do not emit Picture/Video/Audio tags in the optimized prompt.",
            ]
        )

    attachments = data.get("attachments") or []
    if not isinstance(attachments, list) or not 1 <= len(attachments) <= 12:
        raise ValueError("参考素材需为 1–12 个")
    names = [str(item.get("name", "")) for item in attachments if isinstance(item, dict)]
    if len(names) != len(attachments) or any(not name for name in names):
        raise ValueError("参考素材列表无效")
    placeholders = ",".join("?" for _ in names)
    with _db_lock, _connect() as connection:
        rows = {
            str(row["stored_name"]): row
            for row in connection.execute(
                f"SELECT stored_name, owner_user_id, original_name, kind FROM media WHERE stored_name IN ({placeholders})",
                names,
            )
        }
    records: list[dict[str, Any]] = []
    for name in names:
        row = rows.get(name)
        if row is None or (user["role"] != "admin" and int(row["owner_user_id"]) != int(user["id"])):
            raise ValueError("参考素材不属于当前用户")
        records.append(
            {
                "name": name,
                "original_name": Path(str(row["original_name"])).name[:200],
                "kind": str(row["kind"]),
            }
        )
    grouped = {kind: [item for item in records if item["kind"] == kind] for kind in ("image", "video", "audio")}
    if len(grouped["image"]) > 9 or len(grouped["video"]) > 3 or len(grouped["audio"]) > 3:
        raise ValueError("参考素材数量超出限制")
    lines = [f"<Picture {index}> = image file {item['original_name']}" for index, item in enumerate(grouped["image"], 1)]
    audio_index = 0
    for video_index, item in enumerate(grouped["video"], 1):
        metadata = _media_metadata(_safe_media_path(item["name"]), "video")
        if metadata.get("has_audio"):
            audio_index += 1
            lines.append(f"<Audio {audio_index}> = soundtrack embedded in video file {item['original_name']}")
        lines.append(f"<Video {video_index}> = video file {item['original_name']}")
    for item in grouped["audio"]:
        audio_index += 1
        lines.append(f"<Audio {audio_index}> = standalone audio file {item['original_name']}")
    return "\n".join(lines)


def _validate_workflow_access(workflow: dict[str, Any], meta: dict[str, Any], user: dict[str, Any]) -> None:
    if not isinstance(workflow, dict) or not 12 <= len(workflow) <= 22:
        raise ValueError("工作流结构无效")
    if any(not isinstance(node, dict) for node in workflow.values()):
        raise ValueError("工作流节点格式无效")
    classes = [str(node.get("class_type", "")) for node in workflow.values()]
    if not classes or any(value not in ALLOWED_NODE_TYPES for value in classes):
        raise ValueError("工作流包含 H3 创作台不允许的节点")
    if classes.count("SaveVideo") != 1 or classes.count("H3OpenAICompatiblePromptOptimizer") != 1:
        raise ValueError("工作流缺少唯一的 Prompt 优化或视频保存节点")

    generation_spec: tuple[int, int, int] | None = None
    scheduler_steps: int | None = None
    for node in workflow.values():
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        for key in ("unet_name", "clip_name", "vae_name"):
            value = inputs.get(key)
            if value is not None and value not in ALLOWED_MODELS:
                raise ValueError("工作流模型不在允许列表中")
        if node.get("class_type") == "SaveVideo" and not str(inputs.get("filename_prefix", "")).startswith("video/H3_Studio_"):
            raise ValueError("输出路径无效")
        if node.get("class_type") == "H3OpenAICompatiblePromptOptimizer":
            final_prompt = str(inputs.get("user_prompt", "")).strip()
            if not final_prompt or len(final_prompt) > 30_000:
                raise ValueError("最终 Prompt 为空或过长")
            if len(str(inputs.get("model", ""))) > 200:
                raise ValueError("Prompt 模型名称过长")
        if node.get("class_type") in {"H3EasyReferenceToVideo", "MiniMaxH3ImageToVideo"}:
            try:
                width = int(inputs.get("width"))
                height = int(inputs.get("height"))
                length = int(inputs.get("length"))
            except (TypeError, ValueError) as exc:
                raise ValueError("生成规格无效") from exc
            if (
                width < 32
                or height < 32
                or width > MAX_JOB_DIMENSION
                or height > MAX_JOB_DIMENSION
                or width % 32
                or height % 32
                or width * height > MAX_JOB_PIXELS
                or length < 5
                or length > MAX_JOB_LENGTH
                or length % 17 != 5
            ):
                raise ValueError("生成规格超出 H3 创作台允许范围")
            generation_spec = (width, height, length)
        if node.get("class_type") == "BasicScheduler":
            try:
                steps = int(inputs.get("steps"))
            except (TypeError, ValueError) as exc:
                raise ValueError("采样步数无效") from exc
            if not 1 <= steps <= MAX_JOB_STEPS:
                raise ValueError("采样步数超出允许范围")
            scheduler_steps = steps

    if generation_spec and scheduler_steps:
        safety_error = _generation_safety_error(*generation_spec, scheduler_steps)
        if safety_error:
            raise ValueError(safety_error)

    media_names: set[str] = set()
    for item in meta.get("attachments", []) or []:
        if isinstance(item, dict) and item.get("name"):
            media_names.add(str(item["name"]))
    frames = meta.get("frames") or {}
    for item in (frames.get("first"), frames.get("last")):
        if isinstance(item, dict) and item.get("name"):
            media_names.add(str(item["name"]))
    for node in workflow.values():
        if node.get("class_type") == "LoadImage":
            media_names.add(str(node.get("inputs", {}).get("image", "")))
        if node.get("class_type") == "H3EasyReferenceMedia":
            try:
                items = json.loads(node.get("inputs", {}).get("files_json", "[]"))
            except json.JSONDecodeError as exc:
                raise ValueError("参考素材列表无效") from exc
            media_names.update(str(item.get("name", "")) for item in items if isinstance(item, dict))
    if not media_names or any(not name or not _media_owned(name, user) for name in media_names):
        raise ValueError("任务引用了不属于当前用户的素材")


def _job_owner(prompt_id: str) -> int | None:
    with _db_lock, _connect() as connection:
        row = connection.execute("SELECT owner_user_id FROM jobs WHERE prompt_id = ?", (prompt_id,)).fetchone()
    return int(row["owner_user_id"]) if row else None


def _can_access_job(prompt_id: str, user: dict[str, Any]) -> bool:
    owner = _job_owner(prompt_id)
    return owner is not None and (user["role"] == "admin" or owner == int(user["id"]))


def _history_events(entry: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for message in (entry.get("status") or {}).get("messages", []) or []:
        value = message.get("value") if isinstance(message, dict) else message
        if isinstance(value, (list, tuple)) and value:
            details = value[1] if len(value) > 1 and isinstance(value[1], dict) else {}
            events.append((str(value[0]), details))
    return events


def _history_timing(entry: dict[str, Any]) -> tuple[int | None, int | None]:
    started_at = None
    finished_at = None
    for event, details in _history_events(entry):
        try:
            timestamp = int(details.get("timestamp"))
        except (TypeError, ValueError):
            continue
        if event == "execution_start":
            started_at = timestamp if started_at is None else min(started_at, timestamp)
        if event in {"execution_success", "execution_error", "execution_interrupted"}:
            finished_at = timestamp if finished_at is None else max(finished_at, timestamp)
    return started_at, finished_at


def _history_error(entry: dict[str, Any]) -> tuple[str, bool]:
    for event, details in _history_events(entry):
        if event == "execution_error":
            return str(details.get("exception_message") or details.get("exception_type") or "任务执行失败"), False
        if event == "execution_interrupted":
            return "", True
    return "", False


def _history_result(entry: dict[str, Any]) -> dict[str, Any]:
    outputs = entry.get("outputs") or {}
    output = ((outputs.get("16") or {}).get("images") or [None])[0]
    optimized = ((outputs.get("6") or {}).get("text") or [None])[0]
    error, cancelled = _history_error(entry)
    started_at, finished_at = _history_timing(entry)
    elapsed_ms = max(0, finished_at - started_at) if started_at and finished_at else None
    return {
        "output": output,
        "optimizedPrompt": optimized,
        "error": error,
        "cancelled": cancelled,
        "startedAt": started_at,
        "finishedAt": finished_at,
        "elapsedMs": elapsed_ms,
    }


def _aligned_length(seconds: float) -> int:
    frames = max(5, int(seconds * 24 + 0.5))
    return frames + ((5 - (frames % 17)) + 17) % 17


def _generation_safety_error(width: int, height: int, length: int, steps: int) -> str | None:
    work = int(width) * int(height) * int(length) * int(steps)
    if work <= MAX_SAFE_GENERATION_WORK:
        return None
    return (
        "这组分辨率、时长和采样步数超过本机安全负载。"
        "请降低一档画质、缩短时长或减少采样步数；成片后可再使用 AI 高清化。"
    )


def _settings_work(settings: dict[str, Any]) -> float:
    try:
        width = max(32, int(settings.get("width") or 608))
        height = max(32, int(settings.get("height") or 352))
        duration = max(0.2, float(settings.get("duration") or 2))
        if settings.get("upscale"):
            model_factor = 1.0 if str(settings.get("modelFile", "")).endswith("x2plus.pth") else 1.8
            return float(width * height * duration * model_factor)
        steps = max(1, int(settings.get("steps") or 8))
    except (TypeError, ValueError):
        return float(608 * 352 * _aligned_length(2) * 8)
    return float(width * height * _aligned_length(duration) * steps)


def _timing_samples(history: dict[str, Any]) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    with _db_lock, _connect() as connection:
        rows = connection.execute(
            "SELECT prompt_id, job_json, started_at, finished_at FROM jobs WHERE status = 'completed' ORDER BY created_at DESC LIMIT 200"
        ).fetchall()
    for row in rows:
        try:
            meta = json.loads(row["job_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        started_at = int(row["started_at"]) if row["started_at"] else None
        finished_at = int(row["finished_at"]) if row["finished_at"] else None
        entry = history.get(str(row["prompt_id"]))
        if entry:
            history_started, history_finished = _history_timing(entry)
            started_at = history_started or started_at
            finished_at = history_finished or finished_at
        if not started_at or not finished_at:
            continue
        elapsed_ms = finished_at - started_at
        if elapsed_ms < 10_000 or elapsed_ms > 12 * 60 * 60 * 1000:
            continue
        work = _settings_work(meta.get("settings") or {})
        if work <= 0:
            continue
        samples.append(
            {
                "mode": str(meta.get("mode") or "reference"),
                "rate": elapsed_ms / work,
                "elapsed_ms": elapsed_ms,
            }
        )
    return samples


def _estimate_job_ms(settings: dict[str, Any], mode: str, samples: list[dict[str, Any]]) -> tuple[int, int]:
    same_mode = [sample for sample in samples if sample["mode"] == mode]
    selected = same_mode if len(same_mode) >= 2 else ([] if mode == "upscale" else samples)
    if selected:
        rate = statistics.median(float(sample["rate"]) for sample in selected)
        estimate = int(_settings_work(settings) * rate)
    elif mode == "upscale":
        baseline = 1920 * 1080 * 5
        estimate = int(150_000 * _settings_work(settings) / baseline)
    else:
        baseline_work = _settings_work({"width": 608, "height": 352, "duration": 2, "steps": 8})
        estimate = int(FALLBACK_JOB_MS * _settings_work(settings) / baseline_work)
    return max(30_000, min(12 * 60 * 60 * 1000, estimate)), len(selected)


def _queue_row_meta(row: Any) -> dict[str, Any]:
    if not isinstance(row, (list, tuple)) or len(row) < 4 or not isinstance(row[3], dict):
        return {}
    meta = row[3].get("h3_easy_app")
    return meta if isinstance(meta, dict) else {}


def _queue_metrics(
    running_rows: list[Any], pending_rows: list[Any], history: dict[str, Any], samples: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, int]], int, int]:
    now = _now_ms()
    metrics: dict[str, dict[str, int]] = {}
    cursor_ms = 0
    ahead = 0
    fallback_queue_ms = int(statistics.median(sample["elapsed_ms"] for sample in samples)) if samples else FALLBACK_JOB_MS

    with _db_lock, _connect() as connection:
        timing_rows = {
            str(row["prompt_id"]): row
            for row in connection.execute("SELECT prompt_id, started_at FROM jobs WHERE status IN ('pending', 'running', 'cancelling')")
        }

    for row in running_rows:
        prompt_id = str(row[1])
        meta = _queue_row_meta(row)
        estimate_ms, _ = _estimate_job_ms(meta.get("settings") or {}, str(meta.get("mode") or "reference"), samples) if meta else (fallback_queue_ms, 0)
        timing = timing_rows.get(prompt_id)
        started_at = int(timing["started_at"]) if timing is not None and timing["started_at"] else now
        elapsed_ms = max(0, now - started_at)
        remaining_ms = max(15_000, estimate_ms - elapsed_ms)
        metrics[prompt_id] = {
            "queueAhead": 0,
            "queuePosition": 0,
            "estimatedWaitMs": 0,
            "estimatedRunMs": estimate_ms,
            "estimatedRemainingMs": remaining_ms,
        }
        cursor_ms += remaining_ms
        ahead += 1

    for index, row in enumerate(pending_rows):
        prompt_id = str(row[1])
        meta = _queue_row_meta(row)
        estimate_ms, _ = _estimate_job_ms(meta.get("settings") or {}, str(meta.get("mode") or "reference"), samples) if meta else (fallback_queue_ms, 0)
        metrics[prompt_id] = {
            "queueAhead": ahead,
            "queuePosition": index + 1,
            "estimatedWaitMs": cursor_ms,
            "estimatedRunMs": estimate_ms,
            "estimatedRemainingMs": estimate_ms,
        }
        cursor_ms += estimate_ms
        ahead += 1
    return metrics, ahead, cursor_ms


def _insert_job(
    prompt_id: str,
    owner_id: int,
    meta: dict[str, Any],
    status: str = "pending",
    submission: dict[str, Any] | None = None,
) -> None:
    now = _now_ms()
    with _db_lock, _connect() as connection:
        connection.execute(
            "INSERT OR IGNORE INTO jobs(prompt_id, owner_user_id, created_at, job_json, status, result_json, submission_json, updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                prompt_id,
                owner_id,
                int(meta.get("created_at") or now),
                json.dumps(meta, ensure_ascii=False),
                status,
                None,
                json.dumps(submission, ensure_ascii=False) if submission else None,
                now,
            ),
        )


def _optimization_job_row(prompt_id: str) -> sqlite3.Row | None:
    with _db_lock, _connect() as connection:
        return connection.execute(
            "SELECT prompt_id, owner_user_id, created_at, job_json, status, submission_json FROM jobs WHERE prompt_id = ?",
            (prompt_id,),
        ).fetchone()


def _finish_optimization_task(prompt_id: str, task: asyncio.Task) -> None:
    if _optimization_tasks.get(prompt_id) is task:
        _optimization_tasks.pop(prompt_id, None)


def _mark_optimization_failed(prompt_id: str, message: str) -> None:
    now = _now_ms()
    with _db_lock, _connect() as connection:
        row = connection.execute("SELECT status, job_json, created_at FROM jobs WHERE prompt_id = ?", (prompt_id,)).fetchone()
        if row is None or str(row["status"]) != "optimizing":
            return
        meta = json.loads(row["job_json"])
        meta["optimizationFinishedAt"] = now
        meta["optimizationElapsedMs"] = max(0, now - int(row["created_at"]))
        connection.execute(
            "UPDATE jobs SET job_json = ?, status = 'failed', result_json = ?, submission_json = NULL, finished_at = ?, updated_at = ? WHERE prompt_id = ?",
            (
                json.dumps(meta, ensure_ascii=False),
                json.dumps({"error": message, "cancelled": False}, ensure_ascii=False),
                now,
                now,
                prompt_id,
            ),
        )


async def _run_prompt_optimization(server, prompt_id: str, optimize_prompt) -> None:
    global _optimization_lock
    try:
        if _optimization_lock is None:
            _optimization_lock = asyncio.Lock()
        async with _optimization_lock:
            row = _optimization_job_row(prompt_id)
            if row is None or str(row["status"]) != "optimizing" or not row["submission_json"]:
                return
            submission = json.loads(row["submission_json"])
            workflow = submission.get("workflow")
            optimizer = submission.get("optimizer") or {}
            meta = json.loads(row["job_json"])
            with _db_lock, _connect() as connection:
                connection.execute(
                    "UPDATE jobs SET result_json = ?, updated_at = ? WHERE prompt_id = ? AND status = 'optimizing'",
                    (json.dumps({"optimizationStage": "AI 润色中"}, ensure_ascii=False), _now_ms(), prompt_id),
                )

            output = await optimize_prompt(
                user_prompt=str(optimizer.get("user_prompt", "")),
                reference_manifest=str(optimizer.get("reference_manifest", "")),
                model=str(optimizer.get("model", "gpt-6-luna")),
                reasoning_effort=str(optimizer.get("reasoning", "xhigh")),
                enable_optimizer=True,
                api_mode="auto",
                timeout_seconds=180,
            )
            optimized = str(output[0]).strip()
            if not optimized:
                raise RuntimeError("Prompt provider 没有返回文本")

            row = _optimization_job_row(prompt_id)
            if row is None or str(row["status"]) != "optimizing":
                return
            if not isinstance(workflow, dict):
                raise ValueError("待提交工作流结构无效")
            prompt_nodes = [
                node for node in workflow.values()
                if isinstance(node, dict) and node.get("class_type") == "H3OpenAICompatiblePromptOptimizer"
            ]
            if len(prompt_nodes) != 1:
                raise ValueError("待提交工作流缺少唯一 Prompt 节点")
            prompt_nodes[0].setdefault("inputs", {})["user_prompt"] = optimized
            prompt_nodes[0]["inputs"]["enable_optimizer"] = False
            finished = _now_ms()
            meta["optimizedPrompt"] = optimized
            meta["optimizationFinishedAt"] = finished
            meta["optimizationElapsedMs"] = max(0, finished - int(row["created_at"]))
            extra_data = {"h3_easy_app": meta, "create_time": int(meta.get("created_at") or finished)}

            server.node_replace_manager.apply_replacements(workflow)
            valid = await execution.validate_prompt(prompt_id, workflow, None)
            if not valid[0]:
                details = valid[1] or "润色后的工作流校验失败"
                raise ValueError(str(details))

            row = _optimization_job_row(prompt_id)
            if row is None or str(row["status"]) != "optimizing":
                return
            number = server.number
            server.number += 1
            with _db_lock, _connect() as connection:
                connection.execute(
                    "UPDATE jobs SET job_json = ?, status = 'pending', result_json = ?, submission_json = NULL, updated_at = ? WHERE prompt_id = ? AND status = 'optimizing'",
                    (
                        json.dumps(meta, ensure_ascii=False),
                        json.dumps({"optimizationElapsedMs": meta["optimizationElapsedMs"]}, ensure_ascii=False),
                        finished,
                        prompt_id,
                    ),
                )
            try:
                server.prompt_queue.put((number, prompt_id, workflow, extra_data, valid[2], {}))
            except Exception as exc:
                failed_at = _now_ms()
                with _db_lock, _connect() as connection:
                    connection.execute(
                        "UPDATE jobs SET status = 'failed', result_json = ?, finished_at = ?, updated_at = ? WHERE prompt_id = ? AND status = 'pending'",
                        (
                            json.dumps({"error": f"加入 ComfyUI 队列失败：{exc}", "cancelled": False}, ensure_ascii=False),
                            failed_at,
                            failed_at,
                            prompt_id,
                        ),
                    )
                raise
    except asyncio.CancelledError:
        return
    except Exception as exc:
        _mark_optimization_failed(prompt_id, f"AI Prompt 润色失败：{exc}")


def _schedule_prompt_optimization(server, prompt_id: str, optimize_prompt) -> None:
    if optimize_prompt is None or prompt_id in _optimization_tasks:
        return
    task = asyncio.create_task(_run_prompt_optimization(server, prompt_id, optimize_prompt))
    _optimization_tasks[prompt_id] = task
    task.add_done_callback(lambda done, job_id=prompt_id: _finish_optimization_task(job_id, done))


def _resume_prompt_optimizations(server, optimize_prompt) -> None:
    if optimize_prompt is None:
        return
    with _db_lock, _connect() as connection:
        rows = connection.execute(
            "SELECT prompt_id FROM jobs WHERE status = 'optimizing' AND submission_json IS NOT NULL ORDER BY created_at"
        ).fetchall()
    for row in rows:
        _schedule_prompt_optimization(server, str(row["prompt_id"]), optimize_prompt)


def _import_legacy_jobs(server, admin_id: int) -> None:
    rows = list(server.prompt_queue.get_current_queue_volatile()[0]) + list(server.prompt_queue.get_current_queue_volatile()[1])
    for prompt_id, entry in server.prompt_queue.get_history().items():
        prompt = entry.get("prompt") or []
        extra = prompt[3] if len(prompt) > 3 and isinstance(prompt[3], dict) else {}
        rows.append((0, prompt_id, {}, extra))
    for row in rows:
        if len(row) < 4:
            continue
        meta = (row[3] or {}).get("h3_easy_app")
        if isinstance(meta, dict) and meta.get("kind") == "h3_easy_studio":
            _insert_job(str(row[1]), admin_id, meta)


def _list_jobs(server, user: dict[str, Any]) -> dict[str, Any]:
    if user["role"] == "admin":
        _import_legacy_jobs(server, int(user["id"]))
    with _db_lock, _connect() as connection:
        optimizing_rows = connection.execute(
            "SELECT prompt_id FROM jobs WHERE status = 'optimizing' ORDER BY created_at, prompt_id"
        ).fetchall()
        if user["role"] == "admin":
            rows = connection.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 100").fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE owner_user_id = ? ORDER BY created_at DESC LIMIT 100", (user["id"],)
            ).fetchall()

    history = server.prompt_queue.get_history()
    running_rows, pending_rows = server.prompt_queue.get_current_queue_volatile()
    running = {str(row[1]): row for row in running_rows}
    pending = {str(row[1]): row for row in pending_rows}
    samples = _timing_samples(history)
    queue_metrics, queue_remaining, queue_wait_ms = _queue_metrics(running_rows, pending_rows, history, samples)
    now = _now_ms()
    optimizing_order = {str(row["prompt_id"]): index for index, row in enumerate(optimizing_rows)}
    jobs: list[dict[str, Any]] = []
    for row in rows:
        prompt_id = str(row["prompt_id"])
        meta = json.loads(row["job_json"])
        saved_result = json.loads(row["result_json"]) if row["result_json"] else {}
        status = str(row["status"])
        stage = "等待运行"
        progress = 0
        result = saved_result
        started_at = int(row["started_at"]) if row["started_at"] else None
        finished_at = int(row["finished_at"]) if row["finished_at"] else None
        cancel_requested_at = int(row["cancel_requested_at"]) if row["cancel_requested_at"] else None
        estimate_ms, estimate_samples = _estimate_job_ms(
            meta.get("settings") or {}, str(meta.get("mode") or "reference"), samples
        )
        is_upscale = str(meta.get("mode") or "") == "upscale"
        metrics = queue_metrics.get(prompt_id, {})
        if status == "optimizing":
            stage = str(result.get("optimizationStage") or "等待 AI 润色")
            progress = 2
        elif prompt_id in running:
            result.pop("missingSince", None)
            if started_at is None:
                started_at = now
            status = "cancelling" if cancel_requested_at else "running"
            stage = "正在中止高清化" if cancel_requested_at and is_upscale else (
                "正在中止生成" if cancel_requested_at else ("正在逐帧 AI 高清化" if is_upscale else "正在生成")
            )
            progress = 5
        elif prompt_id in pending:
            result.pop("missingSince", None)
            ahead = int(metrics.get("queueAhead", 0))
            status, stage, progress = "pending", (f"前方 {ahead} 个任务" if ahead else "即将开始"), 0
        elif prompt_id in history:
            history_result = _history_result(history[prompt_id])
            result = {**saved_result, **{key: value for key, value in history_result.items() if value is not None}}
            result.pop("missingSince", None)
            started_at = result.get("startedAt") or started_at
            finished_at = result.get("finishedAt") or finished_at
            if result.get("cancelled"):
                status, stage = "cancelled", "已取消"
            elif result.get("error"):
                status, stage = "failed", "高清化失败" if is_upscale else "执行失败"
            else:
                status, stage = "completed", "高清化完成" if is_upscale else "生成完成"
            progress = 100 if status == "completed" else 0
        elif status == "cancelled":
            stage = "已取消"
        elif status == "completed":
            stage, progress = ("高清化完成" if is_upscale else "生成完成"), 100
        elif status == "failed":
            stage = "AI 润色失败" if meta.get("optimizationFinishedAt") and not meta.get("optimizedPrompt") else "执行失败"
        elif status in {"pending", "running", "cancelling"}:
            # ComfyUI removes a completed item from the volatile queue shortly
            # before its history record becomes visible. Treating that brief gap
            # as a restart loses successful long-running jobs during finalization.
            missing_since = int(result.get("missingSince") or 0)
            if not missing_since:
                result = {**result, "missingSince": now}
                stage = "正在确认任务最终状态"
            elif now - missing_since < MISSING_JOB_GRACE_MS:
                stage = "正在确认任务最终状态"
            else:
                status, stage = "failed", "任务已中断"
                result = {key: value for key, value in result.items() if key != "missingSince"}
                result["error"] = "服务重启后任务未恢复"
                finished_at = finished_at or now

        if status in {"completed", "failed", "cancelled"} and finished_at is None:
            finished_at = now
        elapsed_ms = None
        if started_at:
            elapsed_ms = max(0, (finished_at or now) - started_at)

        if (
            status != row["status"]
            or result != saved_result
            or started_at != row["started_at"]
            or finished_at != row["finished_at"]
        ):
            with _db_lock, _connect() as connection:
                connection.execute(
                    "UPDATE jobs SET status = ?, result_json = ?, started_at = ?, finished_at = ?, updated_at = ? WHERE prompt_id = ?",
                    (status, json.dumps(result, ensure_ascii=False), started_at, finished_at, now, prompt_id),
                )
        jobs.append(
            {
                "id": prompt_id,
                "createdAt": int(row["created_at"]),
                "owner": {"id": int(row["owner_user_id"])},
                "status": status,
                "stage": stage,
                "progress": progress,
                **meta,
                **result,
                "startedAt": started_at,
                "finishedAt": finished_at,
                "elapsedMs": elapsed_ms,
                "estimatedRunMs": int(metrics.get("estimatedRunMs", estimate_ms)),
                "estimatedRemainingMs": int(metrics.get("estimatedRemainingMs", estimate_ms)),
                "estimatedWaitMs": int(metrics.get("estimatedWaitMs", 0)),
                "queueAhead": int(metrics.get("queueAhead", 0)),
                "queuePosition": int(metrics.get("queuePosition", 0)),
                "optimizerAhead": int(optimizing_order.get(prompt_id, 0)) if status == "optimizing" else 0,
                "estimateSamples": estimate_samples,
            }
        )

    if user["role"] == "admin":
        with _db_lock, _connect() as connection:
            names = {
                int(row["id"]): {"username": row["username"], "display_name": row["display_name"]}
                for row in connection.execute("SELECT id, username, display_name FROM users")
            }
        for job in jobs:
            job["owner"].update(names.get(job["owner"]["id"], {}))
    return {
        "jobs": jobs,
        "queue_remaining": queue_remaining + len(optimizing_rows),
        "optimization_remaining": len(optimizing_rows),
        "queue_wait_ms": queue_wait_ms,
        "estimate_samples": len(samples),
    }


def _output_for_job(server, prompt_id: str) -> dict[str, Any] | None:
    with _db_lock, _connect() as connection:
        row = connection.execute("SELECT result_json FROM jobs WHERE prompt_id = ?", (prompt_id,)).fetchone()
    if row and row["result_json"]:
        output = json.loads(row["result_json"]).get("output")
        if output:
            return output
    entry = server.prompt_queue.get_history(prompt_id=prompt_id).get(prompt_id)
    return _history_result(entry).get("output") if entry else None


def register_h3_auth(server, optimize_prompt=None) -> None:
    global _registered
    if _registered:
        return
    _registered = True
    _initialize_database()
    server.app.middlewares.insert(0, h3_privacy_middleware)
    routes = server.routes

    @routes.get("/h3_easy/api/session")
    async def session_info(request):
        user = request.get("h3_user")
        if not user:
            return web.json_response({"authenticated": False})
        public = {k: user[k] for k in ("id", "username", "display_name", "role")}
        public["loopback"] = bool(user.get("loopback"))
        return web.json_response({"authenticated": True, "user": public, "csrf_token": user["csrf_token"]})

    @routes.post("/h3_easy/api/login")
    async def login(request):
        _rate_limit_login(request)
        data = await request.json()
        user = await asyncio.to_thread(_authenticate, str(data.get("username", "")).strip(), str(data.get("password", "")))
        if not user:
            return web.json_response({"error": "用户名或密码错误"}, status=401)
        _login_attempts.pop(request.remote or "unknown", None)
        token, csrf = _create_session(int(user["id"]))
        response = web.json_response({"authenticated": True, "user": user, "csrf_token": csrf})
        _set_session_cookie(response, token)
        return response

    @routes.post("/h3_easy/api/register")
    async def register(request):
        _rate_limit_register(request)
        data = await request.json()
        try:
            user = await asyncio.to_thread(
                _create_user,
                str(data.get("username", "")),
                str(data.get("display_name", "")),
                str(data.get("password", "")),
                "user",
            )
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        token, csrf = _create_session(int(user["id"]))
        response = web.json_response({"authenticated": True, "user": user, "csrf_token": csrf})
        _set_session_cookie(response, token)
        return response

    @routes.post("/h3_easy/api/logout")
    async def logout(request):
        user = _request_user(request)
        _require_csrf(request, user)
        if user.get("token_hash"):
            with _db_lock, _connect() as connection:
                connection.execute("DELETE FROM sessions WHERE token_hash = ?", (user["token_hash"],))
        response = web.json_response({"ok": True})
        response.del_cookie(COOKIE_NAME, path="/")
        return response

    @routes.post("/h3_easy/api/upload")
    async def upload(request):
        user = _request_user(request)
        _require_csrf(request, user)
        post = await request.post()
        item = post.get("file")
        if item is None or not getattr(item, "filename", None):
            return web.json_response({"error": "缺少上传文件"}, status=400)
        original_name = Path(item.filename).name
        kind = _kind_from_filename(original_name)
        if kind is None:
            return web.json_response({"error": f"不支持的文件类型: {original_name}"}, status=400)
        suffix = Path(original_name).suffix.lower()
        stem = re.sub(r"[^0-9A-Za-z._-]+", "_", Path(original_name).stem).strip("._") or "reference"
        filename = f"{uuid.uuid4().hex[:12]}_{stem[:80]}{'.png' if kind == 'image' else suffix}"
        subfolder = Path("h3_easy") / f"user_{user['id']}" / kind
        target = (Path(folder_paths.get_input_directory()) / subfolder / filename).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if kind == "image":
                save_uploaded_image(item.file, target)
            else:
                with target.open("wb") as destination:
                    shutil.copyfileobj(item.file, destination, length=1024 * 1024)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        try:
            metadata = _media_metadata(target, kind)
        except av.error.FFmpegError as exc:
            target.unlink(missing_ok=True)
            return web.json_response({"error": f"媒体文件无法解析: {exc}"}, status=400)
        stored_name = (subfolder / filename).as_posix()
        _record_media(stored_name, int(user["id"]), original_name, kind)
        return web.json_response({"name": stored_name, "original_name": original_name, "size": target.stat().st_size, **metadata})

    @routes.get("/h3_easy/api/media")
    async def media(request):
        user = _request_user(request)
        name = request.rel_url.query.get("name", "")
        if not _media_owned(name, user):
            raise web.HTTPForbidden(text="无权访问这个素材")
        path = _safe_media_path(name)
        return web.FileResponse(path, headers={"Cache-Control": "private, no-store", "Content-Type": mimetypes.guess_type(path.name)[0] or "application/octet-stream"})

    @routes.post("/h3_easy/api/optimize")
    async def optimize(request):
        user = _request_user(request)
        _require_csrf(request, user)
        _rate_limit_optimize(request)
        if optimize_prompt is None:
            return web.json_response({"error": "Prompt 润色服务尚未加载"}, status=503)
        data = await request.json()
        user_prompt = str(data.get("user_prompt", "")).strip()
        model = str(data.get("model", "gpt-6-luna")).strip()
        reasoning = str(data.get("reasoning", "xhigh")).strip()
        if not user_prompt:
            return web.json_response({"error": "请先输入视频需求"}, status=400)
        if len(user_prompt) > 30_000 or not model or len(model) > 200:
            return web.json_response({"error": "Prompt 或模型名称过长"}, status=400)
        if reasoning not in {"none", "low", "medium", "high", "xhigh"}:
            return web.json_response({"error": "思考强度无效"}, status=400)
        try:
            manifest = _optimizer_manifest(data, user)
            output = await optimize_prompt(
                user_prompt=user_prompt,
                reference_manifest=manifest,
                model=model,
                reasoning_effort=reasoning,
                enable_optimizer=True,
                api_mode="auto",
                timeout_seconds=180,
            )
            optimized = str(output[0]).strip()
            if not optimized:
                raise RuntimeError("Prompt provider 没有返回文本")
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=502)
        return web.json_response({"optimized_prompt": optimized})

    @routes.get("/h3_easy/api/estimate")
    async def estimate(request):
        _request_user(request)
        try:
            width = int(request.rel_url.query.get("width", "608"))
            height = int(request.rel_url.query.get("height", "352"))
            duration = float(request.rel_url.query.get("duration", "2"))
            steps = int(request.rel_url.query.get("steps", "8"))
        except ValueError:
            return web.json_response({"error": "生成规格无效"}, status=400)
        if (
            width < 32
            or height < 32
            or width > MAX_JOB_DIMENSION
            or height > MAX_JOB_DIMENSION
            or width % 32
            or height % 32
            or width * height > MAX_JOB_PIXELS
            or duration <= 0
            or _aligned_length(duration) > MAX_JOB_LENGTH
            or not 1 <= steps <= MAX_JOB_STEPS
        ):
            return web.json_response({"error": "生成规格超出允许范围"}, status=400)
        safety_error = _generation_safety_error(width, height, _aligned_length(duration), steps)
        if safety_error:
            return web.json_response({"error": safety_error, "unsafe": True}, status=400)
        mode = "first_last" if request.rel_url.query.get("mode") == "first_last" else "reference"
        history = server.prompt_queue.get_history()
        samples = _timing_samples(history)
        settings = {"width": width, "height": height, "duration": duration, "steps": steps}
        run_ms, selected_samples = _estimate_job_ms(settings, mode, samples)
        running_rows, pending_rows = server.prompt_queue.get_current_queue_volatile()
        _, queue_ahead, wait_ms = _queue_metrics(running_rows, pending_rows, history, samples)
        return web.json_response(
            {
                "estimated_run_ms": run_ms,
                "estimated_wait_ms": wait_ms,
                "queue_ahead": queue_ahead,
                "sample_count": selected_samples,
                "confidence": "calibrated" if selected_samples >= 3 else "rough",
                "experimental_duration": duration > 15.1,
            }
        )

    @routes.post("/h3_easy/api/prompt")
    async def prompt(request):
        user = _request_user(request)
        _require_csrf(request, user)
        data = await request.json()
        workflow = data.get("prompt")
        meta = ((data.get("extra_data") or {}).get("h3_easy_app") or {})
        if not isinstance(meta, dict) or meta.get("kind") != "h3_easy_studio":
            return web.json_response({"error": "缺少 H3 任务信息"}, status=400)
        try:
            _validate_workflow_access(workflow, meta, user)
            prompt_id = str(uuid.UUID(str(data.get("prompt_id") or uuid.uuid4())))
        except (ValueError, TypeError) as exc:
            return web.json_response({"error": str(exc)}, status=400)

        meta = {**meta, "owner_user_id": user["id"], "owner_username": user["username"]}
        extra_data = {"h3_easy_app": meta, "create_time": _now_ms()}
        server.node_replace_manager.apply_replacements(workflow)
        valid = await execution.validate_prompt(prompt_id, workflow, None)
        if not valid[0]:
            return web.json_response({"error": valid[1], "node_errors": valid[3]}, status=400)
        number = server.number
        server.number += 1
        _insert_job(prompt_id, int(user["id"]), meta)
        server.prompt_queue.put((number, prompt_id, workflow, extra_data, valid[2], {}))
        return web.json_response({"prompt_id": prompt_id, "number": number, "node_errors": valid[3]})

    @routes.post("/h3_easy/api/submit")
    async def submit_with_optimization(request):
        user = _request_user(request)
        _require_csrf(request, user)
        _rate_limit_optimize(request)
        if optimize_prompt is None:
            return web.json_response({"error": "Prompt 润色服务尚未加载"}, status=503)
        data = await request.json()
        workflow = data.get("prompt")
        meta = ((data.get("extra_data") or {}).get("h3_easy_app") or {})
        if not isinstance(meta, dict) or meta.get("kind") != "h3_easy_studio":
            return web.json_response({"error": "缺少 H3 任务信息"}, status=400)
        if str(meta.get("promptMode") or "ai") != "ai":
            return web.json_response({"error": "手动 Prompt 请使用直接提交接口"}, status=400)
        try:
            _validate_workflow_access(workflow, meta, user)
            prompt_id = str(uuid.UUID(str(data.get("prompt_id") or uuid.uuid4())))
            user_prompt = str(meta.get("userPrompt") or meta.get("prompt") or "").strip()
            settings = meta.get("settings") or {}
            model = str(settings.get("model") or "gpt-6-luna").strip()
            reasoning = str(settings.get("reasoning") or "xhigh").strip()
            if not user_prompt or len(user_prompt) > 30_000 or not model or len(model) > 200:
                raise ValueError("Prompt 或模型名称无效")
            if reasoning not in {"none", "low", "medium", "high", "xhigh"}:
                raise ValueError("思考强度无效")
            manifest = _optimizer_manifest(meta, user)
        except (ValueError, TypeError) as exc:
            return web.json_response({"error": str(exc)}, status=400)

        created_at = int(meta.get("created_at") or _now_ms())
        meta = {
            **meta,
            "version": 6,
            "created_at": created_at,
            "owner_user_id": user["id"],
            "owner_username": user["username"],
            "promptMode": "ai",
            "optimizedPrompt": "",
            "optimizationStartedAt": created_at,
        }
        submission = {
            "workflow": workflow,
            "optimizer": {
                "user_prompt": user_prompt,
                "reference_manifest": manifest,
                "model": model,
                "reasoning": reasoning,
            },
        }
        _insert_job(prompt_id, int(user["id"]), meta, status="optimizing", submission=submission)
        _schedule_prompt_optimization(server, prompt_id, optimize_prompt)
        return web.json_response({"prompt_id": prompt_id, "status": "optimizing", "stage": "等待 AI 润色"})

    @routes.get("/h3_easy/api/queue")
    async def queue(request):
        user = _request_user(request)
        _resume_prompt_optimizations(server, optimize_prompt)
        data = _list_jobs(server, user)
        return web.json_response(
            {
                "queue_remaining": data["queue_remaining"],
                "optimization_remaining": data["optimization_remaining"],
                "queue_wait_ms": data["queue_wait_ms"],
                "running": [job["id"] for job in data["jobs"] if job["status"] == "running"],
                "pending": [job["id"] for job in data["jobs"] if job["status"] == "pending"],
                "optimizing": [job["id"] for job in data["jobs"] if job["status"] == "optimizing"],
            }
        )

    @routes.get("/h3_easy/api/history")
    async def history(request):
        user = _request_user(request)
        _resume_prompt_optimizations(server, optimize_prompt)
        data = _list_jobs(server, user)
        return web.json_response(
            {job["id"]: job for job in data["jobs"] if job["status"] in {"completed", "failed"}}
        )

    @routes.get("/h3_easy/api/history/{prompt_id}")
    async def history_item(request):
        user = _request_user(request)
        _resume_prompt_optimizations(server, optimize_prompt)
        prompt_id = request.match_info["prompt_id"]
        if not _can_access_job(prompt_id, user):
            raise web.HTTPForbidden(text="无权访问这个任务")
        data = _list_jobs(server, user)
        job = next((item for item in data["jobs"] if item["id"] == prompt_id), None)
        return web.json_response({prompt_id: job} if job else {})

    @routes.get("/h3_easy/api/jobs")
    async def jobs(request):
        user = _request_user(request)
        _resume_prompt_optimizations(server, optimize_prompt)
        return web.json_response(_list_jobs(server, user))

    @routes.post("/h3_easy/api/jobs/{prompt_id}/upscale")
    async def upscale_job(request):
        user = _request_user(request)
        _require_csrf(request, user)
        source_prompt_id = request.match_info["prompt_id"]
        if not _can_access_job(source_prompt_id, user):
            raise web.HTTPForbidden(text="无权高清化这个视频")
        source_output = _output_for_job(server, source_prompt_id)
        if not source_output:
            return web.json_response({"error": "源视频尚未生成完成"}, status=409)
        source_relative = Path(str(source_output.get("subfolder", ""))) / str(source_output.get("filename", ""))
        try:
            source_path = _safe_media_path(source_relative.as_posix(), output=True)
        except (ValueError, FileNotFoundError) as exc:
            return web.json_response({"error": str(exc)}, status=400)
        if source_path.stat().st_size <= 0:
            return web.json_response({"error": "源视频文件不完整，不能高清化"}, status=400)

        data = await request.json()
        target_tier = str(data.get("target", "1080p")).lower()
        model_profile = str(data.get("model", "auto")).lower()
        fit_mode = str(data.get("fit", "crop")).lower()
        if target_tier not in STANDARD_OUTPUT_SIZES or model_profile not in {"auto", *UPSCALE_MODELS} or fit_mode not in {"crop", "contain"}:
            return web.json_response({"error": "高清化选项无效"}, status=400)

        with _db_lock, _connect() as connection:
            source_row = connection.execute("SELECT job_json FROM jobs WHERE prompt_id = ?", (source_prompt_id,)).fetchone()
        source_meta = json.loads(source_row["job_json"]) if source_row else {}
        source_settings = source_meta.get("settings") or {}
        aspect = str(source_settings.get("aspect") or "16:9")
        if aspect not in STANDARD_OUTPUT_SIZES[target_tier]:
            aspect = "16:9"
        target_width, target_height = STANDARD_OUTPUT_SIZES[target_tier][aspect]
        try:
            media_meta = _media_metadata(source_path, "video")
        except av.error.FFmpegError as exc:
            return web.json_response({"error": f"源视频无法解析: {exc}"}, status=400)
        source_width = int(media_meta.get("width") or source_settings.get("width") or 0)
        source_height = int(media_meta.get("height") or source_settings.get("height") or 0)
        duration = float(media_meta.get("duration") or source_settings.get("duration") or 1)
        required_scale = max(target_width / max(1, source_width), target_height / max(1, source_height))
        if model_profile == "auto":
            model_profile = "general_2x" if required_scale <= 2.05 else "general_4x"
        model_file = UPSCALE_MODELS[model_profile]
        model_path = folder_paths.get_full_path("upscale_models", model_file)
        if not model_path or not Path(model_path).is_file():
            return web.json_response({"error": f"AI 超分模型尚未安装: {model_file}"}, status=503)

        prompt_id = str(uuid.uuid4())
        workflow = {
            "16": {
                "class_type": "H3VideoAIUpscale",
                "inputs": {
                    "source_path": str(source_path),
                    "model_name": model_file,
                    "target_width": target_width,
                    "target_height": target_height,
                    "fit_mode": fit_mode,
                    "filename_prefix": f"video/H3_Upscale_{prompt_id[:8]}",
                },
            }
        }
        meta = {
            "kind": "h3_easy_studio",
            "version": 5,
            "created_at": _now_ms(),
            "mode": "upscale",
            "taskType": "upscale",
            "sourceJobId": source_prompt_id,
            "sourceOutput": source_output,
            "prompt": f"AI 高清化 · {str(source_meta.get('prompt') or source_output.get('filename') or '视频')}",
            "settings": {
                "upscale": True,
                "target": target_tier,
                "aspect": aspect,
                "width": target_width,
                "height": target_height,
                "duration": duration,
                "sourceWidth": source_width,
                "sourceHeight": source_height,
                "modelProfile": model_profile,
                "modelFile": model_file,
                "fit": fit_mode,
            },
            "owner_user_id": user["id"],
            "owner_username": user["username"],
        }
        extra_data = {"h3_easy_app": meta, "create_time": _now_ms()}
        valid = await execution.validate_prompt(prompt_id, workflow, None)
        if not valid[0]:
            return web.json_response({"error": valid[1], "node_errors": valid[3]}, status=400)
        number = server.number
        server.number += 1
        _insert_job(prompt_id, int(user["id"]), meta)
        server.prompt_queue.put((number, prompt_id, workflow, extra_data, valid[2], {}))
        return web.json_response({"prompt_id": prompt_id, "number": number, "node_errors": valid[3]})

    @routes.post("/h3_easy/api/jobs/{prompt_id}/cancel")
    async def cancel_job(request):
        user = _request_user(request)
        _require_csrf(request, user)
        prompt_id = request.match_info["prompt_id"]
        if not _can_access_job(prompt_id, user):
            raise web.HTTPForbidden(text="无权取消这个任务")
        with _db_lock, _connect() as connection:
            optimizing_row = connection.execute(
                "SELECT status FROM jobs WHERE prompt_id = ?", (prompt_id,)
            ).fetchone()
        if optimizing_row and str(optimizing_row["status"]) == "optimizing":
            now = _now_ms()
            with _db_lock, _connect() as connection:
                connection.execute(
                    "UPDATE jobs SET status = 'cancelled', result_json = ?, submission_json = NULL, finished_at = ?, cancel_requested_at = ?, updated_at = ? WHERE prompt_id = ? AND status = 'optimizing'",
                    (json.dumps({"error": "", "cancelled": True}, ensure_ascii=False), now, now, now, prompt_id),
                )
            # urllib runs in a worker thread and cannot be safely force-cancelled.
            # The persisted state prevents this job from entering the GPU queue;
            # keeping the coroutine alive also preserves one-at-a-time optimization.
            return web.json_response({"ok": True, "state": "cancelled"})
        running, pending = server.prompt_queue.get_current_queue()
        if any(str(row[1]) == prompt_id for row in running):
            now = _now_ms()
            with _db_lock, _connect() as connection:
                connection.execute(
                    "UPDATE jobs SET status = 'cancelling', cancel_requested_at = ?, updated_at = ? WHERE prompt_id = ?",
                    (now, now, prompt_id),
                )
            nodes.interrupt_processing()
            return web.json_response({"ok": True, "state": "cancelling"})
        if any(str(row[1]) == prompt_id for row in pending):
            server.prompt_queue.delete_queue_item(lambda row: str(row[1]) == prompt_id)
            now = _now_ms()
            with _db_lock, _connect() as connection:
                connection.execute(
                    "UPDATE jobs SET status = 'cancelled', result_json = ?, finished_at = ?, cancel_requested_at = ?, updated_at = ? WHERE prompt_id = ?",
                    (json.dumps({"error": "", "cancelled": True}, ensure_ascii=False), now, now, now, prompt_id),
                )
            return web.json_response({"ok": True, "state": "cancelled"})
        with _db_lock, _connect() as connection:
            row = connection.execute("SELECT status FROM jobs WHERE prompt_id = ?", (prompt_id,)).fetchone()
        if row and str(row["status"]) in {"completed", "failed", "cancelled"}:
            return web.json_response({"ok": True, "state": str(row["status"])})
        return web.json_response({"error": "任务已不在队列中"}, status=409)

    @routes.get("/h3_easy/api/output/{prompt_id}")
    async def output(request):
        user = _request_user(request)
        prompt_id = request.match_info["prompt_id"]
        if not _can_access_job(prompt_id, user):
            raise web.HTTPForbidden(text="无权访问这个视频")
        info = _output_for_job(server, prompt_id)
        if not info:
            raise web.HTTPNotFound(text="视频尚未生成")
        relative = Path(str(info.get("subfolder", ""))) / str(info.get("filename", ""))
        path = _safe_media_path(relative.as_posix(), output=True)
        disposition = "attachment" if request.rel_url.query.get("download") == "1" else "inline"
        headers = {
            "Cache-Control": "private, no-cache",
            "Accept-Ranges": "bytes",
            "Content-Type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            "Content-Disposition": f'{disposition}; filename="{path.name}"',
        }
        return web.FileResponse(path, headers=headers)

    @routes.get("/h3_easy/api/admin/users")
    async def users(request):
        _require_admin(request)
        with _db_lock, _connect() as connection:
            rows = connection.execute("SELECT * FROM users ORDER BY role, username COLLATE NOCASE").fetchall()
        return web.json_response({"users": [_public_user(row) for row in rows]})

    @routes.post("/h3_easy/api/admin/users")
    async def create_user(request):
        admin = _require_admin(request)
        _require_csrf(request, admin)
        data = await request.json()
        try:
            user = await asyncio.to_thread(
                _create_user,
                str(data.get("username", "")),
                str(data.get("display_name", "")),
                str(data.get("password", "")),
                str(data.get("role", "user")),
            )
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"user": user})

    @routes.post("/h3_easy/api/admin/users/{user_id}/reset-password")
    async def reset_password(request):
        admin = _require_admin(request)
        _require_csrf(request, admin)
        data = await request.json()
        try:
            await asyncio.to_thread(_reset_password, int(request.match_info["user_id"]), str(data.get("password", "")))
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"ok": True})

    @routes.post("/h3_easy/api/admin/users/{user_id}/active")
    async def set_user_active(request):
        admin = _require_admin(request)
        _require_csrf(request, admin)
        user_id = int(request.match_info["user_id"])
        data = await request.json()
        active = bool(data.get("active"))
        if user_id == int(admin["id"]) and not active:
            return web.json_response({"error": "不能停用当前管理员账号"}, status=400)
        with _db_lock, _connect() as connection:
            cursor = connection.execute("UPDATE users SET active = ? WHERE id = ?", (1 if active else 0, user_id))
            if cursor.rowcount != 1:
                return web.json_response({"error": "用户不存在"}, status=404)
            if not active:
                connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return web.json_response({"ok": True})
