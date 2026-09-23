from __future__ import annotations

import asyncio
import heapq
import json
import os
import re
import shutil
import urllib.error
import urllib.request
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

import av
import comfy.model_management
import comfy.utils
import folder_paths
import nodes
import torch
import torch.nn.functional as torch_functional
from aiohttp import web
from comfy_api.latest import ComfyExtension, InputImpl, io, ui
from comfy_extras.nodes_audio import load as load_audio_file
from comfy_extras.nodes_minimax_h3 import MiniMaxH3ReferenceToVideo
from comfy_extras.nodes_upscale_model import ImageUpscaleWithModel, UpscaleModelLoader
from server import PromptServer

from .h3_auth import register_h3_auth
from .h3_images import IMAGE_EXTENSIONS, save_uploaded_image


WEB_DIRECTORY = "./web"
H3_STUDIO_DIRECTORY = Path(__file__).resolve().parent / "web" / "app"

H3ReferenceBundle = io.Custom("H3_REFERENCE_BUNDLE")
MAX_IMAGES = 9
MAX_VIDEOS = 3
MAX_AUDIOS = 3
MAX_TOTAL_FILES = 12
TARGET_VIDEO_FPS = 24.0
MAX_REFERENCE_SECONDS = 15.0
DEFAULT_KEY_FILE = Path(
    os.environ.get(
        "H3_OPENAI_API_KEY_FILE",
        str(
            Path(os.environ.get("H3_AUTH_DIRECTORY", str(Path(__file__).resolve().parents[2] / "secrets")))
            / "h3_openai_api_key.txt"
        ),
    )
)
DEFAULT_PROVIDER_BASE_URL = os.environ.get(
    "H3_OPENAI_BASE_URL",
    "http://127.0.0.1:8000",
).strip()
DEFAULT_REFERENCE_ITEMS_JSON = json.dumps(
    [
        {
            "name": "minimax_h3_reference_robot.png",
            "original_name": "minimax_h3_reference_robot.png",
            "kind": "image",
        }
    ],
    ensure_ascii=False,
)

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpeg", ".mpg"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"}
H3_UPSCALE_MODELS = {
    "RealESRGAN_x2plus.pth",
    "RealESRGAN_x4plus.pth",
    "realesr-animevideov3.pth",
}


H3_PROMPT_GUIDE = """You are the rewrite engine for MiniMax H3 full-reference mode (ref2va).
Follow the official MiniMax H3 Full-Reference Mode Rewrite Output Format Guide:
https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md

Return only the rewritten H3 prompt, with exactly these six section headings in this order:
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:

Official-format requirements:
1. Write all six sections in English. Preserve the original language only for dialogue or lyrics inside <d> and for text visibly present in the scene. Do not add Markdown fences, analysis, a preface, or a confirmation question.
2. Preserve the user's intent. Make conservative choices when details are missing; never ask a follow-up question.
3. In subject_definitions, create stable labels for referenced content that is actually used:
   - <Subject N> is a reusable visible content unit (person, object, scene, clothing, style, action, pose, or effect), not merely a source file. Cite its source such as <Picture 1> or <Video 1> in the definition.
   - A standalone <Picture N> is only for a concrete first frame, keyframe, last frame, edited keyframe, storyboard, composition, or shot-planning anchor. If an image only defines a subject, cite it inside that <Subject N> definition instead.
   - <Video N> is for a whole-video relationship such as direct editing, continuation, camera/cut/rhythm reference, or temporal structure. Visible content borrowed from a video is still a <Subject N>.
   - <Audio N> is an audio signal that is copied or referenced for voice, dialogue, lyrics, sound effects, beat, rhythm, ambience, music style, or continuity.
   Keep each label's meaning stable in every later section.
4. Resolve phrases such as "the first image", "the second video", "第一张图", "第二个视频", and "第一个音频" against the supplied manifest and replace them with exact valid source tags such as <Picture 1>, <Video 2>, or <Audio 1>. Never invent a Picture, Video, or Audio tag that is absent from the manifest. Subject labels may be created as required.
5. summary is one short paragraph beginning with a square-bracketed task type. Use only applicable types joined by " + ": keyframe completion, reference generation, video editing, video continuation, audio reuse, audio reference. Mere presence of a video or audio file does not by itself choose a task type. Do not introduce new labels here.
6. retention_analysis has one line for every defined reference label. For visible references use exactly one marker: fully_preserved, partially_preserved, attribute_transfer, weak_reference. For audio use exactly one marker: fully_copy, partially_copy, reference, weak_reference. State where and how each item is retained or transferred.
7. detailed_description is the main body and should normally be 350-500 English words for generation tasks. Make it explicit rather than a plot summary: for every shot establish composition; subject appearance and position; environment and lighting; actions and state changes; camera framing, movement, speed, and amplitude; sound; and the exact point where each reference takes effect.
8. Put one or two English style sentences before [Shot 1]. [Shot 1] has no timestamp. Later shots use exactly [Shot N] At MM:SS.mmm, ... at cut times. Maintain temporal and spatial continuity. Use natural English camera directions and avoid contradictory simultaneous actions.
9. Assign stable speakers (S1), (S2), etc. in order of the actual vocal events. When a referenced subject speaks, write <Subject N> (Sx). Write all dialogue and lyrics as <d>[Language] exact words</d>. Preserve requested source words; write [unclear] rather than guessing. Use <scenetrans> or <cutoff> only when required by speech or audio continuity across a cut or at the end.
10. Describe synchronized dialogue, ambience, physical sounds, sound effects, and relevant reference-audio behavior inside their shots. overall_soundscape summarizes ambience and physical sounds across the complete video. non_diegetic_music describes audience-only music including instrumentation, tempo, and dynamics, or N/A when absent. Do not repeat complete dialogue in either audio-summary section.
11. If there are no selected reference files, do not invent reference tags. Use N/A where a reference-only section has no entries, while still producing all six sections.
"""

H3_FIRST_LAST_PROMPT_GUIDE = """You are the prompt rewrite engine for MiniMax H3 first/last-frame video generation (FL2VA).

Return only the final English video prompt. Do not add Markdown fences, analysis, a preface, or a confirmation question.

Requirements:
1. Preserve the user's intent and make conservative choices when details are missing. Never ask a follow-up question and never invent visible identity details that the user did not provide.
2. The first and last images are passed to MiniMax H3 through dedicated first_frame and last_frame inputs. Never call them <Picture 1>, <Picture 2>, reference tags, filenames, or uploaded files in the final prompt.
3. When a first frame is supplied, begin from its exact subject identity, composition, lighting, pose, materials, and scene continuity. Describe only the motion and changes needed after that starting image.
4. When a last frame is supplied, plan physically coherent intermediate motion that arrives at its composition, subject state, camera position, lighting, and scene state at the end. Do not merely cut to the last image unless the user explicitly requests a cut.
5. Write a production-ready natural-language prompt, normally 120-300 words. Establish visual style, subject action, environment, lighting, camera framing and movement, timing or shot progression, and continuity. Prefer precise, compatible directions over decorative prose.
6. Include synchronized dialogue, ambience, physical sounds, sound effects, and non-diegetic music only when requested or useful. Preserve exact requested dialogue and its language; do not translate it.
7. End with concise negative constraints when useful, such as no text, subtitles, logos, watermark, identity drift, abrupt morphing, extra limbs, or unintended cuts. Do not add constraints that conflict with the request.
"""

FIRST_LAST_MANIFEST_PREFIX = "MODE: first_last"

def _kind_from_filename(filename: str) -> str | None:
    suffix = Path(filename).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    if suffix in AUDIO_EXTENSIONS:
        return "audio"
    return None


def _safe_input_path(name: str) -> Path:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("参考文件名为空")
    input_root = Path(folder_paths.get_input_directory()).resolve()
    relative = name.replace("\\", "/").lstrip("/")
    candidate = (input_root / relative).resolve()
    try:
        candidate.relative_to(input_root)
    except ValueError as exc:
        raise ValueError(f"参考文件路径越界: {name}") from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"找不到参考文件: {name}")
    return candidate


def _parse_items(files_json: str) -> list[dict[str, Any]]:
    try:
        raw = json.loads(files_json or "[]")
    except json.JSONDecodeError as exc:
        raise ValueError(f"参考文件列表 JSON 无效: {exc}") from exc
    if not isinstance(raw, list):
        raise ValueError("参考文件列表必须是 JSON 数组")

    items: list[dict[str, Any]] = []
    counts = {"image": 0, "video": 0, "audio": 0}
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"第 {index + 1} 个参考项格式无效")
        name = str(item.get("name", "")).strip()
        original_name = str(item.get("original_name") or Path(name).name)
        detected = _kind_from_filename(name)
        kind = str(item.get("kind") or detected or "").lower()
        if kind not in counts or detected != kind:
            raise ValueError(f"不支持或类型不匹配的参考文件: {original_name}")
        counts[kind] += 1
        normalized: dict[str, Any] = {"name": name, "original_name": original_name, "kind": kind}
        for metadata_key in ("has_audio", "duration", "width", "height"):
            if metadata_key in item:
                normalized[metadata_key] = item[metadata_key]
        items.append(normalized)

    if len(items) > MAX_TOTAL_FILES:
        raise ValueError(f"参考文件总数最多 {MAX_TOTAL_FILES} 个，当前为 {len(items)} 个")
    if counts["image"] > MAX_IMAGES:
        raise ValueError(f"参考图片最多 {MAX_IMAGES} 张")
    if counts["video"] > MAX_VIDEOS:
        raise ValueError(f"参考视频最多 {MAX_VIDEOS} 个")
    if counts["audio"] > MAX_AUDIOS:
        raise ValueError(f"独立参考音频最多 {MAX_AUDIOS} 个")
    return items


def _audio_dict(path: Path) -> dict[str, Any]:
    waveform, sample_rate = load_audio_file(str(path))
    if waveform.ndim == 2:
        waveform = waveform.unsqueeze(0)
    return {"waveform": waveform, "sample_rate": int(sample_rate)}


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
            metadata["has_audio"] = any(
                stream.codec_context is not None for stream in container.streams.audio
            )
    return metadata


def _resample_video_to_24fps(images: torch.Tensor, source_fps: float) -> torch.Tensor:
    if images.shape[0] < 1:
        raise ValueError("参考视频没有可解码画面")
    if source_fps <= 0:
        source_fps = 1.0
    duration = images.shape[0] / source_fps
    target_count = max(1, round(min(duration, MAX_REFERENCE_SECONDS) * TARGET_VIDEO_FPS))
    source_limit = min(images.shape[0], max(1, round(MAX_REFERENCE_SECONDS * source_fps)))
    images = images[:source_limit]
    if target_count == images.shape[0]:
        return images
    indices = torch.linspace(0, images.shape[0] - 1, target_count).round().long()
    return images.index_select(0, indices)


def _build_manifest(images: list[dict[str, Any]], videos: list[dict[str, Any]], audios: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for index, item in enumerate(images, 1):
        lines.append(f"<Picture {index}> = image file {item['original_name']}")

    audio_index = 0
    for video_index, item in enumerate(videos, 1):
        if item.get("audio") is not None:
            audio_index += 1
            lines.append(f"<Audio {audio_index}> = soundtrack embedded in video file {item['original_name']}")
        lines.append(f"<Video {video_index}> = video file {item['original_name']}")

    for item in audios:
        audio_index += 1
        lines.append(f"<Audio {audio_index}> = standalone audio file {item['original_name']}")
    return "\n".join(lines) if lines else "(no reference files selected)"


class H3EasyReferenceMedia(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="H3EasyReferenceMedia",
            display_name="H3 简易参考素材选择器（最多 12 个）",
            category="MiniMax H3/Easy",
            description="一次选择图片、视频和音频；自动分类为 H3 的 Picture / Video / Audio 引用。",
            inputs=[
                io.String.Input(
                    "files_json",
                    display_name="已选参考文件",
                    default=DEFAULT_REFERENCE_ITEMS_JSON,
                    multiline=True,
                    tooltip="由节点上的多文件选择按钮自动维护，不建议手工编辑。",
                ),
            ],
            outputs=[
                H3ReferenceBundle.Output(display_name="参考素材包"),
                io.String.Output(display_name="引用清单"),
            ],
        )

    @classmethod
    def execute(cls, files_json: str) -> io.NodeOutput:
        items = _parse_items(files_json)
        images: list[dict[str, Any]] = []
        videos: list[dict[str, Any]] = []
        audios: list[dict[str, Any]] = []

        for item in items:
            path = _safe_input_path(item["name"])
            if item["kind"] == "image":
                image, _ = nodes.LoadImage().load_image(item["name"])
                images.append({**item, "image": image[:1]})
            elif item["kind"] == "video":
                components = InputImpl.VideoFromFile(str(path)).get_components()
                frames = _resample_video_to_24fps(components.images, float(components.frame_rate))
                videos.append({**item, "frames": frames, "audio": components.audio})
            else:
                audios.append({**item, "audio": _audio_dict(path)})

        manifest = _build_manifest(images, videos, audios)
        bundle = {"images": images, "videos": videos, "audios": audios, "manifest": manifest}
        return io.NodeOutput(bundle, manifest)


def _read_api_key() -> tuple[str, str]:
    value = os.environ.get("H3_OPENAI_API_KEY", "").strip()
    if value:
        return value, "环境变量 H3_OPENAI_API_KEY"
    if DEFAULT_KEY_FILE.is_file():
        value = DEFAULT_KEY_FILE.read_text(encoding="utf-8-sig").strip().splitlines()[0].strip()
        if value and not value.startswith("请"):
            return value, str(DEFAULT_KEY_FILE)
    raise RuntimeError(
        "未配置 H3_OPENAI_API_KEY。请设置环境变量，或把密钥单独写入 "
        f"{DEFAULT_KEY_FILE}；不要把密钥填进工作流。"
    )


def _api_roots(base_url: str) -> tuple[str, str]:
    base = base_url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise ValueError("base_url 必须以 http:// 或 https:// 开头")
    v1 = base if base.endswith("/v1") else base + "/v1"
    return v1 + "/responses", v1 + "/chat/completions"


def _post_json(url: str, payload: dict[str, Any], api_key: str, timeout_seconds: int) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": "ComfyUI-H3-Easy/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body[:800]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接 Prompt provider {url}: {exc.reason}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Provider 返回了非 JSON 内容: {body[:500]}") from exc


def _responses_text(data: dict[str, Any]) -> str:
    direct = data.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    chunks: list[str] = []
    for output in data.get("output", []) or []:
        for content in output.get("content", []) or []:
            text = content.get("text") if isinstance(content, dict) else None
            if isinstance(text, str):
                chunks.append(text)
    return "\n".join(chunks).strip()


def _chat_text(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        return ""
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "\n".join(
            str(part.get("text", "")) for part in content if isinstance(part, dict)
        ).strip()
    return ""


def _clean_prompt(text: str) -> str:
    value = text.strip()
    fenced = re.fullmatch(r"```(?:text|markdown)?\s*(.*?)\s*```", value, flags=re.DOTALL | re.IGNORECASE)
    return fenced.group(1).strip() if fenced else value


class H3OpenAICompatiblePromptOptimizer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="H3OpenAICompatiblePromptOptimizer",
            display_name="H3 Prompt 优化（OpenAI-compatible）",
            category="MiniMax H3/Easy",
            description="把用户想法与 H3 提示词教程、引用清单一起交给服务器配置的 OpenAI-compatible provider。地址和密钥都不保存到工作流。",
            inputs=[
                io.String.Input(
                    "user_prompt",
                    display_name="你的想法（可写“第一张图”，会自动转成 <Picture 1>）",
                    multiline=True,
                    dynamic_prompts=True,
                    default="让参考角色在清晨的工作台上醒来，环顾四周后挥手。保持角色一致，并生成自然的环境声和机械动作音。",
                ),
                io.String.Input("reference_manifest", display_name="引用清单", force_input=True),
                io.String.Input("model", display_name="模型", default="gpt-6-luna"),
                io.Combo.Input(
                    "reasoning_effort",
                    display_name="思考强度",
                    options=["none", "low", "medium", "high", "xhigh"],
                    default="xhigh",
                ),
                io.Boolean.Input("enable_optimizer", display_name="启用 Prompt 优化", default=True),
                io.Combo.Input(
                    "api_mode",
                    display_name="API 模式",
                    options=["auto", "responses", "chat_completions"],
                    default="auto",
                    advanced=True,
                ),
                io.Int.Input(
                    "timeout_seconds",
                    display_name="超时（秒）",
                    default=180,
                    min=10,
                    max=600,
                    advanced=True,
                ),
            ],
            outputs=[
                io.String.Output(display_name="优化后的 Prompt"),
                io.String.Output(display_name="调用状态"),
            ],
            has_intermediate_output=True,
        )

    @classmethod
    async def execute(
        cls,
        user_prompt: str,
        reference_manifest: str,
        model: str,
        reasoning_effort: str,
        enable_optimizer: bool,
        api_mode: str = "auto",
        timeout_seconds: int = 180,
    ) -> io.NodeOutput:
        user_prompt = user_prompt.strip()
        if not user_prompt:
            raise ValueError("请先输入视频创意或原始 Prompt")
        if not enable_optimizer:
            status = "Prompt 优化已关闭，直接使用用户输入。"
            return io.NodeOutput(user_prompt, status, ui=ui.PreviewText(user_prompt))

        api_key, key_source = _read_api_key()
        responses_url, chat_url = _api_roots(DEFAULT_PROVIDER_BASE_URL)
        prompt_guide = (
            H3_FIRST_LAST_PROMPT_GUIDE
            if reference_manifest.lstrip().startswith(FIRST_LAST_MANIFEST_PREFIX)
            else H3_PROMPT_GUIDE
        )
        request_text = (
            "Reference manifest (the only valid reference tags):\n"
            f"{reference_manifest}\n\n"
            "User request:\n"
            f"{user_prompt}"
        )
        failures: list[str] = []

        if api_mode in ("auto", "responses"):
            payload = {
                "model": model.strip(),
                "input": [
                    {"role": "system", "content": [{"type": "input_text", "text": prompt_guide}]},
                    {"role": "user", "content": [{"type": "input_text", "text": request_text}]},
                ],
                "max_output_tokens": 5500,
            }
            if reasoning_effort != "none":
                payload["reasoning"] = {"effort": reasoning_effort}
            try:
                response = await asyncio.to_thread(_post_json, responses_url, payload, api_key, timeout_seconds)
                prompt = _responses_text(response)
                if not prompt:
                    raise RuntimeError("Responses API 没有返回文本")
                prompt = _clean_prompt(prompt)
                status = f"已通过 Responses API 优化；model={model}；reasoning={reasoning_effort}；key={key_source}"
                return io.NodeOutput(prompt, status, ui=ui.PreviewText(prompt))
            except Exception as exc:
                failures.append(str(exc))
                if api_mode == "responses":
                    raise

        payload = {
            "model": model.strip(),
            "messages": [
                {"role": "system", "content": prompt_guide},
                {"role": "user", "content": request_text},
            ],
            "max_tokens": 5500,
        }
        if reasoning_effort != "none":
            payload["reasoning_effort"] = reasoning_effort
        try:
            response = await asyncio.to_thread(_post_json, chat_url, payload, api_key, timeout_seconds)
            prompt = _chat_text(response)
            if not prompt:
                raise RuntimeError("Chat Completions API 没有返回文本")
            prompt = _clean_prompt(prompt)
            fallback = "（Responses 不兼容，已自动回退）" if failures else ""
            status = f"已通过 Chat Completions API 优化{fallback}；model={model}；reasoning={reasoning_effort}；key={key_source}"
            return io.NodeOutput(prompt, status, ui=ui.PreviewText(prompt))
        except Exception as exc:
            failures.append(str(exc))
            raise RuntimeError("Prompt provider 调用失败：\n" + "\n---\n".join(failures)) from exc


register_h3_auth(PromptServer.instance, H3OpenAICompatiblePromptOptimizer.execute)


class H3EasyReferenceToVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="H3EasyReferenceToVideo",
            display_name="H3 简易多参考生成",
            category="MiniMax H3/Easy",
            description="把简易素材选择器的混合媒体包转换成 MiniMax H3 ref2va 原生条件。",
            inputs=[
                io.Clip.Input("clip"),
                io.Vae.Input("vae"),
                io.Vae.Input("audio_vae"),
                io.String.Input("prompt", display_name="最终 Prompt", force_input=True),
                H3ReferenceBundle.Input("references", display_name="参考素材包"),
                io.Int.Input("width", default=608, min=32, max=nodes.MAX_RESOLUTION, step=32),
                io.Int.Input("height", default=352, min=32, max=nodes.MAX_RESOLUTION, step=32),
                io.Int.Input("length", default=56, min=5, max=3600, step=17),
                io.Combo.Input("ref_image_size", options=["match", "max"], default="match"),
            ],
            outputs=[io.Conditioning.Output(display_name="positive"), io.Latent.Output()],
        )

    @classmethod
    def execute(cls, clip, vae, audio_vae, prompt, references, width, height, length, ref_image_size="match"):
        images = OrderedDict(
            (f"ref_image_{index}", item["image"])
            for index, item in enumerate(references.get("images", []))
        )
        videos = OrderedDict(
            (f"ref_video_{index}", item["frames"])
            for index, item in enumerate(references.get("videos", []))
        )
        video_audios = OrderedDict(
            (f"ref_video_audio_{index}", item.get("audio"))
            for index, item in enumerate(references.get("videos", []))
            if item.get("audio") is not None
        )
        audios = OrderedDict(
            (f"ref_audio_{index}", item["audio"])
            for index, item in enumerate(references.get("audios", []))
        )
        return MiniMaxH3ReferenceToVideo.execute(
            clip=clip,
            vae=vae,
            audio_vae=audio_vae,
            prompt=prompt,
            width=width,
            height=height,
            length=length,
            ref_image_size=ref_image_size,
            ref_images=images,
            ref_videos=videos,
            ref_video_audios=video_audios,
            ref_audios=audios,
        )


def _validated_output_video_path(value: str) -> Path:
    output_root = Path(folder_paths.get_output_directory()).resolve()
    path = Path(value).resolve()
    try:
        path.relative_to(output_root)
    except ValueError as exc:
        raise ValueError("高清化源视频必须位于 ComfyUI 输出目录") from exc
    if not path.is_file() or path.stat().st_size <= 0:
        raise ValueError("高清化源视频不存在或文件不完整")
    return path


def _prepare_upscale_frame(image: torch.Tensor, target_width: int, target_height: int, fit_mode: str) -> torch.Tensor:
    source_height, source_width = int(image.shape[1]), int(image.shape[2])
    target_ratio = target_width / target_height
    source_ratio = source_width / source_height
    if fit_mode == "crop":
        if source_ratio > target_ratio:
            crop_width = max(2, int(round(source_height * target_ratio)))
            left = max(0, (source_width - crop_width) // 2)
            image = image[:, :, left : left + crop_width, :]
        elif source_ratio < target_ratio:
            crop_height = max(2, int(round(source_width / target_ratio)))
            top = max(0, (source_height - crop_height) // 2)
            image = image[:, top : top + crop_height, :, :]
    return image


def _finish_upscale_frame(image: torch.Tensor, target_width: int, target_height: int, fit_mode: str) -> torch.Tensor:
    channels_first = image.movedim(-1, 1).float()
    source_height, source_width = int(image.shape[1]), int(image.shape[2])
    if fit_mode == "contain":
        scale = min(target_width / source_width, target_height / source_height)
        scaled_width = max(2, min(target_width, int(round(source_width * scale))))
        scaled_height = max(2, min(target_height, int(round(source_height * scale))))
        scaled = torch_functional.interpolate(
            channels_first, size=(scaled_height, scaled_width), mode="bicubic", align_corners=False, antialias=True
        )
        output = torch.zeros(
            (1, channels_first.shape[1], target_height, target_width), dtype=scaled.dtype, device=scaled.device
        )
        top = (target_height - scaled_height) // 2
        left = (target_width - scaled_width) // 2
        output[:, :, top : top + scaled_height, left : left + scaled_width] = scaled
    else:
        output = torch_functional.interpolate(
            channels_first, size=(target_height, target_width), mode="bicubic", align_corners=False, antialias=True
        )
    return output.movedim(1, -1).clamp_(0, 1)


def _packet_stream(container, input_stream, output_stream):
    for packet in container.demux(input_stream):
        if packet.dts is None:
            continue
        timestamp = float(packet.dts * packet.time_base)
        packet.stream = output_stream
        yield timestamp, packet


def _remux_source_audio(video_only_path: Path, source_path: Path, target_path: Path) -> None:
    with av.open(str(video_only_path)) as video_container, av.open(str(source_path)) as source_container:
        source_audio = next(iter(source_container.streams.audio), None)
        if source_audio is None:
            os.replace(video_only_path, target_path)
            return
        with av.open(str(target_path), mode="w") as output_container:
            video_input = video_container.streams.video[0]
            video_output = output_container.add_stream_from_template(video_input)
            audio_output = output_container.add_stream_from_template(source_audio)
            streams = [
                _packet_stream(video_container, video_input, video_output),
                _packet_stream(source_container, source_audio, audio_output),
            ]
            for _, packet in heapq.merge(*streams, key=lambda item: item[0]):
                output_container.mux(packet)


class H3VideoAIUpscale(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        available = [name for name in folder_paths.get_filename_list("upscale_models") if name in H3_UPSCALE_MODELS]
        return io.Schema(
            node_id="H3VideoAIUpscale",
            display_name="H3 视频 AI 高清化（流式）",
            category="MiniMax H3/Easy",
            description="逐帧 AI 超分并立即编码，保留原视频音轨，避免整段 4K 帧驻留内存。",
            inputs=[
                io.String.Input("source_path", multiline=False),
                io.Combo.Input("model_name", options=available or sorted(H3_UPSCALE_MODELS)),
                io.Int.Input("target_width", default=1920, min=320, max=3840, step=2),
                io.Int.Input("target_height", default=1080, min=320, max=3840, step=2),
                io.Combo.Input("fit_mode", options=["crop", "contain"], default="crop"),
                io.String.Input("filename_prefix", default="video/H3_Upscale"),
            ],
            is_output_node=True,
            outputs=[io.String.Output(display_name="输出文件")],
        )

    @classmethod
    def validate_inputs(cls, source_path, model_name, target_width, target_height, fit_mode, filename_prefix):
        try:
            _validated_output_video_path(source_path)
        except ValueError as exc:
            return str(exc)
        if model_name not in H3_UPSCALE_MODELS or model_name not in folder_paths.get_filename_list("upscale_models"):
            return "指定的 AI 超分模型尚未安装"
        if target_width % 2 or target_height % 2 or target_width * target_height > 3840 * 2160:
            return "目标分辨率必须为偶数，且不能超过 4K 像素量"
        if fit_mode not in {"crop", "contain"}:
            return "画面适配方式无效"
        if not str(filename_prefix).startswith("video/H3_Upscale_"):
            return "高清化输出路径无效"
        return True

    @classmethod
    def execute(cls, source_path, model_name, target_width, target_height, fit_mode, filename_prefix):
        source = _validated_output_video_path(source_path)
        target_width, target_height = int(target_width), int(target_height)
        full_folder, filename, counter, subfolder, _ = folder_paths.get_save_image_path(
            filename_prefix, folder_paths.get_output_directory(), target_width, target_height
        )
        final_path = Path(full_folder) / f"{filename}_{counter:05}_.mp4"
        temp_root = Path(folder_paths.get_temp_directory())
        temp_root.mkdir(parents=True, exist_ok=True)
        token = uuid.uuid4().hex
        video_only_path = temp_root / f"h3_upscale_{token}_video.mp4"
        remux_path = temp_root / f"h3_upscale_{token}_final.mp4"
        loader_output = UpscaleModelLoader.execute(model_name)
        upscale_model = loader_output[0]

        try:
            with av.open(str(source)) as input_container:
                input_stream = input_container.streams.video[0]
                frame_rate = input_stream.average_rate or input_stream.guessed_rate or 24
                total_frames = int(input_stream.frames or 0)
                if total_frames <= 0 and input_stream.duration:
                    total_frames = max(1, int(float(input_stream.duration * input_stream.time_base * frame_rate)))
                progress = comfy.utils.ProgressBar(max(1, total_frames))
                with av.open(str(video_only_path), mode="w") as output_container:
                    output_stream = output_container.add_stream("libx264", rate=frame_rate)
                    output_stream.width = target_width
                    output_stream.height = target_height
                    output_stream.pix_fmt = "yuv420p"
                    output_stream.options = {"preset": "fast", "crf": "18", "movflags": "+faststart"}
                    frame_index = 0
                    for frame in input_container.decode(input_stream):
                        comfy.model_management.throw_exception_if_processing_interrupted()
                        array = frame.to_ndarray(format="rgb24")
                        image = torch.from_numpy(array).unsqueeze(0).float().div_(255.0)
                        image = _prepare_upscale_frame(image, target_width, target_height, fit_mode)
                        enlarged = ImageUpscaleWithModel.execute(upscale_model, image)[0]
                        finished = _finish_upscale_frame(enlarged, target_width, target_height, fit_mode)
                        encoded_frame = av.VideoFrame.from_ndarray(
                            finished[0].mul(255).round().to(torch.uint8).cpu().numpy(), format="rgb24"
                        )
                        for packet in output_stream.encode(encoded_frame):
                            output_container.mux(packet)
                        frame_index += 1
                        progress.update_absolute(frame_index, max(frame_index, total_frames))
                        del array, image, enlarged, finished, encoded_frame
                    for packet in output_stream.encode():
                        output_container.mux(packet)

            _remux_source_audio(video_only_path, source, remux_path)
            final_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(remux_path, final_path)
        finally:
            video_only_path.unlink(missing_ok=True)
            remux_path.unlink(missing_ok=True)
            comfy.model_management.unload_model_and_clones(upscale_model.patcher)
            del upscale_model
            comfy.model_management.cleanup_models()
            comfy.model_management.soft_empty_cache()

        result = ui.SavedResult(final_path.name, subfolder, io.FolderType.output)
        return io.NodeOutput(str(final_path), ui=ui.PreviewVideo([result]))


@PromptServer.instance.routes.post("/h3_easy/upload")
async def h3_easy_upload(request):
    post = await request.post()
    upload = post.get("file")
    if upload is None or not getattr(upload, "filename", None):
        return web.json_response({"error": "缺少上传文件"}, status=400)

    original_name = Path(upload.filename).name
    kind = _kind_from_filename(original_name)
    if kind is None:
        return web.json_response({"error": f"不支持的文件类型: {original_name}"}, status=400)

    suffix = Path(original_name).suffix.lower()
    stem = re.sub(r"[^0-9A-Za-z._-]+", "_", Path(original_name).stem).strip("._") or "reference"
    filename = f"{uuid.uuid4().hex[:12]}_{stem[:80]}{'.png' if kind == 'image' else suffix}"
    subfolder = Path("h3_easy") / kind
    output_dir = Path(folder_paths.get_input_directory()) / subfolder
    output_dir.mkdir(parents=True, exist_ok=True)
    target = (output_dir / filename).resolve()
    input_root = Path(folder_paths.get_input_directory()).resolve()
    try:
        target.relative_to(input_root)
    except ValueError:
        return web.json_response({"error": "上传路径无效"}, status=403)

    try:
        if kind == "image":
            save_uploaded_image(upload.file, target)
        else:
            with target.open("wb") as destination:
                shutil.copyfileobj(upload.file, destination, length=1024 * 1024)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)

    stored_name = (subfolder / filename).as_posix()
    try:
        metadata = _media_metadata(target, kind)
    except av.error.FFmpegError as exc:
        target.unlink(missing_ok=True)
        return web.json_response({"error": f"媒体文件无法解析: {exc}"}, status=400)
    return web.json_response(
        {
            "name": stored_name,
            "original_name": original_name,
            "size": target.stat().st_size,
            **metadata,
        }
    )


@PromptServer.instance.routes.get("/h3_easy/media-info")
async def h3_easy_media_info(request):
    name = request.rel_url.query.get("name", "")
    try:
        path = _safe_input_path(name)
        kind = _kind_from_filename(path.name)
        if kind is None:
            raise ValueError("不支持的媒体类型")
        return web.json_response({"name": name, **_media_metadata(path, kind)})
    except (ValueError, FileNotFoundError, av.error.FFmpegError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


@PromptServer.instance.routes.get("/h3_easy/app")
@PromptServer.instance.routes.get("/h3_easy/app/")
async def h3_easy_app(_request):
    return web.FileResponse(H3_STUDIO_DIRECTORY / "index.html")


class H3EasyExtension(ComfyExtension):
    async def get_node_list(self):
        return [H3EasyReferenceMedia, H3OpenAICompatiblePromptOptimizer, H3EasyReferenceToVideo, H3VideoAIUpscale]


async def comfy_entrypoint() -> H3EasyExtension:
    return H3EasyExtension()
