# MiniMax H3 ComfyUI Studio

本分支新增 Tela 本机创作台，支持生图、首尾帧和多参考视频。安装方式和参数见 [Tela 使用指南](docs/tela.md)。

[English](README.md) | **简体中文**

**在自己的 ComfyUI 上用接近「即梦」的方式创作视频，并让局域网伙伴注册账号一起使用。**

本项目把本地 MiniMax H3 的节点工作流封装成独立网页：描述想法、上传参考素材、提交任务、等待排队、预览和下载带原生音频的视频。模型和素材留在你自己的机器上；不需要另起一套 Django、前端或数据库服务。它是社区项目，不是即梦或 MiniMax 的官方客户端。

> 运行 H3 仍需要合适的 NVIDIA GPU、足够的内存和磁盘空间。网页让创作更简单，不会降低模型自身的算力需求。

## 为什么用它

| 创作体验 | 本项目提供什么 |
| --- | --- |
| 少碰节点图 | 在 `/h3_easy/app` 填想法、选素材和参数；管理员仍能回到 ComfyUI 节点界面 |
| 团队共用一台 GPU | 局域网用户自助注册，各自查看自己的素材、任务、Prompt 和视频；管理员管理用户与全局队列 |
| 连续创作 | 提交后立即返回，AI 润色与 GPU 生成分别排队；可看队位、预估耗时、历史记录、取消与复用设置 |
| 丰富的 H3 输入 | 文生视频、首帧/首尾帧，以及最多 9 图、3 视频、3 音频（总计不超过 12 个）的多参考创作 |
| 成片交付 | 视频含 H3 原生音频，可预览、下载，并另建 1080p / 1440p / 4K AI 高清化任务（需额外模型） |

与单用户的 H3 网页不同，这里重点是 **ComfyUI 原生部署 + 类产品化创作台 + 局域网账号隔离**。它不是云端托管服务，也不承诺与商业产品相同的效果或速度。

## 演示

![使用流程演示：进入创作台、添加虚构参考素材、查看模拟排队](docs/demo/walkthrough.gif)

![创作台与虚构素材示例](docs/demo/compose.png)

> 演示使用独立预览环境、虚构角色和模拟队列；未运行模型生成，也不包含真实账号、素材或任务。

`注册 / 登录 → 添加素材 → 用自然语言描述视频 → 可选 AI 润色 → 查看排队与 ETA → 预览 / 下载 → 可选 AI 高清化`

真实模型的生成效果取决于硬件、模型与设置；欢迎补充经过授权、无隐私素材的实机演示。

## 快速部署（Windows / ComfyUI Portable）

1. **准备 ComfyUI。** 安装并更新 [ComfyUI](https://github.com/comfyanonymous/ComfyUI)，确认版本自带 `comfy_extras.nodes_minimax_h3` 和 `comfy_api.latest`，且可以在本机 `http://127.0.0.1:8188` 打开。准备足够 SSD 空间：下面五个 H3 权重合计约 **59 GiB**，另需运行时缓存和输出空间。Python 环境需能导入 `av`（PyAV）；普通非 Portable 安装还须自行确保依赖可用。

2. **克隆仓库并设置路径。** 在 PowerShell 运行；把示例路径替换成自己的实际目录。以下环境变量在本次 PowerShell 会话有效，启动 ComfyUI 时也要设置对应的运行时变量。

   ```powershell
   git clone https://github.com/Yuiffy/minimax-h3-comfyui-studio.git
   cd minimax-h3-comfyui-studio
   $env:H3_COMFYUI_ROOT = 'D:\ComfyUI_windows_portable\ComfyUI'
   $env:H3_PYTHON_SITE_PACKAGES = 'D:\ComfyUI_windows_portable\python_embeded\Lib\site-packages'
   $env:H3_AUTH_DIRECTORY = 'D:\ComfyUI-private\secrets'
   $py = 'D:\ComfyUI_windows_portable\python_embeded\python.exe'
   ```

   `H3_AUTH_DIRECTORY` 应在仓库和 ComfyUI 的公开/共享目录之外，且只允许管理员读取。非 Portable 环境把 `$py` 改为运行 ComfyUI 的 Python，并把 `H3_PYTHON_SITE_PACKAGES` 指向安装了 `comfyui_workflow_templates_json` 的 site-packages 目录。

3. **下载 H3 模型并安装扩展。** 脚本使用 `curl.exe`，支持续传并校验大小和 SHA-256。也可以手动放置下表文件，再执行安装脚本。安装时 ComfyUI 需已在 `127.0.0.1:8188` 运行，以便导入并收藏示例工作流。

   ```powershell
   & $py .\tools\download_minimax_h3.py
   & $py .\tools\install_h3_easy.py
   ```

   如需高清化，另运行 `& $py .\tools\download_h3_upscale_models.py`。Hugging Face 需要认证时，可设置 `HF_TOKEN` 或 `HUGGINGFACE_HUB_TOKEN`。

4. **设置运行时目录并重启 ComfyUI。** 在启动 ComfyUI 的终端设置相同的 `H3_AUTH_DIRECTORY`，然后按原有方式启动 ComfyUI。建议首次先以本机地址验证；要供可信局域网使用，启动参数增加 `--listen 0.0.0.0 --port 8188`，并仅在防火墙中允许可信局域网访问。访问：

   - 本机：`http://127.0.0.1:8188/h3_easy/app`
   - 局域网：`http://<运行 ComfyUI 的电脑局域网 IP>:8188/h3_easy/app`

5. **首次登录。** 首次启动会创建管理员 `admin`；随机密码写在 `$env:H3_AUTH_DIRECTORY\h3_easy_admin_initial_password.txt`。妥善保存并限制权限。其他人可在登录页自助注册普通账号；管理员可在“用户管理”中管理账号。`127.0.0.1` 是本机管理员恢复入口，不能把它当作远程认证隔离边界。

已有模型时无需重复下载。更新代码可运行 `git pull --ff-only`，在队列空闲时重新执行安装脚本并重启 ComfyUI。安装脚本会复制扩展、导入并收藏工作流；不会提交运行时数据库或密码。

### 模型放置

下载器从 [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3) 获取权重；只在本地下载，仓库不包含模型。

| ComfyUI 下的目录 | 文件 | 用途 |
| --- | --- | --- |
| `models/diffusion_models/` | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | 多参考 |
| `models/diffusion_models/` | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | 文生/首帧/首尾帧 |
| `models/text_encoders/` | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | 文本编码 |
| `models/vae/` | `minimax_h3_video_vae_fp16.safetensors` | 视频解码 |
| `models/vae/` | `minimax_h3_audio_vae_fp32.safetensors` | 音频解码 |

高清化可选模型会自动下载到 `models/upscale_models/`：`RealESRGAN_x2plus.pth`、`RealESRGAN_x4plus.pth`、`realesr-animevideov3.pth`。请遵守上游模型和依赖各自的使用条款。

## 使用与配置

- **创作模式：** 文生视频、首帧必选/尾帧可选的 FL2VA，以及多图/视频/音频的 REF2VA。页面支持快速、均衡、原生高画质三档，2–30 秒及 4–16 步；20/30 秒为实验选项。浏览器与服务端均会限制过高负载的组合。
- **Prompt 润色可选：** 有 OpenAI-compatible 服务时，在启动 ComfyUI 前设置 `H3_OPENAI_BASE_URL`（例如 `http://127.0.0.1:8000`）和 `H3_OPENAI_API_KEY`，或用 `H3_OPENAI_API_KEY_FILE` 指向服务端密钥文件。网页中选用服务实际支持的模型；本项目不提供第三方 API Key。没有 Provider 时，展开“Prompt 高级输入”选择跳过 AI 润色，手动提供最终 H3 Prompt。
- **任务与存储：** 任务、账号与估算数据存于 `H3_AUTH_DIRECTORY/h3_easy_auth.sqlite3`；素材、输出遵循 ComfyUI 的输入/输出目录。管理员可见全局任务，普通账号只可见自己的内容。
- **资源与安全：** 这是可信局域网部署，不应把 `8188` 直接暴露到公网。本机 loopback 可恢复管理员；如需远程或公网使用，须另行设计 HTTPS、代理鉴权、Host 转发和安全隔离，见 [SECURITY.md](SECURITY.md)。

## 架构与排查

`浏览器 → ComfyUI /h3_easy/app 与受保护 API → SQLite 队列 → H3 原生节点 / GPU → ComfyUI 输出`。AI 润色队列先持久化，再进入生成队列；断线刷新可恢复任务，队列预估按本机历史完成任务校准。

- 页面无法连接：检查 ComfyUI 是否已重启并加载扩展、端口和 Windows 防火墙；确认访问的是 `/h3_easy/app`。
- 安装器报告找不到模板：更新 ComfyUI，核对 `H3_PYTHON_SITE_PACKAGES` 中的 `comfyui_workflow_templates_json/templates/video_minimax_h3_r2v.json`。
- 找不到模型：核对文件名及上表位置；重新运行下载器校验。模型较大，先确认 SSD 剩余空间。
- Prompt Provider 失败：核对密钥、服务地址和所选模型；不需要润色时可改为手动 Prompt。
- 普通用户打不开完整节点界面：这是预期的隐私限制；管理员从本机登录后可进入。

代码入口：`custom_nodes/ComfyUI-H3-Easy/web/app/` 为网页，`h3_auth.py` 管理账号和任务，`tools/install_h3_easy.py` 负责安装。请不要把密钥、账号库、素材和模型文件提交到仓库；`.gitignore` 已排除常见运行时文件，但推送前仍需检查 `git status`。

## 许可证与贡献

本仓库原创代码以 [GNU GPL v3.0（仅此版本，GPL-3.0-only）](LICENSE) 发布。可以使用、修改和分发；分发本项目或其修改版时须遵守 GPLv3 的源码与许可要求。仓库不包含 MiniMax H3 模型权重；模型、ComfyUI 和其他第三方依赖分别受其各自许可证或使用条款约束，本许可证不替它们重新授权。

欢迎提交 Issue 或 PR，尤其是不同硬件配置的部署反馈、界面改进与脱敏演示。
