from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path


SERVER = "http://127.0.0.1:8188"
TEMPLATE_DIR = Path(
    r"F:\ai\video\comfyui\ComfyUI_windows_portable\python_embeded\Lib"
    r"\site-packages\comfyui_workflow_templates_json\templates"
)

FIRST_LAST_NAME = "MiniMax_H3_First_Last_Frame_Verified_Quick_Sample.json"
R2V_NAME = "MiniMax_H3_R2V_Reference_9Img_3Video_3Audio_Sample.json"

ROBOT_PROMPT = (
    "A cinematic close-up of a tiny brass robot waking on a wooden workbench at dawn. "
    "It looks around, waves once, and a warm sunbeam catches floating dust. Locked camera, "
    "realistic metal reflections. Audio: a soft mechanical chime, quiet servo movements, "
    "and gentle morning room ambience. No text, subtitles, logos, or watermark."
)

R2V_PROMPT = (
    "Use <Picture 1> as the exact character and material reference. The tiny brass robot "
    "wakes on a wooden workbench at dawn, looks around, and waves once. Keep the same face, "
    "proportions, blue glowing eyes, and brass surface. Locked cinematic camera, warm "
    "sunbeam and floating dust. Audio: a soft mechanical chime, quiet servo movements, "
    "and gentle morning room ambience. No text, subtitles, logos, or watermark."
)


def node(workflow: dict, node_id: int) -> dict:
    return next(item for item in workflow["nodes"] if item["id"] == node_id)


def load_template(name: str) -> dict:
    return json.loads((TEMPLATE_DIR / name).read_text(encoding="utf-8"))


def request_user_file(path: str) -> dict:
    encoded = urllib.parse.quote(path, safe="")
    with urllib.request.urlopen(f"{SERVER}/userdata/{encoded}", timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def post_user_file(path: str, value: dict) -> dict | str:
    encoded = urllib.parse.quote(path, safe="")
    payload = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    request = urllib.request.Request(
        f"{SERVER}/userdata/{encoded}?overwrite=true&full_info=true",
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def validate_links(workflow: dict) -> None:
    node_ids = {item["id"] for item in workflow["nodes"]}
    link_ids: set[int] = set()
    for link in workflow["links"]:
        if not isinstance(link, list) or len(link) < 6:
            raise ValueError(f"invalid ComfyUI link record: {link!r}")
        link_id, origin_id, _, target_id, _, _ = link[:6]
        if origin_id not in node_ids or target_id not in node_ids:
            raise ValueError(f"link {link_id} references a missing node")
        link_ids.add(link_id)

    for item in workflow["nodes"]:
        for input_item in item.get("inputs", []):
            link_id = input_item.get("link")
            if link_id is not None and link_id not in link_ids:
                raise ValueError(
                    f"node {item['id']} input {input_item['name']} references missing link {link_id}"
                )


def build_first_last() -> dict:
    workflow = load_template("video_minimax_h3_t2v.json")
    workflow["id"] = "388e7ef0-ec12-43a9-a706-0775281ffd38"

    main = node(workflow, 105)
    main["title"] = "MiniMax H3 — First Frame / Last Frame（首尾帧，可选）"
    main["widgets_values"][0] = ROBOT_PROMPT
    main["widgets_values"][1:5] = [608, 352, 2, 1785744058]

    node(workflow, 115)["widgets_values"] = ["16:9 (Widescreen)", 0.2, 32]
    node(workflow, 92)["widgets_values"][0] = "video/MiniMax_H3_first_last_frame_sample"

    note = node(workflow, 116)
    note["title"] = "说明：First Frame / Last Frame 工作流"
    note["widgets_values"][0] = """# MiniMax H3 — First Frame / Last Frame（首尾帧）

这是 **FL2VA 首帧/尾帧工作流**：

- 两个图都不接：文生视频
- 只接 First Frame：单图生视频
- First + Last 都接：首尾关键帧控制

本机 RTX 5090 / ComfyUI 0.30.1 已验证；默认约 2 秒、8 步、0.2 MP，并生成原生音频。"""

    subgraph = workflow["definitions"]["subgraphs"][0]
    subgraph["name"] = "First / Last Frame to Video (MiniMax H3)"
    inner_by_id = {item["id"]: item for item in subgraph["nodes"]}
    inner_by_id[9]["widgets_values"][1] = 8
    inner_by_id[15]["widgets_values"][0] = 1785744058
    inner_by_id[104]["title"] = "First Frame / Last Frame（首尾帧）"
    validate_links(workflow)
    return workflow


def build_r2v() -> dict:
    workflow = load_template("video_minimax_h3_r2v.json")
    workflow["id"] = "ef91807b-9f9b-4bee-9fb1-3c8d4dd30db4"
    workflow["nodes"] = [item for item in workflow["nodes"] if item["id"] != 139]
    workflow["links"] = [link for link in workflow["links"] if link[0] != 282]

    node(workflow, 115)["widgets_values"] = ["16:9 (Widescreen)", 0.2, 32]
    node(workflow, 92)["widgets_values"][0] = "video/MiniMax_H3_R2V_reference_sample"
    node(workflow, 124)["widgets_values"] = ["beta", 8, 1]
    node(workflow, 132)["widgets_values"][0] = 2
    node(workflow, 129)["widgets_values"][0] = 1785744058

    image_loader = node(workflow, 137)
    image_loader["title"] = "Reference Image 1 — <Picture 1>"
    image_loader["widgets_values"][0] = "minimax_h3_reference_robot.png"

    prompt = node(workflow, 138)
    prompt["widgets_values"][0] = R2V_PROMPT

    reference = node(workflow, 136)
    reference["title"] = "MiniMax H3 R2V — 最多 9图 / 3视频 / 3音频（建议合计≤12）"
    reference["widgets_values"] = ["", 608, 352, 56, "match"]
    reference["inputs"] = [
        item for item in reference["inputs"] if item["name"] != "ref_images.ref_image_2"
    ]
    next_image = next(
        item for item in reference["inputs"] if item["name"] == "ref_images.ref_image_1"
    )
    next_image["link"] = None

    note = node(workflow, 116)
    note["title"] = "说明：R2V 多参考输入（9图 / 3视频 / 3音频）"
    note["widgets_values"][0] = """# MiniMax H3 R2V 多参考工作流

- **参考图片：最多 9 张**，提示词中写 `<Picture 1>` … `<Picture 9>`
- **参考视频：最多 3 个**，提示词中写 `<Video 1>` … `<Video 3>`；每个视频可配同编号音轨
- **独立参考音频：最多 3 个**，提示词中写 `<Audio 1>` … `<Audio 3>`
- 节点输入槽会自动增长：接入当前空槽后，会出现下一个空槽
- 官方 ComfyUI 节点分别限制为 9 / 3 / 3，没有内置“合计 12”校验；按项目规格建议总参考素材控制在 12 个以内

当前已接入 1 张本机有效示例图，使用专用 `ref2va` 权重；默认 2 秒、8 步、0.2 MP、`beta` 调度器和原生音频。"""

    validate_links(workflow)
    return workflow


def install() -> None:
    workflows = {
        FIRST_LAST_NAME: build_first_last(),
        R2V_NAME: build_r2v(),
    }
    for name, workflow in workflows.items():
        path = f"workflows/{name}"
        result = post_user_file(path, workflow)
        saved = request_user_file(path)
        validate_links(saved)
        print(
            f"WORKFLOW_OK path={result['path']} nodes={len(saved['nodes'])} "
            f"links={len(saved['links'])} arrays={all(isinstance(x, list) for x in saved['links'])}"
        )

    index = request_user_file("workflows/.index.json")
    old_name = "workflows/MiniMax_H3_T2V_Verified_Quick_Sample.json"
    favorites = [item for item in index.get("favorites", []) if item != old_name]
    for name in workflows:
        value = f"workflows/{name}"
        if value not in favorites:
            favorites.append(value)
    index["favorites"] = favorites
    post_user_file("workflows/.index.json", index)
    print("FAVORITES_OK " + " | ".join(favorites))


if __name__ == "__main__":
    install()
