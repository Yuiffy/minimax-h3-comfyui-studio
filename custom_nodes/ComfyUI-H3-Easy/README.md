# ComfyUI-H3-Easy

Local convenience nodes for MiniMax H3 reference-to-video:

- one mixed-media picker for up to 9 images, 3 videos, 3 standalone audio files, and 12 selected files total;
- image thumbnails, playable video/audio previews, and per-item reference badges that insert into the user prompt when clicked;
- uploaded images (including JFIF/JPE) are normalized to PNG for previews and model inputs; AVIF/HEIC/HEIF work when the installed Pillow build provides a decoder. Animated images use the first frame;
- automatic `<Picture i>`, `<Video i>`, and `<Audio i>` manifest generation;
- OpenAI-compatible prompt optimization with configurable base URL, model, and reasoning effort;
- an in-node, persistent preview/copy panel for the optimized intermediate prompt;
- a wrapper around ComfyUI's native `MiniMaxH3ReferenceToVideo` node.

## H3 创作台

Open `http://<ComfyUI server>:8188/h3_easy/app` for a simplified web interface.
It supports both multi-reference generation (images/videos/audio) and H3 FL2VA
first-frame/optional-last-frame generation, with dedicated image previews for
the latter. It also supports text prompts, click/drag/paste attachments, repeated
submissions to ComfyUI's native queue, live progress, cancellation, reusable task
settings, optimized-prompt inspection, and inline video playback/download. Generation
settings include fast, balanced, and native-resolution presets (up to 1344×768 at
16:9), 2–30 second durations, and 4–16 sampling steps. Durations above about 15
seconds are marked experimental because they exceed the range identified by the
native ComfyUI H3 node.

Completed videos can be submitted as separate, cancellable AI-upscale jobs targeting
standard 1080p, 1440p, or 4K output. The node streams one frame at a time through a
Real-ESRGAN model and immediately encodes H.264, then remuxes the source audio. This
keeps the original file and avoids retaining a full decoded 4K clip in memory. The
history UI also provides a movable/resizable player and picture-in-picture; keyed task
cards preserve active video elements across periodic queue refreshes.

H3 dimensions are latent-generation grids and must be multiples of 32. This is why
the native 16:9 option is 1344×768 instead of the monitor-oriented 1366×768. Standard
delivery dimensions are applied only by the post-process task. A client-and-server
workload guard blocks width/height/duration/step combinations that exceed the local
machine's tested safety budget.

All users share the single ComfyUI/GPU queue. The app exposes only aggregate queue
counts and wait estimates to ordinary users, while keeping task content private.
Each task records start/end/cancel timestamps in the existing SQLite auth database.
The UI shows queue position, estimated wait/run/remaining time, live elapsed time,
and final wall-clock duration. Estimates are automatically calibrated from median
throughput across successful jobs on the local machine. Users can remove their own
pending jobs or interrupt their own currently running job; administrators retain
access to all jobs.

The normal submit flow durably records the request in a SQLite-backed FIFO optimizer
queue and returns immediately, so the composer can accept another task while prompt
rewriting runs in the background. The optimized task automatically moves into the
ComfyUI GPU queue, and its final prompt can be viewed or copied before video completion.
Queued optimizer work survives page refreshes and service restarts and can be cancelled
without a late provider response enqueueing the generation. A compact `Prompt 高级输入` disclosure
also offers a manual passthrough mode for experienced users: the supplied H3 prompt is
sent unchanged, persisted as the model-effective prompt, and restored by `复用设置`.
The provider-backed optimize endpoint is authenticated, CSRF-protected, media-owner
checked, and rate-limited.

## LAN privacy mode

On non-loopback addresses the extension requires an H3 account. Ordinary users
can only access their own uploaded media, jobs, intermediate prompts, and output
videos. Administrators can see every H3 task and can open the full ComfyUI UI.
The first administrator is `admin`; its randomly generated initial password is
written outside the repository to
`H3_AUTH_DIRECTORY/h3_easy_admin_initial_password.txt` (by default, alongside the ComfyUI installation in `secrets/`).

Administrators can create users, disable accounts, and reset passwords from the
`用户管理` button in H3 Studio. Loopback access (`127.0.0.1`) is treated as the
local administrator recovery path.

On a trusted internal LAN, new users may also self-register from the login page.
Self-registration always creates an ordinary user; it can never grant admin
permissions. Registration is rate-limited per client address.

Privacy-aware integrations should use `/h3_easy/api/queue`,
`/h3_easy/api/history`, and `/h3_easy/api/history/{prompt_id}` after logging in.
The raw ComfyUI APIs remain available only to administrators.

The optimizer follows MiniMax's official
[Full-Reference Mode Rewrite Output Format Guide](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md)
and emits the six required sections. Natural references such as `第一张图` are resolved against the manifest and rewritten to exact tags such as `<Picture 1>`.

The API key is intentionally never a workflow widget. Configure either:

1. environment variable `H3_OPENAI_API_KEY`; or
2. `H3_OPENAI_API_KEY_FILE` pointing to a server-side file containing the key on its first line.

The provider address is also server-side rather than a workflow widget. It defaults to
`http://127.0.0.1:8000`; administrators can override it with the
`H3_OPENAI_BASE_URL` environment variable before starting ComfyUI.
