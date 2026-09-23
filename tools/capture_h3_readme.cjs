const { chromium } = require("playwright");
const path = require("node:path");

const demoDirectory = path.resolve(__dirname, "../docs/demo");
const previewUrl = `http://127.0.0.1:${process.env.H3_PREVIEW_PORT || 18765}/h3_easy/app`;

(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  await page.goto(previewUrl);
  await page.waitForSelector("#account-pill:not([hidden])");
  await page.locator("#draft-run-estimate").evaluate((node) => { node.textContent = "约 3 分钟"; });
  await page.locator("#draft-queue-estimate").evaluate((node) => { node.textContent = "前方 0 个任务"; });

  await page.screenshot({ path: path.join(demoDirectory, "studio.png") });
  await page.locator("#attachment-grid").evaluate((grid) => {
    const card = document.createElement("div");
    card.className = "attachment-card";
    card.innerHTML = '<div class="attachment-preview image"><img src="/h3_easy/api/media?name=demo" alt="Fictional reference"></div><div class="attachment-body"><div class="attachment-tags"><span class="attachment-tag">&lt;Picture 1&gt;</span></div><span class="attachment-name">reference.png</span></div>';
    grid.append(card);
  });
  await page.locator("#attachment-count").evaluate((node) => { node.textContent = "1 / 12 个素材"; });
  await page.locator("#prompt-input").fill("一只圆滚滚的小机器人在清晨的工作台上醒来，向镜头挥手。柔和的光线，轻微的机械声。保持参考角色一致。");
  await page.locator("#draft-run-estimate").evaluate((node) => { node.textContent = "约 3 分钟"; });
  await page.locator("#draft-queue-estimate").evaluate((node) => { node.textContent = "前方 0 个任务"; });
  await page.screenshot({ path: path.join(demoDirectory, "compose.png") });

  await page.locator("#jobs-list").evaluate((list) => {
    const card = document.createElement("article");
    card.className = "job-card";
    card.innerHTML = '<div class="job-main"><div class="job-content"><div class="job-topline"><span class="job-status pending">排队中</span><span class="job-time">刚刚</span></div><p class="job-prompt">一只圆滚滚的小机器人在清晨的工作台上醒来，向镜头挥手。</p><div class="job-meta"><span>参考素材</span><span>AI 润色</span><span>1 个素材</span><span>16:9 · H3 608×352</span><span>2 秒</span></div><div class="job-timing">前方 1 个任务 · 预计等待 3 分钟</div><div class="job-stage">等待前方任务完成</div><div class="progress-track"><i style="--progress:3%"></i></div></div><div class="job-preview"><img src="/h3_easy/api/media?name=demo" alt="Fictional reference"><span class="job-source-label">参考图预览</span></div></div><div class="job-actions"><button class="task-button primary">复用设置</button><button class="task-button danger">取消任务</button></div>';
    list.replaceChildren(card);
    document.querySelector("#empty-state").classList.add("hidden");
    document.querySelector("#queue-pill").textContent = "全局队列 2";
    document.querySelector("#pending-count").textContent = "1";
  });
  await page.locator("#draft-run-estimate").evaluate((node) => { node.textContent = "约 3 分钟"; });
  await page.locator("#draft-queue-estimate").evaluate((node) => { node.textContent = "前方 1 个任务"; });
  await page.screenshot({ path: path.join(demoDirectory, "queue.png") });

  console.log("studio.png, compose.png, queue.png");
  await context.close();
  await browser.close();
})().catch((error) => { console.error(error); process.exitCode = 1; });
