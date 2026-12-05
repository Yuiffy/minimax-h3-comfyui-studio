# MiniMax H3 ComfyUI Studio

This branch adds a local Tela studio for both image and video generation, including text, first and last frames, and multiple image references. See the [Tela setup guide](docs/tela.md).

**Create videos with your local MiniMax H3 model in a simple, Dreamina-like studio — and invite people on your LAN to sign up and use it.**

[**English**](README.md) | [简体中文](README.zh-CN.md)

This project turns ComfyUI's H3 node workflows into a focused creation page: describe a scene, add references, submit jobs, watch the queue, and preview or download videos with native audio. Your models and media stay on your own machine. No separate web server or database service is required. This is an independent community project, not an official Dreamina or MiniMax client.

> H3 still requires a suitable NVIDIA GPU, memory, and fast local storage. The simpler UI does not reduce the model's compute requirements.

## Demo

![Synthetic walkthrough: open studio, add a reference and prompt, then view the queue](docs/demo/walkthrough.gif)

![Studio with a fictional reference image and example prompt](docs/demo/compose.png)

This is a **synthetic UI walkthrough** captured from an isolated read-only preview of the actual frontend. The character, account label, prompt, and queued job are fictional. No real user data, uploaded media, generation, or model output is shown.

## Why this project?

| Experience | What you get |
| --- | --- |
| Create instead of wiring nodes | A dedicated page at `/h3_easy/app`; administrators can still open ComfyUI's node editor |
| Share one GPU on a trusted LAN | Self-registration, per-user media/jobs/prompts/videos, admin user management, and a shared queue |
| Keep ideas flowing | Submit multiple jobs without waiting for prompt optimization; see position, ETA, history, cancellation, and reusable settings |
| Use H3's inputs | Text-to-video, first/optional last frame, or multi-reference with up to 9 images, 3 videos, and 3 audio files (12 total) |
| Deliver finished videos | Native audio, inline preview/download, and optional separate AI upscale jobs to 1080p, 1440p, or 4K |

The focus is **native ComfyUI deployment + a product-like creative workflow + LAN account isolation**, not another hosted H3 service. Neither speed nor output quality is promised to match a commercial product.

## Quick start (Windows / ComfyUI Portable)

1. **Prepare ComfyUI.** Install and update [ComfyUI](https://github.com/comfyanonymous/ComfyUI). Make sure your version includes `comfy_extras.nodes_minimax_h3` and `comfy_api.latest`, and responds at `http://127.0.0.1:8188`. The five H3 model files below total approximately **59 GiB**; allow additional SSD space for caches and outputs. The ComfyUI Python environment must also import `av` (PyAV).

2. **Clone and set paths.** Replace the example paths with yours in PowerShell. These environment variables live only in the current shell; set the runtime variables again when you start ComfyUI.

   ```powershell
   git clone https://github.com/Yuiffy/minimax-h3-comfyui-studio.git
   cd minimax-h3-comfyui-studio
   $env:H3_COMFYUI_ROOT = 'D:\ComfyUI_windows_portable\ComfyUI'
   $env:H3_PYTHON_SITE_PACKAGES = 'D:\ComfyUI_windows_portable\python_embeded\Lib\site-packages'
   $env:H3_AUTH_DIRECTORY = 'D:\ComfyUI-private\secrets'
   $py = 'D:\ComfyUI_windows_portable\python_embeded\python.exe'
   ```

   Keep `H3_AUTH_DIRECTORY` outside the repository and shared directories, with access limited to the administrator. For a non-Portable installation, use the Python environment running ComfyUI and locate the installed `comfyui_workflow_templates_json` package in its site-packages.

3. **Download weights and install the extension.** The downloader uses `curl.exe`, resumes partial downloads, and checks file size and SHA-256. If you already have the exact files below, skip the download. ComfyUI must be running locally during installation to import and favorite the example workflow.

   ```powershell
   & $py .\tools\download_minimax_h3.py
   & $py .\tools\install_h3_easy.py
   ```

   For optional AI upscaling, also run `& $py .\tools\download_h3_upscale_models.py`. Set `HF_TOKEN` or `HUGGINGFACE_HUB_TOKEN` if Hugging Face authentication is required.

4. **Restart ComfyUI.** Set the same `H3_AUTH_DIRECTORY` in the shell that starts ComfyUI. Test locally first. To serve a **trusted LAN**, start ComfyUI with `--listen 0.0.0.0 --port 8188` and limit firewall access to that LAN.

   - Local: `http://127.0.0.1:8188/h3_easy/app`
   - LAN: `http://<your ComfyUI host's LAN IP>:8188/h3_easy/app`

5. **Sign in.** The first startup creates `admin` and writes a random initial password to `H3_AUTH_DIRECTORY/h3_easy_admin_initial_password.txt`. Restrict access to this file. Others can self-register ordinary accounts from the login page; administrators can manage users. Local loopback (`127.0.0.1`) is an administrator recovery path, **not** a remote security boundary.

To update, run `git pull --ff-only`, rerun the installer when the queue is idle, then restart ComfyUI. The installer copies the extension and imports the example workflow; it does not publish your credentials or account database.

### Required models

The downloader obtains weights from [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3). No model files are included in this repository.

| Directory under ComfyUI | File | Purpose |
| --- | --- | --- |
| `models/diffusion_models/` | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | Multi-reference |
| `models/diffusion_models/` | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | Text / first / last frame |
| `models/text_encoders/` | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | Text encoder |
| `models/vae/` | `minimax_h3_video_vae_fp16.safetensors` | Video VAE |
| `models/vae/` | `minimax_h3_audio_vae_fp32.safetensors` | Audio VAE |

The optional upscale downloader adds `RealESRGAN_x2plus.pth`, `RealESRGAN_x4plus.pth`, and `realesr-animevideov3.pth` to `models/upscale_models/`. Follow the applicable upstream model and dependency terms.

## Usage and configuration

- **Modes:** Text-to-video, first-frame/optional-last-frame FL2VA, or image/video/audio REF2VA. Choose fast, balanced, or native-resolution presets; 2–30 seconds and 4–16 sampling steps. The 20/30-second options are experimental. Both client and server reject unsafe workload combinations.
- **Optional prompt rewriting:** Before starting ComfyUI, set `H3_OPENAI_BASE_URL` (for example `http://127.0.0.1:8000`) and `H3_OPENAI_API_KEY`, or point `H3_OPENAI_API_KEY_FILE` to a server-side key file. Choose a model supported by your OpenAI-compatible provider. No provider or key is bundled. Without one, expand “Prompt 高级输入” and choose “跳过 AI 润色” to supply the final H3 prompt manually.
- **Storage:** Accounts, jobs, and estimates live in `H3_AUTH_DIRECTORY/h3_easy_auth.sqlite3`. Uploaded media and outputs use ComfyUI's input/output directories. Ordinary users only see their own content; admins can inspect the global queue.
- **Security:** Intended for a trusted LAN. **Do not expose port 8188 directly to the public internet.** A remote or public deployment needs additional HTTPS, proxy authentication, Host forwarding, and isolation; see [SECURITY.md](SECURITY.md).

## Architecture and troubleshooting

`Browser → ComfyUI /h3_easy/app + protected API → SQLite queue → native H3 nodes / GPU → ComfyUI output`. The prompt optimization queue is persisted before GPU submission; browser refreshes do not discard queued work, and ETA adapts to completed jobs on your hardware.

- Can't connect: restart ComfyUI after installation, check the port and firewall, and use `/h3_easy/app`.
- Missing workflow template: update ComfyUI and check `H3_PYTHON_SITE_PACKAGES/comfyui_workflow_templates_json/templates/video_minimax_h3_r2v.json`.
- Missing model: check exact filenames and directories above, and rerun the downloader to verify hashes and available SSD space.
- Provider error: check your key, base URL, and model name, or switch to manual H3 prompt input.
- Ordinary users cannot open the full node editor: this is intentional; administrators can access it from the local host.

The frontend is in `custom_nodes/ComfyUI-H3-Easy/web/app/`, accounts and jobs in `h3_auth.py`, and the installer in `tools/install_h3_easy.py`. Do not commit secrets, user databases, media, or weights. `.gitignore` covers common runtime files, but always inspect `git status` before publishing.

## License and contributions

Original code in this repository is licensed under [GNU GPL v3.0 only (GPL-3.0-only)](LICENSE). Distribution of this project or modified versions must comply with GPLv3's source and notice requirements. MiniMax H3 weights, ComfyUI, and other third-party dependencies retain their own licenses and terms; this repository does not relicense them.

Issues and PRs are welcome, especially hardware-specific setup feedback, UI improvements, and privacy-safe demonstrations.
