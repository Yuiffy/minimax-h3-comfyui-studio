# Tela 本地创作台

此分支提供基于 Tela 原生推理的本机工作台。浏览器可提交文生图、参考图生图、文生视频、首帧、尾帧、首尾帧与多参考视频。队列依次运行 GPU 任务，每个任务保存参数、日志和输出。本机界面与 API 都通过 `127.0.0.1` 提供。

## Windows 安装

1. 下载 [Tela v0.4.10 Windows 发行包](https://github.com/sfumato-ai/tela/releases/tag/v0.4.10)，核对 `SHA256SUMS.txt`，解压到 `F:\ai\video\tela-release-v0.4.10`。确认 NVIDIA 驱动可运行 CUDA 12.8，FFmpeg 在 PATH 上。
2. 在 `F:\ai\video\tela-runtime\models` 下按表放置模型。也可用启动器的 `-InstallRoot` 更换 F 盘安装位置。RTX 50 系列使用 NVFP4 配置。

| 目录 | 文件 | 来源 |
| --- | --- | --- |
| `diffusion_models` | `minimax-h3-fl2va-nvfp4.safetensors`、`minimax-h3-ref2va-nvfp4.safetensors`、`minimax-h3-image-nvfp4.safetensors` | [Sfumato NVFP4](https://huggingface.co/sfumato-ai/MiniMax-H3-NVFP4/tree/main/dit) |
| `text_encoders` | `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` | [Comfy-Org H3](https://huggingface.co/Comfy-Org/MiniMax-H3) |
| `vae` | `minimax_h3_video_vae_int8_convrot.safetensors`、`minimax_h3_audio_vae_fp32.safetensors` | [Comfy-Org H3](https://huggingface.co/Comfy-Org/MiniMax-H3) |
| `vae` | `ostris_h3_image_vae_fp16.safetensors` | [Ostris 图像 VAE](https://huggingface.co/ostris/ostris_h3_image_vae) |
| `loras` | `minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors`，用于 FL2VA Turbo | [LightX2V Turbo](https://huggingface.co/lightx2v/Minimax-h3-Turbo) |

3. 在本仓库根目录运行以下命令。

```powershell
$env:UV_CACHE_DIR = 'F:\ai\cache\uv'
uv venv F:\ai\video\tela-runtime\studio-venv
uv pip install --python F:\ai\video\tela-runtime\studio-venv\Scripts\python.exe -r requirements-tela.txt
.\tools\start_tela_studio.ps1
```

打开 [本机创作台](http://127.0.0.1:8188/h3_easy/app)。上传素材、模型缓存、生成任务和输出都位于 `tela-runtime\studio-data`。服务默认给推理设置 12GB 显存预算。旧 ComfyUI 的账户、任务和输出留在原服务的数据目录，可按原 README 使用独立端口启动。

## 模式与参数

| 模式 | 输入与参数 |
| --- | --- |
| FL2VA | 首帧、尾帧均可选。同一张图片可同时用作首尾帧。默认 Turbo 8 步，也可选基础采样。 |
| Ref2VA | 最多九张图、一个视频导引和一个音频文件。用 `<Picture 1>` 等按序引用图片。可单独调整每份参考的尺寸。 |
| H3-Image | 文本或参考图，使用原生 PDD 调度。 |

可以指定尺寸和种子。视频另外可选时长、自动生成声音或静音、多参考导引声音、编码质量。基础采样还提供步数、CFG 和负面提示词。视频时长以 24fps、`17k+5` 帧为单位。

## 本机 API

上传使用 `POST /api/media?filename=example.png`，请求体为原始文件，Content-Type 为 `application/octet-stream`。返回的 ID 可以用于 `POST /api/jobs` 的 `first_frame`、`last_frame` 或 `refs: [{"id":"…","size":"0.23mp"}]`。

任务接受 `mode`、`prompt`、`width`、`height`、`frames`、`seed`、`profile`、`steps`、`audio`、`cfg`、`negative` 和 `crf`。传入 UUID 可在通信中断后安全重复提交相同请求。`GET /api/jobs/{id}` 查询任务，生成完成后通过 `GET /api/jobs/{id}/output` 下载。用 `GET /health` 查看模型是否已就绪。
