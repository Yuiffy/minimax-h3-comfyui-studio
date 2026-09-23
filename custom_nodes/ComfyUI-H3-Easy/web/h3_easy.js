import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";

const LIMITS = { image: 9, video: 3, audio: 3, total: 12 };

function parseItems(widget) {
    try {
        const value = JSON.parse(widget.value || "[]");
        return Array.isArray(value) ? value : [];
    } catch {
        return [];
    }
}

function kindFromFile(file) {
    const top = (file.type || "").split("/")[0];
    if (["image", "video", "audio"].includes(top)) return top;
    const extension = (file.name.match(/\.[^.]+$/)?.[0] || "").toLowerCase();
    if ([".png", ".jpg", ".jpeg", ".jfif", ".jpe", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".avif", ".heic", ".heif"].includes(extension)) return "image";
    if ([".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpeg", ".mpg"].includes(extension)) return "video";
    if ([".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"].includes(extension)) return "audio";
    return null;
}

function viewUrl(item) {
    const parts = String(item.name || "").replaceAll("\\", "/").split("/").filter(Boolean);
    const filename = parts.pop() || "";
    const query = new URLSearchParams({ filename, type: "input" });
    if (parts.length) query.set("subfolder", parts.join("/"));
    return `/view?${query.toString()}`;
}

function referenceLabels(items) {
    const labels = new Map();
    const embeddedAudioCount = items.filter((item) => item.kind === "video" && item.has_audio === true).length;
    let pictureIndex = 0;
    let videoIndex = 0;
    let embeddedAudioIndex = 0;
    let standaloneAudioIndex = 0;

    items.forEach((item, index) => {
        if (item.kind === "image") {
            labels.set(index, [{ tag: `<Picture ${++pictureIndex}>`, detail: "图片" }]);
        } else if (item.kind === "video") {
            const itemLabels = [{ tag: `<Video ${++videoIndex}>`, detail: "视频" }];
            if (item.has_audio === true) {
                itemLabels.push({ tag: `<Audio ${++embeddedAudioIndex}>`, detail: "内嵌音轨" });
            }
            labels.set(index, itemLabels);
        } else {
            standaloneAudioIndex += 1;
            labels.set(index, [
                { tag: `<Audio ${embeddedAudioCount + standaloneAudioIndex}>`, detail: "独立音频" },
            ]);
        }
    });
    return labels;
}

function insertReferenceTag(node, tag) {
    const linkIds = node.outputs?.[1]?.links || [];
    for (const linkId of linkIds) {
        const link = node.graph?.links?.[linkId];
        const target = link ? node.graph?.getNodeById(link.target_id) : null;
        const widget = target?.widgets?.find((candidate) => candidate.name === "user_prompt");
        if (!widget) continue;
        const current = String(widget.value || "").trimEnd();
        widget.value = current ? `${current} ${tag}` : tag;
        widget.callback?.(widget.value);
        target.setDirtyCanvas?.(true, true);
        return true;
    }
    navigator.clipboard?.writeText(tag).catch(() => {});
    return false;
}

function createPreview(item) {
    const url = viewUrl(item);
    if (item.kind === "image") {
        const image = document.createElement("img");
        image.src = url;
        image.alt = item.original_name || "参考图片";
        image.loading = "lazy";
        image.style.cssText = "width:100%;height:112px;display:block;object-fit:cover;background:#111";
        image.title = "双击打开原图";
        image.addEventListener("dblclick", () => window.open(url, "_blank", "noopener,noreferrer"));
        return image;
    }
    if (item.kind === "video") {
        const video = document.createElement("video");
        video.src = url;
        video.muted = true;
        video.playsInline = true;
        video.preload = "metadata";
        video.controls = true;
        video.style.cssText = "width:100%;height:112px;display:block;object-fit:cover;background:#111";
        video.title = "可直接播放参考视频";
        return video;
    }
    const audioBox = document.createElement("div");
    audioBox.style.cssText = "height:112px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;background:linear-gradient(145deg,#202534,#111722)";
    const icon = document.createElement("div");
    icon.textContent = "♫";
    icon.style.cssText = "font-size:34px;color:#90caf9";
    const audio = document.createElement("audio");
    audio.src = url;
    audio.controls = true;
    audio.preload = "metadata";
    audio.style.cssText = "width:94%;height:30px";
    audioBox.append(icon, audio);
    return audioBox;
}

function renderStatus(node, items) {
    const container = node.h3EasyStatus;
    if (!container) return;
    container.replaceChildren();

    const header = document.createElement("div");
    const counts = { image: 0, video: 0, audio: 0 };
    for (const item of items) counts[item.kind] = (counts[item.kind] || 0) + 1;
    header.textContent = items.length
        ? `共 ${items.length}/12 个 · 图片 ${counts.image}/9 · 视频 ${counts.video}/3 · 音频 ${counts.audio}/3`
        : "尚未选择参考素材";
    header.style.cssText = "padding:2px 2px 6px;font-weight:700;color:#eee;font-size:13px";
    container.appendChild(header);

    const hint = document.createElement("div");
    hint.textContent = "Prompt 可写“第一张图”，优化器会换成精确标签；点击下方标签可直接插入 Prompt。";
    hint.style.cssText = "margin:0 0 9px;padding:7px 9px;border-radius:6px;background:#243244;color:#cfe6ff;font-size:11px;line-height:1.45";
    container.appendChild(hint);

    if (!items.length) return;
    const labelMap = referenceLabels(items);
    const grid = document.createElement("div");
    grid.style.cssText = "display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px";

    items.forEach((item, index) => {
        const card = document.createElement("div");
        card.style.cssText = "position:relative;min-width:0;overflow:hidden;border:1px solid #414958;border-radius:8px;background:#202020;box-shadow:0 1px 3px #0008";
        card.addEventListener("pointerdown", (event) => event.stopPropagation());

        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.title = "移除这个参考素材";
        remove.style.cssText = "position:absolute;z-index:2;top:5px;right:5px;width:24px;height:24px;border:0;border-radius:12px;background:#3b2026dd;color:#fff;cursor:pointer;font-weight:700";
        remove.addEventListener("click", (event) => {
            event.stopPropagation();
            const current = parseItems(node.h3EasyFilesWidget);
            setItems(node, node.h3EasyFilesWidget, current.filter((_, currentIndex) => currentIndex !== index));
        });

        const preview = createPreview(item);
        const body = document.createElement("div");
        body.style.cssText = "padding:7px";
        const badges = document.createElement("div");
        badges.style.cssText = "display:flex;flex-wrap:wrap;gap:4px;margin-bottom:5px";
        for (const label of labelMap.get(index) || []) {
            const badge = document.createElement("button");
            badge.type = "button";
            badge.textContent = label.tag;
            badge.title = `${label.detail}；点击插入到 Prompt`;
            badge.style.cssText = "padding:2px 6px;border:1px solid #5a89b4;border-radius:10px;background:#17324a;color:#bfe1ff;font:600 10px/1.35 monospace;cursor:pointer";
            badge.addEventListener("click", (event) => {
                event.stopPropagation();
                const inserted = insertReferenceTag(node, label.tag);
                const oldText = badge.textContent;
                badge.textContent = inserted ? "已插入" : "已复制";
                setTimeout(() => { badge.textContent = oldText; }, 900);
            });
            badges.appendChild(badge);
        }
        const filename = document.createElement("div");
        filename.textContent = item.original_name || item.name;
        filename.title = item.original_name || item.name;
        filename.style.cssText = "overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#ddd;font-size:11px";
        const metadata = document.createElement("div");
        const details = [];
        if (item.width && item.height) details.push(`${item.width}×${item.height}`);
        if (item.duration) details.push(`${Number(item.duration).toFixed(1)}s`);
        if (item.kind === "video") details.push(item.has_audio ? "含音轨" : "无音轨");
        metadata.textContent = details.join(" · ");
        metadata.style.cssText = "height:15px;color:#8993a3;font-size:10px;margin-top:2px";
        body.append(badges, filename, metadata);
        card.append(preview, remove, body);
        grid.appendChild(card);
    });
    container.appendChild(grid);
}

async function hydrateMissingMetadata(node, widget) {
    const items = parseItems(widget);
    let changed = false;
    for (const item of items) {
        if (item.kind !== "video" || typeof item.has_audio === "boolean") continue;
        try {
            const response = await api.fetchApi(`/h3_easy/media-info?name=${encodeURIComponent(item.name)}`);
            if (!response.ok) continue;
            Object.assign(item, await response.json());
            changed = true;
        } catch {
            // A missing preview must not prevent generation; the backend will validate at run time.
        }
    }
    if (changed) setItems(node, widget, items);
}

function setItems(node, widget, items) {
    widget.value = JSON.stringify(items);
    widget.callback?.(widget.value);
    node.h3EasyItems = items;
    renderStatus(node, items);
    node.title = `H3 参考素材（${items.length}/12）`;
    node.setDirtyCanvas?.(true, true);
}

function syncItemsFromWidget(node, widget) {
    const items = parseItems(widget);
    if (JSON.stringify(items) === JSON.stringify(node.h3EasyItems || [])) return;
    node.h3EasyItems = items;
    renderStatus(node, items);
    node.title = `H3 参考素材（${items.length}/12）`;
    node.setDirtyCanvas?.(true, true);
}

function validateSelection(existing, files) {
    const counts = { image: 0, video: 0, audio: 0 };
    for (const item of existing) counts[item.kind]++;
    const accepted = [];
    for (const file of files) {
        const kind = kindFromFile(file);
        if (!kind) throw new Error(`不支持的文件类型：${file.name}`);
        if (existing.length + accepted.length >= LIMITS.total) throw new Error("参考文件总数最多 12 个");
        if (counts[kind] >= LIMITS[kind]) {
            const labels = { image: "图片", video: "视频", audio: "音频" };
            throw new Error(`${labels[kind]}最多 ${LIMITS[kind]} 个`);
        }
        counts[kind]++;
        accepted.push(file);
    }
    return accepted;
}

async function uploadFile(file) {
    const form = new FormData();
    form.append("file", file, file.name);
    const response = await api.fetchApi("/h3_easy/upload", { method: "POST", body: form });
    let data;
    try {
        data = await response.json();
    } catch {
        throw new Error(`上传 ${file.name} 失败：HTTP ${response.status}`);
    }
    if (!response.ok) throw new Error(data.error || `上传 ${file.name} 失败`);
    return data;
}

app.registerExtension({
    name: "h3.easy.reference.media",
    afterConfigureGraph() {
        for (const node of app.graph?._nodes || []) {
            if (node.type !== "H3EasyReferenceMedia") continue;
            const filesWidget = node.widgets?.find((widget) => widget.name === "files_json");
            if (filesWidget && node.h3EasyStatus) setItems(node, filesWidget, parseItems(filesWidget));
        }
    },
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "H3EasyReferenceMedia") return;

        const originalGraphConfigured = nodeType.prototype.onGraphConfigured;
        nodeType.prototype.onGraphConfigured = function () {
            const result = originalGraphConfigured?.apply(this, arguments);
            queueMicrotask(() => {
                const filesWidget = this.widgets?.find((widget) => widget.name === "files_json");
                if (filesWidget && this.h3EasyStatus) setItems(this, filesWidget, parseItems(filesWidget));
            });
            return result;
        };

        const originalAfterGraphConfigured = nodeType.prototype.onAfterGraphConfigured;
        nodeType.prototype.onAfterGraphConfigured = function () {
            const result = originalAfterGraphConfigured?.apply(this, arguments);
            queueMicrotask(() => {
                const filesWidget = this.widgets?.find((widget) => widget.name === "files_json");
                if (filesWidget && this.h3EasyStatus) setItems(this, filesWidget, parseItems(filesWidget));
            });
            return result;
        };

        const originalCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = originalCreated?.apply(this, arguments);
            const filesWidget = this.widgets?.find((widget) => widget.name === "files_json");
            if (!filesWidget) return result;

            filesWidget.hidden = true;
            filesWidget.options = { ...(filesWidget.options || {}), hidden: true };
            filesWidget.type = "hidden";
            filesWidget.computeSize = () => [0, -4];
            this.h3EasyFilesWidget = filesWidget;
            this.h3EasyItems = parseItems(filesWidget);

            const picker = document.createElement("input");
            picker.type = "file";
            picker.multiple = true;
            picker.accept = "image/*,.jfif,.jpe,.avif,.heic,.heif,video/*,audio/*,.mkv,.m4v,.flac,.wav,.mp3,.m4a,.aac,.ogg,.opus";
            picker.style.display = "none";
            document.body.appendChild(picker);

            this.addWidget("button", "＋ 选择图片 / 视频 / 音频", null, () => picker.click());
            this.addWidget("button", "清空全部参考素材", null, () => setItems(this, filesWidget, []));

            const status = document.createElement("div");
            status.style.cssText = [
                "box-sizing:border-box",
                "width:100%",
                "height:420px",
                "overflow:auto",
                "margin:0",
                "padding:8px",
                "border:1px solid #555",
                "border-radius:6px",
                "background:#181818",
                "color:#ddd",
                "font:12px/1.45 sans-serif",
            ].join(";");
            this.h3EasyStatus = status;
            if (this.addDOMWidget) {
                this.addDOMWidget("h3_media_summary", "H3_MEDIA_SUMMARY", status, {
                    serialize: false,
                    hideOnZoom: false,
                    getValue: () => "",
                    setValue: () => {},
                });
            }

            picker.addEventListener("change", async () => {
                const chosen = Array.from(picker.files || []);
                picker.value = "";
                if (!chosen.length) return;
                try {
                    const existing = parseItems(filesWidget);
                    const accepted = validateSelection(existing, chosen);
                    status.textContent = `正在上传 ${accepted.length} 个文件…`;
                    const uploaded = [];
                    for (let index = 0; index < accepted.length; index++) {
                        status.textContent = `正在上传 ${index + 1}/${accepted.length}：${accepted[index].name}`;
                        uploaded.push(await uploadFile(accepted[index]));
                    }
                    setItems(this, filesWidget, [...existing, ...uploaded]);
                } catch (error) {
                    setItems(this, filesWidget, parseItems(filesWidget));
                    alert(`H3 参考素材选择失败\n\n${error.message || error}`);
                }
            });

            const originalRemoved = this.onRemoved;
            this.onRemoved = function () {
                clearInterval(this.h3EasySyncTimer);
                picker.remove();
                return originalRemoved?.apply(this, arguments);
            };

            const originalConfigured = this.onConfigure;
            this.onConfigure = function () {
                const configuredResult = originalConfigured?.apply(this, arguments);
                queueMicrotask(() => setItems(this, filesWidget, parseItems(filesWidget)));
                return configuredResult;
            };

            setItems(this, filesWidget, this.h3EasyItems);
            for (const delay of [0, 100, 500, 1500]) {
                setTimeout(() => {
                    syncItemsFromWidget(this, filesWidget);
                }, delay);
            }
            setTimeout(() => hydrateMissingMetadata(this, filesWidget), 800);
            this.h3EasySyncTimer = setInterval(() => syncItemsFromWidget(this, filesWidget), 500);
            this.setSize([620, Math.max(this.size?.[1] || 0, 590)]);
            return result;
        };
    },
});

function promptTextFromExecution(message) {
    const value = message?.text;
    if (Array.isArray(value)) return value.filter((item) => typeof item === "string").join("\n").trim();
    return typeof value === "string" ? value.trim() : "";
}

function showOptimizedPrompt(node, prompt, state = "已生成，可直接复制；下游会自动使用这段 Prompt。") {
    if (!node.h3PromptPreviewText) return;
    node.h3PromptPreviewText.value = prompt || "";
    node.h3PromptPreviewState.textContent = prompt
        ? state
        : "运行工作流后，优化后的完整 Prompt 会显示在这里。";
    node.properties ||= {};
    node.properties.h3_last_optimized_prompt = prompt || "";
    node.setDirtyCanvas?.(true, true);
}

app.registerExtension({
    name: "h3.easy.prompt.preview",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "H3OpenAICompatiblePromptOptimizer") return;

        const originalCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = originalCreated?.apply(this, arguments);

            const panel = document.createElement("div");
            panel.style.cssText = [
                "box-sizing:border-box",
                "width:100%",
                "height:310px",
                "display:flex",
                "flex-direction:column",
                "gap:7px",
                "padding:9px",
                "border:1px solid #59616f",
                "border-radius:7px",
                "background:#171a1f",
                "color:#ddd",
                "font:12px/1.45 sans-serif",
            ].join(";");
            panel.addEventListener("pointerdown", (event) => event.stopPropagation());

            const toolbar = document.createElement("div");
            toolbar.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px";
            const title = document.createElement("strong");
            title.textContent = "优化后的中间 Prompt（可查看 / 复制）";
            title.style.cssText = "color:#e8f1ff;font-size:13px";
            const copy = document.createElement("button");
            copy.type = "button";
            copy.textContent = "复制 Prompt";
            copy.style.cssText = "padding:4px 10px;border:1px solid #5a89b4;border-radius:5px;background:#17324a;color:#d8edff;cursor:pointer";
            toolbar.append(title, copy);

            const preview = document.createElement("textarea");
            preview.readOnly = true;
            preview.placeholder = "运行工作流后显示完整的六段式 H3 Prompt…";
            preview.spellcheck = false;
            preview.style.cssText = [
                "box-sizing:border-box",
                "width:100%",
                "min-height:230px",
                "flex:1",
                "resize:none",
                "padding:9px",
                "border:1px solid #3e4652",
                "border-radius:5px",
                "background:#0f1115",
                "color:#dce7f5",
                "font:11px/1.5 ui-monospace,SFMono-Regular,Consolas,monospace",
                "white-space:pre-wrap",
            ].join(";");

            const state = document.createElement("div");
            state.style.cssText = "color:#9aa8bb;font-size:11px";
            state.textContent = "运行工作流后，优化后的完整 Prompt 会显示在这里。";
            panel.append(toolbar, preview, state);

            this.h3PromptPreviewText = preview;
            this.h3PromptPreviewState = state;
            this.addDOMWidget?.("h3_optimized_prompt_preview", "H3_PROMPT_PREVIEW", panel, {
                serialize: false,
                hideOnZoom: false,
                getValue: () => "",
                setValue: () => {},
            });

            copy.addEventListener("click", async (event) => {
                event.stopPropagation();
                const text = preview.value.trim();
                if (!text) return;
                await navigator.clipboard?.writeText(text);
                copy.textContent = "已复制";
                setTimeout(() => { copy.textContent = "复制 Prompt"; }, 1000);
            });

            queueMicrotask(() => {
                const saved = String(this.properties?.h3_last_optimized_prompt || "");
                showOptimizedPrompt(this, saved, "已从工作流恢复；重新运行可刷新。 ");
            });
            this.setSize([620, Math.max(this.size?.[1] || 0, 790)]);
            return result;
        };

        const originalExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const result = originalExecuted?.apply(this, arguments);
            const prompt = promptTextFromExecution(message);
            if (prompt) showOptimizedPrompt(this, prompt);
            return result;
        };
    },
});
