const LAST_CHAT = "aifarm.chat.last";
const COLLAPSED_AGENTS = "aifarm.chat.collapsed";
const TASK_STATUS = {
  pending: "ожидает",
  awaiting_approval: "ждёт согласования",
  claimed: "в работе",
  running: "в работе",
  paused: "пауза",
  succeeded: "завершена",
  failed: "ошибка",
  cancelled: "отменена",
  interrupted: "прервана",
};
const DASH_DAYS = [7, 30, 90, 180, 365];

let overviewTimer = 0;
let dashSeq = 0;
let chatSeq = 0;
let chatBusy = "";
let chatEditing = false;
let chatAgents = [];
let chatItems = [];

if (location.pathname === "/") {
  const hash = (location.hash || "").replace(/^#/, "");
  const overviewHash = { dashboard: "/dashboard/", chat: "/chat/" };
  if (!hash) history.replaceState({}, "", "/dashboard/");
  else if (overviewHash[hash]) history.replaceState({}, "", overviewHash[hash]);
}

function stopOverview() {
  if (overviewTimer) clearInterval(overviewTimer);
  overviewTimer = 0;
}

function armOverview(route, draw) {
  stopOverview();
  const wait = route === "chat" ? 4000 : 5000;
  overviewTimer = setInterval(() => {
    if (document.hidden || currentRoute() !== route) {
      stopOverview();
      return;
    }
    if (route === "chat" && (chatBusy || chatEditing)) return;
    draw(true);
  }, wait);
}

async function renderDashboard(quiet) {
  const seq = ++dashSeq;
  const days = DASH_DAYS.includes(window.__dashDays) ? window.__dashDays : 30;
  window.__dashDays = days;
  if (!quiet) workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка обзора…"]));
  const result = await api("/api/v1/overview?days=" + days);
  if (seq !== dashSeq || currentRoute() !== "dashboard") return;
  if (!result.ok) {
    workspace.replaceChildren(el("p", { class: "check bad" }, [result.error]));
    return;
  }
  paintDashboard(result.body);
  armOverview("dashboard", renderDashboard);
}

function paintDashboard(body) {
  const tasks = body.tasks || {};
  const findings = body.findings || {};
  const services = body.services || {};
  const tokens = body.tokens || {};
  const system = body.system || {};
  const traffic = body.traffic || {};
  const modelKey = window.__dashModel || "all";
  workspace.replaceChildren(
    el("header", {}, [
      el("h1", {}, ["Обзор"]),
      el("p", { class: "lede" }, ["Общее состояние · обновление само"]),
    ]),
    el("div", { class: "stat-grid" }, [
      statCard("Активные задачи", String(tasks.running || 0), " / " + (tasks.total || 0), taskBits(tasks)),
      statCard("Подтверждённые находки", String(findings.confirmed || 0), "", [
        sev("critical", "Критичные " + (findings.critical || 0)),
        sev("high", "Высокие " + (findings.high || 0)),
        sev("medium", "Средние " + (findings.medium || 0)),
        sev("low", "Низкие " + (findings.low || 0)),
      ]),
      statCard("Сервисы", String(services.count || 0), "", [
        el("span", { class: "meta" }, ["Сервисы фермы. Граф активов сюда не переносится."]),
      ]),
      statCard("Обмены трафиком", String(traffic.count || 0), "", [
        el("span", { class: "meta" }, [traffic.detail || "Запись трафика не подключена."]),
      ]),
      statCard("Токены", formatTokens((tokens.prompt || 0) + (tokens.completion || 0)), "", [
        el("span", { class: "meta" }, [
          "Вход " + formatTokens(tokens.prompt || 0) + " · выход " + formatTokens(tokens.completion || 0),
        ]),
      ]),
    ]),
    tokenCard(tokens, modelKey),
    el("div", { class: "split" }, [
      el("section", { class: "card" }, [
        el("h2", {}, ["Лента"]),
        activityList(body.activity || []),
      ]),
      el("section", { class: "card" }, [
        el("h2", {}, ["Находки"]),
        findingList(findings.recent || []),
      ]),
    ]),
    el("section", { class: "card" }, [
      el("div", { class: "row" }, [
        el("h2", {}, ["Задачи"]),
        el("span", { class: "meta" }, [String(tasks.total || 0)]),
      ]),
      taskList(tasks.recent || []),
    ]),
    el("section", { class: "card" }, [
      el("h2", {}, ["Состояние"]),
      el("ul", { class: "feed" }, [
        feedRow("Модель диалога", system.dialogue_configured ? "настроена" : "не настроена"),
        feedRow("Провайдер", [system.provider, system.model].filter(Boolean).join(" · ") || "—"),
        feedRow("Аварийный выключатель", system.kill_switch ? "включён" : "выключен"),
        feedRow("Ожидают согласования", String(system.pending_approvals || 0)),
      ]),
    ]),
  );
}

function statCard(label, value, suffix, extra) {
  return el("section", { class: "card" }, [
    el("p", { class: "meta" }, [label]),
    el("p", { class: "stat-value" }, [value, suffix ? el("small", {}, [suffix]) : ""]),
    el("div", {}, extra || []),
  ]);
}

function sev(kind, text) {
  return el("span", { class: "sev " + kind }, [text]);
}

function taskBits(tasks) {
  const bits = [];
  if (tasks.running) bits.push(el("span", { class: "sev high" }, ["В работе " + tasks.running]));
  if (tasks.paused) bits.push(el("span", { class: "sev medium" }, ["Пауза " + tasks.paused]));
  if (tasks.succeeded) bits.push(el("span", { class: "sev low" }, ["Завершено " + tasks.succeeded]));
  if (!tasks.total) bits.push(el("span", { class: "meta" }, ["Задач нет"]));
  return bits;
}

function tokenCard(tokens, modelKey) {
  const models = tokens.by_model || [];
  const shown = modelKey === "all" ? models : models.filter((item) => item.model === modelKey);
  const prompt = shown.reduce((sum, item) => sum + item.prompt_tokens, 0);
  const completion = shown.reduce((sum, item) => sum + item.completion_tokens, 0);
  const total = prompt + completion;
  const series = seriesFor(tokens.series || [], modelKey);
  const peak = series.reduce((max, item) => Math.max(max, item.total), 0);
  return el("section", { class: "card stack" }, [
    el("div", { class: "row" }, [
      el("h2", {}, ["Токены моделей"]),
      el("div", { class: "tabs" }, DASH_DAYS.map((days) => el("button", {
        type: "button",
        "aria-selected": days === window.__dashDays ? "true" : "false",
        onclick: () => {
          window.__dashDays = days;
          renderDashboard(false);
        },
      }, [days >= 365 ? "1г" : days + "д"]))),
    ]),
    el("div", { class: "tabs" }, [
      modelTab("all", "Все", modelKey),
      ...models.map((item) => modelTab(item.model, item.model, modelKey)),
    ]),
    el("p", { class: "stat-value" }, [formatTokens(total) || "—"]),
    el("div", { class: "stack" }, [
      meter("Вход", prompt, total, "#7d9a32"),
      meter("Выход", completion, total, "#1d4f86"),
    ]),
    series.length
      ? el("div", { class: "day-bars" }, series.map((item) => el("div", { class: "day-bar", title: item.day + ": " + item.total }, [
          el("span", { style: "height:" + Math.max(4, Math.round((item.total / (peak || 1)) * 72)) + "px" }),
          el("small", {}, [item.day.slice(5)]),
        ])))
      : el("p", { class: "meta" }, ["Нет данных"]),
  ]);
}

function modelTab(key, label, current) {
  return el("button", {
    type: "button",
    "aria-selected": key === current ? "true" : "false",
    onclick: () => {
      window.__dashModel = key;
      renderDashboard(true);
    },
  }, [label]);
}

function seriesFor(rows, modelKey) {
  const byDay = new Map();
  for (const row of rows) {
    if (modelKey !== "all" && row.model !== modelKey) continue;
    const prev = byDay.get(row.day) || 0;
    byDay.set(row.day, prev + row.prompt_tokens + row.completion_tokens);
  }
  return [...byDay.entries()].map(([day, total]) => ({ day, total }));
}

function meter(label, value, total, color) {
  const pct = total ? Math.max(2, Math.round((value / total) * 100)) : 0;
  return el("div", { class: "meter" }, [
    el("div", { class: "row" }, [el("span", {}, [label]), el("span", { class: "meta" }, [formatTokens(value)])]),
    el("div", { class: "meter-track" }, [el("span", { style: "width:" + (value ? pct : 0) + "%;background:" + color })]),
  ]);
}

function activityList(items) {
  if (!items.length) return el("p", { class: "meta" }, ["Записей нет"]);
  return el("ul", { class: "feed" }, items.map((item) => feedRow(
    item.actor + " · " + item.action + " · " + item.entity_type,
    rel(item.created_at),
  )));
}

function findingList(items) {
  if (!items.length) return el("p", { class: "meta" }, ["Подтверждённых находок нет"]);
  return el("ul", { class: "feed" }, items.map((item) => feedRow(
    (item.severity || "—") + " · " + (item.location || ""),
    rel(item.created_at),
  )));
}

function taskList(items) {
  if (!items.length) return el("p", { class: "meta" }, ["Задач нет"]);
  return el("ul", { class: "feed" }, items.map((item) => feedRow(
    item.task_type + " · " + (TASK_STATUS[item.status] || item.status),
    formatTokens((item.prompt_tokens || 0) + (item.completion_tokens || 0)),
  )));
}

function feedRow(left, right) {
  return el("li", {}, [el("span", {}, [left]), el("span", { class: "meta" }, [right])]);
}

function formatTokens(value) {
  const number = Number(value) || 0;
  if (number >= 1000000) return (number / 1000000).toFixed(1) + "М";
  if (number >= 1000) return (number / 1000).toFixed(1) + "к";
  return String(number);
}

function rel(ts) {
  if (!ts) return "—";
  const seconds = Math.floor((Date.now() - Date.parse(ts)) / 1000);
  if (!Number.isFinite(seconds) || seconds < 0) return "только что";
  if (seconds < 60) return seconds + " с назад";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return minutes + " мин назад";
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return hours + " ч назад";
  return Math.floor(hours / 24) + " дн назад";
}

async function renderChat(quiet) {
  const seq = ++chatSeq;
  ensureChatQuery();
  const mode = chatId() ? "thread" : "draft";
  const laid = document.querySelector("#chat-layout");
  if (!quiet || !laid || laid.dataset.mode !== mode) {
    if (!quiet) workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка чата…"]));
  }
  const [agents, conversations] = await Promise.all([
    api("/api/v1/agents"),
    api("/api/v1/conversations"),
  ]);
  if (seq !== chatSeq || currentRoute() !== "chat") return;
  if (!agents.ok || !conversations.ok) {
    workspace.replaceChildren(el("p", { class: "check bad" }, [agents.error || conversations.error]));
    return;
  }
  chatAgents = agents.body || [];
  chatItems = conversations.body || [];
  const shell = document.querySelector("#chat-layout");
  if (!shell || shell.dataset.mode !== mode) paintChat(mode);
  else replaceRail();
  if (mode === "thread" && !selectingTranscript()) await loadThread();
  if (currentRoute() === "chat") armOverview("chat", renderChat);
}

function ensureChatQuery() {
  const params = new URLSearchParams(location.search);
  if (params.has("c")) return;
  const saved = localStorage.getItem(LAST_CHAT);
  if (saved) history.replaceState({}, "", "/chat/?c=" + encodeURIComponent(saved));
}

function chatId() {
  return new URLSearchParams(location.search).get("c") || "";
}

function paintChat(mode) {
  const main = mode === "draft" ? draftMain() : threadMain();
  workspace.replaceChildren(el("div", { id: "chat-layout", class: "chat-layout" }, [
    el("aside", { class: "chat-rail" }, [
      el("button", { type: "button", class: "primary", onclick: openDraft }, ["Новый диалог"]),
      agentFilter(),
      el("div", { id: "chat-list" }),
    ]),
    main,
  ]));
  document.querySelector("#chat-layout").dataset.mode = mode;
  replaceRail();
  const filter = document.querySelector("#chat-filter");
  if (filter) filter.value = window.__chatFilter || "";
}

function agentFilter() {
  return el("label", { class: "field" }, [
    el("span", {}, ["Агент"]),
    el("select", {
      id: "chat-filter",
      onchange: (event) => {
        window.__chatFilter = event.target.value;
        replaceRail();
      },
    }, [
      el("option", { value: "" }, ["Все агенты"]),
      ...chatAgents.map((agent) => el("option", { value: agent.type_key }, [agent.name])),
    ]),
  ]);
}

function replaceRail() {
  const list = document.querySelector("#chat-list");
  if (!list || chatEditing) return;
  const filter = window.__chatFilter || "";
  const visible = chatItems.filter((item) => !filter || item.agent_key === filter);
  const pinned = visible.filter((item) => item.pinned);
  const groups = groupByAgent(visible.filter((item) => !item.pinned));
  const collapsed = collapsedAgents();
  list.replaceChildren(
    pinned.length ? el("div", { class: "chat-group" }, [
      el("p", { class: "meta" }, ["Закреплённые"]),
      ...pinned.map(chatRow),
    ]) : "",
    ...groups.map((group) => el("div", { class: "chat-group" }, [
      el("button", { type: "button", onclick: () => toggleGroup(group.key) }, [
        collapsed.has(group.key) ? "▸ " : "▾ ",
        group.name,
        el("span", { class: "meta" }, [" " + group.items.length]),
      ]),
      ...(collapsed.has(group.key) ? [] : group.items.map(chatRow)),
    ])),
  );
  if (!visible.length) list.append(el("p", { class: "meta" }, ["Диалогов нет"]));
}

function groupByAgent(items) {
  const groups = [];
  const index = new Map();
  for (const item of items) {
    let group = index.get(item.agent_key);
    if (!group) {
      group = { key: item.agent_key, name: item.agent_name || item.agent_key, items: [] };
      index.set(item.agent_key, group);
      groups.push(group);
    }
    group.items.push(item);
  }
  return groups;
}

function chatRow(item) {
  const current = item.id === chatId();
  return el("div", {}, [
    el("button", {
      type: "button",
      class: "chat-row" + (current ? " current" : ""),
      onclick: () => selectChat(item.id),
    }, [
      el("strong", {}, [item.title || "Новый диалог"]),
      el("small", {}, [item.preview || item.agent_name || ""]),
      chatBusy === item.id ? el("span", { class: "live-pill" }, ["идёт ответ"]) : "",
    ]),
    el("div", { class: "chat-tools" }, [
      el("button", { type: "button", onclick: () => pinChat(item) }, [item.pinned ? "Открепить" : "Закрепить"]),
      el("button", { type: "button", onclick: () => renameChat(item) }, ["Переименовать"]),
      el("button", { type: "button", onclick: () => deleteChat(item) }, ["Удалить"]),
    ]),
  ]);
}

function draftMain() {
  return el("section", { class: "chat-main" }, [
    el("header", { class: "card chat-head" }, [
      el("h1", {}, ["Новый диалог"]),
      el("p", { class: "meta" }, ["Выберите агента. Ответ придёт текстом, без инструментов."]),
    ]),
    el("div", { id: "chat-transcript", class: "transcript" }, [
      el("p", { class: "meta" }, [chatAgents.length ? "Напишите первое сообщение." : "Нет агентов. Сначала создайте агента в разделе «Агенты»."]),
    ]),
    composer(true),
  ]);
}

function threadMain() {
  const item = chatItems.find((row) => row.id === chatId());
  return el("section", { class: "chat-main" }, [
    el("header", { class: "card chat-head" }, [
      el("h1", {}, [item ? (item.title || "Новый диалог") : "Диалог"]),
      el("p", { class: "meta" }, [item ? item.agent_name : "Диалог не найден"]),
    ]),
    el("div", { id: "chat-transcript", class: "transcript" }, [
      el("p", { class: "meta" }, ["Загрузка переписки…"]),
    ]),
    composer(false),
  ]);
}

function composer(draft) {
  return el("form", { class: "composer", onsubmit: (event) => { event.preventDefault(); sendChat(draft); } }, [
    draft ? el("label", { class: "field" }, [
      el("span", {}, ["Агент"]),
      el("select", { id: "chat-agent" }, chatAgents.length
        ? chatAgents.map((agent) => el("option", { value: agent.id }, [agent.name]))
        : [el("option", { value: "" }, ["Нет агентов"])]),
    ]) : "",
    el("textarea", {
      id: "chat-input",
      placeholder: "Сообщение агенту",
      onkeydown: onComposerKey,
    }),
    el("div", { class: "actions" }, [
      el("button", { id: "chat-send", class: "primary", type: "submit" }, ["Отправить"]),
      el("span", { id: "chat-status", class: "meta" }, [""]),
    ]),
    el("p", { class: "meta" }, ["Enter отправляет, Shift+Enter переносит строку. Shell и MCP из чата не запускаются."]),
  ]);
}

function onComposerKey(event) {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    event.target.form.requestSubmit();
  }
}

async function loadThread() {
  const box = document.querySelector("#chat-transcript");
  const id = chatId();
  if (!box || !id) return;
  const result = await api("/api/v1/conversations/" + encodeURIComponent(id) + "/messages");
  const fresh = document.querySelector("#chat-transcript");
  if (!fresh || chatId() !== id) return;
  if (!result.ok) {
    fresh.replaceChildren(el("p", { class: "check bad" }, [result.error]));
    return;
  }
  const stick = fresh.scrollHeight - fresh.scrollTop - fresh.clientHeight < 48;
  const messages = result.body || [];
  fresh.replaceChildren(...(messages.length
    ? messages.map(bubble)
    : [el("p", { class: "meta" }, ["Сообщений пока нет."])]));
  if (stick) fresh.scrollTop = fresh.scrollHeight;
}

function bubble(message) {
  const who = message.role === "user" ? "Оператор" : (message.model || "Агент");
  return el("article", { class: "bubble " + (message.role === "user" ? "user" : "assistant") }, [
    el("small", {}, [who]),
    message.content || "",
  ]);
}

async function sendChat(draft) {
  if (chatBusy) return;
  const input = document.querySelector("#chat-input");
  const content = input ? input.value.trim() : "";
  if (!content) return setChatStatus("Введите сообщение.");
  let id = chatId();
  if (draft) {
    const agentId = (document.querySelector("#chat-agent") || {}).value || "";
    if (!agentId) return setChatStatus("Выберите агента.");
    chatBusy = "draft";
    setComposerBusy(true);
    const created = await api("/api/v1/conversations", {
      method: "POST",
      body: JSON.stringify({ agent_id: agentId }),
    });
    if (!created.ok) {
      chatBusy = "";
      setComposerBusy(false);
      return setChatStatus(created.error);
    }
    id = created.body.id;
    history.pushState({}, "", "/chat/?c=" + encodeURIComponent(id));
    localStorage.setItem(LAST_CHAT, id);
  }
  chatBusy = id;
  setComposerBusy(true);
  setChatStatus("Идёт ответ…");
  replaceRail();
  const sent = await api("/api/v1/conversations/" + encodeURIComponent(id) + "/messages", {
    method: "POST",
    body: JSON.stringify({ content }),
  });
  chatBusy = "";
  if (input) input.value = sent.ok ? "" : input.value;
  setChatStatus(sent.ok ? "" : sent.error);
  await renderChat(false);
}

function setComposerBusy(busy) {
  const input = document.querySelector("#chat-input");
  const send = document.querySelector("#chat-send");
  if (input) input.disabled = busy;
  if (send) send.disabled = busy;
}

function setChatStatus(text) {
  const node = document.querySelector("#chat-status");
  if (node) node.textContent = text || "";
}

function selectChat(id) {
  localStorage.setItem(LAST_CHAT, id);
  history.pushState({}, "", "/chat/?c=" + encodeURIComponent(id));
  renderChat(false);
}

function openDraft() {
  localStorage.removeItem(LAST_CHAT);
  history.pushState({}, "", "/chat/?c=");
  renderChat(false);
}

async function pinChat(item) {
  const result = await api("/api/v1/conversations/" + encodeURIComponent(item.id), {
    method: "PATCH",
    body: JSON.stringify({ pinned: !item.pinned }),
  });
  if (!result.ok) return setChatStatus(result.error);
  await renderChat(true);
}

async function renameChat(item) {
  chatEditing = true;
  const title = window.prompt("Название диалога", item.title || "");
  chatEditing = false;
  if (title == null) return;
  const result = await api("/api/v1/conversations/" + encodeURIComponent(item.id), {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
  if (!result.ok) return setChatStatus(result.error);
  await renderChat(true);
}

async function deleteChat(item) {
  if (!window.confirm("Удалить диалог «" + (item.title || "Новый диалог") + "»?")) return;
  const result = await api("/api/v1/conversations/" + encodeURIComponent(item.id), { method: "DELETE" });
  if (!result.ok) return setChatStatus(result.error);
  if (chatId() === item.id) {
    localStorage.removeItem(LAST_CHAT);
    history.pushState({}, "", "/chat/?c=");
  }
  await renderChat(false);
}

function collapsedAgents() {
  try {
    const keys = JSON.parse(localStorage.getItem(COLLAPSED_AGENTS) || "[]");
    return new Set(Array.isArray(keys) ? keys : []);
  } catch (error) {
    return new Set();
  }
}

function toggleGroup(key) {
  const keys = collapsedAgents();
  if (keys.has(key)) keys.delete(key);
  else keys.add(key);
  localStorage.setItem(COLLAPSED_AGENTS, JSON.stringify([...keys]));
  replaceRail();
}

function selectingTranscript() {
  const box = document.querySelector("#chat-transcript");
  const selection = document.getSelection();
  return Boolean(box && selection && !selection.isCollapsed && selection.anchorNode && box.contains(selection.anchorNode));
}

start();
