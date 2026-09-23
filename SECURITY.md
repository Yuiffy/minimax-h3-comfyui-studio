# Security notes

H3 Studio's LAN privacy mode separates H3 media, jobs, optimized prompts, and
generated video by application user. Administrators can view all H3 tasks.

The local `127.0.0.1` interface is intentionally an administrator recovery path.
Do not expose ComfyUI port 8188 directly to the public internet. Use a trusted
LAN. A reverse proxy requires HTTPS, its own access control, and preservation of
the external `Host` header; otherwise do not deploy this application that way.

Credentials and runtime databases belong under the private `H3_AUTH_DIRECTORY`
(outside shared folders and this repository) and must never be committed. If a credential is
accidentally committed, revoke it immediately and rewrite repository history.
