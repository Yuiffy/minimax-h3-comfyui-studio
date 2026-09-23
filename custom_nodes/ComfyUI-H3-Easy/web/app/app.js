(() => {
  "use strict";

  const LIMITS = { image: 9, video: 3, audio: 3, total: 12 };
  const MAX_SAFE_GENERATION_WORK = 2100000000;
  const RESOLUTIONS = {
    fast: {
      "16:9": [608, 352], "9:16": [352, 608], "1:1": [480, 480],
      "4:3": [512, 384], "3:4": [384, 512],
    },
    balanced: {
      "16:9": [896, 512], "9:16": [512, 896], "1:1": [672, 672],
      "4:3": [768, 576], "3:4": [576, 768],
    },
    native: {
      "16:9": [1344, 768], "9:16": [768, 1344], "1:1": [1024, 1024],
      "4:3": [1184, 896], "3:4": [896, 1184],
    },
  };
  const MODE_COPY = {
    reference: {
      description: "像聊天一样输入需求，添加图片、视频或音频，然后连续提交多个任务。",
      placeholder: "例如：让第一张图中的角色在雨夜街头缓慢回头，参考第一个视频的运镜。镜头从中景平稳推进到近景，保留角色身份，生成雨声和远处车流声。",
      help: "可以写“第一张图”，也可以点击素材上的 <code>&lt;Picture 1&gt;</code>",
      presets: [
        ["角色挥手", "保持第一张图中的角色身份，让角色看向镜头并自然挥一次手。镜头稳定缓慢推进，生成自然环境声和动作音。"],
        ["参考运镜", "参考第一个视频的镜头运动和节奏，但使用第一张图中的角色与场景。保持身份、材质和光线连续。"],
        ["电影感开场", "让第一张图作为开场构图，角色缓慢醒来并观察周围。画面电影感，动作克制，生成同步环境声。"],
      ],
    },
    first_last: {
      description: "选择首帧，并可选尾帧；H3 会生成自然衔接的中间动作和原生音频。",
      placeholder: "例如：从首帧的构图自然开始，角色缓慢转身走向窗边，镜头轻微侧移；若已提供尾帧，动作与运镜平滑抵达尾帧的构图和姿态。生成脚步声与安静室内环境声。",
      help: "首尾图由模型的专用输入控制；直接描述中间动作和如何到达尾帧，无需写 <code>&lt;Picture&gt;</code> 标签",
      presets: [
        ["自然衔接", "从首帧的构图和姿态自然开始，主体完成一个连续、物理合理的动作；若有尾帧，平滑抵达尾帧的构图与姿态。保持身份、材质、光线和空间连续。"],
        ["平稳运镜", "从首帧开始，镜头稳定缓慢推进并轻微侧移，主体动作自然克制；若有尾帧，让运镜和主体状态在结尾准确衔接尾帧。生成同步环境声。"],
        ["电影感过渡", "以首帧为开场画面，用电影感光影和流畅动作推进场景；若有尾帧，设计合理的中间运动，在最后自然落到尾帧，避免突变、闪烁和身份漂移。"],
      ],
    },
  };
  const NODE_STAGES = {
    "1": "加载 H3 模型",
    "2": "加载 Prompt 编码器",
    "3": "加载视频 VAE",
    "4": "加载音频 VAE",
    "5": "读取首帧 / 参考素材",
    "6": "大模型优化 Prompt",
    "7": "构建 H3 生成条件",
    "8": "准备随机噪声",
    "9": "准备引导器",
    "10": "准备采样器",
    "11": "生成采样计划",
    "12": "生成视频与音频",
    "13": "解码视频",
    "14": "解码音频",
    "15": "合成视频",
    "16": "保存结果",
    "17": "读取尾帧",
  };
  const STORAGE_KEY = "h3-easy-studio-jobs-v1";
  const MAX_STORED_JOBS = 40;

  function makeId() {
    const bytes = new Uint8Array(16);
    if (globalThis.crypto?.getRandomValues) {
      globalThis.crypto.getRandomValues(bytes);
    } else {
      for (let index = 0; index < bytes.length; index += 1) bytes[index] = Math.floor(Math.random() * 256);
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = [...bytes].map((value) => value.toString(16).padStart(2, "0"));
    return `${hex.slice(0, 4).join("")}-${hex.slice(4, 6).join("")}-${hex.slice(6, 8).join("")}-${hex.slice(8, 10).join("")}-${hex.slice(10).join("")}`;
  }

  async function copyText(value) {
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(value);
        return;
      } catch {
        // Ordinary LAN HTTP pages may not receive Clipboard API permission.
      }
    }
    const temporary = document.createElement("textarea");
    temporary.value = value;
    temporary.readOnly = true;
    temporary.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0";
    document.body.append(temporary);
    temporary.select();
    const copied = document.execCommand("copy");
    temporary.remove();
    if (!copied) throw new Error("浏览器未允许复制，请手动选择文本复制");
  }

  const elements = {
    connection: document.querySelector("#connection-pill"),
    queuePill: document.querySelector("#queue-pill"),
    accountPill: document.querySelector("#account-pill"),
    comfyLink: document.querySelector("#comfy-link"),
    logout: document.querySelector("#logout-button"),
    adminUsersButton: document.querySelector("#admin-users-button"),
    loginScreen: document.querySelector("#login-screen"),
    loginForm: document.querySelector("#login-form"),
    loginUsername: document.querySelector("#login-username"),
    loginPassword: document.querySelector("#login-password"),
    loginError: document.querySelector("#login-error"),
    loginSubmit: document.querySelector("#login-submit"),
    showRegister: document.querySelector("#show-register"),
    showLogin: document.querySelector("#show-login"),
    registerForm: document.querySelector("#register-form"),
    registerUsername: document.querySelector("#register-username"),
    registerDisplayName: document.querySelector("#register-display-name"),
    registerPassword: document.querySelector("#register-password"),
    registerPasswordConfirm: document.querySelector("#register-password-confirm"),
    registerError: document.querySelector("#register-error"),
    registerSubmit: document.querySelector("#register-submit"),
    adminDialog: document.querySelector("#admin-dialog"),
    adminClose: document.querySelector("#admin-close"),
    adminCreateForm: document.querySelector("#admin-create-form"),
    newUsername: document.querySelector("#new-username"),
    newDisplayName: document.querySelector("#new-display-name"),
    newPassword: document.querySelector("#new-password"),
    newRole: document.querySelector("#new-role"),
    adminUsers: document.querySelector("#admin-users"),
    composerDescription: document.querySelector("#composer-description"),
    modeSelector: document.querySelector("#mode-selector"),
    dropzone: document.querySelector("#attachment-dropzone"),
    fileInput: document.querySelector("#file-input"),
    chooseFiles: document.querySelector("#choose-files"),
    attachmentGrid: document.querySelector("#attachment-grid"),
    attachmentCount: document.querySelector("#attachment-count"),
    framePanel: document.querySelector("#frame-panel"),
    firstFrameInput: document.querySelector("#first-frame-input"),
    lastFrameInput: document.querySelector("#last-frame-input"),
    firstFrameContent: document.querySelector('[data-frame-content="first"]'),
    lastFrameContent: document.querySelector('[data-frame-content="last"]'),
    prompt: document.querySelector("#prompt-input"),
    promptHelp: document.querySelector("#prompt-help-text"),
    promptCount: document.querySelector("#prompt-count"),
    manualPromptToggle: document.querySelector("#manual-prompt-toggle"),
    manualPromptField: document.querySelector("#manual-prompt-field"),
    manualPrompt: document.querySelector("#manual-prompt-input"),
    manualPromptHelp: document.querySelector("#manual-prompt-help"),
    aspect: document.querySelector("#aspect-input"),
    quality: document.querySelector("#quality-input"),
    duration: document.querySelector("#duration-input"),
    steps: document.querySelector("#steps-input"),
    model: document.querySelector("#model-input"),
    reasoning: document.querySelector("#reasoning-input"),
    seed: document.querySelector("#seed-input"),
    seedMode: document.querySelector("#seed-mode"),
    seedHint: document.querySelector("#seed-hint"),
    submit: document.querySelector("#submit-job"),
    jobsList: document.querySelector("#jobs-list"),
    emptyState: document.querySelector("#empty-state"),
    runningCount: document.querySelector("#running-count"),
    pendingCount: document.querySelector("#pending-count"),
    refreshJobs: document.querySelector("#refresh-jobs"),
    filterTabs: document.querySelector("#filter-tabs"),
    draftRunEstimate: document.querySelector("#draft-run-estimate"),
    draftQueueEstimate: document.querySelector("#draft-queue-estimate"),
    estimateNote: document.querySelector("#estimate-note"),
    upscaleDialog: document.querySelector("#upscale-dialog"),
    upscaleForm: document.querySelector("#upscale-form"),
    upscaleClose: document.querySelector("#upscale-close"),
    upscaleCancel: document.querySelector("#upscale-cancel"),
    upscaleSource: document.querySelector("#upscale-source"),
    upscaleTarget: document.querySelector("#upscale-target"),
    upscaleModel: document.querySelector("#upscale-model"),
    upscaleFit: document.querySelector("#upscale-fit"),
    upscaleNote: document.querySelector("#upscale-note"),
    upscaleSubmit: document.querySelector("#upscale-submit"),
    floatingPlayer: document.querySelector("#floating-player"),
    floatingVideo: document.querySelector("#floating-video"),
    playerTitle: document.querySelector("#player-title"),
    playerDragHandle: document.querySelector("#player-drag-handle"),
    playerPip: document.querySelector("#player-pip"),
    playerClose: document.querySelector("#player-close"),
    toast: document.querySelector("#toast"),
  };

  const state = {
    mode: "reference",
    attachments: [],
    frames: { first: null, last: null },
    jobs: new Map(),
    clientId: makeId(),
    filter: "all",
    socket: null,
    reconnectTimer: null,
    syncing: false,
    uploadCount: 0,
    authenticated: false,
    user: null,
    csrf: "",
    estimate: null,
    estimateTimer: null,
    jobCards: new Map(),
    upscaleSourceJob: null,
    optimizerCount: 0,
  };

  async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.csrf && !["GET", "HEAD"].includes(String(options.method || "GET").toUpperCase())) headers.set("X-H3-CSRF", state.csrf);
    const response = await fetch(url, { ...options, headers });
    if (response.status === 401) showLogin();
    return response;
  }

  function showLogin() {
    state.authenticated = false;
    state.user = null;
    state.csrf = "";
    state.jobs.clear();
    state.jobCards.clear();
    state.attachments = [];
    state.frames = { first: null, last: null };
    elements.prompt.value = "";
    elements.manualPrompt.value = "";
    setManualPromptEnabled(false);
    renderAttachments();
    renderFrames();
    renderJobs();
    updatePromptCount();
    elements.loginScreen.hidden = false;
    elements.loginUsername.focus();
    setConnection("offline", "等待登录");
  }

  function applySession(data) {
    state.jobs.clear();
    state.jobCards.clear();
    state.authenticated = true;
    state.user = data.user;
    state.csrf = data.csrf_token || "";
    elements.loginScreen.hidden = true;
    elements.accountPill.hidden = false;
    elements.accountPill.textContent = `${data.user.display_name} · ${data.user.role === "admin" ? "管理员" : "个人空间"}`;
    elements.logout.hidden = Boolean(data.user.loopback);
    const isAdmin = data.user.role === "admin";
    elements.comfyLink.hidden = !isAdmin;
    elements.adminUsersButton.hidden = !isAdmin;
  }

  async function initializeSession() {
    try {
      const response = await fetch("/h3_easy/api/session", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok || !data.authenticated) {
        showLogin();
        return false;
      }
      applySession(data);
      return true;
    } catch {
      showLogin();
      return false;
    }
  }

  function fileKind(file) {
    const mimeKind = String(file.type || "").split("/")[0];
    if (["image", "video", "audio"].includes(mimeKind)) return mimeKind;
    const extension = (String(file.name).match(/\.[^.]+$/)?.[0] || "").toLowerCase();
    if ([".png", ".jpg", ".jpeg", ".jfif", ".jpe", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".avif", ".heic", ".heif"].includes(extension)) return "image";
    if ([".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpeg", ".mpg"].includes(extension)) return "video";
    if ([".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"].includes(extension)) return "audio";
    return null;
  }

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return "";
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function viewUrl(item) {
    return `/h3_easy/api/media?${new URLSearchParams({ name: item.name || "" }).toString()}`;
  }

  function outputUrl(job, download = false) {
    return `/h3_easy/api/output/${encodeURIComponent(job.id)}${download ? "?download=1" : ""}`;
  }

  function referenceLabels(items) {
    const labels = new Map();
    const embeddedAudioTotal = items.filter((item) => item.kind === "video" && item.has_audio === true).length;
    let picture = 0;
    let video = 0;
    let videoAudio = 0;
    let audio = 0;
    items.forEach((item, index) => {
      if (item.kind === "image") labels.set(index, [`<Picture ${++picture}>`]);
      if (item.kind === "video") {
        const current = [`<Video ${++video}>`];
        if (item.has_audio === true) current.push(`<Audio ${++videoAudio}>`);
        labels.set(index, current);
      }
      if (item.kind === "audio") labels.set(index, [`<Audio ${embeddedAudioTotal + ++audio}>`]);
    });
    return labels;
  }

  function showToast(message, error = false) {
    elements.toast.textContent = message;
    elements.toast.className = `toast show${error ? " error" : ""}`;
    clearTimeout(showToast.timer);
    showToast.timer = setTimeout(() => { elements.toast.className = "toast"; }, 3200);
  }

  function setConnection(status, text) {
    elements.connection.className = `connection-pill ${status}`;
    elements.connection.querySelector("span").textContent = text;
  }

  function validateNewFiles(files) {
    const counts = { image: 0, video: 0, audio: 0 };
    state.attachments.forEach((item) => { counts[item.kind] += 1; });
    const accepted = [];
    for (const file of files) {
      const kind = fileKind(file);
      if (!kind) throw new Error(`不支持的文件类型：${file.name}`);
      if (state.attachments.length + accepted.length >= LIMITS.total) throw new Error("参考素材总数最多 12 个");
      if (counts[kind] >= LIMITS[kind]) {
        const names = { image: "图片", video: "视频", audio: "音频" };
        throw new Error(`${names[kind]}最多 ${LIMITS[kind]} 个`);
      }
      counts[kind] += 1;
      accepted.push({ file, kind });
    }
    return accepted;
  }

  async function uploadFiles(fileList) {
    let accepted;
    try {
      accepted = validateNewFiles(Array.from(fileList || []));
    } catch (error) {
      showToast(error.message || String(error), true);
      return;
    }
    for (const { file, kind } of accepted) {
      const localId = makeId();
      const temporary = {
        localId,
        original_name: file.name,
        kind,
        size: file.size,
        preview: URL.createObjectURL(file),
        uploading: true,
      };
      state.attachments.push(temporary);
      state.uploadCount += 1;
      renderAttachments();
      try {
        const body = new FormData();
        body.append("file", file, file.name);
        const response = await apiFetch("/h3_easy/api/upload", { method: "POST", body });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || `上传 ${file.name} 失败`);
        Object.assign(temporary, data, { uploading: false });
      } catch (error) {
        state.attachments = state.attachments.filter((item) => item.localId !== localId);
        showToast(error.message || String(error), true);
      } finally {
        state.uploadCount -= 1;
        URL.revokeObjectURL(temporary.preview);
        delete temporary.preview;
        renderAttachments();
      }
    }
  }

  async function uploadFrame(file, slot) {
    if (!file) return;
    if (fileKind(file) !== "image") {
      showToast("首帧和尾帧只能选择图片", true);
      return;
    }
    const previous = state.frames[slot];
    const localId = makeId();
    const temporary = {
      localId,
      original_name: file.name,
      kind: "image",
      size: file.size,
      preview: URL.createObjectURL(file),
      uploading: true,
    };
    state.frames[slot] = temporary;
    state.uploadCount += 1;
    renderFrames();
    try {
      const body = new FormData();
      body.append("file", file, file.name);
      const response = await apiFetch("/h3_easy/api/upload", { method: "POST", body });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `上传 ${file.name} 失败`);
      if (state.frames[slot]?.localId === localId) Object.assign(temporary, data, { uploading: false });
    } catch (error) {
      if (state.frames[slot]?.localId === localId) state.frames[slot] = previous;
      showToast(error.message || String(error), true);
    } finally {
      state.uploadCount -= 1;
      URL.revokeObjectURL(temporary.preview);
      delete temporary.preview;
      renderFrames();
    }
  }

  async function uploadFrameFiles(fileList, preferredSlot) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    if (preferredSlot) {
      await uploadFrame(files[0], preferredSlot);
      if (files.length > 1) showToast("这个位置一次只接收一张图片");
      return;
    }
    for (const file of files.slice(0, 2)) {
      const slot = !state.frames.first ? "first" : !state.frames.last ? "last" : null;
      if (!slot) {
        showToast("首帧和尾帧都已有图片，请点击对应位置替换", true);
        break;
      }
      await uploadFrame(file, slot);
    }
  }

  function removeFrame(slot) {
    if (state.frames[slot]?.uploading) return;
    state.frames[slot] = null;
    renderFrames();
  }

  function removeAttachment(localId) {
    const item = state.attachments.find((candidate) => candidate.localId === localId);
    if (item?.uploading) return;
    state.attachments = state.attachments.filter((candidate) => candidate.localId !== localId);
    renderAttachments();
  }

  function insertTag(tag) {
    const input = elements.prompt;
    const before = input.value.slice(0, input.selectionStart);
    const after = input.value.slice(input.selectionEnd);
    const prefix = before && !/\s$/.test(before) ? " " : "";
    const suffix = after && !/^\s/.test(after) ? " " : "";
    input.value = `${before}${prefix}${tag}${suffix}${after}`;
    const cursor = (before + prefix + tag).length;
    input.setSelectionRange(cursor, cursor);
    input.focus();
    updatePromptCount();
  }

  function attachmentPreview(item) {
    const wrapper = document.createElement("div");
    wrapper.className = `attachment-preview ${item.kind}`;
    const url = item.preview || (item.name ? viewUrl(item) : "");
    if (item.kind === "image") {
      const image = document.createElement("img");
      image.src = url;
      image.alt = item.original_name || "参考图片";
      image.loading = "lazy";
      wrapper.append(image);
    } else if (item.kind === "video") {
      const video = document.createElement("video");
      video.src = url;
      video.muted = true;
      video.playsInline = true;
      video.preload = "metadata";
      video.controls = true;
      wrapper.append(video);
    } else {
      const icon = document.createElement("span");
      icon.textContent = "♫";
      wrapper.append(icon);
      if (url) {
        const audio = document.createElement("audio");
        audio.src = url;
        audio.preload = "metadata";
        audio.controls = true;
        wrapper.append(audio);
      }
    }
    return wrapper;
  }

  function renderAttachments() {
    elements.attachmentGrid.replaceChildren();
    const labels = referenceLabels(state.attachments);
    state.attachments.forEach((item, index) => {
      const card = document.createElement("article");
      card.className = `attachment-card${item.uploading ? " uploading" : ""}`;
      card.append(attachmentPreview(item));

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "attachment-remove";
      remove.textContent = "×";
      remove.title = "移除素材";
      remove.addEventListener("click", () => removeAttachment(item.localId));
      card.append(remove);

      const body = document.createElement("div");
      body.className = "attachment-body";
      const tagRow = document.createElement("div");
      tagRow.className = "attachment-tags";
      for (const tag of labels.get(index) || []) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "attachment-tag";
        button.textContent = tag;
        button.title = "插入到视频需求";
        button.addEventListener("click", () => insertTag(tag));
        tagRow.append(button);
      }
      const name = document.createElement("div");
      name.className = "attachment-name";
      name.textContent = item.original_name || item.name || "素材";
      name.title = name.textContent;
      const meta = document.createElement("div");
      meta.className = "attachment-meta";
      const details = [];
      if (item.width && item.height) details.push(`${item.width}×${item.height}`);
      if (item.duration) details.push(`${Number(item.duration).toFixed(1)}s`);
      if (item.kind === "video" && typeof item.has_audio === "boolean") details.push(item.has_audio ? "含音轨" : "无音轨");
      if (item.size) details.push(formatBytes(Number(item.size)));
      meta.textContent = details.join(" · ");
      body.append(tagRow, name, meta);
      card.append(body);
      elements.attachmentGrid.append(card);
    });
    elements.attachmentCount.textContent = `${state.attachments.length} / ${LIMITS.total} 个素材`;
    elements.submit.disabled = state.uploadCount > 0;
  }

  function renderFrame(slot) {
    const item = state.frames[slot];
    const content = slot === "first" ? elements.firstFrameContent : elements.lastFrameContent;
    const card = document.querySelector(`[data-frame-slot="${slot}"]`);
    const choose = document.querySelector(`[data-frame-choose="${slot}"]`);
    const remove = document.querySelector(`[data-frame-remove="${slot}"]`);
    content.replaceChildren();
    card.classList.toggle("has-frame", Boolean(item));
    card.classList.toggle("uploading", Boolean(item?.uploading));
    choose.textContent = item ? `替换${slot === "first" ? "首" : "尾"}帧` : `选择${slot === "first" ? "首" : "尾"}帧`;
    remove.hidden = !item;
    if (!item) {
      const empty = document.createElement("div");
      empty.className = "frame-empty";
      const icon = document.createElement("i");
      icon.textContent = "+";
      const title = document.createElement("strong");
      title.textContent = slot === "first" ? "添加开场画面" : "添加结束画面";
      const help = document.createElement("span");
      help.textContent = "点击选择或拖入图片";
      empty.append(icon, title, help);
      content.append(empty);
      return;
    }
    const image = document.createElement("img");
    image.src = item.preview || viewUrl(item);
    image.alt = item.original_name || (slot === "first" ? "首帧" : "尾帧");
    const filename = document.createElement("div");
    filename.className = "frame-file";
    filename.textContent = item.original_name || item.name || "图片";
    filename.title = filename.textContent;
    content.append(image, filename);
  }

  function renderFrames() {
    renderFrame("first");
    renderFrame("last");
    elements.submit.disabled = state.uploadCount > 0;
  }

  function setMode(mode) {
    state.mode = mode === "first_last" ? "first_last" : "reference";
    const isReference = state.mode === "reference";
    elements.dropzone.hidden = !isReference;
    elements.framePanel.hidden = isReference;
    elements.modeSelector.querySelectorAll("button[data-mode]").forEach((button) => {
      const active = button.dataset.mode === state.mode;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
    });
    const copy = MODE_COPY[state.mode];
    elements.composerDescription.textContent = copy.description;
    elements.prompt.placeholder = copy.placeholder;
    elements.promptHelp.innerHTML = copy.help;
    elements.manualPromptHelp.textContent = isReference
      ? "此模式不会调用大模型。请使用素材卡片上的 <Picture N> / <Video N> / <Audio N> 精确标签。"
      : "此模式不会调用大模型。首尾帧通过专用输入传入，请勿编写 <Picture> / <Video> / <Audio> 标签。";
    document.querySelectorAll("[data-prompt-preset]").forEach((button, index) => {
      const preset = copy.presets[index];
      if (!preset) return;
      button.textContent = preset[0];
      button.dataset.promptPreset = preset[1];
    });
    scheduleDraftEstimate();
  }

  function updatePromptCount() {
    elements.promptCount.textContent = `${elements.prompt.value.trim().length} 字`;
  }

  function alignedLength(seconds) {
    const frames = Math.max(5, Math.round(Number(seconds) * 24));
    return frames + ((5 - (frames % 17)) + 17) % 17;
  }

  function currentSettings() {
    const quality = RESOLUTIONS[elements.quality.value] ? elements.quality.value : "fast";
    const [width, height] = RESOLUTIONS[quality][elements.aspect.value] || RESOLUTIONS.fast["16:9"];
    return {
      aspect: elements.aspect.value,
      quality,
      width,
      height,
      duration: Number(elements.duration.value),
      steps: Number(elements.steps.value),
      model: elements.model.value.trim() || "gpt-5.6-luna",
      reasoning: elements.reasoning.value,
      seedMode: elements.seedMode.value === "manual" ? "manual" : "random",
      seed: Math.max(0, Math.min(2147483647, Math.floor(Number(elements.seed.value) || 0))),
    };
  }

  function generationSafetyMessage(settings = currentSettings()) {
    const work = settings.width * settings.height * alignedLength(settings.duration) * settings.steps;
    if (work <= MAX_SAFE_GENERATION_WORK) return "";
    return "这组画质、时长和采样步数超过本机安全负载。请降低一档画质、缩短时长或减少采样步数；完成后可再使用 AI 高清化。";
  }

  function refreshGenerationChoices() {
    const aspect = elements.aspect.value;
    const names = { fast: "快速生成", balanced: "均衡生成", native: "原生高画质" };
    [...elements.quality.options].forEach((option) => {
      const size = RESOLUTIONS[option.value]?.[aspect];
      if (size) option.textContent = `${names[option.value]} · H3 ${size[0]}×${size[1]}${option.value === "native" ? "（模型原生网格）" : ""}`;
    });
    const settings = currentSettings();
    [...elements.duration.options].forEach((option) => {
      const candidate = { ...settings, duration: Number(option.value) };
      option.disabled = Boolean(generationSafetyMessage(candidate));
      option.title = option.disabled ? "当前画质和步数下超过本机安全负载" : "";
    });
  }

  function formatTimeSpan(milliseconds, approximate = false) {
    const totalSeconds = Math.max(0, Math.round(Number(milliseconds || 0) / 1000));
    if (approximate) {
      if (totalSeconds < 60) return "不到 1 分钟";
      const minutes = Math.max(1, Math.round(totalSeconds / 60));
      if (minutes < 60) return `约 ${minutes} 分钟`;
      const hours = Math.floor(minutes / 60);
      const remainder = minutes % 60;
      return `约 ${hours} 小时${remainder ? ` ${remainder} 分钟` : ""}`;
    }
    if (totalSeconds < 60) return `${totalSeconds} 秒`;
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    if (minutes < 60) return `${minutes} 分${seconds ? ` ${seconds} 秒` : ""}`;
    const hours = Math.floor(minutes / 60);
    const remainder = minutes % 60;
    return `${hours} 小时${remainder ? ` ${remainder} 分` : ""}`;
  }

  function updateEstimateBanner() {
    const estimate = state.estimate;
    if (!estimate) {
      elements.draftRunEstimate.textContent = "正在计算…";
      elements.draftQueueEstimate.textContent = "正在读取…";
      return;
    }
    elements.draftRunEstimate.textContent = formatTimeSpan(estimate.estimated_run_ms, true);
    elements.draftQueueEstimate.textContent = estimate.queue_ahead > 0
      ? `前方 ${estimate.queue_ahead} 个 · 等待 ${formatTimeSpan(estimate.estimated_wait_ms, true)}`
      : "当前无需等待";
    const settings = currentSettings();
    const safetyMessage = generationSafetyMessage(settings);
    if (safetyMessage) {
      elements.draftRunEstimate.textContent = "已超过安全负载";
      elements.draftQueueEstimate.textContent = "请先调整生成规格";
      elements.estimateNote.textContent = safetyMessage;
      return;
    }
    const notes = [estimate.sample_count > 0
      ? `基于 ${estimate.sample_count} 次同类/本机任务校准`
      : "暂无足够历史样本，当前为保守估算"];
    if (settings.quality === "native") notes.push("原生高画质会显著增加显存和耗时");
    if (estimate.experimental_duration) notes.push("超过 15 秒超出官方标注训练范围，属于实验生成");
    elements.estimateNote.textContent = `${notes.join("；")}。`;
  }

  async function updateDraftEstimate() {
    clearTimeout(state.estimateTimer);
    if (!state.authenticated) return;
    const settings = currentSettings();
    refreshGenerationChoices();
    const safetyMessage = generationSafetyMessage(settings);
    if (safetyMessage) {
      state.estimate = null;
      elements.draftRunEstimate.textContent = "已超过安全负载";
      elements.draftQueueEstimate.textContent = "不会提交这个组合";
      elements.estimateNote.textContent = safetyMessage;
      return;
    }
    const query = new URLSearchParams({
      mode: state.mode,
      width: String(settings.width),
      height: String(settings.height),
      duration: String(settings.duration),
      steps: String(settings.steps),
    });
    try {
      const response = await apiFetch(`/h3_easy/api/estimate?${query.toString()}`, { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "无法估算耗时");
      state.estimate = data;
      updateEstimateBanner();
    } catch (error) {
      elements.draftRunEstimate.textContent = "暂时无法估算";
      elements.draftQueueEstimate.textContent = "稍后自动重试";
      if (error?.message) elements.estimateNote.textContent = error.message;
    }
  }

  function scheduleDraftEstimate() {
    clearTimeout(state.estimateTimer);
    state.estimateTimer = setTimeout(updateDraftEstimate, 180);
  }

  function serializableMediaItem({ name, original_name, kind, size, has_audio, duration, width, height }) {
    return {
      name,
      original_name,
      kind,
      ...(size ? { size } : {}),
      ...(typeof has_audio === "boolean" ? { has_audio } : {}),
      ...(duration ? { duration } : {}),
      ...(width ? { width } : {}),
      ...(height ? { height } : {}),
    };
  }

  function serializableAttachments(items = state.attachments) {
    return items.map(serializableMediaItem);
  }

  function serializableFrames(frames = state.frames) {
    return {
      first: frames.first ? serializableMediaItem(frames.first) : null,
      last: frames.last ? serializableMediaItem(frames.last) : null,
    };
  }

  function buildReferenceWorkflow(finalPrompt, attachments, settings, promptId) {
    return {
      "1": { class_type: "UNETLoader", inputs: { unet_name: "minimax_h3_ref2va_pruned_int8_convrot.safetensors", weight_dtype: "default" } },
      "2": { class_type: "CLIPLoader", inputs: { clip_name: "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", type: "minimax", device: "default" } },
      "3": { class_type: "VAELoader", inputs: { vae_name: "minimax_h3_video_vae_fp16.safetensors" } },
      "4": { class_type: "VAELoader", inputs: { vae_name: "minimax_h3_audio_vae_fp32.safetensors" } },
      "5": { class_type: "H3EasyReferenceMedia", inputs: { files_json: JSON.stringify(attachments) } },
      "6": { class_type: "H3OpenAICompatiblePromptOptimizer", inputs: {
        user_prompt: finalPrompt,
        reference_manifest: ["5", 1],
        model: settings.model,
        reasoning_effort: settings.reasoning,
        enable_optimizer: false,
        api_mode: "auto",
        timeout_seconds: 180,
      } },
      "7": { class_type: "H3EasyReferenceToVideo", inputs: {
        clip: ["2", 0], vae: ["3", 0], audio_vae: ["4", 0], prompt: ["6", 0], references: ["5", 0],
        width: settings.width, height: settings.height, length: alignedLength(settings.duration), ref_image_size: "match",
      } },
      "8": { class_type: "RandomNoise", inputs: { noise_seed: settings.seed } },
      "9": { class_type: "BasicGuider", inputs: { model: ["1", 0], conditioning: ["7", 0] } },
      "10": { class_type: "KSamplerSelect", inputs: { sampler_name: "res_multistep" } },
      "11": { class_type: "BasicScheduler", inputs: { model: ["1", 0], scheduler: "beta", steps: settings.steps, denoise: 1.0 } },
      "12": { class_type: "SamplerCustomAdvanced", inputs: { noise: ["8", 0], guider: ["9", 0], sampler: ["10", 0], sigmas: ["11", 0], latent_image: ["7", 1] } },
      "13": { class_type: "VAEDecode", inputs: { samples: ["12", 0], vae: ["3", 0] } },
      "14": { class_type: "VAEDecodeAudio", inputs: { samples: ["12", 0], vae: ["4", 0] } },
      "15": { class_type: "CreateVideo", inputs: { images: ["13", 0], audio: ["14", 0], fps: 24.0, bit_depth: 8 } },
      "16": { class_type: "SaveVideo", inputs: { video: ["15", 0], filename_prefix: `video/H3_Studio_${promptId.slice(0, 8)}`, format: "mp4", codec: "auto" } },
    };
  }

  function buildFirstLastWorkflow(finalPrompt, frames, settings, promptId) {
    const frameManifest = [
      "MODE: first_last",
      "first_frame: supplied through the dedicated first_frame model input",
      `last_frame: ${frames.last ? "supplied through the dedicated last_frame model input" : "not supplied"}`,
      "Do not emit Picture/Video/Audio tags in the optimized prompt.",
    ].join("\n");
    const conditioningInputs = {
      clip: ["2", 0],
      vae: ["3", 0],
      prompt: ["6", 0],
      width: settings.width,
      height: settings.height,
      length: alignedLength(settings.duration),
      first_frame: ["5", 0],
      ...(frames.last ? { last_frame: ["17", 0] } : {}),
    };
    return {
      "1": { class_type: "UNETLoader", inputs: { unet_name: "minimax_h3_fl2va_pruned_int8_convrot.safetensors", weight_dtype: "default" } },
      "2": { class_type: "CLIPLoader", inputs: { clip_name: "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", type: "minimax", device: "default" } },
      "3": { class_type: "VAELoader", inputs: { vae_name: "minimax_h3_video_vae_fp16.safetensors" } },
      "4": { class_type: "VAELoader", inputs: { vae_name: "minimax_h3_audio_vae_fp32.safetensors" } },
      "5": { class_type: "LoadImage", inputs: { image: frames.first.name } },
      "6": { class_type: "H3OpenAICompatiblePromptOptimizer", inputs: {
        user_prompt: finalPrompt,
        reference_manifest: frameManifest,
        model: settings.model,
        reasoning_effort: settings.reasoning,
        enable_optimizer: false,
        api_mode: "auto",
        timeout_seconds: 180,
      } },
      "7": { class_type: "MiniMaxH3ImageToVideo", inputs: conditioningInputs },
      "8": { class_type: "RandomNoise", inputs: { noise_seed: settings.seed } },
      "9": { class_type: "BasicGuider", inputs: { model: ["1", 0], conditioning: ["7", 0] } },
      "10": { class_type: "KSamplerSelect", inputs: { sampler_name: "res_multistep" } },
      "11": { class_type: "BasicScheduler", inputs: { model: ["1", 0], scheduler: "simple", steps: settings.steps, denoise: 1.0 } },
      "12": { class_type: "SamplerCustomAdvanced", inputs: { noise: ["8", 0], guider: ["9", 0], sampler: ["10", 0], sigmas: ["11", 0], latent_image: ["7", 1] } },
      "13": { class_type: "VAEDecode", inputs: { samples: ["12", 0], vae: ["3", 0] } },
      "14": { class_type: "VAEDecodeAudio", inputs: { samples: ["12", 0], vae: ["4", 0] } },
      "15": { class_type: "CreateVideo", inputs: { images: ["13", 0], audio: ["14", 0], fps: 24.0, bit_depth: 8 } },
      "16": { class_type: "SaveVideo", inputs: { video: ["15", 0], filename_prefix: `video/H3_Studio_FL_${promptId.slice(0, 8)}`, format: "mp4", codec: "auto" } },
      ...(frames.last ? { "17": { class_type: "LoadImage", inputs: { image: frames.last.name } } } : {}),
    };
  }

  function buildWorkflow(mode, finalPrompt, attachments, frames, settings, promptId) {
    return mode === "first_last"
      ? buildFirstLastWorkflow(finalPrompt, frames, settings, promptId)
      : buildReferenceWorkflow(finalPrompt, attachments, settings, promptId);
  }

  function saveLocalJobs() {
    // Jobs are persisted server-side and scoped to the signed-in user.
  }

  function loadLocalJobs() {
    localStorage.removeItem(STORAGE_KEY);
  }

  function setManualPromptEnabled(enabled) {
    elements.manualPromptToggle.checked = Boolean(enabled);
    elements.manualPromptField.hidden = !enabled;
    elements.manualPrompt.disabled = !enabled;
    if (enabled) elements.manualPrompt.focus();
  }

  async function submitJob() {
    const userPrompt = elements.prompt.value.trim();
    const manualPrompt = elements.manualPrompt.value.trim();
    const manualMode = elements.manualPromptToggle.checked;
    if (!manualMode && !userPrompt) {
      showToast("请先描述你想生成的视频", true);
      elements.prompt.focus();
      return;
    }
    if (manualMode && !manualPrompt) {
      showToast("请在 Prompt 高级输入中填写 H3 原始 Prompt", true);
      document.querySelector("#prompt-advanced").open = true;
      elements.manualPrompt.focus();
      return;
    }
    if (state.uploadCount > 0 || state.attachments.some((item) => item.uploading) || Object.values(state.frames).some((item) => item?.uploading)) {
      showToast("素材还在上传，请稍候", true);
      return;
    }
    if (state.mode === "first_last" && !state.frames.first) {
      showToast("首尾帧模式请至少选择首帧", true);
      document.querySelector('[data-frame-slot="first"]').scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    if (state.mode === "reference" && state.attachments.length === 0) {
      showToast("参考素材模式请至少添加一个素材", true);
      elements.dropzone.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }

    const promptId = makeId();
    const attachments = serializableAttachments();
    const frames = serializableFrames();
    const settings = currentSettings();
    const safetyMessage = generationSafetyMessage(settings);
    if (safetyMessage) {
      showToast(safetyMessage, true);
      document.querySelector(".advanced-panel").open = true;
      return;
    }
    if (settings.seedMode === "random") {
      settings.seed = randomSeed();
      elements.seed.value = String(settings.seed);
    }
    elements.submit.disabled = true;
    elements.submit.querySelector("span").textContent = "正在提交…";

    try {
      const finalPrompt = manualMode ? manualPrompt : userPrompt;
      const displayPrompt = userPrompt || finalPrompt;
      const meta = {
        kind: "h3_easy_studio",
        version: 6,
        created_at: Date.now(),
        mode: state.mode,
        prompt: displayPrompt,
        userPrompt,
        promptMode: manualMode ? "manual" : "ai",
        rawPrompt: manualMode ? finalPrompt : "",
        optimizedPrompt: manualMode ? finalPrompt : "",
        attachments,
        frames,
        settings,
      };
      const workflow = buildWorkflow(state.mode, finalPrompt, attachments, frames, settings, promptId);
      const response = await apiFetch(manualMode ? "/h3_easy/api/prompt" : "/h3_easy/api/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Comfy-Usage-Source": "H3 Easy Studio" },
        body: JSON.stringify({
          prompt: workflow,
          prompt_id: promptId,
          client_id: state.clientId,
          extra_data: { h3_easy_app: meta },
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        const details = result.error?.message || result.error || Object.values(result.node_errors || {})[0]?.errors?.[0]?.message;
        throw new Error(details || "任务校验失败");
      }
      state.jobs.set(promptId, {
        id: promptId,
        createdAt: meta.created_at,
        mode: state.mode,
        prompt: displayPrompt,
        userPrompt,
        promptMode: meta.promptMode,
        rawPrompt: meta.rawPrompt,
        optimizedPrompt: meta.optimizedPrompt,
        attachments,
        frames,
        settings,
        status: manualMode ? "pending" : (result.status || "optimizing"),
        number: result.number,
        stage: manualMode ? "已加入生成队列" : (result.stage || "等待 AI 润色"),
        progress: manualMode ? 0 : 2,
        estimatedRunMs: state.estimate?.estimated_run_ms,
        estimatedWaitMs: state.estimate?.estimated_wait_ms,
        queueAhead: state.estimate?.queue_ahead || 0,
      });
      saveLocalJobs();
      renderJobs();
      showToast(manualMode ? "任务已加入生成队列，可以继续创建下一个" : "已提交，AI 润色将在后台排队；可以继续构思下一个");
      elements.prompt.value = "";
      elements.manualPrompt.value = "";
      setManualPromptEnabled(false);
      if (state.mode === "reference") state.attachments = [];
      else state.frames = { first: null, last: null };
      renderAttachments();
      renderFrames();
      updatePromptCount();
      randomizeSeed();
      elements.prompt.focus();
      setTimeout(syncJobs, 250);
      setTimeout(updateDraftEstimate, 350);
    } catch (error) {
      showToast(error.message || String(error), true);
    } finally {
      elements.submit.disabled = false;
      elements.submit.querySelector("span").textContent = "提交到任务队列";
    }
  }

  function metaFromQueueRow(row) {
    const extra = row?.[3] || {};
    return extra.h3_easy_app || null;
  }

  function ingestMeta(id, meta, status, extra = {}) {
    if (!id || !meta || meta.kind !== "h3_easy_studio") return null;
    const existing = state.jobs.get(id) || {};
    const job = {
      ...existing,
      id,
      createdAt: meta.created_at || existing.createdAt || Date.now(),
      mode: meta.mode || existing.mode || "reference",
      prompt: meta.prompt || existing.prompt || "",
      attachments: meta.attachments || existing.attachments || [],
      frames: meta.frames || existing.frames || { first: null, last: null },
      settings: meta.settings || existing.settings || {},
      status: status || existing.status || "pending",
      ...extra,
    };
    state.jobs.set(id, job);
    return job;
  }

  function errorFromHistory(entry) {
    const messages = entry?.status?.messages || [];
    for (const message of messages) {
      const tuple = Array.isArray(message) ? message : message?.value;
      if (tuple?.[0] === "execution_error") return tuple[1]?.exception_message || tuple[1]?.exception_type || "任务执行失败";
      if (tuple?.[0] === "execution_interrupted") return "任务已取消";
    }
    return entry?.status?.status_str === "error" ? "任务执行失败" : "";
  }

  function ingestHistoryEntry(id, entry) {
    const meta = entry?.prompt?.[3]?.h3_easy_app;
    const local = state.jobs.get(id);
    if (!meta && !local) return;
    const error = errorFromHistory(entry);
    const output = entry?.outputs?.["16"]?.images?.[0] || local?.output;
    const optimizedPrompt = entry?.outputs?.["6"]?.text?.[0] || local?.optimizedPrompt;
    const completed = entry?.status?.status_str === "success" && entry?.status?.completed !== false;
    ingestMeta(id, meta || { kind: "h3_easy_studio", ...local }, error ? "failed" : completed ? "completed" : local?.status, {
      error,
      output,
      optimizedPrompt,
      progress: completed ? 100 : local?.progress,
      stage: error ? "执行失败" : completed ? "生成完成" : local?.stage,
    });
  }

  async function fetchJson(url, options) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 6500);
    try {
      const response = await apiFetch(url, { ...options, signal: controller.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } finally {
      clearTimeout(timeout);
    }
  }

  async function syncJobs() {
    if (state.syncing) return;
    state.syncing = true;
    try {
      if (!state.authenticated) return;
      const data = await fetchJson("/h3_easy/api/jobs");
      for (const job of data.jobs || []) state.jobs.set(job.id, { ...state.jobs.get(job.id), ...job });
      state.optimizerCount = Number(data.optimization_remaining || 0);
      elements.queuePill.textContent = `全局队列 ${Number(data.queue_remaining || 0)}`;
      setConnection("online", "服务已连接");
      saveLocalJobs();
      renderJobs();
      scheduleDraftEstimate();
    } catch (error) {
      if (error.name !== "AbortError") setConnection("offline", "连接重试中");
    } finally {
      state.syncing = false;
    }
  }

  function handleSocketMessage(event) {
    if (typeof event.data !== "string") return;
    let message;
    try { message = JSON.parse(event.data); } catch { return; }
    const data = message.data || {};
    const id = data.prompt_id;
    const job = id ? state.jobs.get(id) : null;

    if (message.type === "status") {
      const remaining = data.status?.exec_info?.queue_remaining;
      if (Number.isFinite(remaining)) elements.queuePill.textContent = `全局队列 ${remaining + state.optimizerCount}`;
    }
    if (!job) {
      if (["status", "execution_start", "execution_success", "execution_error"].includes(message.type)) setTimeout(syncJobs, 120);
      return;
    }
    if (message.type === "execution_start") {
      Object.assign(job, { status: "running", stage: "任务开始运行", progress: 1 });
    } else if (message.type === "executing") {
      if (data.node) job.stage = job.mode === "upscale" ? "正在逐帧 AI 高清化并保留音轨" : (NODE_STAGES[String(data.node)] || "正在处理");
    } else if (message.type === "progress") {
      const value = Number(data.value || 0);
      const max = Number(data.max || 1);
      job.progress = Math.max(2, Math.min(96, Math.round(value / max * 100)));
    } else if (message.type === "executed") {
      if (String(data.node) === "6") job.optimizedPrompt = data.output?.text?.[0] || job.optimizedPrompt;
      if (String(data.node) === "16") job.output = data.output?.images?.[0] || job.output;
    } else if (message.type === "execution_error") {
      Object.assign(job, { status: "failed", stage: "执行失败", error: data.exception_message || data.exception_type || "任务执行失败" });
    } else if (message.type === "execution_interrupted") {
      Object.assign(job, { status: "failed", stage: "已取消", error: "任务已取消" });
    } else if (message.type === "execution_success") {
      Object.assign(job, { status: "completed", stage: "生成完成", progress: 100 });
      setTimeout(syncJobs, 180);
    }
    saveLocalJobs();
    renderJobs();
  }

  function connectSocket() {
    clearTimeout(state.reconnectTimer);
    if (!state.authenticated) return;
    setConnection("online", "服务已连接");
    syncJobs();
  }

  function statusLabel(status) {
    return ({ optimizing: "AI 润色中", pending: "排队中", running: "生成中", completed: "已完成", failed: "失败", cancelled: "已取消", cancelling: "取消中" })[status] || "等待中";
  }

  function relativeTime(timestamp) {
    const seconds = Math.max(0, Math.round((Date.now() - Number(timestamp || Date.now())) / 1000));
    if (seconds < 60) return "刚刚";
    if (seconds < 3600) return `${Math.floor(seconds / 60)} 分钟前`;
    if (seconds < 86400) return `${Math.floor(seconds / 3600)} 小时前`;
    return new Date(timestamp).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  function jobTimingText(job) {
    if (job.status === "optimizing") {
      const elapsed = Date.now() - Number(job.optimizationStartedAt || job.createdAt || Date.now());
      const queueText = Number(job.optimizerAhead || 0) > 0 ? ` · 前方 ${job.optimizerAhead} 个润色任务` : "";
      return `${job.stage || "等待 AI 润色"}${queueText} · 已等待 ${formatTimeSpan(elapsed)} · 完成后自动进入生成队列`;
    }
    if (job.status === "pending") {
      const parts = [Number(job.queueAhead || 0) > 0 ? `前方 ${job.queueAhead} 个任务` : "即将开始"];
      if (Number(job.estimatedWaitMs) > 0) parts.push(`预计等待 ${formatTimeSpan(job.estimatedWaitMs, true)}`);
      if (Number(job.estimatedRunMs) > 0) parts.push(`预计生成 ${formatTimeSpan(job.estimatedRunMs, true)}`);
      return parts.join(" · ");
    }
    if (["running", "cancelling"].includes(job.status)) {
      const elapsed = job.startedAt ? Date.now() - Number(job.startedAt) : Number(job.elapsedMs || 0);
      const parts = [`已耗时 ${formatTimeSpan(elapsed)}`];
      if (job.status === "cancelling") parts.push("正在安全中止");
      else if (Number(job.estimatedRunMs) > 0) {
        const remaining = Math.max(0, Number(job.estimatedRunMs) - elapsed);
        parts.push(remaining > 0 ? `预计剩余 ${formatTimeSpan(remaining, true)}` : "已超过预估，仍在生成");
      }
      return parts.join(" · ");
    }
    const elapsed = Number(job.elapsedMs || (job.startedAt && job.finishedAt ? Number(job.finishedAt) - Number(job.startedAt) : 0));
    if (elapsed > 0) return `${job.status === "cancelled" ? "取消前运行" : "任务耗时"} ${formatTimeSpan(elapsed)}`;
    if (Number(job.optimizationElapsedMs) > 0) return `AI 润色耗时 ${formatTimeSpan(job.optimizationElapsedMs)}`;
    if (job.status === "cancelled") return "排队时取消 · 未占用生成时间";
    return "暂无耗时记录";
  }

  function updateLiveTimers() {
    document.querySelectorAll("[data-job-timing]").forEach((element) => {
      const job = state.jobs.get(element.dataset.jobTiming);
      if (job) element.textContent = jobTimingText(job);
    });
  }

  function taskButton(label, className, handler) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `task-button ${className || ""}`.trim();
    button.textContent = label;
    button.addEventListener("click", handler);
    return button;
  }

  function restoreJob(job) {
    elements.prompt.value = job.userPrompt ?? job.prompt ?? "";
    setMode(job.mode || "reference");
    const manualMode = job.promptMode === "manual";
    elements.manualPrompt.value = manualMode ? (job.rawPrompt || job.optimizedPrompt || "") : "";
    setManualPromptEnabled(manualMode);
    state.attachments = (job.attachments || []).map((item) => ({ ...item, localId: makeId(), uploading: false }));
    state.frames = {
      first: job.frames?.first ? { ...job.frames.first, localId: makeId(), uploading: false } : null,
      last: job.frames?.last ? { ...job.frames.last, localId: makeId(), uploading: false } : null,
    };
    const settings = job.settings || {};
    if (settings.aspect) elements.aspect.value = settings.aspect;
    if (settings.quality && RESOLUTIONS[settings.quality]) {
      elements.quality.value = settings.quality;
    } else if (settings.width && settings.height) {
      const matchedQuality = Object.entries(RESOLUTIONS).find(([, ratios]) => {
        const size = ratios[settings.aspect || "16:9"];
        return size?.[0] === Number(settings.width) && size?.[1] === Number(settings.height);
      })?.[0];
      elements.quality.value = matchedQuality || "fast";
    }
    if (settings.duration) elements.duration.value = String(settings.duration);
    if (settings.steps) elements.steps.value = String(settings.steps);
    if (settings.model) elements.model.value = settings.model;
    if (settings.reasoning) elements.reasoning.value = settings.reasoning;
    if (Number.isFinite(settings.seed)) elements.seed.value = String(settings.seed);
    elements.seedMode.value = settings.seedMode === "random" ? "random" : "manual";
    updateSeedMode();
    renderAttachments();
    renderFrames();
    updatePromptCount();
    scheduleDraftEstimate();
    document.querySelector(".composer-panel").scrollIntoView({ behavior: "smooth", block: "start" });
    (manualMode ? elements.manualPrompt : elements.prompt).focus();
    showToast("任务内容已放回输入区，可以修改后再次提交");
  }

  async function cancelJob(job) {
    try {
      job.status = "cancelling";
      job.stage = "正在取消";
      renderJobs();
      const response = await apiFetch(`/h3_easy/api/jobs/${encodeURIComponent(job.id)}/cancel`, { method: "POST" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "取消任务失败");
      if (data.state === "cancelled") {
        Object.assign(job, { status: "cancelled", stage: "已取消", error: "", cancelled: true, finishedAt: Date.now() });
      }
      showToast(data.state === "cancelling" ? "正在安全中止生成" : "任务已从队列取消");
      saveLocalJobs();
      renderJobs();
      setTimeout(syncJobs, 250);
      setTimeout(updateDraftEstimate, 350);
    } catch (error) {
      showToast(error.message || String(error), true);
      setTimeout(syncJobs, 150);
    }
  }

  function openFloatingPlayer(job) {
    if (!job?.output) return;
    const url = outputUrl(job);
    if (elements.floatingVideo.dataset.jobId !== job.id) {
      elements.floatingVideo.pause();
      elements.floatingVideo.src = url;
      elements.floatingVideo.dataset.jobId = job.id;
      elements.floatingVideo.load();
    }
    elements.playerTitle.textContent = job.mode === "upscale" ? `高清版 · ${job.output.filename || "视频"}` : (job.prompt || job.output.filename || "视频预览");
    elements.floatingPlayer.hidden = false;
  }

  function closeFloatingPlayer() {
    elements.floatingVideo.pause();
    elements.floatingPlayer.hidden = true;
  }

  function upscaleTargetSize(job, target) {
    const aspect = job.settings?.aspect || "16:9";
    const sizes = {
      "1080p": { "16:9": [1920,1080], "9:16": [1080,1920], "1:1": [1080,1080], "4:3": [1440,1080], "3:4": [1080,1440] },
      "1440p": { "16:9": [2560,1440], "9:16": [1440,2560], "1:1": [1440,1440], "4:3": [1920,1440], "3:4": [1440,1920] },
      "4k": { "16:9": [3840,2160], "9:16": [2160,3840], "1:1": [2160,2160], "4:3": [2880,2160], "3:4": [2160,2880] },
    };
    return sizes[target]?.[aspect] || sizes[target]?.["16:9"] || [1920,1080];
  }

  function updateUpscaleNote() {
    const job = state.upscaleSourceJob;
    if (!job) return;
    const [width, height] = upscaleTargetSize(job, elements.upscaleTarget.value);
    const source = job.settings || {};
    const method = elements.upscaleFit.value === "crop" ? "轻微中心裁切并填满" : "完整保留，必要时留黑边";
    elements.upscaleNote.textContent = `${source.width || "?"}×${source.height || "?"} → ${width}×${height}；${method}。将创建独立任务，原视频和音轨保留。`;
  }

  function openUpscaleDialog(job) {
    state.upscaleSourceJob = job;
    elements.upscaleSource.textContent = job.mode === "upscale"
      ? `基于现有高清版：${job.output?.filename || job.prompt}`
      : `源视频：${job.prompt || job.output?.filename || "已完成视频"}`;
    elements.upscaleTarget.value = job.settings?.width >= 2500 ? "4k" : "1080p";
    elements.upscaleModel.value = "auto";
    elements.upscaleFit.value = "crop";
    updateUpscaleNote();
    elements.upscaleDialog.showModal();
  }

  async function submitUpscale(event) {
    event.preventDefault();
    const source = state.upscaleSourceJob;
    if (!source?.output) return;
    elements.upscaleSubmit.disabled = true;
    elements.upscaleSubmit.querySelector("span").textContent = "正在加入队列…";
    try {
      const response = await apiFetch(`/h3_easy/api/jobs/${encodeURIComponent(source.id)}/upscale`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: elements.upscaleTarget.value, model: elements.upscaleModel.value, fit: elements.upscaleFit.value }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "高清化任务提交失败");
      const [width, height] = upscaleTargetSize(source, elements.upscaleTarget.value);
      state.jobs.set(data.prompt_id, {
        id: data.prompt_id,
        createdAt: Date.now(),
        mode: "upscale",
        taskType: "upscale",
        sourceJobId: source.id,
        prompt: `AI 高清化 · ${source.prompt || source.output.filename || "视频"}`,
        settings: { upscale: true, aspect: source.settings?.aspect || "16:9", width, height, target: elements.upscaleTarget.value, duration: source.settings?.duration },
        status: "pending",
        stage: "已加入高清化队列",
        progress: 0,
      });
      elements.upscaleDialog.close();
      state.upscaleSourceJob = null;
      renderJobs();
      showToast("高清化任务已加入队列，原视频会保留");
      setTimeout(syncJobs, 250);
    } catch (error) {
      showToast(error.message || String(error), true);
    } finally {
      elements.upscaleSubmit.disabled = false;
      elements.upscaleSubmit.querySelector("span").textContent = "加入高清化队列";
    }
  }

  function createJobCard(job) {
    const card = document.createElement("article");
    card.className = "job-card";
    const main = document.createElement("div");
    main.className = "job-main";
    const content = document.createElement("div");
    content.className = "job-content";
    const top = document.createElement("div");
    top.className = "job-topline";
    const status = document.createElement("span");
    status.className = `job-status ${job.status || "pending"}`;
    status.textContent = statusLabel(job.status);
    const time = document.createElement("span");
    time.className = "job-time";
    time.textContent = relativeTime(job.createdAt);
    top.append(status, time);

    const prompt = document.createElement("p");
    prompt.className = "job-prompt";
    prompt.textContent = job.prompt || "未命名任务";
    const meta = document.createElement("div");
    meta.className = "job-meta";
    const settings = job.settings || {};
    const isFirstLast = job.mode === "first_last";
    const isUpscale = job.mode === "upscale" || job.taskType === "upscale";
    const metaValues = [
      ...(state.user?.role === "admin" && job.owner?.username ? [`用户：${job.owner.display_name || job.owner.username}`] : []),
      isUpscale ? "AI 高清化" : (isFirstLast ? "首尾帧" : "参考素材"),
      ...(isUpscale ? [] : [job.promptMode === "manual" ? "手动 H3 Prompt" : "AI 润色"]),
      isUpscale
        ? `${settings.sourceWidth || "?"}×${settings.sourceHeight || "?"} → ${settings.width || "?"}×${settings.height || "?"}`
        : isFirstLast
        ? (job.frames?.last ? "首帧 + 尾帧" : "仅首帧")
        : `${(job.attachments || []).length} 个素材`,
      ...(isUpscale ? [settings.modelProfile === "anime_4x" ? "动漫视频模型" : "Real-ESRGAN"] : [`${settings.aspect || "16:9"} · H3 ${settings.width || 608}×${settings.height || 352}`]),
      `${settings.duration || 2} 秒`,
      ...(!isUpscale ? [`${settings.steps || 8} 步`] : []),
    ];
    metaValues.forEach((value) => {
      const chip = document.createElement("span");
      chip.textContent = value;
      meta.append(chip);
    });
    const timing = document.createElement("div");
    timing.className = "job-timing";
    timing.dataset.jobTiming = job.id;
    timing.textContent = jobTimingText(job);
    content.append(top, prompt, meta, timing);

    if (["optimizing", "running", "pending", "cancelling"].includes(job.status)) {
      const stage = document.createElement("div");
      stage.className = "job-stage";
      stage.textContent = job.stage || (job.status === "optimizing" ? "等待 AI 润色" : (job.status === "pending" ? "等待前方任务完成" : "正在生成"));
      const track = document.createElement("div");
      track.className = "progress-track";
      const fill = document.createElement("i");
      fill.style.setProperty("--progress", `${job.status === "pending" ? 3 : Math.max(2, job.progress || 2)}%`);
      track.append(fill);
      content.append(stage, track);
    }
    if (job.error) {
      const error = document.createElement("div");
      error.className = "job-error";
      error.textContent = job.error;
      content.append(error);
    }

    const preview = document.createElement("div");
    preview.className = "job-preview";
    if (job.output) {
      const video = document.createElement("video");
      video.src = outputUrl(job);
      video.controls = true;
      video.preload = "metadata";
      video.playsInline = true;
      video.loop = false;
      const open = document.createElement("button");
      open.type = "button";
      open.className = "preview-open-button";
      open.textContent = "浮窗预览";
      open.addEventListener("click", () => openFloatingPlayer(job));
      preview.append(video, open);
    } else {
      const sourceImage = isFirstLast
        ? job.frames?.first
        : (job.attachments || []).find((item) => item.kind === "image");
      if (sourceImage?.name) {
        const image = document.createElement("img");
        image.src = viewUrl(sourceImage);
        image.alt = isFirstLast ? "任务首帧" : "任务参考图";
        const label = document.createElement("span");
        label.className = "job-source-label";
        label.textContent = isFirstLast ? "首帧预览" : "参考图预览";
        preview.append(image, label);
      } else {
        const placeholder = document.createElement("div");
        placeholder.className = "job-preview-placeholder";
        const symbol = document.createElement("span");
        symbol.textContent = job.status === "failed" ? "!" : job.status === "completed" ? "✓" : "◌";
        placeholder.append(symbol);
        preview.append(placeholder);
      }
    }
    main.append(content, preview);
    card.append(main);

    const actions = document.createElement("div");
    actions.className = "job-actions";
    if (!isUpscale) actions.append(taskButton("复用设置", "primary", () => restoreJob(job)));
    if (job.output) {
      actions.append(taskButton("浮窗预览", "primary", () => openFloatingPlayer(job)));
      const download = document.createElement("a");
      download.className = "task-button";
      download.textContent = "下载视频";
      download.href = outputUrl(job, true);
      download.download = job.output.filename || "h3-video.mp4";
      download.style.display = "inline-flex";
      download.style.alignItems = "center";
      download.style.textDecoration = "none";
      actions.append(download);
      actions.append(taskButton("AI 扩分辨率", "", () => openUpscaleDialog(job)));
    }
    if (job.optimizedPrompt) {
      const promptKind = job.promptMode === "manual" ? "手动 Prompt" : "AI 润色 Prompt";
      actions.append(taskButton(`查看${promptKind}`, "", () => {
        const details = card.querySelector(".job-details");
        if (details) {
          details.open = true;
          details.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      }));
      actions.append(taskButton(`复制${promptKind}`, "", async () => {
        await copyText(job.optimizedPrompt);
        showToast(`${promptKind} 已复制`);
      }));
    }
    if (["optimizing", "pending", "running"].includes(job.status)) {
      actions.append(taskButton("取消任务", "danger", () => cancelJob(job)));
    }
    card.append(actions);

    if (job.optimizedPrompt) {
      const details = document.createElement("details");
      details.className = "job-details";
      const summary = document.createElement("summary");
      summary.textContent = job.promptMode === "manual"
        ? "模型实际使用的手动 H3 Prompt"
        : "AI 润色后的完整 Prompt（模型实际使用）";
      const value = document.createElement("pre");
      value.className = "optimized-prompt";
      value.textContent = job.optimizedPrompt;
      details.append(summary, value);
      card.append(details);
    }
    return card;
  }

  function visibleJobs() {
    const all = [...state.jobs.values()].sort((a, b) => Number(b.createdAt || 0) - Number(a.createdAt || 0));
    if (state.filter === "active") return all.filter((job) => ["optimizing", "pending", "running", "cancelling"].includes(job.status));
    if (state.filter === "completed") return all.filter((job) => ["completed", "failed", "cancelled"].includes(job.status));
    return all;
  }

  function jobRenderKey(job) {
    return JSON.stringify({
      status: job.status, stage: job.stage, progress: job.progress, error: job.error,
      output: job.output, prompt: job.prompt, mode: job.mode, taskType: job.taskType,
      settings: job.settings, owner: job.owner, optimizedPrompt: job.optimizedPrompt,
      attachments: job.attachments, frames: job.frames,
    });
  }

  async function handleLogin(event) {
    event.preventDefault();
    elements.loginError.textContent = "";
    elements.loginSubmit.disabled = true;
    try {
      const response = await fetch("/h3_easy/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: elements.loginUsername.value.trim(), password: elements.loginPassword.value }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "登录失败");
      applySession(data);
      elements.loginPassword.value = "";
      connectSocket();
    } catch (error) {
      elements.loginError.textContent = error.message || String(error);
    } finally {
      elements.loginSubmit.disabled = false;
    }
  }

  function toggleAuthForm(showRegister) {
    elements.loginForm.hidden = showRegister;
    elements.registerForm.hidden = !showRegister;
    elements.loginError.textContent = "";
    elements.registerError.textContent = "";
    (showRegister ? elements.registerUsername : elements.loginUsername).focus();
  }

  async function handleRegister(event) {
    event.preventDefault();
    elements.registerError.textContent = "";
    if (elements.registerPassword.value !== elements.registerPasswordConfirm.value) {
      elements.registerError.textContent = "两次输入的密码不一致";
      return;
    }
    elements.registerSubmit.disabled = true;
    try {
      const response = await fetch("/h3_easy/api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: elements.registerUsername.value.trim(),
          display_name: elements.registerDisplayName.value.trim(),
          password: elements.registerPassword.value,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "注册失败");
      applySession(data);
      elements.registerForm.reset();
      toggleAuthForm(false);
      connectSocket();
      showToast("账号已创建，已进入个人空间");
    } catch (error) {
      elements.registerError.textContent = error.message || String(error);
    } finally {
      elements.registerSubmit.disabled = false;
    }
  }

  async function logout() {
    try { await apiFetch("/h3_easy/api/logout", { method: "POST" }); } catch { /* session is cleared locally regardless */ }
    state.jobs.clear();
    renderJobs();
    showLogin();
  }

  function renderAdminUsers(users) {
    elements.adminUsers.replaceChildren(...users.map((user) => {
      const row = document.createElement("article");
      row.className = "admin-user";
      const identity = document.createElement("div");
      const name = document.createElement("strong");
      name.textContent = `${user.display_name} · ${user.username}`;
      const meta = document.createElement("small");
      meta.textContent = `${user.role === "admin" ? "管理员" : "普通用户"} · ${user.active ? "已启用" : "已停用"}`;
      identity.append(name, meta);
      const actions = document.createElement("div");
      actions.className = "admin-user-actions";
      actions.append(taskButton("重置密码", "", async () => {
        const password = window.prompt(`为 ${user.username} 设置新密码（至少 10 位）`);
        if (!password) return;
        const response = await apiFetch(`/h3_easy/api/admin/users/${user.id}/reset-password`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
        const data = await response.json();
        if (!response.ok) return showToast(data.error || "重置失败", true);
        showToast("密码已重置，该用户需要重新登录");
      }));
      if (user.id !== state.user?.id) actions.append(taskButton(user.active ? "停用" : "启用", user.active ? "danger" : "primary", async () => {
        const response = await apiFetch(`/h3_easy/api/admin/users/${user.id}/active`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: !user.active }) });
        const data = await response.json();
        if (!response.ok) return showToast(data.error || "操作失败", true);
        await loadAdminUsers();
      }));
      row.append(identity, actions);
      return row;
    }));
  }

  async function loadAdminUsers() {
    const response = await apiFetch("/h3_easy/api/admin/users");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "无法读取用户列表");
    renderAdminUsers(data.users || []);
  }

  async function openAdminUsers() {
    try {
      await loadAdminUsers();
      elements.adminDialog.showModal();
    } catch (error) {
      showToast(error.message || String(error), true);
    }
  }

  async function createAdminUser(event) {
    event.preventDefault();
    const response = await apiFetch("/h3_easy/api/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: elements.newUsername.value.trim(),
        display_name: elements.newDisplayName.value.trim(),
        password: elements.newPassword.value,
        role: elements.newRole.value,
      }),
    });
    const data = await response.json();
    if (!response.ok) return showToast(data.error || "创建失败", true);
    elements.adminCreateForm.reset();
    await loadAdminUsers();
    showToast(`账号 ${data.user.username} 已创建`);
  }

  function renderJobs() {
    const jobs = visibleJobs();
    const desired = [];
    jobs.forEach((job) => {
      const key = jobRenderKey(job);
      let card = state.jobCards.get(job.id);
      if (!card || card.dataset.renderKey !== key) {
        if (card && document.fullscreenElement && card.contains(document.fullscreenElement)) {
          desired.push(card);
          return;
        }
        card = createJobCard(job);
        card.dataset.jobId = job.id;
        card.dataset.renderKey = key;
        state.jobCards.set(job.id, card);
      }
      desired.push(card);
    });
    const desiredSet = new Set(desired);
    let cursor = elements.jobsList.firstChild;
    desired.forEach((card) => {
      if (card === cursor) {
        cursor = cursor.nextSibling;
      } else {
        elements.jobsList.insertBefore(card, cursor);
      }
    });
    [...elements.jobsList.children].forEach((card) => { if (!desiredSet.has(card)) card.remove(); });
    elements.emptyState.classList.toggle("hidden", jobs.length > 0);
    const all = [...state.jobs.values()];
    elements.runningCount.textContent = String(all.filter((job) => ["running", "cancelling"].includes(job.status)).length);
    elements.pendingCount.textContent = String(all.filter((job) => ["optimizing", "pending"].includes(job.status)).length);
  }

  function updateSeedMode() {
    const random = elements.seedMode.value === "random";
    elements.seed.disabled = random;
    elements.seedHint.textContent = random
      ? "每次提交自动随机，复用设置时也会重新随机。"
      : "使用固定种子，复用设置时保持不变。";
  }

  function randomSeed() {
    if (globalThis.crypto?.getRandomValues) {
      const buffer = new Uint32Array(1);
      globalThis.crypto.getRandomValues(buffer);
      return buffer[0] & 0x7fffffff;
    } else {
      return Math.floor(Math.random() * 2147483648);
    }
  }

  function bindEvents() {
    elements.loginForm.addEventListener("submit", handleLogin);
    elements.registerForm.addEventListener("submit", handleRegister);
    elements.showRegister.addEventListener("click", () => toggleAuthForm(true));
    elements.showLogin.addEventListener("click", () => toggleAuthForm(false));
    elements.logout.addEventListener("click", logout);
    elements.adminUsersButton.addEventListener("click", openAdminUsers);
    elements.adminClose.addEventListener("click", () => elements.adminDialog.close());
    elements.adminCreateForm.addEventListener("submit", createAdminUser);
    elements.upscaleForm.addEventListener("submit", submitUpscale);
    elements.upscaleClose.addEventListener("click", () => elements.upscaleDialog.close());
    elements.upscaleCancel.addEventListener("click", () => elements.upscaleDialog.close());
    [elements.upscaleTarget, elements.upscaleFit].forEach((input) => input.addEventListener("change", updateUpscaleNote));
    elements.playerClose.addEventListener("click", closeFloatingPlayer);
    elements.playerPip.addEventListener("click", async () => {
      try {
        if (document.pictureInPictureElement) await document.exitPictureInPicture();
        else if (document.pictureInPictureEnabled) await elements.floatingVideo.requestPictureInPicture();
      } catch (error) { showToast(error.message || "浏览器不支持画中画", true); }
    });
    elements.playerDragHandle.addEventListener("pointerdown", (event) => {
      if (event.target.closest("button")) return;
      const rect = elements.floatingPlayer.getBoundingClientRect();
      const startX = event.clientX;
      const startY = event.clientY;
      const startLeft = rect.left;
      const startTop = rect.top;
      const move = (moveEvent) => {
        const left = Math.max(0, Math.min(window.innerWidth - 100, startLeft + moveEvent.clientX - startX));
        const top = Math.max(0, Math.min(window.innerHeight - 60, startTop + moveEvent.clientY - startY));
        elements.floatingPlayer.style.left = `${left}px`;
        elements.floatingPlayer.style.top = `${top}px`;
      };
      const stop = () => {
        document.removeEventListener("pointermove", move);
        document.removeEventListener("pointerup", stop);
      };
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", stop);
    });
    elements.modeSelector.addEventListener("click", (event) => {
      const button = event.target.closest("button[data-mode]");
      if (button) setMode(button.dataset.mode);
    });
    elements.chooseFiles.addEventListener("click", () => elements.fileInput.click());
    elements.dropzone.addEventListener("click", (event) => {
      if (event.target.closest("button,video,audio,.attachment-card")) return;
      elements.fileInput.click();
    });
    elements.fileInput.addEventListener("change", () => {
      uploadFiles(elements.fileInput.files);
      elements.fileInput.value = "";
    });
    ["dragenter", "dragover"].forEach((name) => elements.dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      elements.dropzone.classList.add("dragover");
    }));
    ["dragleave", "drop"].forEach((name) => elements.dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      elements.dropzone.classList.remove("dragover");
    }));
    elements.dropzone.addEventListener("drop", (event) => uploadFiles(event.dataTransfer.files));
    document.querySelectorAll("[data-frame-choose]").forEach((button) => button.addEventListener("click", () => {
      const input = button.dataset.frameChoose === "first" ? elements.firstFrameInput : elements.lastFrameInput;
      input.click();
    }));
    document.querySelectorAll("[data-frame-remove]").forEach((button) => button.addEventListener("click", () => removeFrame(button.dataset.frameRemove)));
    [[elements.firstFrameInput, "first"], [elements.lastFrameInput, "last"]].forEach(([input, slot]) => {
      input.addEventListener("change", () => {
        uploadFrameFiles(input.files, slot);
        input.value = "";
      });
    });
    document.querySelectorAll("[data-frame-slot]").forEach((slotElement) => {
      const slot = slotElement.dataset.frameSlot;
      slotElement.addEventListener("click", (event) => {
        if (event.target.closest("button")) return;
        (slot === "first" ? elements.firstFrameInput : elements.lastFrameInput).click();
      });
      ["dragenter", "dragover"].forEach((name) => slotElement.addEventListener(name, (event) => {
        event.preventDefault();
        slotElement.classList.add("dragover");
      }));
      ["dragleave", "drop"].forEach((name) => slotElement.addEventListener(name, (event) => {
        event.preventDefault();
        slotElement.classList.remove("dragover");
      }));
      slotElement.addEventListener("drop", (event) => uploadFrameFiles(event.dataTransfer.files, slot));
    });
    document.addEventListener("paste", (event) => {
      const files = Array.from(event.clipboardData?.files || []);
      if (files.length) {
        event.preventDefault();
        if (state.mode === "first_last") uploadFrameFiles(files);
        else uploadFiles(files);
      }
    });
    elements.prompt.addEventListener("input", updatePromptCount);
    elements.manualPromptToggle.addEventListener("change", () => setManualPromptEnabled(elements.manualPromptToggle.checked));
    document.querySelectorAll("[data-prompt-preset]").forEach((button) => button.addEventListener("click", () => {
      elements.prompt.value = button.dataset.promptPreset || "";
      updatePromptCount();
      elements.prompt.focus();
    }));
    elements.seedMode.addEventListener("change", updateSeedMode);
    [elements.aspect, elements.quality, elements.duration, elements.steps].forEach((input) => {
      input.addEventListener("change", () => { refreshGenerationChoices(); scheduleDraftEstimate(); });
    });
    elements.submit.addEventListener("click", submitJob);
    elements.prompt.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") submitJob();
    });
    elements.refreshJobs.addEventListener("click", syncJobs);
    elements.filterTabs.addEventListener("click", (event) => {
      const button = event.target.closest("button[data-filter]");
      if (!button) return;
      state.filter = button.dataset.filter;
      elements.filterTabs.querySelectorAll("button").forEach((item) => item.classList.toggle("active", item === button));
      renderJobs();
    });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) syncJobs(); });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !elements.floatingPlayer.hidden && !document.fullscreenElement) closeFloatingPlayer();
    });
  }

  async function start() {
    loadLocalJobs();
    bindEvents();
    setMode(state.mode);
    renderAttachments();
    renderFrames();
    setManualPromptEnabled(false);
    refreshGenerationChoices();
    renderJobs();
    updatePromptCount();
    if (await initializeSession()) connectSocket();
    setInterval(() => { if (state.authenticated) syncJobs(); }, 5000);
    setInterval(updateLiveTimers, 1000);
  }

  start();
})();
