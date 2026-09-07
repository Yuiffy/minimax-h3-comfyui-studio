# MiniMax H3 ComfyUI Studio

面向内部局域网的 MiniMax H3 视频创作台。项目在本机 ComfyUI 上运行，把节点工作流封装成接近聊天产品的网页：用户输入视频需求、添加素材、连续提交任务，ComfyUI 在 GPU 上排队生成带原生音频的视频。

当前部署同时支持：

- 多参考素材：最多 9 张图片、3 个视频、3 个音频，总数不超过 12 个；
- 首尾帧：首帧必选、尾帧可选，使用 H3 FL2VA 模型生成自然衔接；
- OpenAI-compatible 大模型自动优化 Prompt，可切换模型和思考强度，并在任务卡查看/复制模型实际使用的 Prompt；
- 快速、均衡、原生高画质三档分辨率，2–30 秒时长和 4–16 步采样；
- 已完成视频可另建 AI 高清化任务，输出标准 1080p、1440p 或 4K，保留原片和音轨；
- 多任务全局排队、队位与等待预估、实时/最终耗时、取消、历史恢复、复用设置、成片预览与下载；
- 支持可移动、可自由缩放和画中画的视频浮窗，列表刷新不会重建正在播放的视频；
- 局域网账号、自助注册、管理员视图和按用户隔离的素材、任务、Prompt 与视频。

## 使用入口

- 本机：<http://127.0.0.1:8188/h3_easy/app>
- 当前局域网：<http://192.168.19.69:8188/h3_easy/app>
- 管理员在本机登录后可以从网页右上角打开完整 ComfyUI 节点界面。

普通用户在登录页自助注册即可。自助注册只会创建普通用户，不能获得管理员权限。管理员可以在网页的“用户管理”中创建、停用账号或重置密码。

## 规格、耗时与排队

生成设置提供三档 H3 生成网格：快速档沿用约 `608×352` 的轻量规格，均衡档约 `896×512`，原生高画质档的 16:9 为 H3 节点默认的 `1344×768`；其他画面比例会使用像素量接近、且宽高均为 32 倍数的尺寸。`1366×768` 是常见显示器分辨率，但 1366 不能被 32 整除，不适合作为 H3 潜空间网格，因此这里使用 `1344×768`。需要标准交付尺寸时，在视频完成后使用 AI 高清化。

时长可选 2、4、6、8、10、12、15、20 或 30 秒。ComfyUI H3 原生节点将约 5–15 秒标为训练范围，20/30 秒会在页面明确标为实验生成，可能更慢、占用更多显存或不如训练范围稳定。

页面会按“宽 × 高 × 帧数 × 步数”限制本机危险组合，并动态禁用当前画质和步数下超过安全负载的时长。以原生 16:9、12 步为例，当前上限约为 6 秒；如需长视频，先降低生成档位或采样步数，再对满意成片单独高清化。浏览器和服务端都会校验，不能通过手工构造请求绕过。

AI 润色和单 GPU 生成分别使用先进先出队列。点击提交后，网页只等待本机服务确认任务已经持久化，不再等待大模型返回；输入区和提交按钮会立即恢复，可以继续构思并提交下一条。润色完成后任务会自动进入 ComfyUI GPU 队列。页面只公开全局数量和等待预估，不公开其他用户的任务内容。每个用户可取消自己的润色中或生成排队任务，也可中止自己正在生成的任务；管理员可管理全部任务。

耗时数据保存在运行目录的 `h3_easy_auth.sqlite3` 中。服务记录任务开始、结束和取消时间，并按分辨率、帧数和采样步数，以本机已完成任务的中位速度估算生成时间。任务提交前会显示预计生成耗时、前方任务数和预计等待时间；任务列表会显示已耗时、预计剩余时间或最终实际耗时。样本越多，预估通常越稳定。

## AI 高清化与视频预览

已完成任务的卡片提供“AI 扩分辨率”。点击后可选择：

- 标准 1080p、1440p 或 4K；
- 自动模型、Real-ESRGAN 通用 2× / 4×，或动漫视频 4×；
- 轻微中心裁切并填满标准比例，或完整保留画面并按需留黑边。

高清化是独立的 ComfyUI 任务，与视频生成共用全局队列，因此有独立的排队、耗时、历史和取消状态。处理按单帧读取、AI 放大、立即编码的方式进行，不把整段 4K 帧留在内存；输出为 H.264 MP4，并复用原视频音轨。原片不会覆盖。

任务卡的视频使用浏览器分段读取并关闭循环播放。定时同步只更新状态发生变化的卡片，不会每 5 秒重建所有 `<video>`。点击“浮窗预览”可得到可拖动、右下角可缩放的独立播放器，也可进入浏览器画中画。

## 隐私模型

同一局域网中的普通用户只能访问自己的：

- 上传图片、视频和音频；
- 任务及其中间优化 Prompt；
- 生成的视频文件。

管理员可以查看所有 H3 用户的任务与视频。未登录用户和普通用户不能绕过网页读取 ComfyUI 原生 `/queue`、`/history`、`/view` 或完整节点界面。隐私版集成接口是：

- `/h3_easy/api/queue`
- `/h3_easy/api/history`
- `/h3_easy/api/history/{prompt_id}`

`127.0.0.1` 是管理员恢复入口。该设计用于可信内部局域网，不应把 8188 端口直接暴露到公网。更多边界见 [SECURITY.md](SECURITY.md)。

## Prompt 优化

参考素材模式的优化规则依据 MiniMax 官方 [Full-Reference Mode Rewrite Output Format Guide](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md)，会把“第一张图”“第二个视频”等自然描述转换成模型需要的引用标记。

首尾帧模式使用独立规则：图片通过 `first_frame` / `last_frame` 原生输入传入，不会在 Prompt 中错误生成 `<Picture>` 标签。

默认提交流程会先把用户输入、素材清单和待运行工作流持久化到 SQLite 的 AI 润色队列，然后立即释放网页输入区。任务卡会显示“等待 AI 润色”或“AI 润色中”；润色完成后保存模型实际使用的 Prompt，并自动转入 ComfyUI 生成队列。此时即可在任务卡中查看或复制 AI 润色 Prompt，不需要等视频生成结束。刷新网页不会丢失润色任务，服务重启后也会从 SQLite 恢复；取消过的任务不会在迟到的 Provider 响应返回后进入生成队列。

少数熟悉 H3 格式的用户可以展开输入区下方的“Prompt 高级输入”，勾选“跳过 AI 润色”，直接填写模型最终使用的原始 Prompt。多参考模式必须使用素材卡片对应的 `<Picture N>`、`<Video N>`、`<Audio N>` 标签；首尾帧模式的图片通过专用输入传入，不应写这些标签。手动模式会忽略 Prompt 模型和思考强度，但仍会保存、展示和复用实际 Prompt。

当前服务端默认配置：

```text
base_url = http://154.89.152.240:8080
model = gpt-5.6-luna
reasoning_effort = xhigh
```

密钥不会写进网页、工作流或 Git 仓库。放在：

```text
F:\ai\video\comfyui\secrets\h3_openai_api_key.txt
```

文件第一行只写 API Key。也可以在启动 ComfyUI 前设置 `H3_OPENAI_API_KEY`；Provider 地址可通过 `H3_OPENAI_BASE_URL` 覆盖。

## 当前本机目录

本项目的安装与下载脚本是为当前 Windows 主机编写的，默认目录如下：

```text
ComfyUI        F:\ai\video\comfyui\ComfyUI_windows_portable\ComfyUI
Python         F:\ai\video\comfyui\ComfyUI_windows_portable\python_embeded\python.exe
模型           F:\ai\video\comfyui\ComfyUI_windows_portable\ComfyUI\models
输入素材       F:\ai\video\temp\inputs
输出视频       F:\ai\video\outputs
运行密钥/账号  F:\ai\video\comfyui\secrets
```

`F:` 是 Samsung NVMe 固态硬盘。模型不会下载到机械盘，也不会提交到 Git。

## 所需模型

模型来自 `Comfy-Org/MiniMax-H3`，当前脚本会下载并校验以下文件，总量约 59 GiB：

| 目录 | 文件 | 用途 |
|---|---|---|
| `models/diffusion_models` | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | 多参考素材生成 |
| `models/diffusion_models` | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | 文生视频、首帧、首尾帧生成 |
| `models/text_encoders` | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | H3 文本编码器 |
| `models/vae` | `minimax_h3_video_vae_fp16.safetensors` | 视频 VAE |
| `models/vae` | `minimax_h3_audio_vae_fp32.safetensors` | 音频 VAE |

AI 高清化还需要三个体积较小的 Real-ESRGAN 权重：

| 目录 | 文件 | 用途 |
|---|---|---|
| `models/upscale_models` | `RealESRGAN_x2plus.pth` | 通用 2× |
| `models/upscale_models` | `RealESRGAN_x4plus.pth` | 通用 4× |
| `models/upscale_models` | `realesr-animevideov3.pth` | 动漫视频 4× |

下载脚本支持断点续传和 SHA-256 校验：

```powershell
& "F:\ai\video\comfyui\ComfyUI_windows_portable\python_embeded\python.exe" `
  ".\tools\download_minimax_h3.py"
```

下载依赖 `curl.exe`。如 Hugging Face 需要认证，可提前设置 `HF_TOKEN` 或 `HUGGINGFACE_HUB_TOKEN`。代理速度由系统网络/Clash TUN 决定，脚本不强制覆盖代理设置。

高清化模型同样下载到 `F:` 固态盘，并校验发布文件大小和 SHA-256：

```powershell
python ".\tools\download_h3_upscale_models.py"
```

## 安装和更新

前提：ComfyUI 正在 `127.0.0.1:8188` 运行，并已包含 MiniMax H3 原生节点。

1. 克隆仓库：

   ```powershell
   git clone https://github.com/ShuZhiYunKang/minimax-h3-comfyui-studio.git
   cd minimax-h3-comfyui-studio
   ```

2. 按上一节下载模型，或确认五个模型已存在。

3. 安装自定义节点和示例工作流：

   ```powershell
   & "F:\ai\video\comfyui\ComfyUI_windows_portable\python_embeded\python.exe" `
     ".\tools\install_h3_easy.py"
   ```

4. 重启 ComfyUI，再访问 `/h3_easy/app`。

当前主机建议使用稳定启动参数，避免 H3 大模型同时占用大量锁页内存和任务缓存：

```powershell
powershell -ExecutionPolicy Bypass -File ".\tools\configure_comfy_safety.ps1"
```

脚本为启动命令加入 `--fast-disk --cache-none --disable-pinned-memory --async-offload 1 --reserve-vram 2`。应在队列为空时执行并重启 ComfyUI；`--fast-disk` 的卸载目录仍是 `F:` NVMe。

安装器会：

- 把 `custom_nodes/ComfyUI-H3-Easy` 同步到 ComfyUI；
- 安装并收藏可复用的多参考示例工作流；
- 保留运行时密钥、账号数据库和管理员密码文件，不将其写回仓库。

以后拉取更新时执行：

```powershell
git pull --ff-only
& "F:\ai\video\comfyui\ComfyUI_windows_portable\python_embeded\python.exe" `
  ".\tools\install_h3_easy.py"
```

然后重启 ComfyUI。只修改 `web/app` 静态文件时通常刷新网页即可，但涉及 Python 节点、路由、账号或隐私逻辑时必须重启。

## 初始管理员

首次启用隐私模式时会创建：

```text
username = admin
```

随机初始密码只写入：

```text
F:\ai\video\comfyui\secrets\h3_easy_admin_initial_password.txt
```

该文件以及 `h3_easy_auth.sqlite3` 不能提交、发送或放进共享目录。本机 `127.0.0.1` 可作为管理员恢复通道。

## 仓库结构

```text
custom_nodes/ComfyUI-H3-Easy/  ComfyUI 节点、隐私服务和 H3 网页
workflows/                     ComfyUI 工作流及 API 烟雾测试图
tools/                         模型下载、安装、密钥配置和测试脚本
secrets/                       仅保留无密钥的示例文件
SECURITY.md                    安全边界与部署提醒
```

核心文件：

- `custom_nodes/ComfyUI-H3-Easy/__init__.py`：素材解析、Prompt 优化与 H3 条件节点；
- `custom_nodes/ComfyUI-H3-Easy/h3_auth.py`：账号、Session、权限、任务归属及受保护文件接口；
- `custom_nodes/ComfyUI-H3-Easy/web/app/`：创作台前端；
- `tools/install_h3_easy.py`：当前主机的一键同步安装脚本。
- `tools/download_h3_upscale_models.py`：高清化模型下载、断点续传和哈希校验；
- `tools/configure_comfy_safety.ps1`：为当前 Windows 启动脚本设置稳定性参数。

## 验证与排查

基础语法检查：

```powershell
node --check ".\custom_nodes\ComfyUI-H3-Easy\web\app\app.js"
& "F:\ai\video\comfyui\ComfyUI_windows_portable\python_embeded\python.exe" `
  -m py_compile `
  ".\custom_nodes\ComfyUI-H3-Easy\__init__.py" `
  ".\custom_nodes\ComfyUI-H3-Easy\h3_auth.py"
```

常见问题：

- 页面一直显示正在连接：确认 ComfyUI 监听 `0.0.0.0:8188`，并检查 Windows 防火墙；
- 局域网页面仍是旧版本：执行安装脚本后强制刷新浏览器；
- Prompt provider 报错：检查服务器端 API Key、`H3_OPENAI_BASE_URL` 和代理连接；
- 模型不存在：核对模型文件名和上表目录，重新运行下载校验脚本；
- 大任务后整机无响应或自动重启：先确认服务使用安全启动参数，并参考下方“RTX 5090 连续生成稳定性”限制功率后复测；不要运行页面已标记为超过安全负载的组合；
- 普通用户无法打开节点界面：这是隐私模式的预期行为，完整 ComfyUI 仅管理员可用；
- 登录页同时显示登录和注册：强制刷新，确保已加载最新 `app.css`。

### RTX 5090 连续生成稳定性

当前主机曾在多个 H3 任务连续生成时发生无蓝屏自动重启。现场记录为 `Kernel-Power 41`、`BugcheckCode = 0`，重启前还出现过 Windows 虚拟内存过低警告；ComfyUI 没有记录 CUDA、显卡驱动或 Python 执行错误。这类现象说明 H3 连续满载是触发条件，但不能仅凭日志区分电源瞬态、供电保护和内存提交压力。

本机 RTX 5090 默认功率上限为 575 W。将上限临时降至 450 W 后，已连续完成 3 个任务（1 个 10 秒/8 步、2 个 6 秒/12 步），未再自动重启。可用管理员 PowerShell 执行：

```powershell
# 查看当前、默认和允许的功率范围
nvidia-smi --query-gpu=name,power.limit,power.default_limit,power.min_limit,power.max_limit --format=csv,noheader

# 本机已验证的诊断/缓解值
nvidia-smi -pl 450

# 恢复本机默认值
nvidia-smi -pl 575
```

功率限制可能在 Windows 重启或显卡驱动重载后恢复默认值，开始长队列前应重新查询确认。分页文件应保持系统管理并预留足够磁盘空间；若 450 W 下仍自动重启，应停止长队列，继续检查电源、12V-2x6 供电连接、主板/BIOS 和内存稳定性，而不是把它当作普通 ComfyUI 任务失败。

## 版本与敏感信息

开发修改通过 Git 提交保存，远端是组织私有仓库：

<https://github.com/ShuZhiYunKang/minimax-h3-comfyui-studio>

`.gitignore` 已排除以下内容：

- API Key、环境变量和运行时账号数据库；
- 管理员初始密码；
- H3 模型及其他大模型权重；
- 上传素材、输出视频、音频和日志；
- Python 缓存。

提交前仍应执行 `git status` 并检查 staged diff；不要依赖 `.gitignore` 替代人工检查。
