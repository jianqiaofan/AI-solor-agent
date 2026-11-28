const RESULT_COPY = "先新建一个项目，这里会列出资料和成果里的文件。";

const ROBOT_SVG = `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 6v3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><circle cx="16" cy="5" r="1.3" fill="currentColor"/><rect x="7" y="9" width="18" height="15" rx="5" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="13" cy="15.5" r="1.4" fill="currentColor"/><circle cx="19" cy="15.5" r="1.4" fill="currentColor"/><path d="M12.5 20h7" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>`;

const titleEl = document.getElementById("title");
const projectLabel = document.getElementById("project-label");
const projectsEl = document.getElementById("projects");
const newChatBtn = document.getElementById("new-chat");
const historyEl = document.getElementById("history");
const searchEl = document.getElementById("search");
const welcomeTitle = document.querySelector("#welcome h2");
const welcomeText = document.querySelector("#welcome p");
const projectDialog = document.getElementById("project-dialog");
const sapDialog = document.getElementById("sap-dialog");
const cadDialog = document.getElementById("cad-dialog");
const projectForm = document.getElementById("project-form");
const projectNameEl = document.getElementById("project-name");
const projectError = document.getElementById("project-error");
const welcomeEl = document.getElementById("welcome");
const messagesEl = document.getElementById("messages");
const transcriptEl = document.getElementById("transcript");
const inputEl = document.getElementById("input");
const sendBtn = document.getElementById("send");
const formEl = document.getElementById("composer");
const modelEl = document.getElementById("model");
const bannerEl = document.getElementById("banner");
const toastEl = document.getElementById("toast");
const resultsEl = document.getElementById("results");
const toggleBtn = document.getElementById("toggle-panel");
const resultBody = document.getElementById("result-body");
const flowEl = document.getElementById("flow");
const flowSvg = document.getElementById("flow-svg");
const flowButtons = document.getElementById("flow-buttons");
const flowHint = document.getElementById("flow-hint");
const flowDialog = document.getElementById("flow-dialog");
const flowDialogText = document.getElementById("flow-dialog-text");
const statusDot = document.getElementById("status-dot");
const statusText = document.getElementById("status-text");

let projects = [];
let activeProjectId = null;
let conversations = [];
let activeId = null;
let streaming = false;
let abortController = null;
let activeReveal = null;
// 等确认的对话框。取消时靠它把话还给用户。
let pendingDialog = null;
// 等确认的流程节点。用户在流程图上点了一个做完的节点。
let pendingFlowNode = null;

document.getElementById("new-project").addEventListener("click", openProjectDialog);
document.getElementById("project-cancel").addEventListener("click", closeProjectDialog);
projectDialog.addEventListener("click", (event) => {
  if (event.target === projectDialog) closeProjectDialog();
});
projectForm.addEventListener("submit", createProject);
document.getElementById("sap-cancel").addEventListener("click", cancelSapDialog);
sapDialog.addEventListener("click", (event) => {
  if (event.target === sapDialog) cancelSapDialog();
});
document.getElementById("sap-form").addEventListener("submit", confirmSap);
document.getElementById("cad-cancel").addEventListener("click", cancelCadDialog);
cadDialog.addEventListener("click", (event) => {
  if (event.target === cadDialog) cancelCadDialog();
});
document.getElementById("cad-form").addEventListener("submit", confirmCloseCad);
document.getElementById("flow-cancel").addEventListener("click", cancelFlowDialog);
flowDialog.addEventListener("click", (event) => {
  if (event.target === flowDialog) cancelFlowDialog();
});
document.getElementById("flow-form").addEventListener("submit", confirmFlowDialog);
flowSvg.addEventListener("click", onFlowClick);
flowButtons.addEventListener("click", onFlowButtonClick);
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  closeFileMenu();
  closeTextMenu();
  if (!projectDialog.hidden) closeProjectDialog();
  if (!sapDialog.hidden) cancelSapDialog();
  if (!cadDialog.hidden) cancelCadDialog();
  if (!flowDialog.hidden) cancelFlowDialog();
});
document.addEventListener("click", (event) => {
  if (fileMenu && !fileMenu.hidden && !fileMenu.contains(event.target)) closeFileMenu();
  if (textMenu && !textMenu.contains(event.target)) closeTextMenu();
});
inputEl.addEventListener("contextmenu", (event) => {
  if (inputEl.disabled) return;
  event.preventDefault();
  const selected = inputEl.value.slice(inputEl.selectionStart, inputEl.selectionEnd);
  openTextMenu(event.clientX, event.clientY, [
    { label: "复制", disabled: selected.length === 0, run: () => copyPlainText(selected) },
    { label: "粘贴", disabled: false, run: pasteIntoInput },
  ]);
});
messagesEl.addEventListener("contextmenu", (event) => {
  const bubble = event.target.closest(".msg.user, .msg.assistant");
  if (!bubble) return;
  const message = bubble.querySelector(".msg-text");
  if (!message) return;
  const selected = messageSelection(message);
  if (!selected) return;
  event.preventDefault();
  openTextMenu(event.clientX, event.clientY, [
    { label: "复制", disabled: false, run: () => copyPlainText(selected) },
  ]);
});
transcriptEl.addEventListener("scroll", closeTextMenu, { passive: true });
newChatBtn.addEventListener("click", newConversation);
searchEl.addEventListener("input", renderHistory);
formEl.addEventListener("submit", onSubmit);
inputEl.addEventListener("input", () => {
  fitInput();
  syncSend();
});
inputEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    formEl.requestSubmit();
  }
});
toggleBtn.addEventListener("click", () => setPanel(resultsEl.hidden));
for (const button of document.querySelectorAll(".tabs button")) {
  button.addEventListener("click", () => showTab(button.dataset.tab));
}

let booting = false;
let projectsLoaded = false;
let currentTab = "files";
let filesRequest = 0;
let preferredLeft = 0;
let preferredRight = 0;

init();
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && !projectsLoaded) init();
});

function remember(key, value) {
  try { localStorage.setItem(key, value); } catch (error) { /* 窗口刚打开时可能还写不进 */ }
  try { sessionStorage.setItem(key, value); } catch (error) { /* 同上 */ }
}

function recall(key) {
  try {
    return localStorage.getItem(key) || sessionStorage.getItem(key) || "";
  } catch (error) {
    return "";
  }
}

function forget(key) {
  try { localStorage.removeItem(key); } catch (error) { /* 没有这份记录也没关系 */ }
  try { sessionStorage.removeItem(key); } catch (error) { /* 同上 */ }
}

function fetchJson(url, options) {
  const controller = new AbortController();
  let abortTimer = 0;
  let watchdog = 0;
  const request = fetch(url, { ...(options || {}), signal: controller.signal, cache: "no-store" }).then((response) => {
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  });
  request.catch(() => {});
  const timeout = new Promise((_, reject) => {
    watchdog = setTimeout(() => reject(new Error("timeout")), 4500);
  });
  abortTimer = setTimeout(() => controller.abort(), 4000);
  return Promise.race([request, timeout]).finally(() => {
    clearTimeout(abortTimer);
    clearTimeout(watchdog);
  });
}

function chosenProject() {
  if (!projects.length) return "";
  const savedProject = recall("agent-project-id");
  return projects.some((item) => item.id === savedProject) ? savedProject : projects[0].id;
}

function applyBootProjects() {
  const boot = window.__BOOT_PROJECTS__;
  if (!Array.isArray(boot) || !boot.length) return false;
  projects = boot.slice();
  projectsLoaded = true;
  renderProjects();
  return true;
}

async function init() {
  if (booting) return;
  booting = true;
  try {
    const savedPanel = recall("agent-results-open");
    if (savedPanel === "") setPanel(window.innerWidth >= 1180);
    else setPanel(savedPanel === "1");
    applyBootProjects();
    showTab();
    const first = chosenProject();
    if (first) selectProject(first);
    loadMeta();
    await loadProjects();
    const next = chosenProject();
    if (!next) {
      applyProjectChrome();
      showWelcome();
      return;
    }
    if (next !== activeProjectId) await selectProject(next);
  } catch (error) {
    if (statusText.textContent === "正在连接") statusText.textContent = "页面没有完成加载";
  } finally {
    booting = false;
  }
}

async function loadMeta() {
  let data;
  try {
    data = await fetchJson("/api/meta");
  } catch (error) {
    if (statusText.textContent === "正在连接") statusText.textContent = "模型状态没有读出来";
    return;
  }
  modelEl.replaceChildren();
  for (const name of data.models) {
    const option = document.createElement("option");
    option.value = name;
    option.textContent = modelLabel(name);
    option.selected = name === data.model;
    modelEl.append(option);
  }
  statusDot.classList.toggle("is-ready", Boolean(data.ready));
  statusText.textContent = data.ready ? "DeepSeek 已连接" : "等待 API Key";
  bannerEl.hidden = Boolean(data.ready);
  if (!data.ready) {
    bannerEl.textContent = "还没有 API Key。请在项目根目录的 .env 里填写 DEEPSEEK_API_KEY，保存后刷新此页。";
  }
}

async function loadProjects() {
  let lastError = null;
  for (let attempt = 0; attempt < 4; attempt += 1) {
    try {
      const data = await fetchJson("/api/projects");
      projects = data.projects || [];
      projectsLoaded = true;
      renderProjects();
      return;
    } catch (error) {
      lastError = error;
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
  }
  if (!projects.length) {
    projectsLoaded = false;
    statusText.textContent = "项目没有读出来";
    renderProjects();
  }
}

function renderProjects() {
  projectsEl.replaceChildren();
  if (!projects.length) {
    const empty = document.createElement("div");
    empty.className = "history-empty";
    empty.textContent = "还没有项目";
    projectsEl.append(empty);
    return;
  }
  for (const item of projects) projectsEl.append(projectRow(item));
}

function projectRow(item) {
  const row = document.createElement("div");
  row.className = "project-row";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "project" + (item.id === activeProjectId ? " is-active" : "");
  button.addEventListener("click", () => selectProject(item.id));
  const name = document.createElement("span");
  name.className = "project-name";
  name.textContent = item.name;
  button.append(name);
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "conv-delete";
  remove.setAttribute("aria-label", "删除项目");
  remove.textContent = "×";
  remove.addEventListener("click", (event) => {
    event.stopPropagation();
    deleteProject(item.id, item.name);
  });
  row.append(button, remove);
  return row;
}

async function selectProject(id) {
  if (!projects.some((item) => item.id === id)) return;
  if (id === activeProjectId && !streaming) return;
  if (streaming) stop();
  activeProjectId = id;
  remember("agent-project-id", id);
  activeId = null;
  messagesEl.replaceChildren();
  inputEl.value = "";
  searchEl.value = "";
  fitInput();
  hideToast();
  applyProjectChrome();
  await loadConversations();
}

function openProjectDialog() {
  projectError.hidden = true;
  projectError.textContent = "";
  projectNameEl.value = "";
  projectDialog.hidden = false;
  projectNameEl.focus();
}

function closeProjectDialog() {
  projectDialog.hidden = true;
}

function showSapDialog(text) {
  // 记住是用户哪句话触发的。取消的时候要把这句话放回输入框。
  pendingDialog = { kind: "sap", text: String(text || "") };
  sapDialog.hidden = false;
}

function closeSapDialog() {
  sapDialog.hidden = true;
}

// 点「取消」：这次不调用 SAP2000。把刚才那句话放回输入框，
// 发送按钮跟着恢复，人可以继续往下说，也可以改了再发一次。
function cancelSapDialog() {
  closeSapDialog();
  releaseComposer();
  showToast("没有调用 SAP2000。可以改一改再发，或者直接说下一步。", "info");
}

// 把对话框拦下的那句话还给用户。输入框里已经有话了就接着往后接。
function releaseComposer() {
  const pending = pendingDialog;
  pendingDialog = null;
  if (pending && pending.text) {
    const restored = pending.text;
    if (!inputEl.value.trim()) {
      inputEl.value = restored;
    } else {
      inputEl.value = inputEl.value.trim() + " " + restored;
    }
    const end = inputEl.value.length;
    inputEl.setSelectionRange(end, end);
  }
  fitInput();
  syncSend();
  inputEl.focus();
}

function confirmSap(event) {
  event.preventDefault();
  closeSapDialog();
  pendingDialog = null;
  sendMessage("确认调用 SAP2000", { confirmSap: true });
}

function showCadDialog(text) {
  pendingDialog = { kind: "cad", text: String(text || "") };
  cadDialog.hidden = false;
}

function closeCadDialog() {
  cadDialog.hidden = true;
}

// 点「取消」：AutoCAD 先不关。同样把话还给用户，发送按钮恢复可用。
function cancelCadDialog() {
  closeCadDialog();
  releaseComposer();
  showToast("没有关闭 AutoCAD。可以改一改再发，或者直接说下一步。", "info");
}

function confirmCloseCad(event) {
  event.preventDefault();
  closeCadDialog();
  pendingDialog = null;
  sendMessage("关闭 AutoCAD", { confirmCad: true });
}

async function createProject(event) {
  event.preventDefault();
  projectError.hidden = true;
  const response = await fetch("/api/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: projectNameEl.value }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    projectError.hidden = false;
    projectError.textContent = data.message || "没有建成。";
    return;
  }
  closeProjectDialog();
  projects = [data, ...projects.filter((item) => item.id !== data.id)];
  projects.sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)));
  await selectProject(data.id);
  await greetProject(data.id);
}

async function greetProject(projectId) {
  if (currentProject()?.id !== projectId) return;
  welcomeEl.hidden = true;
  const node = appendMessage("assistant", "正在思考");
  node.classList.add("is-pending");
  const body = node.querySelector(".msg-text");
  scrollDown();
  let text = "";
  try {
    const response = await fetch("/api/projects/" + encodeURIComponent(projectId) + "/greeting", {
      method: "POST",
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      node.remove();
      showToast(data.message || "没有说上话。");
      showWelcome();
      return;
    }
    await readStream(response, {
      onStatus(text) {
        if (!text) return;
        body.textContent = text;
      },
      onMeta() {
        // 开场白存好以后会重新加载对话，这里不用处理。
      },
      onDelta(piece) {
        node.classList.remove("is-pending");
        text += piece;
        body.innerHTML = renderMarkdown(text);
        scrollDown();
      },
      onError(message) {
        node.classList.remove("is-pending");
        node.classList.add("is-error");
        body.textContent = message;
      },
      onDone() {
        // 收尾在下面统一处理。
      },
    });
    node.classList.remove("is-pending");
    if (text.trim()) {
      body.innerHTML = renderMarkdown(text);
    } else {
      node.remove();
      showWelcome();
      return;
    }
  } catch (error) {
    node.remove();
    showWelcome();
    return;
  }
  await loadConversations();
  scrollDown();
}

const EXTRACT_ACTION = "从资料提取设计参数";

// 下一步按钮上的小图标。跟 WorkBuddy 一样，图标 + 一行字，圆角胶囊。
const ACTION_ICONS = {
  extract: '<path d="M4 6.5h12M4 12h8M4 17.5h6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M14.5 15.5v5M12 18h5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
  loads: '<path d="M3 16.5h18" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M6 13.5V9m5 4.5V5m5 8.5v-3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M4 19.5h16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" opacity=".45"/>',
  loads_asce: '<path d="M3 16.5h18" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M6 13.5V9m5 4.5V5m5 8.5v-3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M4 19.5h16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" opacity=".45"/>',
  loads_euro: '<path d="M3 16.5h18" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M6 13.5V9m5 4.5V5m5 8.5v-3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M4 19.5h16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" opacity=".45"/>',
  line: '<path d="M3 7h18" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M6.5 7v12M17.5 7v12" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M4 19.5h16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" opacity=".45"/>',
  sap: '<rect x="3.5" y="5" width="17" height="14" rx="3" stroke="currentColor" stroke-width="1.6"/><path d="M8 12h8M12 8v8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
};

// 每一步做完，下一步的按钮长什么样、点了填什么话。
// 提取那一步要先看看「资料」区有没有文件，其余的直接填进输入框。
const NEXT_ACTIONS = {
  extract: {
    label: "我已上传设计资料，请开始提取设计参数",
    text: EXTRACT_ACTION,
    handler: runExtractAction,
  },
  loads: {
    label: "请开始计算风荷载和雪荷载",
    text: "计算荷载",
    handler: runNextAction,
  },
  loads_asce: {
    label: "按USA(ASCE7-16) 计算",
    text: "按 USA(ASCE7-16) 计算荷载",
    handler: runNextAction,
  },
  loads_euro: {
    label: "按Europe(Eurocode 1991-4)计算",
    text: "按 Europe(Eurocode 1991-4) 计算荷载",
    handler: runNextAction,
  },
  line: {
    label: "请开始设计支架，布置主梁和立柱",
    text: "设计支架",
    handler: runNextAction,
  },
  sap: {
    label: "请调用 SAP2000 进行力学计算",
    text: "调用 SAP2000",
    handler: runNextAction,
  },
};

function appendNextAction(node, payload) {
  if (!payload || !node) return null;
  const body = node.querySelector(".msg-text") || node;
  // 一条回复下面只挂一组下一步按钮。
  for (const old of body.querySelectorAll(".quick-actions")) old.remove();
  const holder = document.createElement("div");
  holder.className = "quick-actions";
  // 后端可以给一个按钮，也可以给几个让用户挑。
  const choices = Array.isArray(payload.next_options) && payload.next_options.length
    ? payload.next_options
    : [{
      next_action: payload.next_action,
      next_label: payload.next_label,
      next_text: payload.next_text,
    }];
  for (const choice of choices) {
    const action = choice.next_action || choice.action;
    const base = NEXT_ACTIONS[action];
    if (!base) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "quick-action";
    button.dataset.action = action;
    // 按钮上写什么、点了填什么话，都以后端给的为准。
    button.textContent = choice.next_label || choice.label || base.label;
    button.dataset.text = choice.next_text || choice.text || base.text;
    const icon = ACTION_ICONS[action];
    if (icon) {
      // 图标放在文字前面，跟 WorkBuddy 的样子一致。
      const mark = document.createElement("span");
      mark.className = "quick-action-icon";
      mark.setAttribute("aria-hidden", "true");
      mark.innerHTML = '<svg viewBox="0 0 24 24" fill="none">' + icon + "</svg>";
      button.prepend(mark);
    }
    button.addEventListener("click", base.handler);
    holder.append(button);
  }
  if (!holder.childElementCount) return null;
  // 按钮属于这条助手回复，放进正文里，而不是浮在页面上。
  body.append(holder);
  return holder;
}

// 缺参数时，用一张表单让用户补。展示设计参数时，用同一张表但按下确认直接存。
// 下面每个字段按后端给的样子画。
function appendParamForm(node, spec, projectId) {
  if (!spec || !node) return null;
  const groups = Array.isArray(spec.groups) ? spec.groups : null;
  const fields = Array.isArray(spec.fields) ? spec.fields : [];
  if (!groups && !fields.length) return null;
  const body = node.querySelector(".msg-text") || node;
  // 一条回复下面只挂一张表单。
  for (const old of body.querySelectorAll(".param-form")) old.remove();
  const wrap = document.createElement("div");
  wrap.className = "param-form";
  if (spec.mode === "save") wrap.classList.add("is-save");
  const form = document.createElement("form");
  form.className = "param-form-inner";
  const saveMode = spec.mode === "save";
  form.addEventListener("submit", (event) => {
    if (saveMode) submitSavedForm(event, form, projectId);
    else submitParamForm(event, form);
  });
  if (spec.title) {
    const title = document.createElement("p");
    title.className = "param-form-title";
    title.textContent = spec.title;
    form.append(title);
  }
  if (groups) {
    for (const group of groups) {
      if (!group || !Array.isArray(group.fields) || !group.fields.length) continue;
      const section = document.createElement("fieldset");
      section.className = "param-group";
      const legend = document.createElement("legend");
      legend.textContent = group.label || "";
      section.append(legend);
      // 组里的字段排成网格，一行放四个。
      const grid = document.createElement("div");
      grid.className = "param-grid";
      for (const field of group.fields) {
        grid.append(buildParamField(field));
      }
      section.append(grid);
      form.append(section);
    }
  } else {
    const grid = document.createElement("div");
    grid.className = "param-grid";
    for (const field of fields) {
      grid.append(buildParamField(field));
    }
    form.append(grid);
  }
  const actions = document.createElement("div");
  actions.className = "param-form-actions";
  const confirm = document.createElement("button");
  confirm.type = "submit";
  confirm.className = "param-form-confirm";
  confirm.textContent = saveMode ? "确认并保存为新版本" : "确认";
  actions.append(confirm);
  form.append(actions);
  wrap.append(form);
  body.append(wrap);
  return wrap;
}

function buildParamField(field) {
  const row = document.createElement("div");
  row.className = "param-field";
  const name = field.key || field.label || "";
  // 中文名字，提交时带给助手，它认得出来。
  const caption = document.createElement("span");
  caption.className = "param-caption";
  caption.dataset.key = name;
  caption.dataset.label = field.label || name;
  caption.hidden = true;
  caption.textContent = field.label || name;
  row.append(caption);
  if (field.type === "radio") {
    const group = document.createElement("fieldset");
    group.className = "param-radios";
    const legend = document.createElement("legend");
    legend.textContent = field.label || name;
    group.append(legend);
    const options = Array.isArray(field.choices) ? field.choices : [];
    const current = field.value === undefined || field.value === null ? "" : String(field.value);
    for (const choice of options) {
      const value = choice.value !== undefined ? choice.value : choice;
      const text = choice.label !== undefined ? choice.label : String(value);
      const item = document.createElement("label");
      item.className = "param-radio";
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = name;
      radio.value = String(value);
      // 现在的值就选中它。
      if (String(value) === current) radio.checked = true;
      const span = document.createElement("span");
      span.textContent = text;
      item.append(radio, span);
      group.append(item);
    }
    // 选项文字长的单选组整行排，别挤在半格子里。
    const longest = options.reduce((max, choice) => {
      const text = choice && choice.label !== undefined ? choice.label : String(choice);
      return Math.max(max, String(text).length);
    }, 0);
    if (longest > 8) row.classList.add("is-wide");
    row.append(group);
  } else if (field.type === "select") {
    const label = document.createElement("label");
    label.className = "param-label";
    const caption2 = document.createElement("span");
    caption2.className = "param-name";
    caption2.textContent = field.label || name;
    label.append(caption2);
    const select = document.createElement("select");
    select.name = name;
    const current = field.value === undefined || field.value === null ? "" : String(field.value);
    for (const choice of field.choices || []) {
      const value = choice.value !== undefined ? choice.value : choice;
      const text = choice.label !== undefined ? choice.label : String(value);
      const option = document.createElement("option");
      option.value = String(value);
      option.textContent = text;
      select.append(option);
    }
    // 现在的值就选中它。没有值就留着空白的第一项。
    if (current) {
      if (!select.querySelector('option[value="' + CSS.escape(current) + '"]')) {
        // 现在的值不在可选范围里，就把它单独加进去，
        // 别让下拉框自动选中第一项，把原来的值悄悄改掉。
        const keep = document.createElement("option");
        keep.value = current;
        keep.textContent = current;
        select.append(keep);
      }
      select.value = current;
    }
    label.append(select);
    row.append(label);
  } else {
    const label = document.createElement("label");
    label.className = "param-label";
    const caption2 = document.createElement("span");
    caption2.className = "param-name";
    caption2.textContent = field.label || name;
    label.append(caption2);
    const control = document.createElement("span");
    control.className = "param-control";
    const input = document.createElement("input");
    input.type = "text";
    input.name = name;
    input.inputMode = "decimal";
    input.placeholder = field.hint || "";
    // 现在的值先填进去。
    if (field.value !== undefined && field.value !== null) input.value = String(field.value);
    if (field.unit) {
      const unit = document.createElement("span");
      unit.className = "param-unit";
      unit.textContent = field.unit;
      control.append(input, unit);
    } else {
      control.append(input);
    }
    label.append(control);
    row.append(label);
  }
  if (field.hint && field.type !== "radio") {
    const hint = document.createElement("p");
    hint.className = "param-hint";
    hint.textContent = field.hint;
    row.append(hint);
  }
  return row;
}

// 用户按下确认，把填好的值整理成一句话，填进输入框。
// 不直接发出去，用户还能补上别的话再一起发。
function submitParamForm(event, form) {
  event.preventDefault();
  if (streaming) return;
  const values = new FormData(form);
  const parts = [];
  for (const [key, raw] of values.entries()) {
    const text = String(raw === undefined ? "" : raw).trim();
    if (!text) continue;
    // 用字段的中文名字，助手那边认得出来。
    const label = form.querySelector('[data-key="' + key + '"]');
    const name = label ? label.dataset.label : key;
    parts.push(name + " 是 " + text);
  }
  if (!parts.length) {
    showToast("请先填一下要补的参数。");
    return;
  }
  fillInput(parts.join("，"));
}

// 展示设计参数那张表：按下确认直接存成新的一版，不发给助手。
function submitSavedForm(event, form, projectId) {
  event.preventDefault();
  if (streaming) return;
  if (!projectId) {
    showToast("还没有选项目。");
    return;
  }
  const values = {};
  const fields = new FormData(form);
  for (const [key, raw] of fields.entries()) {
    values[key] = String(raw === undefined ? "" : raw);
  }
  const button = form.querySelector(".param-form-confirm");
  if (button) {
    button.disabled = true;
    button.textContent = "正在保存…";
  }
  fetch("/api/projects/" + encodeURIComponent(projectId) + "/parameters", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ values: values }),
  })
    .then((response) => response.json().then((data) => ({ ok: response.ok, data })))
    .then(({ ok, data }) => {
      if (button) {
        button.disabled = false;
        button.textContent = "确认并保存为新版本";
      }
      if (!ok) {
        showToast(data.message || "没有保存成功。");
        return;
      }
      showToast(data.message || "已保存。");
      renderResult();
    })
    .catch(() => {
      if (button) {
        button.disabled = false;
        button.textContent = "确认并保存为新版本";
      }
      showToast("没有保存成功。");
    });
}

// 把一句话填进输入框，不直接发出去。用户看过、想改了，再自己发。
// 输入框里已经有话时，追加在后面，不覆盖掉。
function fillInput(text) {
  if (!text || inputEl.disabled) return;
  inputEl.focus();
  const current = inputEl.value.trim();
  const next = current ? current + " " + text : text;
  inputEl.value = next;
  fitInput();
  syncSend();
  inputEl.setSelectionRange(next.length, next.length);
}

// 除了提取那一步，其余的下一步按钮点了把话填进输入框。
function runNextAction(event) {
  if (!activeProjectId || streaming) return;
  const button = event && event.currentTarget;
  const spec = NEXT_ACTIONS[button && button.dataset.action];
  if (!spec) return;
  // 每个按钮带自己要填的那句话，规范那两个按钮各填各的。
  fillInput((button && button.dataset.text) || spec.text);
}

async function runExtractAction(event) {
  if (!activeProjectId || streaming) return;
  const button = event && event.currentTarget;
  const project = currentProject();
  if (!project) return;
  const workspace = await fetchJson("/api/projects/" + encodeURIComponent(project.id) + "/files")
    .catch(() => null);
  const materials = workspace && workspace.folders
    ? (workspace.folders.find((item) => item.name === "资料") || { files: [] })
    : { files: [] };
  const hasFiles = Array.isArray(materials.files) && materials.files.some((item) => !item.directory);
  if (!hasFiles) {
    showToast("「资料」区还没有文件。请把设计资料拖到右侧的「资料」区，再点一次。");
    return;
  }
  fillInput(EXTRACT_ACTION);
}

async function deleteProject(id, name) {
  if (!window.confirm("删除项目「" + name + "」？其中的对话会一起删掉，资料和成果目录会保留。")) return;
  if (streaming && activeProjectId === id) stop();
  const response = await fetch("/api/projects/" + encodeURIComponent(id), { method: "DELETE" });
  if (!response.ok) {
    showToast("没有删掉。");
    return;
  }
  projects = projects.filter((item) => item.id !== id);
  if (activeProjectId === id) {
    activeProjectId = null;
    activeId = null;
    forget("agent-project-id");
    conversations = [];
    messagesEl.replaceChildren();
    inputEl.value = "";
    fitInput();
    if (projects[0]) {
      await selectProject(projects[0].id);
      return;
    }
    applyProjectChrome();
    renderHistory();
    showWelcome();
  } else {
    renderProjects();
  }
}

function currentProject() {
  return projects.find((item) => item.id === activeProjectId) || null;
}

function applyProjectChrome() {
  const project = currentProject();
  projectLabel.textContent = project ? project.name : "未选择项目";
  newChatBtn.disabled = !project;
  searchEl.disabled = !project;
  inputEl.disabled = !project;
  modelEl.disabled = !project;
  inputEl.placeholder = project ? "输入消息，Enter 发送" : "请先新建项目";
  if (!activeId) {
    titleEl.textContent = project ? "新对话" : "ESET Solor 设计助手";
    document.title = project ? project.name + " · 设计助手" : "ESET Solor 设计助手";
  }
  syncSend();
  renderProjects();
  renderResult(currentTab);
  renderFlow();
}

function showWelcome() {
  const project = currentProject();
  if (!project) {
    welcomeTitle.textContent = "先新建一个项目";
    welcomeText.textContent = "每个项目的对话单独保存，不会和别的项目混在一起。";
    welcomeEl.hidden = false;
    return;
  }
  if (messagesEl.childElementCount) {
    welcomeEl.hidden = true;
    return;
  }
  welcomeTitle.textContent = "需要我做什么？";
  welcomeText.textContent = "只讨论「" + project.name + "」。可以说「从资料提取设计参数」，或「设计支架」先布置线模。";
  welcomeEl.hidden = false;
}

async function loadConversations() {
  if (!activeProjectId) {
    conversations = [];
    renderHistory();
    showWelcome();
    return;
  }
  const response = await fetch("/api/conversations?project_id=" + encodeURIComponent(activeProjectId));
  const data = await response.json();
  conversations = data.conversations || [];
  renderHistory();
  let nodes = [];
  if (conversations.length) nodes = (await openConversation(conversations[0].id)) || [];
  else newConversation();
  await refreshQuickActions(nodes);
}

async function refreshQuickActions(nodes) {
  if (!activeProjectId) return;
  const data = await fetchJson("/api/projects/" + encodeURIComponent(activeProjectId) + "/state")
    .catch(() => null);
  if (!data) return;
  const list = Array.isArray(nodes) ? nodes : [];
  const assistants = list.filter((item) => item && item.classList.contains("assistant"));
  if (!assistants.length) return;
  // 还缺参数的话，把表单挂到最后一条回复下面。
  if (data.form) {
    const last = assistants[assistants.length - 1];
    if (!last.querySelector(".param-form")) appendParamForm(last, data.form, activeProjectId);
  }
  const action = data.next_action;
  if (!action) return;
  const payload = {
    next_action: action,
    next_label: data.next_label,
    next_text: data.next_text,
    next_options: data.next_options,
  };
  if (action === "extract") {
    // 用户还没提取过时，按钮挂在开场白下面；用户已经说过话了，就不再重复提醒。
    if (!data.awaiting_extraction) return;
    const first = assistants[0];
    if (first.querySelector(".quick-actions")) return;
    appendNextAction(first, payload);
  } else {
    // 提取过了，按钮挂在最后一条回复下面。
    const last = assistants[assistants.length - 1];
    if (last.querySelector(".quick-actions")) return;
    appendNextAction(last, payload);
  }
  scrollDown();
}

function renderHistory() {
  const query = searchEl.value.trim().toLowerCase();
  const matched = conversations.filter((item) => item.title.toLowerCase().includes(query));
  historyEl.replaceChildren();
  if (!matched.length) {
    const empty = document.createElement("div");
    empty.className = "history-empty";
    empty.textContent = !activeProjectId
      ? "请先选择项目"
      : conversations.length
        ? "没有匹配的对话"
        : "还没有对话";
    historyEl.append(empty);
    return;
  }
  const groups = new Map();
  for (const item of matched) {
    const label = bucket(item.updated_at);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(item);
  }
  for (const label of ["今天", "昨天", "更早"]) {
    const items = groups.get(label);
    if (!items) continue;
    const heading = document.createElement("div");
    heading.className = "group-label";
    heading.textContent = label;
    historyEl.append(heading);
    for (const item of items) historyEl.append(conversationRow(item));
  }
}

function conversationRow(item) {
  const row = document.createElement("div");
  row.className = "conv-row";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "conv" + (item.id === activeId ? " is-active" : "");
  button.addEventListener("click", () => openConversation(item.id));
  const name = document.createElement("span");
  name.className = "conv-title";
  name.textContent = item.title;
  const time = document.createElement("span");
  time.className = "conv-time";
  time.textContent = formatTime(item.updated_at);
  button.append(name, time);
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "conv-delete";
  remove.setAttribute("aria-label", "删除对话");
  remove.textContent = "×";
  remove.addEventListener("click", (event) => {
    event.stopPropagation();
    deleteConversation(item.id, item.title);
  });
  row.append(button, remove);
  return row;
}

async function openConversation(id) {
  if (streaming && activeId === id) return;
  if (streaming) stop();
  const response = await fetch("/api/conversations/" + encodeURIComponent(id));
  if (!response.ok) {
    showToast("这则对话打不开。");
    return;
  }
  const data = await response.json();
  if (data.project_id && data.project_id !== activeProjectId) {
    showToast("这则对话不属于当前项目。");
    return;
  }
  activeId = data.id;
  titleEl.textContent = data.title;
  document.title = pageTitle(data.title);
  messagesEl.replaceChildren();
  const nodes = [];
  for (const message of data.messages || []) {
    nodes.push(appendMessage(message.role, message.content, { markdown: message.role === "assistant" }));
  }
  showWelcome();
  hideToast();
  renderHistory();
  scrollDown();
  return nodes;
}

function newConversation() {
  if (!activeProjectId) return;
  if (streaming) stop();
  activeId = null;
  titleEl.textContent = "新对话";
  document.title = pageTitle("新对话");
  messagesEl.replaceChildren();
  inputEl.value = "";
  fitInput();
  syncSend();
  hideToast();
  showWelcome();
  renderHistory();
  inputEl.focus();
}

function pageTitle(conversationTitle) {
  const project = currentProject();
  if (!project) return "ESET Solor 设计助手";
  if (!conversationTitle || conversationTitle === "新对话") return project.name + " · 设计助手";
  return conversationTitle + " · " + project.name;
}

function onSubmit(event) {
  event.preventDefault();
  if (streaming) {
    stop();
    return;
  }
  sendMessage();
}

async function sendMessage(textOverride, options) {
  const text = String(textOverride || inputEl.value).trim();
  if (!activeProjectId) {
    showToast("请先新建并选中一个项目。");
    return;
  }
  if (!text || streaming) return;
  const projectAtSend = activeProjectId;
  const previous = inputEl.value;
  if (!textOverride) inputEl.value = "";
  fitInput();
  syncSend();
  hideToast();
  welcomeEl.hidden = true;
  // 用户自己开口了，开场白里那个选项就不再留着。
  for (const holder of document.querySelectorAll(".quick-actions")) holder.remove();
  const userNode = appendMessage("user", text);
  const pending = appendMessage("assistant", "正在思考");
  pending.classList.add("is-pending");
  const body = pending.querySelector(".msg-text");
  setStreaming(true);
  abortController = new AbortController();
  const reveal = createAnswerReveal(body, () => scrollDown());
  activeReveal = reveal;
  let started = false;
  scrollDown();
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: activeProjectId,
        conversation_id: activeId,
        text,
        model: modelEl.value,
        confirm_sap: Boolean(options && options.confirmSap),
        confirm_cad: Boolean(options && options.confirmCad),
      }),
      signal: abortController.signal,
    });
    if (!response.ok) {
      if (activeProjectId !== projectAtSend) return;
      userNode.remove();
      pending.remove();
      inputEl.value = previous;
      fitInput();
      const data = await response.json().catch(() => ({}));
      showToast(data.message || "发送失败。");
      showWelcome();
      return;
    }
    started = true;
    await readStream(response, {
      onStatus(text) {
        if (!text) return;
        setFlowActivity(text);
        if (!pending.classList.contains("is-pending")) return;
        body.textContent = text;
      },
      onMeta(conversation) {
        if (activeProjectId !== projectAtSend) return;
        if (conversation.project_id && conversation.project_id !== projectAtSend) return;
        activeId = conversation.id;
        upsert(conversation);
        titleEl.textContent = conversation.title;
        document.title = pageTitle(conversation.title);
        renderHistory();
      },
      onDelta(piece) {
        pending.classList.remove("is-pending");
        pending.classList.add("is-streaming");
        reveal.push(piece);
      },
      onError(message) {
        reveal.fail(message);
      },
      onDone(event) {
        if (event && event.refresh_layout && activeProjectId === projectAtSend) showTab("layout");
        else if (event && event.refresh_files && activeProjectId === projectAtSend) renderResult();
        if (activeProjectId === projectAtSend) {
          // 这一步做完了，流程图的状态要重新读一遍。
          setFlowActivity("");
          refreshFlow();
        }
        reveal.complete(event);
      },
    });
    reveal.complete();
    const outcome = await reveal.finished;
    if (activeReveal !== reveal) return;
    pending.classList.remove("is-pending", "is-streaming");
    if (outcome.status === "error") {
      pending.classList.add("is-error");
      paintAnswer(body, outcome.shown, true);
      const note = document.createElement("p");
      note.textContent = outcome.message || "没有收到模型回复。";
      body.append(note);
    } else if (outcome.status === "cancelled") {
      if (!outcome.shown) pending.remove();
      else paintAnswer(body, outcome.shown, true);
    } else if (outcome.shown) {
      paintAnswer(body, outcome.shown, true);
      if (outcome.event && outcome.event.confirm_sap && activeProjectId === projectAtSend) showSapDialog(text);
      if (outcome.event && outcome.event.confirm_cad && activeProjectId === projectAtSend) showCadDialog(text);
      // 缺参数时，给用户一张表单去补。
      if (outcome.event && outcome.event.form && activeProjectId === projectAtSend) {
        appendParamForm(pending, outcome.event.form, projectAtSend);
        scrollDown();
      }
      // 这一步做完了，下面挂上下一步的按钮。
      if (outcome.event && outcome.event.next_step && activeProjectId === projectAtSend) {
        appendNextAction(pending, outcome.event.next_step);
        scrollDown();
      }
      bannerEl.hidden = true;
      statusDot.classList.add("is-ready");
      statusText.textContent = "DeepSeek 已连接";
    } else {
      body.textContent = "模型没有返回文字。";
    }
  } catch (error) {
    reveal.cancel();
    if (error.name === "AbortError" && !started) {
      userNode.remove();
      pending.remove();
      inputEl.value = previous;
      fitInput();
      showWelcome();
    } else if (error.name === "AbortError") {
      pending.classList.remove("is-pending", "is-streaming");
      if (!reveal.shown()) pending.remove();
      else paintAnswer(body, reveal.shown(), true);
    } else if (!started) {
      userNode.remove();
      pending.remove();
      inputEl.value = previous;
      fitInput();
      showToast("没有连上助手服务。");
      showWelcome();
    } else {
      pending.classList.remove("is-pending", "is-streaming");
      pending.classList.add("is-error");
      body.textContent = reveal.shown() || "回复中断了。";
    }
  } finally {
    if (activeReveal === reveal) activeReveal = null;
    setStreaming(false);
    abortController = null;
    scrollDown();
    inputEl.focus();
  }
}

function createAnswerReveal(body, onPaint) {
  let incoming = "";
  let shown = "";
  let timer = 0;
  let status = "open";
  let doneEvent = null;
  let errorMessage = "";
  let resolveFinished = () => {};
  const finished = new Promise((resolve) => {
    resolveFinished = resolve;
  });

  function kick() {
    if (!timer) timer = window.setInterval(tick, 40);
  }

  function stopTimer() {
    if (!timer) return;
    window.clearInterval(timer);
    timer = 0;
  }

  function tick() {
    if (status === "cancelled") {
      stopTimer();
      return;
    }
    if (incoming) {
      const count = Math.min(16, Math.max(2, Math.ceil(incoming.length / 110)));
      shown += incoming.slice(0, count);
      incoming = incoming.slice(count);
      paintAnswer(body, shown, false);
      onPaint();
      return;
    }
    if (status === "open") return;
    stopTimer();
    resolveFinished({ status, shown, event: doneEvent, message: errorMessage });
  }

  return {
    push(text) {
      if (status !== "open" || !text) return;
      incoming += text;
      kick();
    },
    complete(event) {
      if (status !== "open") return;
      doneEvent = event || null;
      status = "done";
      kick();
      tick();
    },
    fail(message) {
      if (status !== "open") return;
      errorMessage = message || "";
      status = "error";
      kick();
      tick();
    },
    cancel() {
      if (status === "cancelled") return;
      status = "cancelled";
      incoming = "";
      stopTimer();
      resolveFinished({ status, shown, event: null, message: "" });
    },
    shown() {
      return shown;
    },
    finished,
  };
}

function paintAnswer(body, text, finalPaint) {
  if (finalPaint || text.endsWith("\n")) {
    body.innerHTML = renderMarkdown(text);
    return;
  }
  const split = text.lastIndexOf("\n");
  if (split < 0) {
    body.textContent = text;
    return;
  }
  body.innerHTML = renderMarkdown(text.slice(0, split + 1));
  const tail = document.createElement("p");
  tail.textContent = text.slice(split + 1);
  body.append(tail);
}

async function readStream(response, handlers) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() || "";
    for (const frame of frames) {
      const line = frame.split("\n").find((item) => item.startsWith("data:"));
      if (!line) continue;
      const data = JSON.parse(line.slice(5).trim());
      if (data.type === "meta" && data.conversation) handlers.onMeta(data.conversation);
      else if (data.type === "status" && handlers.onStatus) handlers.onStatus(data.text || "");
      else if (data.type === "delta") handlers.onDelta(data.text || "");
      else if (data.type === "error") handlers.onError(data.message || "没有收到模型回复。");
      else if (data.type === "done") handlers.onDone(data);
    }
  }
}

function stop() {
  if (abortController) abortController.abort();
  if (activeReveal) activeReveal.cancel();
}

function appendMessage(role, text, { markdown = false } = {}) {
  const node = document.createElement("article");
  node.className = "msg " + (role === "assistant" ? "assistant" : "user");
  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.innerHTML = ROBOT_SVG;
    node.append(avatar);
  }
  const body = document.createElement("div");
  body.className = "msg-text";
  if (role === "assistant" && markdown) body.innerHTML = renderMarkdown(text);
  else body.textContent = text;
  node.append(body);
  messagesEl.append(node);
  return node;
}

async function deleteConversation(id, title) {
  if (!window.confirm("删除「" + title + "」？")) return;
  if (streaming && activeId === id) stop();
  const response = await fetch("/api/conversations/" + encodeURIComponent(id), { method: "DELETE" });
  if (!response.ok) {
    showToast("没有删掉。");
    return;
  }
  conversations = conversations.filter((item) => item.id !== id);
  if (activeId === id) newConversation();
  else renderHistory();
}

function upsert(summary) {
  const index = conversations.findIndex((item) => item.id === summary.id);
  if (index >= 0) conversations[index] = { ...conversations[index], ...summary };
  else conversations.unshift(summary);
  conversations.sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)));
}

function setStreaming(value) {
  streaming = value;
  syncSend();
  for (const button of document.querySelectorAll(".quick-action")) {
    button.disabled = value;
  }
}

function syncSend() {
  if (streaming) {
    sendBtn.disabled = false;
    sendBtn.textContent = "停止";
    sendBtn.classList.add("is-stop");
    return;
  }
  sendBtn.classList.remove("is-stop");
  sendBtn.textContent = "发送";
  sendBtn.disabled = !activeProjectId || inputEl.value.trim() === "";
}

function fitInput() {
  inputEl.style.height = "auto";
  inputEl.style.height = Math.min(inputEl.scrollHeight, 160) + "px";
}

function setPanel(open) {
  resultsEl.hidden = !open;
  toggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
  toggleBtn.textContent = open ? "收起结果" : "结果";
  remember("agent-results-open", open ? "1" : "0");
  if (open) keepColumnsInView();
}

const LEFT_MIN = 180;
const LEFT_MAX = 480;
const RIGHT_MIN = 280;
const RIGHT_MAX = 840;
const CENTER_MIN = 320;
const SPLITTER_WIDTH = 8;

function initSplitters() {
  preferredLeft = Number(recall("agent-sidebar-width")) || 0;
  preferredRight = Number(recall("agent-results-width")) || 0;
  keepColumnsInView();
  bindSplitter(document.getElementById("split-left"), "left");
  bindSplitter(document.getElementById("split-right"), "right");
  window.addEventListener("resize", () => {
    if (document.body.classList.contains("is-resizing")) return;
    keepColumnsInView();
  });
}

function bindSplitter(handle, side) {
  const key = side === "left" ? "agent-sidebar-width" : "agent-results-width";
  syncSplitterAria(handle, side, side === "left" ? currentLeft() : currentRight());
  handle.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || (side === "right" && resultsEl.hidden)) return;
    event.preventDefault();
    const startX = event.clientX;
    const start = side === "left" ? currentLeft() : currentRight();
    handle.classList.add("is-dragging");
    document.body.classList.add("is-resizing");
    handle.setPointerCapture(event.pointerId);
    const onMove = (ev) => {
      const dx = ev.clientX - startX;
      const desired = side === "left" ? start + dx : start - dx;
      syncSplitterAria(handle, side, applyColumn(side, desired));
    };
    const onEnd = () => {
      handle.classList.remove("is-dragging");
      document.body.classList.remove("is-resizing");
      handle.removeEventListener("pointermove", onMove);
      handle.removeEventListener("pointerup", onEnd);
      handle.removeEventListener("pointercancel", onEnd);
      const width = side === "left" ? currentLeft() : currentRight();
      if (side === "left") preferredLeft = width;
      else preferredRight = width;
      remember(key, String(width));
      syncSplitterAria(handle, side, width);
    };
    handle.addEventListener("pointermove", onMove);
    handle.addEventListener("pointerup", onEnd);
    handle.addEventListener("pointercancel", onEnd);
  });
  handle.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (side === "right" && resultsEl.hidden) return;
    event.preventDefault();
    const step = event.shiftKey ? 32 : 8;
    const dir = event.key === "ArrowRight" ? 1 : -1;
    const current = side === "left" ? currentLeft() : currentRight();
    const desired = side === "left" ? current + dir * step : current - dir * step;
    const width = applyColumn(side, desired);
    if (side === "left") preferredLeft = width;
    else preferredRight = width;
    remember(key, String(width));
    syncSplitterAria(handle, side, width);
  });
}

function keepColumnsInView() {
  if (preferredLeft) applyColumn("left", preferredLeft);
  if (!resultsEl.hidden && preferredRight) applyColumn("right", preferredRight);
}

function applyColumn(side, desired) {
  const width = clampWidth(side, desired);
  document.querySelector(".app").style.setProperty(side === "left" ? "--col-left" : "--col-right", width + "px");
  return width;
}

function clampWidth(side, desired) {
  const { min, max } = columnLimits(side);
  return Math.round(Math.min(Math.max(min, max), Math.max(min, desired)));
}

function columnLimits(side) {
  const app = document.querySelector(".app");
  const rightOpen = !resultsEl.hidden;
  const splitters = rightOpen ? SPLITTER_WIDTH * 2 : SPLITTER_WIDTH;
  const other = side === "left" ? (rightOpen ? currentRight() : 0) : currentLeft();
  const min = side === "left" ? LEFT_MIN : RIGHT_MIN;
  const cap = side === "left" ? LEFT_MAX : RIGHT_MAX;
  const room = app.clientWidth - splitters - CENTER_MIN - other;
  return { min, max: Math.min(cap, Math.max(min, room)) };
}

function currentLeft() {
  return Math.round(document.querySelector(".sidebar").getBoundingClientRect().width);
}

function currentRight() {
  if (resultsEl.hidden) return 0;
  return Math.round(resultsEl.getBoundingClientRect().width);
}

function syncSplitterAria(handle, side, width) {
  const { min, max } = columnLimits(side);
  handle.setAttribute("aria-valuemin", String(min));
  handle.setAttribute("aria-valuemax", String(max));
  handle.setAttribute("aria-valuenow", String(width));
}

initSplitters();

function showTab(tab) {
  currentTab = tab || "files";
  for (const button of document.querySelectorAll(".tabs button")) {
    button.classList.toggle("is-active", button.dataset.tab === currentTab);
  }
  renderResult();
}

function renderLayout(project, ticket) {
  resultBody.classList.add("is-layout");
  resultBody.textContent = "正在画主梁和立柱…";
  fetch("/api/projects/" + encodeURIComponent(project.id) + "/layout")
    .then((response) => {
      if (!response.ok) throw new Error("layout");
      return response.json();
    })
    .then((data) => {
      if (ticket !== filesRequest || currentProject()?.id !== project.id || currentTab !== "layout") return;
      paintLayout(data);
    })
    .catch(() => {
      if (ticket !== filesRequest) return;
      resultBody.textContent = "布置图没有画出来。";
    });
}

function paintLayout(data) {
  resultBody.replaceChildren();
  if (!data.ready) {
    const message = document.createElement("p");
    message.className = "layout-message";
    message.textContent = data.message || "暂时不能画主梁和立柱。";
    resultBody.append(message);
    return;
  }
  const scroll = document.createElement("div");
  scroll.className = "layout-scroll";
  scroll.innerHTML = data.svg || "";
  resultBody.append(scroll);
  for (const issue of data.issues || []) {
    const row = document.createElement("p");
    row.className = "layout-issues";
    row.textContent = issue;
    resultBody.append(row);
  }
  if (data.overhang_start_mm != null && data.overhang_end_mm != null) {
    const note = document.createElement("p");
    note.className = "layout-message";
    note.textContent = "起点悬挑 " + formatMm(data.overhang_start_mm) + " mm，终点悬挑 " + formatMm(data.overhang_end_mm) + " mm";
    resultBody.append(note);
  }
  if (data.columns && data.columns.length) {
    resultBody.append(layoutTable(data.columns));
  }
}

function layoutTable(columns) {
  const table = document.createElement("table");
  table.className = "layout-table";
  const head = document.createElement("tr");
  for (const label of ["序号", "类型", "y（mm）", "间距（mm）"]) {
    const cell = document.createElement("th");
    cell.textContent = label;
    head.append(cell);
  }
  table.append(head);
  columns.forEach((column, index) => {
    const row = document.createElement("tr");
    const gap = column.gap_mm == null ? "—" : formatMm(column.gap_mm);
    const cells = [
      String(column.index || index + 1),
      column.kind === "drive" ? "驱动立柱" : "非驱动立柱",
      formatMm(column.y_mm),
      gap,
    ];
    for (const value of cells) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    table.append(row);
  });
  return table;
}

function formatMm(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "";
  if (Math.abs(number - Math.round(number)) < 0.05) return String(Math.round(number));
  return number.toFixed(1);
}

function renderResult() {
  const project = currentProject();
  const ticket = ++filesRequest;
  resultBody.classList.remove("is-path", "is-layout", "is-revisions");
  if (!project) {
    resultBody.textContent = RESULT_COPY;
    return;
  }
  if (currentTab === "layout") {
    renderLayout(project, ticket);
    return;
  }
  if (currentTab === "revisions") {
    renderRevisions(project, ticket);
    return;
  }
  resultBody.classList.add("is-path");
  resultBody.textContent = "正在读取文件…";
  fetch("/api/projects/" + encodeURIComponent(project.id) + "/files")
    .then((response) => {
      if (!response.ok) throw new Error("read");
      return response.json();
    })
    .then((data) => {
      if (ticket !== filesRequest || currentProject()?.id !== project.id) return;
      paintFiles(project.id, data);
    })
    .catch(() => {
      if (ticket !== filesRequest) return;
      resultBody.textContent = "文件没有读出来。";
    });
}

// 右侧「版本」这一页。列出设计案例的每一版，可以退回去。
function renderRevisions(project, ticket) {
  resultBody.classList.add("is-revisions");
  resultBody.textContent = "正在读取版本…";
  fetch("/api/projects/" + encodeURIComponent(project.id) + "/revisions")
    .then((response) => {
      if (!response.ok) throw new Error("revisions");
      return response.json();
    })
    .then((data) => {
      if (ticket !== filesRequest || currentProject()?.id !== project.id) return;
      paintRevisions(project, data);
    })
    .catch(() => {
      if (ticket !== filesRequest) return;
      resultBody.textContent = "版本没有读出来。";
    });
}

function paintRevisions(project, data) {
  resultBody.replaceChildren();
  const revisions = data.revisions || [];
  if (!data.current) {
    const empty = document.createElement("p");
    empty.className = "revision-empty";
    empty.textContent = "还没有设计案例。先从资料里提取设计参数。";
    resultBody.append(empty);
    return;
  }

  const head = document.createElement("div");
  head.className = "revision-head";
  const title = document.createElement("div");
  title.className = "revision-title";
  title.textContent = "当前版本 " + data.current;
  const badge = document.createElement("span");
  badge.className = "revision-status" + (data.status === "confirmed" ? " is-confirmed" : "");
  badge.textContent = data.status === "confirmed" ? "已锁定" : "草稿";
  title.append(badge);
  head.append(title);
  const missing = data.missing || [];
  if (missing.length) {
    const hint = document.createElement("p");
    hint.className = "revision-hint";
    hint.textContent = "还缺：" + missing.map(revisionLabel).join("、");
    head.append(hint);
  }
  if (data.note) {
    const note = document.createElement("p");
    note.className = "revision-hint";
    note.textContent = data.note;
    head.append(note);
  }
  resultBody.append(head);

  if (!revisions.length) {
    const empty = document.createElement("p");
    empty.className = "revision-empty";
    empty.textContent = "还没有历史版本。改一次参数就会存一版。";
    resultBody.append(empty);
    return;
  }

  const list = document.createElement("div");
  list.className = "revision-list";
  for (const item of revisions) {
    list.append(revisionRow(project, item));
  }
  resultBody.append(list);
}

function revisionRow(project, item) {
  const row = document.createElement("div");
  row.className = "revision-row";
  const head = document.createElement("div");
  head.className = "revision-row-head";
  const name = document.createElement("span");
  name.className = "revision-name";
  name.textContent = item.revision;
  head.append(name);
  const stamp = document.createElement("span");
  stamp.className = "revision-time";
  stamp.textContent = formatRevisionTime(item.saved_at);
  head.append(stamp);
  row.append(head);

  if (item.note) {
    const note = document.createElement("p");
    note.className = "revision-note";
    note.textContent = item.note;
    row.append(note);
  }
  const changes = item.changes || [];
  if (changes.length) {
    const list = document.createElement("ul");
    list.className = "revision-changes";
    for (const change of changes) {
      const entry = document.createElement("li");
      entry.textContent =
        revisionLabel(change.key) + " " + change.from + " → " + change.to;
      list.append(entry);
    }
    row.append(list);
  }

  const button = document.createElement("button");
  button.type = "button";
  button.className = "revision-restore";
  button.textContent = "恢复这一版";
  button.addEventListener("click", () => restoreRevision(project, item.revision, button));
  row.append(button);
  return row;
}

function restoreRevision(project, revision, button) {
  if (!window.confirm("把设计案例恢复到 " + revision + "？现在的这一版会先存一份快照。")) return;
  button.disabled = true;
  button.textContent = "正在恢复…";
  fetch("/api/projects/" + encodeURIComponent(project.id) + "/revisions/" + encodeURIComponent(revision) + "/restore", {
    method: "POST",
  })
    .then((response) => response.json().then((data) => ({ ok: response.ok, data })))
    .then(({ ok, data }) => {
      if (!ok) {
        showToast(data.message || "没有恢复成功。");
        button.disabled = false;
        button.textContent = "恢复这一版";
        return;
      }
      showToast(data.message || "已恢复。");
      renderResult();
    })
    .catch(() => {
      showToast("没有恢复成功。");
      button.disabled = false;
      button.textContent = "恢复这一版";
    });
}

function revisionLabel(key) {
  const labels = {
    "site.design_code": "设计规范",
    "site.wind_speed": "风速",
    "site.wind_speed_unit": "风速单位",
    "site.wind_speed_averaging": "风速时距",
    "site.snow_load": "雪荷载",
    "site.snow_load_unit": "雪荷载单位",
    "site.risk_category": "风险类别",
    "site.terrain_category": "地形类别",
    "site.snow_exposure": "雪荷载暴露条件",
    "site.altitude_m": "海拔高度",
    "geometry.module_length_mm": "组件长度",
    "geometry.module_width_mm": "组件宽度",
    "geometry.ground_clearance_mm": "组件下沿离地高度",
    "geometry.module_weight_kg": "组件重量",
    "geometry.arrangement_columns": "布置列数",
    "geometry.arrangement_rows": "组件排数",
    "geometry.pile_embedment_depth_mm": "桩入土深度",
    "geometry.module_orientation": "组件朝向",
    "site.temperature_high_c": "极端最高温度",
    "site.temperature_low_c": "极端最低温度",
  };
  return labels[key] || key;
}

function formatRevisionTime(value) {
  if (!value) return "";
  const stamp = new Date(value);
  if (Number.isNaN(stamp.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return (
    stamp.getFullYear() + "-" + pad(stamp.getMonth() + 1) + "-" + pad(stamp.getDate()) +
    " " + pad(stamp.getHours()) + ":" + pad(stamp.getMinutes())
  );
}

let fileMenu = null;
let fileMenuTarget = null;
let textMenu = null;

function paintFiles(projectId, data) {
  closeFileMenu();
  resultBody.replaceChildren();
  const path = document.createElement("div");
  path.className = "result-path";
  path.textContent = data.path || "";
  resultBody.append(path);
  const picker = document.createElement("input");
  picker.type = "file";
  picker.multiple = true;
  picker.hidden = true;
  picker.addEventListener("change", () => {
    const chosen = [...picker.files];
    picker.value = "";
    addMaterials(projectId, chosen);
  });
  resultBody.append(picker);
  for (const folder of data.folders || []) {
    const section = document.createElement("section");
    section.className = "file-section";
    const heading = document.createElement("h3");
    heading.textContent = folder.name;
    section.append(heading);
    if (folder.name === "资料") {
      section.classList.add("is-drop");
      const hint = document.createElement("p");
      hint.className = "file-hint";
      hint.textContent = "把文件拖到这里。在文件上右键可以添加或删除。";
      section.append(hint);
    }
    section.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      openFileMenu(event, { projectId, path: "", name: "", picker });
    });
    if (!folder.files || !folder.files.length) {
      const empty = document.createElement("p");
      empty.className = "file-empty";
      empty.textContent = "还没有文件";
      section.append(empty);
    } else {
      section.append(fileTree(projectId, folder.files, picker));
    }
    resultBody.append(section);
  }
}

function fileTree(projectId, nodes, picker) {
  const list = document.createElement("ul");
  list.className = "file-tree";
  for (const node of nodes) list.append(fileNode(projectId, node, picker));
  return list;
}

function fileNode(projectId, node, picker) {
  const item = document.createElement("li");
  if (node.directory) {
    const children = Array.isArray(node.children) ? node.children : [];
    const folder = document.createElement("button");
    folder.type = "button";
    folder.className = "file-folder";
    folder.append(fileCaret(children.length > 0));
    const label = document.createElement("span");
    label.textContent = node.name;
    folder.append(label);
    const branch = children.length ? fileTree(projectId, children, picker) : null;
    if (branch) {
      folder.setAttribute("aria-expanded", "true");
      folder.addEventListener("click", () => {
        const open = folder.getAttribute("aria-expanded") !== "true";
        folder.setAttribute("aria-expanded", open ? "true" : "false");
        branch.hidden = !open;
      });
    }
    folder.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      event.stopPropagation();
      openFileMenu(event, { projectId, path: "", name: node.name, picker });
    });
    item.append(folder);
    if (branch) item.append(branch);
    return item;
  }
  const button = document.createElement("button");
  button.type = "button";
  button.className = "file-link";
  button.textContent = node.name;
  button.addEventListener("click", () => openWorkspaceFile(projectId, node.path));
  button.addEventListener("contextmenu", (event) => {
    event.preventDefault();
    event.stopPropagation();
    openFileMenu(event, { projectId, path: node.path, name: node.name, picker });
  });
  item.append(button);
  return item;
}

function fileCaret(visible) {
  const caret = document.createElement("span");
  caret.className = visible ? "file-caret" : "file-caret is-empty";
  caret.setAttribute("aria-hidden", "true");
  return caret;
}

function ensureFileMenu() {
  if (fileMenu) return fileMenu;
  fileMenu = document.createElement("div");
  fileMenu.className = "file-menu";
  fileMenu.hidden = true;
  for (const [action, label] of [["add", "添加文件"], ["delete", "删除文件"]]) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.action = action;
    button.textContent = label;
    fileMenu.append(button);
  }
  fileMenu.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button || button.disabled) return;
    const target = fileMenuTarget;
    closeFileMenu();
    if (!target) return;
    if (button.dataset.action === "add") target.picker.click();
    if (button.dataset.action === "delete") deleteWorkspaceFile(target.projectId, target.path, target.name);
  });
  document.body.append(fileMenu);
  return fileMenu;
}

function openFileMenu(event, target) {
  closeTextMenu();
  const menu = ensureFileMenu();
  fileMenuTarget = target;
  menu.querySelector("[data-action=delete]").disabled = !target.path;
  menu.hidden = false;
  const width = menu.offsetWidth;
  const height = menu.offsetHeight;
  const margin = 8;
  let x = event.clientX;
  let y = event.clientY;
  if (x + width > window.innerWidth - margin) x = window.innerWidth - width - margin;
  if (y + height > window.innerHeight - margin) y = window.innerHeight - height - margin;
  menu.style.left = Math.max(margin, x) + "px";
  menu.style.top = Math.max(margin, y) + "px";
}

function closeFileMenu() {
  if (!fileMenu) return;
  fileMenu.hidden = true;
  fileMenuTarget = null;
}

function openTextMenu(x, y, items) {
  closeFileMenu();
  closeTextMenu();
  const menu = document.createElement("div");
  menu.className = "file-menu";
  menu.setAttribute("role", "menu");
  for (const item of items) {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("role", "menuitem");
    button.textContent = item.label;
    button.disabled = Boolean(item.disabled);
    button.addEventListener("click", () => {
      closeTextMenu();
      item.run();
    });
    menu.append(button);
  }
  document.body.append(menu);
  textMenu = menu;
  const margin = 8;
  let left = x;
  let top = y;
  if (left + menu.offsetWidth > window.innerWidth - margin) left = window.innerWidth - menu.offsetWidth - margin;
  if (top + menu.offsetHeight > window.innerHeight - margin) top = window.innerHeight - menu.offsetHeight - margin;
  menu.style.left = Math.max(margin, left) + "px";
  menu.style.top = Math.max(margin, top) + "px";
}

function closeTextMenu() {
  if (!textMenu) return;
  textMenu.remove();
  textMenu = null;
}

function messageSelection(message) {
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return "";
  const range = selection.getRangeAt(0);
  if (!message.contains(range.startContainer) || !message.contains(range.endContainer)) return "";
  return range.toString();
}

function copyPlainText(text) {
  if (!text) return;
  const done = navigator.clipboard && navigator.clipboard.writeText
    ? navigator.clipboard.writeText(text)
    : Promise.reject(new Error("clipboard"));
  done.catch(() => showToast("没有复制成功。"));
}

async function pasteIntoInput() {
  let text = "";
  try {
    text = await navigator.clipboard.readText();
  } catch (error) {
    showToast("没有读到剪贴板。可以按 Ctrl+V 粘贴。");
    return;
  }
  if (!text || inputEl.disabled) return;
  const start = inputEl.selectionStart ?? inputEl.value.length;
  const end = inputEl.selectionEnd ?? start;
  inputEl.focus();
  inputEl.setRangeText(text, start, end, "end");
  inputEl.dispatchEvent(new Event("input", { bubbles: true }));
}

function deleteWorkspaceFile(projectId, path, name) {
  if (!path || currentProject()?.id !== projectId) return;
  if (!window.confirm("删除「" + name + "」？这个文件会从项目目录里去掉。")) return;
  showToast("正在删除…");
  fetch("/api/projects/" + encodeURIComponent(projectId) + "/files", {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  }).then(async (response) => {
    const data = await response.json().catch(() => ({}));
    if (currentProject()?.id !== projectId) return;
    if (!response.ok) {
      showToast(data.message || "没有删掉。");
      return;
    }
    paintFiles(projectId, data);
    showToast("已删除。");
  }).catch(() => {
    if (currentProject()?.id === projectId) showToast("没有删掉。");
  });
}

function hasDroppedFiles(event) {
  return Boolean(event.dataTransfer && [...event.dataTransfer.types].includes("Files"));
}

function droppedFiles(dataTransfer) {
  const items = [...(dataTransfer.items || [])];
  const files = [];
  let sawDirectory = false;
  if (items.length && items[0].webkitGetAsEntry) {
    for (const item of items) {
      const entry = item.webkitGetAsEntry && item.webkitGetAsEntry();
      if (entry && entry.isDirectory) {
        sawDirectory = true;
        continue;
      }
      const file = item.getAsFile && item.getAsFile();
      if (file) files.push(file);
    }
    return { files, sawDirectory };
  }
  return { files: [...dataTransfer.files], sawDirectory: false };
}

document.addEventListener("dragover", (event) => {
  if (!hasDroppedFiles(event)) return;
  event.preventDefault();
  const zone = event.target.closest ? event.target.closest(".is-drop") : null;
  const composer = event.target.closest ? event.target.closest(".composer") : null;
  for (const item of document.querySelectorAll(".is-drop")) {
    item.classList.toggle("is-over", item === zone && !composer);
  }
  const box = document.querySelector(".composer");
  if (box) box.classList.toggle("is-over", Boolean(composer));
});

document.addEventListener("drop", (event) => {
  if (!hasDroppedFiles(event)) return;
  event.preventDefault();
  for (const item of document.querySelectorAll(".is-drop")) item.classList.remove("is-over");
  const box = document.querySelector(".composer");
  if (box) box.classList.remove("is-over");
  const project = currentProject();
  if (!project) return;
  const dropped = droppedFiles(event.dataTransfer);
  const composer = event.target.closest ? event.target.closest(".composer") : null;
  if (composer) {
    const shortcut = dropped.files.find((file) => /\.lnk$/i.test(file.name));
    if (!shortcut) {
      showToast("请把 AutoCAD 的快捷方式拖到对话框里。");
      return;
    }
    useCadShortcut(shortcut);
    return;
  }
  const zone = event.target.closest ? event.target.closest(".is-drop") : null;
  if (!zone) {
    showToast("请把文件拖到「资料」上。");
    return;
  }
  if (dropped.sawDirectory && !dropped.files.length) {
    showToast("请拖入文件，不要拖文件夹。");
    return;
  }
  if (dropped.sawDirectory) showToast("文件夹已跳过，只放入文件。");
  addMaterials(project.id, dropped.files);
});

async function useCadShortcut(file) {
  if (!activeProjectId || streaming) return;
  showToast("正在识别快捷方式…");
  const body = new FormData();
  body.append("file", file, file.name);
  try {
    const response = await fetch("/api/cad/shortcut", { method: "POST", body });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      showToast(data.message || "没有识别出 AutoCAD。");
      return;
    }
    hideToast();
    sendMessage("使用这个 AutoCAD：" + data.executable);
  } catch (error) {
    showToast("没有识别出 AutoCAD。");
  }
}

function addMaterials(projectId, fileList) {
  const files = [...fileList].filter((file) => file && file.name);
  if (!files.length || currentProject()?.id !== projectId) return;
  const body = new FormData();
  for (const file of files) body.append("files", file, file.name);
  showToast("正在放入资料…");
  return fetch("/api/projects/" + encodeURIComponent(projectId) + "/materials", {
    method: "POST",
    body,
  }).then(async (response) => {
    const data = await response.json().catch(() => ({}));
    if (currentProject()?.id !== projectId) return;
    if (!response.ok) {
      showToast(data.message || "没有放进资料。");
      return;
    }
    paintFiles(projectId, data);
    showToast(data.message || "已放入资料。");
  }).catch(() => {
    if (currentProject()?.id === projectId) showToast("没有放进资料。");
  });
}

function openWorkspaceFile(projectId, path) {
  fetch("/api/projects/" + encodeURIComponent(projectId) + "/open", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  }).then(async (response) => {
    if (response.ok) return;
    const data = await response.json().catch(() => ({}));
    showToast(data.message || "没有打开。");
  }).catch(() => showToast("没有打开。"));
}

function showToast(message, kind) {
  toastEl.hidden = false;
  toastEl.textContent = message;
  toastEl.classList.toggle("is-info", kind === "info");
}

function hideToast() {
  toastEl.hidden = true;
  toastEl.textContent = "";
}

function scrollDown() {
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

function modelLabel(name) {
  if (name === "deepseek-flash") return "DeepSeek Flash";
  if (name === "deepseek-v4-pro") return "DeepSeek V4 Pro";
  return name;
}

function bucket(iso) {
  const date = new Date(iso);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (date >= today) return "今天";
  if (date >= yesterday) return "昨天";
  return "更早";
}

function formatTime(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (value) => String(value).padStart(2, "0");
  const time = pad(date.getHours()) + ":" + pad(date.getMinutes());
  if (bucket(iso) === "今天") return time;
  return pad(date.getMonth() + 1) + "-" + pad(date.getDate()) + " " + time;
}

function renderMarkdown(source) {
  const parts = String(source).split("```");
  return parts.map((part, index) => {
    if (index % 2 === 1) {
      const newline = part.indexOf("\n");
      const body = newline === -1 ? part : part.slice(newline + 1);
      return "<pre><code>" + escapeHtml(body.replace(/\n$/, "")) + "</code></pre>";
    }
    return renderBlocks(part);
  }).join("");
}

function renderBlocks(source) {
  const lines = source.split("\n");
  let html = "";
  let list = [];
  let index = 0;
  const flush = () => {
    if (!list.length) return;
    html += "<ul>" + list.map((item) => "<li>" + inline(item) + "</li>").join("") + "</ul>";
    list = [];
  };
  while (index < lines.length) {
    const line = lines[index];
    const item = /^[-*]\s+(.*)$/.exec(line);
    if (item) {
      list.push(item[1]);
      index += 1;
      continue;
    }
    flush();
    if (isTableRow(line) && index + 1 < lines.length && isTableSeparator(lines[index + 1])) {
      const headers = splitTableRow(line);
      const align = splitTableRow(lines[index + 1]).map(tableAlign);
      index += 2;
      const rows = [];
      while (index < lines.length && isTableRow(lines[index]) && !isTableSeparator(lines[index])) {
        rows.push(splitTableRow(lines[index]));
        index += 1;
      }
      html += renderTable(headers, align, rows);
      continue;
    }
    if (!line.trim()) {
      index += 1;
      continue;
    }
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (heading) html += '<p class="md-h">' + inline(heading[2]) + "</p>";
    else html += "<p>" + inline(line) + "</p>";
    index += 1;
  }
  flush();
  return html;
}

function isTableRow(line) {
  const trimmed = line.trim();
  return trimmed.startsWith("|") && trimmed.endsWith("|") && trimmed.length > 2;
}

function isTableSeparator(line) {
  if (!isTableRow(line)) return false;
  return splitTableRow(line).every((cell) => /^:?-{3,}:?$/.test(cell));
}

function splitTableRow(line) {
  let text = line.trim();
  if (text.startsWith("|")) text = text.slice(1);
  if (text.endsWith("|")) text = text.slice(0, -1);
  return text.split("|").map((cell) => cell.trim());
}

function tableAlign(cell) {
  if (cell.startsWith(":") && cell.endsWith(":")) return "center";
  if (cell.endsWith(":")) return "right";
  return "left";
}

function renderTable(headers, align, rows) {
  const head = "<tr>" + headers.map((cell, column) => (
    "<th" + alignAttr(align[column]) + ">" + inline(cell) + "</th>"
  )).join("") + "</tr>";
  const body = rows.map((row) => (
    "<tr>" + headers.map((_, column) => (
      "<td" + alignAttr(align[column]) + ">" + inline(row[column] || "") + "</td>"
    )).join("") + "</tr>"
  )).join("");
  return '<div class="md-table-wrap"><table><thead>' + head + "</thead><tbody>" + body + "</tbody></table></div>";
}

function alignAttr(value) {
  if (value === "right" || value === "center") return ' class="' + value + '"';
  return "";
}

function inline(text) {
  return escapeHtml(text)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

function escapeHtml(text) {
  return text.replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

// ---------------------------------------------------------------- 设计流程图
//
// 九个节点。1 到 6 串行，6 之后分出 7、8、9 三个并行。
// 状态从后端拿：done 是已完成，todo 是未完成，active 是正在做。
// 正在做由页面上报活动文字反推，见 FLOW_ACTIVITY。

// 步骤条的尺寸。照 Element 的居中步骤条：圆点在上，标题和状态在下。
const FLOW_STEP_R = 12;
const FLOW_STEP_TITLE_Y = 36;
const FLOW_STEP_DESC_Y = 52;
const FLOW_PAD_X = 16;
const FLOW_PAD_TOP = 12;
const FLOW_PAD_BOTTOM = 6;

// 步骤条上的每一步占多宽。
const FLOW_STEP_W = 122;

// 步骤条上是哪六个。后三个做成并行的按钮。
const FLOW_CHAIN_IDS = ["upload", "extract", "loads", "layout", "analysis", "section"];

// 助手正在做的事和节点的对应关系。文字对上了，那个节点就是进行中。
const FLOW_ACTIVITY = {
  "正在从资料提取设计参数": "extract",
  "正在计算风荷载": "loads",
  "正在计算雪荷载": "loads",
  "正在计算荷载": "loads",
  "正在布置主梁和立柱": "layout",
  "正在调用SAP2000进行力学计算": "analysis",
  "正在绘制CAD图纸": "drawing",
  "正在写入设计参数": "section",
};

// 流程图现在画出来的内容。
let flowNodes = [];
let flowEdges = [];
let flowChainIds = FLOW_CHAIN_IDS.slice();
let flowUnlocked = false;
let flowCurrent = null;
let flowActive = null;
let flowRequest = 0;

// 读一遍流程状态，然后重画。
function renderFlow() {
  const project = currentProject();
  const ticket = ++flowRequest;
  if (!project) {
    flowEl.hidden = true;
    flowNodes = [];
    return;
  }
  flowEl.hidden = false;
  fetch("/api/projects/" + encodeURIComponent(project.id) + "/flow")
    .then((response) => {
      if (!response.ok) throw new Error("flow");
      return response.json();
    })
    .then((data) => {
      if (ticket !== flowRequest || currentProject()?.id !== project.id) return;
      flowNodes = Array.isArray(data.nodes) ? data.nodes : [];
      flowEdges = Array.isArray(data.edges) ? data.edges : [];
      flowChainIds = Array.isArray(data.chain) && data.chain.length
        ? data.chain
        : FLOW_CHAIN_IDS.slice();
      // 第 6 步做完，那三个并行的按钮才放开。
      flowUnlocked = Boolean(data.unlocked);
      flowCurrent = data.current || null;
      flowHint.textContent = data.hint || "";
      paintFlow();
    })
    .catch(() => {
      if (ticket !== flowRequest) return;
      flowEl.hidden = true;
    });
}

// 画流程图。上面一条居中步骤条，下面三个并行的按钮。
function paintFlow() {
  if (!flowNodes.length) {
    flowSvg.replaceChildren();
    flowButtons.replaceChildren();
    return;
  }
  const placed = placeFlowNodes();
  const spots = placed.positions;
  const parts = [];

  // 步骤条上的连线。照 Element 的做法，圆点之间画一条横线。
  for (let index = 0; index + 1 < placed.chain.length; index += 1) {
    const from = spots[placed.chain[index].id];
    const to = spots[placed.chain[index + 1].id];
    if (from && to) parts.push(flowLineSvg(from, to));
  }

  // 步骤条上的圆点和文字。
  placed.chain.forEach((node, index) => {
    const spot = spots[node.id];
    if (!spot) return;
    parts.push(flowNodeSvg(node, spot, index + 1));
  });

  const width = FLOW_PAD_X * 2 + placed.width;
  const height = FLOW_PAD_TOP + placed.height + FLOW_PAD_BOTTOM;
  flowSvg.setAttribute("viewBox", "0 0 " + width + " " + height);
  flowSvg.setAttribute("width", String(width));
  flowSvg.setAttribute("height", String(height));
  flowSvg.innerHTML = parts.join("");

  paintFlowButtons(placed.parallel);
}

// 步骤条上的连线。已走过的线是主色，还没走的是浅灰。
function flowLineSvg(from, to) {
  const done = flowEdgeDone(from.node, to.node);
  const className = "flow-line" + (done ? " is-done" : "");
  const y = FLOW_PAD_TOP + FLOW_STEP_R;
  const left = from.x + FLOW_STEP_R;
  const right = to.x - FLOW_STEP_R;
  return (
    '<path class="' + className + '" d="M ' + left + " " + y + " L " + right + " " + y + '"></path>'
  );
}

// 排节点。步骤条上的六个排一行，并行的三个排一行。
function placeFlowNodes() {
  const positions = {};
  const chain = [];
  const parallel = [];

  for (const node of flowNodes) {
    if (flowChainIds.includes(node.id)) chain.push(node);
    else parallel.push(node);
  }

  chain.forEach((node, index) => {
    positions[node.id] = {
      x: FLOW_PAD_X + index * FLOW_STEP_W + FLOW_STEP_W / 2,
      y: FLOW_PAD_TOP,
      node: node,
      index: index,
    };
  });

  return {
    width: chain.length ? chain.length * FLOW_STEP_W : 0,
    height: FLOW_STEP_DESC_Y + 6,
    positions: positions,
    chain: chain,
    parallel: parallel,
  };
}

// 一个步骤。圆点在上，标题和状态在下。
function flowNodeSvg(node, spot, order) {
  const state = flowStateOf(node);
  const className = "flow-node is-" + state;
  const label = escapeHtml(node.label);

  const cx = spot.x;
  const cy = spot.y + FLOW_STEP_R;

  // 已完成的圆点里画一个对勾。
  const mark = state === "done"
    ? '<path class="flow-check" d="M ' + (cx - 4.5) + " " + cy +
      " L " + (cx - 1) + " " + (cy + 4) +
      " L " + (cx + 5) + " " + (cy - 4.5) + '"></path>'
    : "";

  const number = state === "done"
    ? ""
    : '<text class="flow-number" x="' + cx + '" y="' + (cy + 4) + '" text-anchor="middle">' +
      String(order) + "</text>";

  return (
    '<g class="' + className + '" data-node-id="' + escapeHtml(node.id) + '" tabindex="0" role="button" ' +
    'aria-label="' + label + '">' +
    '<circle class="flow-dot" cx="' + cx + '" cy="' + cy + '" r="' + FLOW_STEP_R + '"></circle>' +
    mark + number +
    '<text class="flow-title-text" x="' + cx + '" y="' + (spot.y + FLOW_STEP_TITLE_Y) +
    '" text-anchor="middle">' + label + "</text>" +
    '<text class="flow-sub-text" x="' + cx + '" y="' + (spot.y + FLOW_STEP_DESC_Y) +
    '" text-anchor="middle">' + escapeHtml(flowSubtitle(node)) + "</text>" +
    "</g>"
  );
}

// 副标题。写这一步现在的状态。
function flowSubtitle(node) {
  if (flowActive && flowActive === node.id) return "进行中";
  return node.state === "done" ? "已完成" : "未完成";
}

// 并行的三个，做成三个按钮。第 6 步做完才能点。
function paintFlowButtons(parallel) {
  const parts = [];
  parallel.forEach((node) => {
    const state = flowStateOf(node);
    const label = escapeHtml(node.label);
    const disabled = flowUnlocked ? "" : " disabled";
    const className = "flow-button" + (state === "done" ? " is-done" : "") +
      (flowUnlocked ? " is-open" : " is-locked");

    parts.push(
      '<button type="button" class="' + className + '" data-node-id="' + escapeHtml(node.id) + '"' +
      disabled + ' title="' + label + '">' +
      '<span class="flow-button-label">' + label + "</span>" +
      '<span class="flow-button-state">' + escapeHtml(flowSubtitle(node)) + "</span>" +
      "</button>"
    );
  });
  flowButtons.innerHTML = parts.join("");
}

// 节点现在的状态。正在做的那个节点算进行中。
function flowStateOf(node) {
  if (flowActive && flowActive === node.id) return "active";
  return node.state === "done" ? "done" : "todo";
}

// 连线是不是已经走过了。上游做完了，这根线才亮。
function flowEdgeDone(from, to) {
  if (flowActive && flowActive === to.id) return true;
  return flowStateOf(from) === "done";
}

// 点节点。做过的先问要不要重做，没做的直接填话。
function onFlowClick(event) {
  const group = event.target.closest ? event.target.closest(".flow-node") : null;
  if (!group) return;
  handleFlowPick(group.getAttribute("data-node-id"));
}

// 点并行的按钮。走同一套逻辑，只是按钮另有禁用的时候。
function onFlowButtonClick(event) {
  const button = event.target.closest ? event.target.closest(".flow-button") : null;
  if (!button) return;
  if (button.disabled) {
    showToast("先做完截面材质分析，这一步才开放。", "info");
    return;
  }
  handleFlowPick(button.getAttribute("data-node-id"));
}

// 选中一个节点。做过的先问要不要重做，没做的直接填话。
function handleFlowPick(id) {
  const node = flowNodes.find((item) => item.id === id);
  if (!node) return;
  if (flowActive && flowActive === id) {
    showToast("这一步正在做，等它做完。", "info");
    return;
  }
  if (node.state === "done") {
    pendingFlowNode = node;
    flowDialogText.textContent =
      "「" + node.label + "」已经做过了。重新做这一步，后面的结果可能需要跟着重算。确定要重新做吗？";
    flowDialog.hidden = false;
    return;
  }
  applyFlowPrompt(node);
}

// 把节点对应的话填进输入框，用户过目后再发。
function applyFlowPrompt(node) {
  if (!node || !node.prompt) return;
  fillInput(node.prompt);
}

function cancelFlowDialog() {
  flowDialog.hidden = true;
  pendingFlowNode = null;
}

function confirmFlowDialog(event) {
  event.preventDefault();
  flowDialog.hidden = true;
  const node = pendingFlowNode;
  pendingFlowNode = null;
  if (!node) return;
  applyFlowPrompt(node);
}

// 助手在做事的时候，把对应的节点点亮。
function setFlowActivity(text) {
  const id = FLOW_ACTIVITY[String(text || "").trim()] || null;
  if (id === flowActive) return;
  flowActive = id;
  paintFlow();
}

// 这边做完一步，流程图要重新读一次状态。
function refreshFlow() {
  if (!activeProjectId) return;
  renderFlow();
}

