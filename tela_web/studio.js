"use strict";

const get = id => document.getElementById(id);
const mode = get("mode");
const statusLabels = {queued: "排队中", running: "生成中", success: "已完成", failed: "生成失败"};
const modeLabels = {image: "图片", fl2va: "首尾帧 / 文生视频", ref2va: "多参考视频"};
const cards = new Map();

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function toggleMode() {
  const still = mode.value === "image";
  const frames = mode.value === "fl2va";
  get("anchors").hidden = !frames;
  get("reference-panel").hidden = frames;
  get("video-options").hidden = still;
  get("refs").accept = still ? "image/*" : "image/*,video/*,audio/*";
  get("reference-help").textContent = still
    ? "可直接文生图，也可上传图片，用 <Picture 1>、<Picture 2> 指定各参考图。"
    : "用 <Picture 1>、<Picture 2> 引用图片，可加入一个视频导引与一个音频文件。";
  get("profile").options[0].disabled = !frames;
  get("profile").value = frames ? "turbo" : "base";
  get("audio").options[2].disabled = frames;
  if (frames && get("audio").value === "forced") get("audio").value = "generate";
  get("width").value = still ? "1024" : "512";
  get("height").value = still ? "1024" : "288";
  get("refs").value = "";
  get("reference-sizes").replaceChildren();
}
mode.addEventListener("change", toggleMode);
get("refs").addEventListener("change", () => {
  const sizes = [...get("refs").files].map((file, i) => {
    const label = document.createElement("label");
    label.textContent = file.name + " · 参考尺寸（MP）";
    const size = document.createElement("input");
    size.type = "number";
    size.min = "0.01";
    size.max = "1";
    size.step = "0.01";
    size.value = "0.23";
    size.dataset.index = i;
    if (/\.(wav|mp3|flac|ogg|m4a)$/i.test(file.name)) label.hidden = true;
    label.append(size);
    return label;
  });
  get("reference-sizes").replaceChildren(...sizes);
});

async function upload(file) {
  const result = await api("/api/media?filename=" + encodeURIComponent(file.name),
    {method: "POST", headers: {"Content-Type": "application/octet-stream"}, body: file});
  return result.id;
}

get("composer").addEventListener("submit", async event => {
  event.preventDefault();
  const button = get("submit");
  const message = get("message");
  button.disabled = true;
  message.textContent = "正在提交";
  try {
    const still = mode.value === "image";
    const profile = still ? "pdd" : get("profile").value;
    const job = {mode: mode.value, prompt: get("prompt").value, profile,
      width: +get("width").value, height: +get("height").value, seed: +get("seed").value,
      frames: still ? 1 : +get("frames").value, audio: still ? "none" : get("audio").value,
      steps: still ? 0 : profile === "turbo" ? 8 : +get("steps").value,
      cfg: profile === "base" ? +get("cfg").value : 1, crf: +get("crf").value,
      negative: profile === "base" ? get("negative").value : ""};
    if (mode.value === "fl2va") {
      for (const side of ["first", "last"]) {
        const file = get(side).files[0];
        if (file) job[side + "_frame"] = await upload(file);
      }
    } else {
      job.refs = await Promise.all([...get("refs").files].map(async (file, i) => ({
        id: await upload(file),
        size: /\.(wav|mp3|flac|ogg|m4a)$/i.test(file.name) ? "" : document.querySelector(`[data-index="${i}"]`).value + "mp"
      })));
    }
    await api("/api/jobs", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(job)});
    message.textContent = "已加入队列";
    await refresh();
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

function jobCard(job) {
  const prior = cards.get(job.id);
  if (prior?.dataset.status === job.status) return prior;
  const card = document.createElement("article");
  card.dataset.status = job.status;
  const title = document.createElement("strong");
  title.textContent = modeLabels[job.request.mode] + " · " + statusLabels[job.status];
  const prompt = document.createElement("p");
  prompt.textContent = job.request.prompt.slice(0, 220);
  const settings = document.createElement("small");
  const {width, height, frames, seed} = job.request;
  settings.textContent = `${width}×${height} · ${frames} 帧 · 种子 ${seed}`;
  card.append(title, prompt, settings);
  if (job.url) {
    const still = job.request.mode === "image";
    const media = document.createElement(still ? "img" : "video");
    if (still) { media.alt = "生成图片"; media.loading = "lazy"; }
    else { media.controls = true; media.preload = "metadata"; }
    media.src = job.url;
    const download = document.createElement("a");
    download.href = job.url;
    download.download = still ? "h3-image.png" : "h3-video.mp4";
    download.textContent = "下载";
    card.append(media, download);
  }
  if (job.error) {
    const error = document.createElement("p");
    error.textContent = job.error;
    card.append(error);
  }
  cards.set(job.id, card);
  if (prior) prior.replaceWith(card);
  return card;
}

async function refresh() {
  try {
    const [state, jobs] = await Promise.all([api("/health"), api("/api/jobs")]);
    get("health").textContent = state.ready ? "Tela 已就绪" : "模型准备中";
    const list = get("jobs");
    for (const job of [...jobs].reverse()) {
      const card = jobCard(job);
      if (!card.isConnected) list.prepend(card);
    }
    for (const [id, card] of cards) {
      if (!jobs.some(job => job.id === id)) { card.remove(); cards.delete(id); }
    }
    const empty = list.querySelector(":scope > p");
    if (jobs.length) empty?.remove();
    else if (empty) empty.textContent = "暂无生成记录";
  } catch {
    get("health").textContent = "未连接";
  }
}
toggleMode();
refresh();
setInterval(refresh, 3000);
