from __future__ import annotations

import json
import os
import shutil
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = "http://127.0.0.1:8188"
COMFY_ROOT = Path(os.environ.get("H3_COMFYUI_ROOT", r"F:\ai\video\comfyui\ComfyUI_windows_portable\ComfyUI"))
SITE_PACKAGES = Path(
    os.environ.get(
        "H3_PYTHON_SITE_PACKAGES",
        str(COMFY_ROOT.parent / "python_embeded" / "Lib" / "site-packages"),
    )
)
TEMPLATE = SITE_PACKAGES / "comfyui_workflow_templates_json" / "templates" / "video_minimax_h3_r2v.json"
CUSTOM_NODE_SOURCE = ROOT / "custom_nodes" / "ComfyUI-H3-Easy"
CUSTOM_NODE_TARGET = COMFY_ROOT / "custom_nodes" / "ComfyUI-H3-Easy"
KEY_EXAMPLE_SOURCE = ROOT / "secrets" / "h3_openai_api_key.example.txt"
KEY_DIR = Path(os.environ.get("H3_AUTH_DIRECTORY", str(COMFY_ROOT.parent.parent / "secrets")))
KEY_EXAMPLE_TARGET = KEY_DIR / "h3_openai_api_key.example.txt"
AUTH_DB_TARGET = KEY_DIR / "h3_easy_auth.sqlite3"
ADMIN_PASSWORD_TARGET = KEY_DIR / "h3_easy_admin_initial_password.txt"

WORKFLOW_NAME = "MiniMax_H3_Easy_R2V_MultiReference_AutoPrompt_NoConfirm.json"
WORKFLOW_SOURCE = ROOT / "workflows" / WORKFLOW_NAME

DEFAULT_REFERENCES = json.dumps(
    [
        {
            "name": "minimax_h3_reference_robot.png",
            "original_name": "minimax_h3_reference_robot.png",
            "kind": "image",
        }
    ],
    ensure_ascii=False,
)

DEFAULT_PROMPT = (
    "使用参考图片中的角色作为唯一身份和材质依据。让它在清晨的木质工作台上醒来，"
    "环顾四周，然后朝镜头挥一次手。保持外形一致，画面自然连贯；同时生成柔和的机械提示音、"
    "伺服运动声和安静的清晨室内环境声。"
)


def _node(workflow: dict, node_id: int) -> dict:
    return next(item for item in workflow["nodes"] if item["id"] == node_id)


def _new_node(
    node_id: int,
    node_type: str,
    title: str,
    pos: list[int],
    size: list[int],
    inputs: list[dict],
    outputs: list[dict],
    widgets_values: list,
    order: int,
) -> dict:
    return {
        "id": node_id,
        "type": node_type,
        "pos": pos,
        "size": size,
        "flags": {},
        "order": order,
        "mode": 0,
        "inputs": inputs,
        "outputs": outputs,
        "properties": {"Node name for S&R": node_type},
        "widgets_values": widgets_values,
        "title": title,
    }


def _socket(name: str, socket_type: str, link: int) -> dict:
    return {"name": name, "type": socket_type, "link": link}


def _output(name: str, socket_type: str) -> dict:
    return {"name": name, "type": socket_type, "links": []}


def _refresh_links(workflow: dict) -> None:
    nodes = {item["id"]: item for item in workflow["nodes"]}
    for item in nodes.values():
        for output in item.get("outputs", []):
            output["links"] = []
        for input_item in item.get("inputs", []):
            input_item["link"] = None

    for link in workflow["links"]:
        link_id, origin_id, origin_slot, target_id, target_slot, _ = link
        nodes[origin_id]["outputs"][origin_slot].setdefault("links", []).append(link_id)
        nodes[target_id]["inputs"][target_slot]["link"] = link_id

    for item in nodes.values():
        for output in item.get("outputs", []):
            if not output.get("links"):
                output["links"] = None


def validate_workflow(workflow: dict) -> None:
    nodes = {item["id"]: item for item in workflow["nodes"]}
    link_ids: set[int] = set()
    for link in workflow["links"]:
        if not isinstance(link, list) or len(link) != 6:
            raise ValueError(f"invalid link record: {link!r}")
        link_id, origin_id, origin_slot, target_id, target_slot, _ = link
        if origin_id not in nodes or target_id not in nodes:
            raise ValueError(f"link {link_id} references a missing node")
        if origin_slot >= len(nodes[origin_id].get("outputs", [])):
            raise ValueError(f"link {link_id} has an invalid origin slot")
        if target_slot >= len(nodes[target_id].get("inputs", [])):
            raise ValueError(f"link {link_id} has an invalid target slot")
        link_ids.add(link_id)
    for item in nodes.values():
        for input_item in item.get("inputs", []):
            if input_item.get("link") is not None and input_item["link"] not in link_ids:
                raise ValueError(f"node {item['id']} references missing input link")


def build_workflow() -> dict:
    workflow = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    workflow["id"] = "146acf31-c9fc-4c8e-92ae-559cf74af315"
    workflow["revision"] = 0
    workflow["last_node_id"] = 143
    workflow["last_link_id"] = 293

    removed_nodes = {116, 117, 136, 137, 138, 139, 140}
    removed_links = {270, 271, 272, 273, 274, 275, 276, 277, 278, 279, 282}
    workflow["nodes"] = [item for item in workflow["nodes"] if item["id"] not in removed_nodes]
    workflow["links"] = [link for link in workflow["links"] if link[0] not in removed_links]

    positions = {
        127: [-2210, 4890],
        128: [-2210, 5040],
        119: [-2210, 5210],
        120: [-2210, 5330],
        115: [-2210, 5660],
        132: [-2210, 5890],
        131: [-2210, 6010],
        129: [80, 4890],
        126: [80, 5030],
        123: [80, 5160],
        124: [80, 5290],
        125: [520, 5050],
        122: [840, 4930],
        121: [840, 5090],
        130: [1130, 5000],
        92: [1460, 5000],
    }
    for node_id, position in positions.items():
        _node(workflow, node_id)["pos"] = position

    _node(workflow, 92)["widgets_values"] = ["video/MiniMax_H3_Easy_R2V_AutoPrompt", "auto", "auto"]
    _node(workflow, 92)["title"] = "输出视频（原生音频）"
    _node(workflow, 115)["widgets_values"] = ["16:9 (Widescreen)", 0.2, 32]
    _node(workflow, 115)["title"] = "分辨率（默认 608×352 快速测试）"
    _node(workflow, 132)["widgets_values"] = [2]
    _node(workflow, 132)["title"] = "时长（秒）"
    _node(workflow, 124)["widgets_values"] = ["beta", 8, 1]
    _node(workflow, 124)["title"] = "采样（beta / 8 步）"
    _node(workflow, 129)["widgets_values"] = [1785744058, "randomize"]

    picker = _new_node(
        141,
        "H3EasyReferenceMedia",
        "① 一次选择多种参考素材（9图 / 3视频 / 3音频，总数≤12）",
        [-1770, 5640],
        [500, 330],
        [],
        [_output("参考素材包", "H3_REFERENCE_BUNDLE"), _output("引用清单", "STRING")],
        [DEFAULT_REFERENCES],
        9,
    )
    optimizer = _new_node(
        142,
        "H3OpenAICompatiblePromptOptimizer",
        "② 自动优化 Prompt（运行后下方可查看/复制；无需确认）",
        [-1190, 5640],
        [620, 790],
        [_socket("reference_manifest", "STRING", 291)],
        [_output("优化后的 Prompt", "STRING"), _output("调用状态", "STRING")],
        [
            DEFAULT_PROMPT,
            "gpt-6-luna",
            "xhigh",
            True,
            "auto",
            180,
        ],
        10,
    )
    easy = _new_node(
        143,
        "H3EasyReferenceToVideo",
        "③ MiniMax H3 多参考生成（直接执行）",
        [-500, 4890],
        [500, 410],
        [
            _socket("clip", "CLIP", 283),
            _socket("vae", "VAE", 284),
            _socket("audio_vae", "VAE", 285),
            _socket("prompt", "STRING", 286),
            _socket("references", "H3_REFERENCE_BUNDLE", 287),
            _socket("width", "INT", 288),
            _socket("height", "INT", 289),
            _socket("length", "INT", 290),
        ],
        [_output("positive", "CONDITIONING"), _output("LATENT", "LATENT")],
        ["", 608, 352, 56, "match"],
        11,
    )
    workflow["nodes"].extend([picker, optimizer, easy])

    workflow["links"].extend(
        [
            [283, 128, 0, 143, 0, "CLIP"],
            [284, 119, 0, 143, 1, "VAE"],
            [285, 120, 0, 143, 2, "VAE"],
            [286, 142, 0, 143, 3, "STRING"],
            [287, 141, 0, 143, 4, "H3_REFERENCE_BUNDLE"],
            [288, 115, 0, 143, 5, "INT"],
            [289, 115, 1, 143, 6, "INT"],
            [290, 131, 1, 143, 7, "INT"],
            [291, 141, 1, 142, 0, "STRING"],
            [292, 143, 0, 126, 1, "CONDITIONING"],
            [293, 143, 1, 125, 4, "LATENT"],
        ]
    )
    workflow["groups"] = [
        {"id": 1, "title": "模型（全部位于 F: 固态硬盘）", "bounding": [-2250, 4810, 720, 650], "color": "#3f789e", "flags": {}},
        {"id": 2, "title": "用户输入：选素材、写想法、切换 LLM", "bounding": [-2250, 5550, 1680, 930], "color": "#8b5a9e", "flags": {}},
        {"id": 3, "title": "H3 条件生成", "bounding": [-540, 4810, 580, 610], "color": "#3f789e", "flags": {}},
        {"id": 4, "title": "采样", "bounding": [40, 4810, 730, 650], "color": "#3f789e", "flags": {}},
        {"id": 5, "title": "解码与保存", "bounding": [800, 4810, 980, 420], "color": "#3f789e", "flags": {}},
    ]
    workflow["extra"]["ds"] = {"scale": 0.82, "offset": [2290, -4730]}
    workflow["extra"]["frontendVersion"] = "1.47.12"

    _refresh_links(workflow)
    validate_workflow(workflow)
    return workflow


def _post_user_file(path: str, value: dict) -> dict:
    encoded = urllib.parse.quote(path, safe="")
    request = urllib.request.Request(
        f"{SERVER}/userdata/{encoded}?overwrite=true&full_info=true",
        data=json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _get_user_file(path: str) -> dict:
    encoded = urllib.parse.quote(path, safe="")
    with urllib.request.urlopen(f"{SERVER}/userdata/{encoded}", timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def install() -> None:
    if not COMFY_ROOT.joinpath("main.py").is_file():
        raise FileNotFoundError(f"ComfyUI not found: {COMFY_ROOT}; set H3_COMFYUI_ROOT")
    if not TEMPLATE.is_file():
        raise FileNotFoundError(
            f"MiniMax H3 workflow template not found: {TEMPLATE}; "
            "update ComfyUI or set H3_PYTHON_SITE_PACKAGES"
        )
    CUSTOM_NODE_TARGET.mkdir(parents=True, exist_ok=True)
    shutil.copytree(CUSTOM_NODE_SOURCE, CUSTOM_NODE_TARGET, dirs_exist_ok=True)
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(KEY_EXAMPLE_SOURCE, KEY_EXAMPLE_TARGET)

    workflow = build_workflow()
    WORKFLOW_SOURCE.write_text(
        json.dumps(workflow, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    result = _post_user_file(f"workflows/{WORKFLOW_NAME}", workflow)
    saved = _get_user_file(f"workflows/{WORKFLOW_NAME}")
    validate_workflow(saved)

    index = _get_user_file("workflows/.index.json")
    workflow_path = f"workflows/{WORKFLOW_NAME}"
    favorites = index.setdefault("favorites", [])
    if workflow_path not in favorites:
        favorites.append(workflow_path)
    _post_user_file("workflows/.index.json", index)

    print(f"CUSTOM_NODE_OK {CUSTOM_NODE_TARGET}")
    print(f"KEY_EXAMPLE_OK {KEY_EXAMPLE_TARGET}")
    print(f"AUTH_DB_RUNTIME_ONLY {AUTH_DB_TARGET}")
    print(f"ADMIN_PASSWORD_RUNTIME_ONLY {ADMIN_PASSWORD_TARGET}")
    print(f"WORKFLOW_OK {result['path']} nodes={len(saved['nodes'])} links={len(saved['links'])}")
    print("RESTART_REQUIRED ComfyUI must restart before the three H3 Easy nodes are available")


if __name__ == "__main__":
    install()
