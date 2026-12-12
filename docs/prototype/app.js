"use strict";

const app = document.querySelector("#app");
const nav = document.querySelector("#nav");
const device = document.querySelector("#device");
const prefix = "parallelleaf.prototype.v1.";
const demo = "示例读者";
const title = "The Harbor Notebook";
let timer;
let uploadEvents;
let selectedChapter = 0;
let showEnglish = true;
let showChinese = true;
let returnTo = "";
let session = sessionStorage.getItem(prefix + "session") || "";

function read(key, fallback) {
  return JSON.parse(localStorage.getItem(prefix + key)) ?? fallback;
}
function save(key, value) {
  localStorage.setItem(prefix + key, JSON.stringify(value));
}
function escapeText(value) {
  const span = document.createElement("span");
  span.textContent = value;
  return span.innerHTML.replaceAll('"', "&quot;");
}
function navigate(route) {
  if (location.hash.slice(1) === route) render();
  else location.hash = route;
}
function cover(compact = false) {
  return `<aside class="cover ${compact ? "compact" : ""}" aria-label="示例书封面"><div class="eyebrow">双语样书</div><strong lang="en">The Harbor<br>Notebook</strong><p>港湾手记</p><small>英语 / 中文 · 3 章 · 9 段</small></aside>`;
}
function jobs() {
  return read("jobs." + session, []);
}
function makeJob(name, scenario, age = 0) {
  const created = Date.now() - age;
  return { id: crypto.randomUUID(), name, scenario, created, started: created };
}

// 按受理时间还原演示进度，重新打开详情时沿用原任务。
function progress(job) {
  const seconds = (Date.now() - job.started) / 1000;
  if (seconds < 2) return { state: "排队中", phase: "等待处理" };
  if (seconds < 4) return { state: "处理中", phase: "正在提取正文" };
  if (job.scenario === "scan") return { state: "失败", phase: "未检测到文字层，请更换有文字层的 PDF。" };
  const count = Math.min(9, Math.floor(seconds - 4));
  if (count >= 4 && job.scenario === "timeout") return { state: "失败", phase: "翻译请求超时，已保存 4 段译文。", count: 4 };
  if (count < 9) return { state: "处理中", phase: "正在翻译", count };
  if (seconds < 16) return { state: "处理中", phase: job.resumePdf ? "正在生成 PDF，沿用已有 EPUB" : "正在生成 EPUB 和 PDF", count };
  if (job.scenario === "pdf") return { state: "失败", phase: "PDF 生成失败。9 段译文和 EPUB 已保存。", count };
  return { state: "成功", phase: "两种双语成品均已就绪。", count };
}
function login(name) {
  session = name;
  sessionStorage.setItem(prefix + "session", name);
  if (name === demo && read("jobs." + demo, null) === null) {
    save("jobs." + demo, [makeJob(title + ".epub", "ok", 3600000)]);
  }
  const destination = returnTo || "new";
  returnTo = "";
  navigate(destination);
}
async function digest(name, password) {
  const bytes = new TextEncoder().encode(name + "\n" + password);
  const result = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(result), byte => byte.toString(16).padStart(2, "0")).join("");
}
function auth(register) {
  const action = register ? "注册" : "登录";
  app.innerHTML = `<div class="grid auth">${cover()}<section class="auth-panel"><div class="eyebrow">个人书房</div><h1>${action} ParallelLeaf</h1><p class="sub">上传英文电子书，阅读中英对照版本。</p><form><label for="account">演示账号</label><input required id="account" autocomplete="username"><label for="password">演示密码</label><input required id="password" type="password" autocomplete="${register ? "new-password" : "current-password"}"><small>仅用于本地原型，请使用虚构凭据。</small><p class="error" role="alert"></p><button class="primary">${action}</button></form><div class="actions"><a href="#${register ? "login" : "register"}">${register ? "已有账号，去登录" : "注册账号"}</a><button class="link" id="demo">体验示例账号</button></div></section></div>`;
  app.querySelector("#demo").onclick = () => login(demo);
  app.querySelector("form").onsubmit = async event => {
    event.preventDefault();
    const name = app.querySelector("#account").value.trim();
    const password = app.querySelector("#password").value;
    const error = app.querySelector(".error");
    if (!name || name === demo) { error.textContent = "请使用其他演示账号名。"; return; }
    const key = "account." + name;
    const hash = await digest(name, password);
    if (register) {
      if (read(key, null)) { error.textContent = "此演示账号已存在。"; return; }
      save(key, hash);
      navigate("login");
    } else if (read(key, null) === hash) login(name);
    else error.textContent = "账号或密码有误，请重新输入。";
  };
}
function newJob() {
  app.innerHTML = `<div class="eyebrow">翻译工作台</div><h1>新建翻译任务</h1><p class="sub">选择英文原书，生成可随身阅读的双语版本。</p><div class="grid"><form class="card"><div class="drop"><strong>拖入电子书，或粘贴文件</strong><small id="file-hint">支持 TXT、EPUB 和文本型 PDF，支持粘贴。</small><input class="file-input" id="file" type="file" accept=".txt,.epub,.pdf" aria-describedby="file-hint"><label class="btn file-picker" for="file">选择文件</label><button type="button" id="clear-file" hidden>取消选择</button><p id="selected" role="status"></p><p class="error" role="alert"></p></div><div class="direction"><strong>翻译方向</strong><span>英语 → 中文</span></div><details><summary>演示场景</summary><label for="scenario">处理结果</label><select id="scenario"><option value="ok">正常完成</option><option value="scan">PDF 缺少文字层</option><option value="timeout">翻译超时</option><option value="pdf">PDF 成品生成失败</option></select></details><button class="primary">创建任务</button></form><section class="sample-panel">${cover(true)}<div class="sample-info"><p>预览与下载使用这本样书。选择本地文件时仅记录文件名。</p><button type="button" id="sample">使用示例书</button></div></section></div>`;
  let sample = false;
  let filename = "";
  const input = app.querySelector("#file");
  const drop = app.querySelector(".drop");
  const selected = app.querySelector("#selected");
  const error = app.querySelector(".error");

  const clearButton = app.querySelector("#clear-file");
  function clearSelection() {
    sample = false;
    filename = "";
    input.value = "";
    selected.textContent = "";
    error.textContent = "";
    clearButton.hidden = true;
  }
  clearButton.onclick = () => {
    clearSelection();
    input.focus();
  };

  function selectFiles(files) {
    const name = files.length === 1 ? files[0].name : "";
    clearSelection();
    if (!name || !/\.(txt|epub|pdf)$/i.test(name)) {
      error.textContent = files.length > 1 ? "每次只能选择一本电子书。" : "请选择 TXT、EPUB 或文本型 PDF 文件。";
      return;
    }
    filename = name;
    clearButton.hidden = false;
    selected.textContent = "已选择：" + name;
  }

  app.querySelector("#sample").onclick = () => {
    clearButton.hidden = false;
    sample = true;
    filename = "";
    input.value = "";
    error.textContent = "";
    selected.textContent = "已选择示例书《港湾手记》。";
  };
  input.onchange = () => {
    if (input.files.length) selectFiles(input.files);
  };

  uploadEvents = new AbortController();
  const options = { signal: uploadEvents.signal };
  document.addEventListener("dragover", event => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    const inside = drop.contains(event.target);
    drop.classList.toggle("dragging", inside);
    event.dataTransfer.dropEffect = inside ? "copy" : "none";
  }, options);
  drop.ondragleave = event => {
    if (!drop.contains(event.relatedTarget)) drop.classList.remove("dragging");
  };
  document.addEventListener("drop", event => {
    drop.classList.remove("dragging");
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    if (drop.contains(event.target)) selectFiles(event.dataTransfer.files);
  }, options);
  document.addEventListener("paste", event => {
    if (event.target.closest?.('textarea, input:not([type="file"]), [contenteditable="true"]')) return;
    const files = event.clipboardData?.files;
    if (!files?.length) {
      error.textContent = "未读到文件，请复制电子书文件后粘贴，或点击“选择文件”。";
      return;
    }
    event.preventDefault();
    selectFiles(files);
  }, options);

  app.querySelector("form").onsubmit = event => {
    event.preventDefault();
    const scenario = app.querySelector("#scenario").value;
    const name = sample ? title + (scenario === "scan" ? ".pdf" : ".epub") : filename;
    if (!name) { error.textContent = "请选择一本电子书，或使用示例书。"; return; }
    if (scenario === "scan" && !/\.pdf$/i.test(name)) { error.textContent = "请选择 PDF 或使用示例书演示缺少文字层的情况。"; return; }
    const job = makeJob(name, scenario);
    save("jobs." + session, [job, ...jobs()]);
    navigate("job/" + job.id);
  };
}
function historyPage() {
  const entries = jobs().sort((a,b) => b.created - a.created);
  app.innerHTML = `<div class="eyebrow">个人书房</div><div class="page-heading"><div><h1>我的翻译</h1><p class="sub">共 ${entries.length} 项任务，最近创建的排在最前。</p></div><a class="btn primary" href="#new">新建翻译任务</a></div><section class="list card">${entries.length ? entries.map(job => {
    const status = progress(job).state;
    return `<div class="history-entry"><a class="row" href="#job/${job.id}"><div><strong>${escapeText(job.name)}</strong><small>英语 → 中文 · ${new Date(job.created).toLocaleString("zh-CN")}</small></div><span class="pill ${status === "失败" ? "failed" : ""}">${status}</span></a>
      <div class="history-actions">${status === "成功" ? `<a class="btn" href="#preview/${job.id}?from=history">阅读预览</a>` : ""}
        <button type="button" class="delete-job" data-delete="${job.id}">删除</button></div></div>`;
  }).join("") : "还没有翻译任务。选择一本英文电子书开始吧。 "}</section>`;
  app.querySelector(".list").onclick = event => {
    const button = event.target.closest("[data-delete]");
    if (!button) return;
    const job = entries.find(entry => entry.id === button.dataset.delete);
    if (!job || !window.confirm(`永久删除《${job.name}》？原书、译文和成品将一起删除。`)) return;
    save("jobs." + session, jobs().filter(entry => entry.id !== job.id));
    render();
  };
}
function reader(previewLink) {
  const [en, zh, pairs] = chapters[selectedChapter];
  return `<div class="reader-heading"><h2>双语预览</h2>${previewLink}</div>
    <div class="language-options">
      <label><input type="checkbox" id="english" ${showEnglish ? "checked" : ""} ${showChinese ? "" : "disabled"}>显示英文</label>
      <label><input type="checkbox" id="chinese" ${showChinese ? "checked" : ""} ${showEnglish ? "" : "disabled"}>显示中文</label>
    </div>
    <nav class="chapter-buttons" aria-label="章节目录">${chapters.map((c,i) =>
      `<button data-chapter="${i}" ${i === selectedChapter ? 'aria-current="page"' : ""}>第 ${i+1} 章 · ${c[1]}</button>`).join("")}</nav>
    <h3 class="chapter-title" tabindex="-1">${en} / ${zh}</h3>
    ${pairs.map(([english,chinese]) => `<div class="pair">${showEnglish ? `<p lang="en">${english}</p>` : ""}${showChinese ? `<p lang="zh-CN">${chinese}</p>` : ""}</div>`).join("")}
    <div class="chapter-end">${selectedChapter + 1 < chapters.length ? `<button data-chapter="${selectedChapter + 1}">下一章</button>` : "本书完"}</div>`;
}
function previewPage(id, fromHistory) {
  const job = jobs().find(item => item.id === id);
  if (!job) {
    app.innerHTML = '<h1>无法访问此任务</h1><a href="#history">返回我的翻译</a>';
    return;
  }
  const ready = progress(job).state === "成功";
  app.innerHTML = `<a href="${fromHistory ? "#history" : "#job/" + job.id}">${fromHistory ? "返回我的翻译" : "返回任务详情"}</a><h1 class="reading-title">${escapeText(job.name)}</h1>
    ${ready ? '<article class="reader"></article>' : '<p role="status">此任务尚无可读成品。</p>'}`;
  if (ready) mountReader(id);
}
function mountReader(id, previewLink = "") {
  const key = "reading." + JSON.stringify([session, id]);
  const saved = read(key, {});
  selectedChapter = Number.isInteger(saved.chapter) && chapters[saved.chapter] ? saved.chapter : 0;
  showEnglish = saved.language !== "zh";
  showChinese = saved.language !== "en";
  function remember() {
    save(key, { chapter: selectedChapter, language: !showEnglish ? "zh" : !showChinese ? "en" : "both" });
  }
  const preview = app.querySelector(".reader");
  preview.innerHTML = reader(previewLink);
  preview.onclick = event => {
    const button = event.target.closest("[data-chapter]");
    if (!button) return;
    selectedChapter = Number(button.dataset.chapter);
    remember();
    preview.innerHTML = reader(previewLink);
    app.querySelector(".chapter-title").focus();
  };
  preview.onchange = event => {
    const control = event.target;
    if (control.id === "english") showEnglish = control.checked;
    else showChinese = control.checked;
    remember();
    preview.innerHTML = reader(previewLink);
    document.getElementById(control.id).focus();
  };
}
function detail(id) {
  const list = jobs();
  const job = list.find(item => item.id === id);
  if (!job) { app.innerHTML = '<h1>无法访问此任务</h1><a href="#history">返回我的翻译</a>'; return; }
  const p = progress(job);
  const completed = p.state === "成功";
  const failed = p.state === "失败";
  app.innerHTML = `<a href="#history">我的翻译</a><h1 style="margin-top:18px">${escapeText(job.name)}</h1><p class="meta">英语 → 中文 · 任务 ID <small>${job.id}</small></p><section class="card"><span class="pill ${failed ? "failed" : ""}">${p.state}</span><h2 style="margin-top:16px">${p.phase}</h2>${p.count !== undefined ? `<label for="progress">已完成 ${p.count} / 9 段翻译</label><progress id="progress" class="bar" value="${p.count}" max="9"></progress>` : ""}${completed ? `<div class="actions"><a download class="btn" href="samples/harbor.epub">下载 EPUB</a><a download class="btn" href="samples/harbor.pdf">下载 PDF</a></div>` : failed ? job.scenario === "scan" ? '<a class="btn" href="#new">更换文件</a>' : '<button id="retry">重试原任务</button>' : '<p class="sub">可以关闭此页，稍后从“我的翻译”查看进度。</p>'}</section>${completed ? '<article class="reader"></article>' : ""}`;
  if (completed) mountReader(id, `<a class="btn primary" href="#preview/${job.id}">阅读预览</a>`);
  if (completed && location.protocol === "file:") {
    for (const link of app.querySelectorAll("a[download]")) {
      const filename = link.getAttribute("href").split("/").pop();
      link.download = filename;
      link.href = sampleDownloads[filename.split(".").pop()];
    }
  }
  const retry = app.querySelector("#retry");
  if (retry) retry.onclick = () => {
    job.resumePdf = job.scenario === "pdf";
    job.started = Date.now() - (job.resumePdf ? 13000 : 8000);
    job.scenario = "ok";
    save("jobs." + session, list);
    detail(id);
  };
  if (!completed && !failed) timer = setTimeout(() => detail(id), 1000);
}
const appearanceModes = [
  ["system", "跟随系统"],
  ["light", "浅色"],
  ["dark", "深色"]
];
const systemAppearance = window.matchMedia("(prefers-color-scheme: dark)");
let appearance = read("appearance", "system");
if (!appearanceModes.some(([value]) => value === appearance)) appearance = "system";

function applyAppearance() {
  const dark = appearance === "dark" || (appearance === "system" && systemAppearance.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}
systemAppearance.addEventListener("change", applyAppearance);
applyAppearance();

function settingsPage() {
  app.innerHTML = `<h1>设置</h1>
    <section class="card settings-card">
      <fieldset><legend>外观模式</legend>
        <p class="sub">外观偏好保存在当前浏览器。</p>
        <div class="appearance-options">
          ${appearanceModes.map(([value, label]) => `
            <label class="appearance-option">
              <span class="theme-preview preview-${value}" aria-hidden="true"></span>
              <span><input type="radio" name="appearance" value="${value}" ${value === appearance ? "checked" : ""}>${label}</span>
            </label>`).join("")}
        </div>
      </fieldset>
    </section>`;
  app.querySelector("fieldset").onchange = event => {
    appearance = event.target.value;
    save("appearance", appearance);
    applyAppearance();
  };
}

function render() {
  clearTimeout(timer);
  uploadEvents?.abort();
  const route = location.hash.slice(1) || "new";
  document.body.classList.toggle("workspace", Boolean(session));
  document.body.classList.toggle("reading-room", Boolean(session) && route.startsWith("preview/"));
  nav.hidden = !session;
  const accountPanel = document.querySelector(".account-panel");
  accountPanel.hidden = !session;
  if (session) {
    device.textContent = session;
    document.querySelector(".avatar").textContent = Array.from(session)[0];
    const leave = () => {
      session = "";
      sessionStorage.removeItem(prefix + "session");
      accountPanel.open = false;
      returnTo = "";
      navigate("login");
    };
    document.querySelector("#logout").onclick = leave;
    document.querySelector("#switch-device").onclick = () => {
      leave();
      returnTo = "history";
    };
    const activeRoute = route.startsWith("job/") ? "history" : route;
    for (const link of nav.querySelectorAll("a")) {
      if (link.hash === "#" + activeRoute) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
  }
  if (!session) {
    if (route !== "register" && route !== "login") returnTo = route;
    auth(route === "register");
  } else if (route.startsWith("job/")) detail(route.slice(4));
  else if (route.startsWith("preview/")) {
    const [id, query] = route.slice(8).split("?");
    previewPage(id, new URLSearchParams(query).get("from") === "history");
  }
  else if (route === "settings") settingsPage();
  else if (route === "history") {
    historyPage();
    if (jobs().some(j => ["处理中","排队中"].includes(progress(j).state))) timer = setTimeout(render, 2000);
  } else newJob();
}
window.addEventListener("hashchange", () => { render(); window.scrollTo(0,0); });
render();
