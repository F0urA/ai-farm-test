const TOKEN_KEY = "aifarm.token";

const boot = document.querySelector("#boot");
const login = document.querySelector("#login");
const app = document.querySelector("#app");
const loginForm = document.querySelector("#login-form");
const username = document.querySelector("#username");
const password = document.querySelector("#password");
const agree = document.querySelector("#agree-terms");
const loginError = document.querySelector("#login-error");
const loginHealth = document.querySelector("#login-health");
const loginSubmit = document.querySelector("#login-submit");
const terms = document.querySelector("#terms");
const termsBody = document.querySelector("#terms-body");
const termsAgree = document.querySelector("#terms-agree");
const termsStatus = document.querySelector("#terms-status");
const workspace = document.querySelector("#workspace");
const logout = document.querySelector("#logout");

let token = sessionStorage.getItem(TOKEN_KEY) || "";
let grokTimer = 0;
let grokAttempt = "";
let agentScreen = { mode: "list", agentId: "" };
let skillScreen = { mode: "list", skillId: "" };

document.querySelector("#open-terms").addEventListener("click", openTerms);
termsBody.addEventListener("scroll", syncTerms);
terms.addEventListener("close", () => {
  if (terms.returnValue === "agree") agree.checked = true;
  syncLogin();
});
password.addEventListener("input", syncLogin);
agree.addEventListener("change", syncLogin);
loginForm.addEventListener("submit", onLogin);
logout.addEventListener("click", () => {
  stopGrok();
  token = "";
  sessionStorage.removeItem(TOKEN_KEY);
  showLogin("");
});
window.addEventListener("hashchange", () => {
  if (token && !app.hidden) openPanel();
});

syncLogin();

function syncLogin() {
  loginSubmit.disabled = !password.value || !agree.checked;
}

function showLogin(message) {
  const focusPassword = login.hidden;
  boot.hidden = true;
  app.hidden = true;
  login.hidden = false;
  if (focusPassword) password.focus();
  if (message) {
    loginError.hidden = false;
    loginError.textContent = message;
  } else {
    loginError.hidden = true;
    loginError.textContent = "";
  }
  syncLogin();
}

function showApp() {
  boot.hidden = true;
  login.hidden = true;
  app.hidden = false;
}

async function start() {
  const health = await probe("/health");
  if (!health.ok) {
    loginHealth.hidden = false;
    loginHealth.textContent = health.status === 0
      ? "Сервер не ответил на /health. Вход можно повторить, когда API поднимется."
      : "Проверка /health вернула ошибку. Вход можно повторить.";
  } else {
    loginHealth.hidden = false;
    loginHealth.textContent = health.body && health.body.version
      ? "Сервер " + health.body.version
      : "Сервер ответил.";
  }
  if (!token) {
    showLogin("");
    return;
  }
  const probeSession = await api("/api/v1/connections");
  if (!probeSession.ok) {
    token = "";
    sessionStorage.removeItem(TOKEN_KEY);
    showLogin(probeSession.status === 401 ? "" : probeSession.error);
    return;
  }
  await openPanel();
}

async function onLogin(event) {
  event.preventDefault();
  if (!agree.checked) {
    showLogin("Сначала прочитайте и примите условия использования.");
    return;
  }
  loginSubmit.disabled = true;
  loginSubmit.textContent = "Вход…";
  const result = await probe("/api/v1/session", {
    method: "POST",
    body: JSON.stringify({ username: username.value, password: password.value }),
  });
  loginSubmit.textContent = "Войти";
  syncLogin();
  if (!result.ok) {
    showLogin(result.status === 401 ? "Неверное имя или пароль." : result.error);
    return;
  }
  token = result.body.token || "";
  sessionStorage.setItem(TOKEN_KEY, token);
  password.value = "";
  await openPanel();
}

function openTerms() {
  termsAgree.disabled = true;
  termsStatus.textContent = "Прокрутите условия до конца";
  terms.showModal();
  termsBody.scrollTop = 0;
  requestAnimationFrame(syncTerms);
}

function syncTerms() {
  const atEnd = termsBody.scrollTop + termsBody.clientHeight >= termsBody.scrollHeight - 8;
  termsAgree.disabled = !atEnd;
  termsStatus.textContent = atEnd ? "Условия прочитаны" : "Прокрутите условия до конца";
}

function currentRoute() {
  const path = location.pathname.replace(/\/$/, "") || "/";
  const routes = {
    "/": "dashboard",
    "/dashboard": "dashboard",
    "/chat": "chat",
    "/system/llm": "llm",
    "/system/agents": "agents",
    "/system/skills": "skills",
    "/system/tools": "tools",
    "/system/mcp": "mcp",
    "/function/tasks": "tasks",
    "/function/findings": "findings",
    "/system/logs": "logs",
    "/system/settings": "settings",
  };
  if (routes[path]) return routes[path];
  const hash = (location.hash || "").replace(/^#/, "");
  if (routes["/" + hash] && hash !== "") return hash === "system" ? "llm" : hash;
  if (hash === "agents" || hash === "skills" || hash === "tools" || hash === "mcp" || hash === "llm") return hash;
  return "dashboard";
}

function markNav() {
  const route = currentRoute();
  for (const link of document.querySelectorAll("[data-route]")) {
    const on = link.dataset.route === route;
    link.classList.toggle("nav-current", on);
    if (on) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

async function openPanel() {
  showApp();
  markNav();
  stopGrok();
  if (typeof stopOverview === "function") stopOverview();
  if (typeof stopOperate === "function") stopOperate();
  if (typeof closeSheet === "function") closeSheet();
  if (typeof loadWho === "function") loadWho();
  if (currentRoute() !== "agents") agentScreen.mode = "list";
  if (currentRoute() !== "skills") skillScreen.mode = "list";
  const route = currentRoute();
  workspace.classList.toggle("chat-mode", route === "chat");
  if (route === "dashboard" && typeof renderDashboard === "function") return renderDashboard();
  if (route === "chat" && typeof renderChat === "function") return renderChat();
  if (route === "tasks" && typeof renderTasks === "function") return renderTasks();
  if (route === "findings" && typeof renderFindings === "function") return renderFindings();
  if (route === "logs" && typeof renderLogs === "function") return renderLogs();
  if (route === "settings" && typeof renderSettings === "function") return renderSettings();
  if (route === "llm" && window.__llmConnections) return renderLlm();
  if (typeof renderSystem === "function") return renderSystem(route);
  return renderLlm();
}

async function renderLlm() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка подключений…"]));
  const [connections, models, orch] = await Promise.all([
    api("/api/v1/connections"),
    api("/api/v1/models"),
    api("/api/v1/orchestrator"),
  ]);
  if (currentRoute() !== "llm") return;
  if (connections.status === 401 || models.status === 401) return;
  if (!connections.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [connections.error]));
    return;
  }
  renderPanel(connections.body, models.ok ? models.body : null, models.ok ? "" : models.error, orch.ok ? orch.body : null);
}

function renderPanel(catalog, modelsView, modelsError, orchestrator) {
  stopGrok();
  const providers = catalog.providers || [];
  const connections = catalog.connections || [];
  const dialogue = (modelsView && modelsView.dialogue) || {};
  const page = el("div", { class: "stack" }, [
    el("header", {}, [
      el("h1", {}, ["Подключение LLM"]),
      el("p", { class: "lede" }, [
        "Ключ и подписка — разные входы. Секрет сохраняется на сервере и в панель не возвращается. Модели агентов этот экран не меняет.",
      ]),
    ]),
    dialogueCard(dialogue, modelsView, modelsError),
    orchestratorCard(orchestrator || { prompt: "", task_prompt: "", connection_ids: [], model_connection_id: "" }, catalog),
    el("section", { class: "card stack" }, [
      el("h2", {}, ["Сохранённые подключения"]),
      connections.length
        ? el("div", { class: "stack", id: "saved" }, connections.map((row) => connectionCard(row, providers)))
        : el("p", { class: "meta" }, ["Пока пусто. Новое подключение сохраняется ниже."]),
    ]),
    connectForm(providers),
  ]);
  workspace.replaceChildren(page);
  const select = page.querySelector("#provider");
  select.addEventListener("change", () => fillProvider(providers, select.value));
  fillProvider(providers, select.value);
  page.querySelector("#connect-form").addEventListener("submit", (event) => saveConnection(event, providers));
  page.querySelector("#check-new").addEventListener("click", () => checkDraft(providers));
  page.querySelector("#grok-start").addEventListener("click", () => startGrok(providers));
  page.querySelector("#grok-cancel").addEventListener("click", cancelGrok);
}

function dialogueCard(dialogue, modelsView, modelsError) {
  const ready = Boolean(dialogue.provider && dialogue.model);
  const last = modelsView && modelsView.last_check;
  const agents = (modelsView && modelsView.agents) || [];
  const bits = [
    el("div", { class: "row" }, [
      el("div", {}, [
        el("h2", {}, ["Диалог"]),
        el("p", { class: "meta" }, [
          ready
            ? (dialogue.provider + " · " + dialogue.model + (dialogue.fallback_model ? " · запасная " + dialogue.fallback_model : ""))
            : "Диалоговая модель не задана. Ответ не выдумывается.",
        ]),
        el("div", { class: "badges" }, [
          el("span", { class: dialogue.key_set ? "badge ok" : "badge warn" }, [dialogue.key_set ? "Секрет на сервере" : "Секрет не задан"]),
          dialogue.plan_usage ? el("span", { class: "badge on" }, ["Подписка"]) : "",
        ]),
      ]),
      el("button", { class: "primary", type: "button", id: "check-dialogue", disabled: !ready, onclick: checkDialogue }, ["Проверить"]),
    ]),
  ];
  if (last) {
    bits.push(el("p", { class: last.ok ? "check ok" : "check bad" }, [
      "Последняя проверка: " + (last.ok ? "pong" : "ошибка") + (last.detail ? " · " + last.detail : ""),
    ]));
  }
  if (modelsView && modelsView.agents_unchanged_note) {
    const note = modelsView.agents_unchanged_note === "Saving the dialogue model does not change agent models."
      ? "Сохранение модели диалога не меняет модели агентов."
      : modelsView.agents_unchanged_note;
    bits.push(el("p", { class: "meta" }, [note]));
  }
  if (modelsError) bits.push(el("p", { class: "error" }, [modelsError]));
  if (agents.length) {
    bits.push(el("p", { class: "meta" }, [
      "Агенты: " + agents.map((agent) => agent.name + " → " + (agent.model || "—")).join(", "),
    ]));
  }
  bits.push(el("p", { class: "check", id: "dialogue-check" }));
  return el("section", { class: "card stack" }, bits);
}

function orchestratorCard(settings, catalog) {
  const connections = (catalog && catalog.connections) || [];
  const allowed = new Set(settings.connection_ids || []);
  const options = [["", "Не выбрана"]].concat(
    connections.map((row) => [row.id, row.provider + " · " + row.model]),
  );
  const form = el("form", { class: "card stack", id: "orch-form" }, [
    el("h2", {}, ["Оркестратор"]),
    el("p", { class: "meta" }, [
      "Текст оркестратора дописывается перед контрактом назначения. Текст карточки задачи уходит воркеру целиком, оркестратор добавляет цель после него. Воркер получает модель только из отмеченных подключений.",
    ]),
    field("Промпт оркестратора", el("textarea", { id: "orch-prompt" }, [settings.prompt || ""])),
    field("Текст карточки задачи", el("textarea", { id: "orch-task" }, [settings.task_prompt || ""])),
    connections.length
      ? checkGroup(
          "Модели для воркеров",
          connections.map((row) => [row.id, row.provider + " · " + row.model]),
          allowed,
          "orch-conn",
        )
      : el("p", { class: "meta" }, ["Сначала сохраните подключение ниже."]),
    field("Модель оркестратора", selectOf("orch-model", options, settings.model_connection_id || "")),
    el("p", { id: "orch-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить оркестратор"]),
    ]),
  ]);
  form.addEventListener("submit", (event) => saveOrchestrator(event));
  return form;
}

async function saveOrchestrator(event) {
  event.preventDefault();
  const status = document.querySelector("#orch-status");
  const ids = checked("orch-conn");
  const modelId = valueOf("#orch-model");
  if (modelId && !ids.includes(modelId)) ids.push(modelId);
  const result = await api("/api/v1/orchestrator", {
    method: "PUT",
    body: JSON.stringify({
      prompt: rawValue("#orch-prompt"),
      task_prompt: rawValue("#orch-task"),
      connection_ids: ids,
      model_connection_id: modelId,
    }),
  });
  setStatus(status, result.ok ? "Сохранено." : result.error, result.ok);
}

function connectionCard(row, providers) {
  const spec = providers.find((item) => item.id === row.provider);
  const label = spec ? spec.label : row.provider;
  const actions = [];
  if (!row.selected) {
    actions.push(el("button", { class: "primary", type: "button", onclick: () => useConnection(row.id) }, ["Для диалога"]));
  }
  if (row.ready && row.base_url) {
    actions.push(el("button", { class: "ghost", type: "button", onclick: () => showModels(row.id) }, ["Модели"]));
  }
  actions.push(el("button", { class: "danger", type: "button", onclick: () => removeConnection(row.id) }, ["Удалить"]));
  return el("article", { class: "card", id: "connection-" + row.id }, [
    el("div", { class: "row" }, [
      el("div", {}, [
        el("strong", {}, [label]),
        el("p", { class: "meta" }, [
          row.model + (row.fallback_model ? " · запасная " + row.fallback_model : "") + (row.base_url ? " · " + row.base_url : ""),
        ]),
        el("div", { class: "badges" }, [
          el("span", { class: "badge" }, [authLabel(row.auth || (spec && spec.auth))]),
          el("span", { class: row.ready ? "badge ok" : "badge warn" }, [row.ready ? "Готово" : "Нет секрета"]),
          row.selected ? el("span", { class: "badge on" }, ["Диалог"]) : "",
        ]),
      ]),
      el("div", { class: "actions" }, actions),
    ]),
    el("div", { id: "models-" + row.id }),
  ]);
}

function connectForm(providers) {
  const groups = [
    ["subscription", "Подписка"],
    ["account", "Счёт аккаунта"],
    ["api", "Ключ API"],
  ];
  const select = el("select", { id: "provider", name: "provider" });
  for (const [auth, title] of groups) {
    const group = el("optgroup", { label: title });
    for (const item of providers.filter((provider) => provider.auth === auth)) {
      group.append(el("option", { value: item.id }, [item.label]));
    }
    if (group.children.length) select.append(group);
  }
  return el("section", { class: "card" }, [
    el("h2", {}, ["Новое подключение"]),
    el("form", { id: "connect-form", class: "stack" }, [
      el("label", { class: "field" }, [el("span", {}, ["Провайдер"]), select]),
      el("p", { class: "meta", id: "provider-note" }),
      el("div", { id: "provider-extra" }),
      el("div", { class: "split" }, [
        el("label", { class: "field" }, [
          el("span", {}, ["Модель"]),
          el("input", { id: "model", name: "model", autocomplete: "off", placeholder: "Идентификатор модели" }),
        ]),
        el("label", { class: "field" }, [
          el("span", {}, ["Запасная модель"]),
          el("input", { id: "fallback", name: "fallback", autocomplete: "off", placeholder: "Необязательно" }),
        ]),
      ]),
      el("label", { class: "field", id: "base-field" }, [
        el("span", {}, ["Базовый URL"]),
        el("input", { id: "base-url", name: "base_url", autocomplete: "off" }),
      ]),
      el("label", { class: "field", id: "key-field" }, [
        el("span", {}, ["Ключ API"]),
        el("input", { id: "api-key", name: "api_key", type: "password", autocomplete: "new-password" }),
      ]),
      el("label", { class: "agree" }, [
        el("input", { id: "use-dialogue", type: "checkbox", checked: "checked" }),
        el("span", {}, ["Использовать для диалога. Карточки агентов останутся прежними."]),
      ]),
      el("div", { id: "grok-box", hidden: true, class: "stack" }, [
        el("p", { class: "meta" }, ["Вход Grok или X открывает код на auth.x.ai. Токен в панель не попадает."]),
        el("p", { id: "grok-code", class: "meta" }),
        el("div", { class: "actions" }, [
          el("button", { id: "grok-start", class: "primary", type: "button" }, ["Получить код"]),
          el("button", { id: "grok-cancel", class: "ghost", type: "button" }, ["Отменить вход"]),
        ]),
      ]),
      el("p", { id: "form-status", class: "check" }),
      el("div", { class: "actions" }, [
        el("button", { id: "check-new", class: "ghost", type: "button" }, ["Проверить"]),
        el("button", { id: "save-new", class: "primary", type: "submit" }, ["Сохранить"]),
      ]),
    ]),
  ]);
}

function fillProvider(providers, id) {
  const spec = providers.find((item) => item.id === id);
  const note = document.querySelector("#provider-note");
  const extra = document.querySelector("#provider-extra");
  const baseField = document.querySelector("#base-field");
  const base = document.querySelector("#base-url");
  const keyField = document.querySelector("#key-field");
  const grokBox = document.querySelector("#grok-box");
  const save = document.querySelector("#save-new");
  const check = document.querySelector("#check-new");
  if (!spec) return;
  note.textContent = spec.note || "";
  extra.replaceChildren();
  const flexible = spec.id === "custom" || spec.id === "ollama";
  const subscriptionOnly = spec.sign_in === "chatgpt" || spec.sign_in === "grok";
  const chatgpt = spec.sign_in === "chatgpt";
  baseField.hidden = chatgpt || (!flexible && !spec.default_base_url);
  base.readOnly = !flexible;
  base.value = chatgpt ? "" : (spec.default_base_url || "");
  document.querySelector("#model").closest(".split").hidden = chatgpt;
  document.querySelector("#use-dialogue").closest(".agree").hidden = chatgpt;
  keyField.hidden = subscriptionOnly;
  keyField.querySelector("span").textContent = spec.key_required ? "Ключ API" : "Ключ API, если он есть";
  if (subscriptionOnly) document.querySelector("#api-key").value = "";
  grokBox.hidden = spec.sign_in !== "grok";
  save.hidden = subscriptionOnly;
  check.hidden = subscriptionOnly;
  if (spec.sign_in === "chatgpt") {
    extra.append(el("p", { class: "meta" }, [
      "Вход в подписку ChatGPT выполняется на этой машине командой /model в aifarm. Возврат кода идёт на 127.0.0.1, панель его не принимает. Ключ платформы OpenAI — отдельный провайдер.",
    ]));
  } else if (spec.sign_in === "openrouter" || spec.sign_in === "poe") {
    extra.append(el("p", { class: "meta" }, [
      "Браузерный вход этого провайдера тоже остаётся в aifarm: сервер принимает возврат только на 127.0.0.1. Здесь можно вставить ключ того же аккаунта.",
    ]));
  }
}

function draftBody(providers) {
  const spec = providers.find((item) => item.id === document.querySelector("#provider").value);
  return {
    spec,
    body: {
      provider: spec ? spec.id : "",
      model: document.querySelector("#model").value.trim(),
      fallback_model: document.querySelector("#fallback").value.trim(),
      base_url: document.querySelector("#base-url").value.trim(),
      api_key: document.querySelector("#api-key").value,
      use_for_dialogue: document.querySelector("#use-dialogue").checked,
    },
  };
}

async function checkDraft(providers) {
  const { spec, body } = draftBody(providers);
  const status = document.querySelector("#form-status");
  if (!spec || spec.sign_in === "chatgpt" || spec.sign_in === "grok") return;
  if (!body.model) {
    setStatus(status, "Укажите модель. Проверка не отправлялась.", false);
    return;
  }
  setStatus(status, "Один короткий запрос к провайдеру…", true);
  const result = await api("/api/v1/models/check", { method: "POST", body: JSON.stringify(body) });
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  const text = result.body.ok ? "Ответ содержит pong." : (result.body.error || result.body.text || "Ответ без pong.");
  setStatus(status, text + " · " + (result.body.elapsed_ms || 0) + " мс. Подключение ещё не сохранено.", result.body.ok);
}

async function saveConnection(event, providers) {
  event.preventDefault();
  const { spec, body } = draftBody(providers);
  const status = document.querySelector("#form-status");
  if (!spec || spec.sign_in === "chatgpt") return;
  if (spec.sign_in === "grok") {
    setStatus(status, "Сначала получите код и подтвердите вход.", false);
    return;
  }
  if (!body.model) {
    setStatus(status, "Укажите модель.", false);
    return;
  }
  if (spec.key_required && !body.api_key) {
    setStatus(status, "Ключ не введён. Ничего не сохранено.", false);
    return;
  }
  const result = await api("/api/v1/connections", { method: "POST", body: JSON.stringify(body) });
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  await openPanel();
}

async function startGrok() {
  stopGrok();
  const status = document.querySelector("#form-status");
  const code = document.querySelector("#grok-code");
  setStatus(status, "Запрос кода…", true);
  const started = await api("/api/v1/connections/sign-in", {
    method: "POST",
    body: JSON.stringify({ provider: "grok", action: "start" }),
  });
  if (!started.ok) {
    setStatus(status, started.error, false);
    return;
  }
  grokAttempt = started.body.attempt_id || "";
  const attempt = grokAttempt;
  const href = String(started.body.verification_uri || "");
  const safeHref = href.startsWith("https://") || href.startsWith("http://") ? href : "";
  code.replaceChildren(
    "Код: ",
    el("strong", {}, [started.body.user_code || ""]),
    " · ",
    safeHref
      ? el("a", { href: safeHref, target: "_blank", rel: "noreferrer" }, [safeHref])
      : "Ссылка не пришла",
  );
  setStatus(status, "Откройте ссылку и подтвердите код. Панель опрашивает сервер.", true);
  const interval = Math.max(1, Number(started.body.interval) || 5);
  const deadline = Date.now() + (Number(started.body.expires_in) || 600) * 1000;
  const poll = async () => {
    if (grokAttempt !== attempt) return;
    if (Date.now() > deadline) {
      await cancelGrok();
      setStatus(document.querySelector("#form-status"), "Время входа истекло. Ничего не сохранено.", false);
      return;
    }
    const result = await api("/api/v1/connections/sign-in", {
      method: "POST",
      body: JSON.stringify({ provider: "grok", action: "poll", attempt_id: attempt }),
    });
    if (grokAttempt !== attempt) return;
    if (!result.ok) {
      stopGrok();
      setStatus(document.querySelector("#form-status"), result.error, false);
      return;
    }
    if (result.body.status === "authorized") {
      await finishGrok(attempt);
      return;
    }
    const next = Math.max(1, Number(result.body.interval) || interval);
    if (grokAttempt !== attempt) return;
    grokTimer = window.setTimeout(poll, next * 1000);
  };
  grokTimer = window.setTimeout(poll, interval * 1000);
}

async function finishGrok(attemptId) {
  stopGrok();
  const model = document.querySelector("#model").value.trim();
  const status = document.querySelector("#form-status");
  if (!model) {
    await api("/api/v1/connections/sign-in", {
      method: "POST",
      body: JSON.stringify({ provider: "grok", action: "cancel", attempt_id: attemptId }),
    });
    setStatus(status, "Модель не указана. Вход отменён, ничего не сохранено.", false);
    return;
  }
  const saved = await api("/api/v1/connections/sign-in", {
    method: "POST",
    body: JSON.stringify({
      provider: "grok",
      action: "finish",
      attempt_id: attemptId,
      model,
      use_for_dialogue: document.querySelector("#use-dialogue").checked,
    }),
  });
  if (!saved.ok) {
    setStatus(status, saved.error, false);
    return;
  }
  await openPanel();
}

async function cancelGrok() {
  const attempt = grokAttempt;
  stopGrok();
  if (!attempt) return;
  await api("/api/v1/connections/sign-in", {
    method: "POST",
    body: JSON.stringify({ provider: "grok", action: "cancel", attempt_id: attempt }),
  });
  const status = document.querySelector("#form-status");
  if (status) setStatus(status, "Вход отменён.", false);
}

function stopGrok() {
  if (grokTimer) window.clearTimeout(grokTimer);
  grokTimer = 0;
  grokAttempt = "";
}

async function useConnection(id) {
  const result = await api("/api/v1/connections/" + encodeURIComponent(id) + "/use", { method: "POST" });
  if (!result.ok) {
    window.alert(result.error);
    return;
  }
  await openPanel();
}

async function removeConnection(id) {
  if (!window.confirm("Удалить подключение? Секрет будет стёрт.")) return;
  const result = await api("/api/v1/connections/" + encodeURIComponent(id), { method: "DELETE" });
  if (!result.ok) {
    window.alert(result.error);
    return;
  }
  await openPanel();
}

async function showModels(id) {
  const slot = document.querySelector("#models-" + id);
  if (!slot) return;
  slot.textContent = "Запрос списка…";
  const result = await api("/api/v1/connections/" + encodeURIComponent(id) + "/models");
  if (!result.ok) {
    slot.textContent = result.error;
    return;
  }
  const names = result.body.models || [];
  if (!names.length) {
    slot.textContent = "Провайдер вернул пустой список.";
    return;
  }
  const list = el("ul", { class: "models" });
  for (const name of names) {
    const item = el("li", {}, [
      name + " ",
      el("button", { class: "link", type: "button", onclick: () => { document.querySelector("#model").value = name; } }, ["в поле модели"]),
    ]);
    list.append(item);
  }
  slot.replaceChildren(list);
}

async function checkDialogue() {
  const slot = document.querySelector("#dialogue-check");
  setStatus(slot, "Один короткий запрос к текущей диалоговой модели…", true);
  const result = await api("/api/v1/models/check", { method: "POST", body: "{}" });
  if (!result.ok) {
    setStatus(slot, result.error, false);
    return;
  }
  const text = result.body.ok ? "Ответ содержит pong." : (result.body.error || result.body.text || "Ответ без pong.");
  setStatus(slot, text + " · " + (result.body.elapsed_ms || 0) + " мс", Boolean(result.body.ok));
}

function setStatus(node, text, ok) {
  if (!node) return;
  node.textContent = text;
  node.className = "check " + (ok ? "ok" : "bad");
}

function authLabel(auth) {
  if (auth === "subscription") return "Подписка";
  if (auth === "account") return "Счёт";
  return "Ключ API";
}

async function api(path, options) {
  const headers = { Authorization: "Bearer " + token };
  if (options && options.body) headers["Content-Type"] = "application/json";
  const result = await probe(path, { ...(options || {}), headers });
  if (result.status === 401 && path !== "/api/v1/session") {
    token = "";
    sessionStorage.removeItem(TOKEN_KEY);
    showLogin("Сессия недействительна. Войдите снова.");
  }
  return result;
}

async function probe(path, options) {
  const init = { ...(options || {}) };
  if (init.body) {
    const headers = { ...(init.headers || {}) };
    if (!headers["Content-Type"] && !headers["content-type"]) headers["Content-Type"] = "application/json";
    init.headers = headers;
  }
  try {
    const response = await fetch(path, init);
    const body = await response.json().catch(() => ({}));
    return { ok: response.ok, status: response.status, body, error: detailOf(body, response.status) };
  } catch (error) {
    return { ok: false, status: 0, body: null, error: "Нет связи с сервером." };
  }
}

function detailOf(body, status) {
  if (body && typeof body.detail === "string") return body.detail;
  if (body && Array.isArray(body.detail)) {
    return body.detail.map((item) => item.msg || "Поле отклонено").join("; ");
  }
  if (status === 0) return "Нет связи с сервером.";
  return "Запрос отклонён (" + status + ").";
}

const TASK_TYPES = [
  ["research_service", "Разбор сервиса"],
  ["prepare_patch", "Правка в worktree"],
  ["validate_patch", "Проверка тестами"],
];
const PERMISSIONS = [
  ["workspace:read", "Чтение дерева"],
  ["workspace:write", "Запись в worktree"],
  ["workspace:test", "Запуск тестов сервиса"],
];
const AUTONOMY = [
  ["advisory", "Совет: без записи"],
  ["assisted", "Помощь"],
  ["supervised", "Под наблюдением"],
];
const COMMANDS = [
  ["enable", "Включить"],
  ["pause", "Пауза"],
  ["resume", "Продолжить"],
  ["disable", "Остановить"],
];
const STATE_LABELS = {
  DISABLED: "выключен",
  STARTING: "запускается",
  IDLE: "ждёт",
  RUNNING: "работает",
  PAUSING: "встаёт на паузу",
  PAUSED: "на паузе",
  DRAINING: "завершает задачу",
  STOPPING: "останавливается",
  ERROR: "ошибка",
  OFFLINE: "не на связи",
};

function stateLabel(value) {
  return STATE_LABELS[value] || value || "—";
}

async function renderAgents() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка агентов…"]));
  const [agents, tools, orch, connections] = await Promise.all([
    api("/api/v1/agents"),
    api("/api/v1/tools"),
    api("/api/v1/orchestrator"),
    api("/api/v1/connections"),
  ]);
  if (currentRoute() !== "agents") return;
  if (!agents.ok || !tools.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [agents.ok ? tools.error : agents.error]));
    return;
  }
  window.__orch = orch.ok ? orch.body : { connection_ids: [], agent_connections: {} };
  window.__orchConnections = connections.ok ? connections.body : { connections: [] };
  const catalog = Array.isArray(tools.body) ? tools.body : [];
  const rows = agents.body || [];
  if (agentScreen.mode === "create") {
    drawAgentForm(null, catalog);
    return;
  }
  if (agentScreen.mode === "edit") {
    const fresh = rows.find((item) => item.id === agentScreen.agentId);
    if (!fresh) agentScreen.mode = "list";
    else {
      drawAgentForm(fresh, catalog);
      return;
    }
  }
  drawAgentList(rows);
}

function drawAgentList(rows) {
  const cards = rows.map((agent) => el("button", {
    class: "card-button",
    type: "button",
    onclick: () => {
      agentScreen = { mode: "edit", agentId: agent.id };
      renderAgents();
    },
  }, [
    el("strong", {}, [agent.name]),
    el("p", { class: "meta" }, [agent.type_key + " · " + (agent.model || "модель не задана")]),
    el("p", { class: "meta" }, [agent.description || "Без описания"]),
    el("div", { class: "badges" }, [
      el("span", { class: "badge" }, [stateLabel(agent.desired_state) + " → " + stateLabel(agent.actual_state)]),
      el("span", { class: "badge" }, ["Инструменты: " + (agent.tools || []).length]),
      agent.is_template ? el("span", { class: "badge on" }, ["Шаблон"]) : "",
    ]),
  ]));
  workspace.replaceChildren(el("div", { class: "stack" }, [
    el("header", { class: "row" }, [
      el("div", {}, [
        el("h1", {}, ["Агенты"]),
        el("p", { class: "lede" }, ["Модель, промпт и доступ к инструментам рабочего дерева. Имя и тип после создания не меняются."]),
      ]),
      el("button", {
        class: "primary",
        type: "button",
        onclick: () => {
          agentScreen = { mode: "create", agentId: "" };
          renderAgents();
        },
      }, ["Новый агент"]),
    ]),
    rows.length ? el("div", { class: "agent-grid" }, cards) : el("p", { class: "meta" }, ["Агентов пока нет."]),
  ]));
}

function drawAgentForm(agent, catalog) {
  const creating = !agent;
  const selectedTools = new Set(agent ? agent.tools || [] : []);
  const selectedPerms = new Set(agent ? agent.permissions || [] : ["workspace:read"]);
  const selectedTypes = new Set(agent ? agent.accepted_task_types || [] : []);
  const page = el("form", { class: "stack", id: "agent-form" }, [
    el("header", { class: "row" }, [
      el("div", {}, [
        el("h1", {}, [creating ? "Новый агент" : agent.name]),
        el("p", { class: "lede" }, [creating ? "Агент создаётся выключенным." : agent.type_key]),
      ]),
      el("button", { class: "ghost", type: "button", id: "agent-back" }, ["К списку"]),
    ]),
    creating ? el("div", { class: "split" }, [
      field("Имя", el("input", { id: "agent-name", required: true, autocomplete: "off" })),
      field("Тип", el("input", { id: "agent-type", required: true, autocomplete: "off", placeholder: "review_notes" })),
    ]) : "",
    field("Описание", el("input", { id: "agent-description", value: agent ? agent.description : "" })),
    el("div", { class: "split" }, [
      field("Модель", agentModelSelect("agent-model", agent)),
      field("Запасная модель", el("input", { id: "agent-fallback", value: agent && agent.fallback_model ? agent.fallback_model : "" })),
    ]),
    field("Системный промпт", el("textarea", { id: "agent-prompt" }, [agent ? agent.system_prompt : ""])),
    el("div", { class: "split" }, [
      checkGroup("Инструменты", catalog.map((item) => [item.key, item.key + " — " + item.description]), selectedTools, "tool"),
      checkGroup("Разрешения", PERMISSIONS, selectedPerms, "perm"),
    ]),
    checkGroup("Типы задач", TASK_TYPES, selectedTypes, "task"),
    el("div", { class: "split" }, [
      field("Лимит токенов", el("input", { id: "agent-tokens", type: "number", min: "1", value: String(agent ? agent.token_limit : 4000) })),
      field("Потолок одного вызова", el("input", { id: "agent-cap", type: "number", min: "1", value: String(agent ? agent.per_call_token_cap : 1024) })),
      field("Таймаут, секунды", el("input", { id: "agent-timeout", type: "number", min: "1", value: String(agent ? agent.timeout_seconds : 60) })),
      field("Шагов не больше", el("input", { id: "agent-steps", type: "number", min: "1", value: String(agent ? agent.max_iterations : 4) })),
    ]),
    field("Автономность", selectOf("agent-autonomy", AUTONOMY, agent ? agent.autonomy : "assisted")),
    el("p", { id: "agent-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить"]),
      creating ? "" : el("button", { class: "ghost", type: "button", id: "agent-clone" }, ["Клонировать"]),
      creating ? "" : el("button", { class: "danger", type: "button", id: "agent-delete" }, ["Удалить"]),
    ]),
    creating ? "" : el("div", { class: "actions" }, COMMANDS.map(([command, label]) =>
      el("button", { class: "ghost", type: "button", onclick: () => sendCommand(agent.id, command) }, [label])
    )),
  ]);
  workspace.replaceChildren(page);
  page.querySelector("#agent-back").addEventListener("click", () => {
    agentScreen = { mode: "list", agentId: "" };
    renderAgents();
  });
  page.addEventListener("submit", (event) => saveAgent(event, agent, catalog));
  const clone = page.querySelector("#agent-clone");
  if (clone) clone.addEventListener("click", () => cloneAgent(agent));
  const remove = page.querySelector("#agent-delete");
  if (remove) remove.addEventListener("click", () => deleteAgent(agent));
}

async function saveAgent(event, agent, catalog) {
  event.preventDefault();
  const status = document.querySelector("#agent-status");
  const allowed = new Set((catalog || []).map((item) => item.key));
  const tools = checked("tool").filter((name) => allowed.has(name));
  const body = {
    description: valueOf("#agent-description"),
    connection_id: valueOf("#agent-model"),
    model: valueOf("#agent-model") ? undefined : "unconfigured",
    fallback_model: valueOf("#agent-fallback"),
    system_prompt: rawValue("#agent-prompt"),
    tools,
    permissions: checked("perm"),
    accepted_task_types: checked("task"),
    token_limit: numberOf("#agent-tokens"),
    per_call_token_cap: numberOf("#agent-cap"),
    timeout_seconds: numberOf("#agent-timeout"),
    max_iterations: numberOf("#agent-steps"),
    autonomy: valueOf("#agent-autonomy"),
  };
  if ([body.token_limit, body.per_call_token_cap, body.timeout_seconds, body.max_iterations].some((item) => !Number.isInteger(item) || item < 1)) {
    setStatus(status, "Лимиты должны быть целыми числами больше нуля.", false);
    return;
  }
  let result;
  if (!agent) {
    const name = valueOf("#agent-name");
    const typeKey = valueOf("#agent-type");
    if (!/^[a-z][a-z0-9_]{0,40}$/.test(typeKey)) {
      setStatus(status, "Тип — латиница в нижнем регистре, цифры и подчёркивание.", false);
      return;
    }
    if (!name) {
      setStatus(status, "Укажите имя.", false);
      return;
    }
    result = await api("/api/v1/agents", {
      method: "POST",
      body: JSON.stringify({ ...body, name, type_key: typeKey, fallback_model: body.fallback_model || null }),
    });
  } else {
    result = await api("/api/v1/agents/" + encodeURIComponent(agent.id), {
      method: "PATCH",
      body: JSON.stringify(body),
    });
  }
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  agentScreen = { mode: "edit", agentId: result.body.id };
  await renderAgents();
  const saved = document.querySelector("#agent-status");
  setStatus(saved, "Сохранено.", true);
}

async function sendCommand(agentId, command) {
  const status = document.querySelector("#agent-status");
  const result = await api("/api/v1/agents/" + encodeURIComponent(agentId) + "/commands", {
    method: "POST",
    body: JSON.stringify({ command }),
  });
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  agentScreen = { mode: "edit", agentId };
  await renderAgents();
  setStatus(document.querySelector("#agent-status"), "Команда «" + command + "» принята.", true);
}

async function cloneAgent(agent) {
  const name = window.prompt("Имя копии", agent.name + "-copy");
  if (!name) return;
  const result = await api("/api/v1/agents/" + encodeURIComponent(agent.id) + "/clone", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
  const status = document.querySelector("#agent-status");
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  agentScreen = { mode: "edit", agentId: result.body.id };
  await renderAgents();
}

async function deleteAgent(agent) {
  if (!window.confirm("Удалить агента «" + agent.name + "»? Задачи останутся.")) return;
  const result = await api("/api/v1/agents/" + encodeURIComponent(agent.id), { method: "DELETE" });
  if (!result.ok) {
    setStatus(document.querySelector("#agent-status"), result.error, false);
    return;
  }
  agentScreen = { mode: "list", agentId: "" };
  await renderAgents();
}

async function renderTools() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка инструментов…"]));
  const [tools, agents] = await Promise.all([api("/api/v1/tools"), api("/api/v1/agents")]);
  if (currentRoute() !== "tools") return;
  if (!tools.ok || !agents.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [tools.ok ? agents.error : tools.error]));
    return;
  }
  const catalog = tools.body || [];
  const rows = agents.body || [];
  const cards = catalog.map((tool) => el("article", { class: "card stack" }, [
    el("div", {}, [
      el("h2", {}, [tool.key]),
      el("p", { class: "meta" }, [tool.description]),
      el("p", { class: "meta" }, ["Нужно разрешение " + tool.permission]),
    ]),
    rows.length
      ? el("div", { class: "checks" }, rows.map((agent) => el("label", {}, [
          el("input", {
            type: "checkbox",
            "data-tool": tool.key,
            "data-agent": agent.id,
            checked: (agent.tools || []).includes(tool.key),
          }),
          el("span", {}, [agent.name]),
        ])))
      : el("p", { class: "meta" }, ["Сначала создайте агента."]),
  ]));
  const page = el("form", { class: "stack", id: "tools-form" }, [
    el("header", {}, [
      el("h1", {}, ["Инструменты"]),
      el("p", { class: "lede" }, ["Пять инструментов рабочего дерева. Галочка записывает имя в карточку агента. Новые команды отсюда не добавляются."]),
    ]),
    el("div", { class: "stack" }, cards),
    el("p", { id: "tools-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить привязки"]),
    ]),
  ]);
  workspace.replaceChildren(page);
  page.addEventListener("submit", (event) => saveToolBindings(event, catalog, rows));
}

async function saveToolBindings(event, catalog, agents) {
  event.preventDefault();
  const status = document.querySelector("#tools-status");
  const order = catalog.map((item) => item.key);
  const wanted = new Map(agents.map((agent) => [agent.id, new Set(agent.tools || [])]));
  for (const box of document.querySelectorAll("#tools-form input[data-tool]")) {
    const set = wanted.get(box.dataset.agent);
    if (!set) continue;
    if (box.checked) set.add(box.dataset.tool);
    else set.delete(box.dataset.tool);
  }
  const jobs = [];
  for (const agent of agents) {
    const next = order.filter((key) => wanted.get(agent.id).has(key));
    const before = order.filter((key) => (agent.tools || []).includes(key));
    if (next.join() === before.join()) continue;
    jobs.push(api("/api/v1/agents/" + encodeURIComponent(agent.id), {
      method: "PATCH",
      body: JSON.stringify({ tools: next }),
    }));
  }
  if (!jobs.length) {
    setStatus(status, "Изменений нет.", true);
    return;
  }
  const results = await Promise.all(jobs);
  const failed = results.find((item) => !item.ok);
  if (failed) {
    setStatus(status, failed.error, false);
    return;
  }
  setStatus(status, "Привязки сохранены.", true);
  await renderTools();
  setStatus(document.querySelector("#tools-status"), "Привязки сохранены.", true);
}

async function renderSkills() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка навыков…"]));
  const [skills, agents] = await Promise.all([api("/api/v1/skills"), api("/api/v1/agents")]);
  if (currentRoute() !== "skills") return;
  if (!skills.ok || !agents.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [skills.ok ? agents.error : skills.error]));
    return;
  }
  const rows = skills.body || [];
  const people = agents.body || [];
  if (skillScreen.mode === "create") {
    drawSkillForm(null, people);
    return;
  }
  if (skillScreen.mode === "edit") {
    const fresh = rows.find((item) => item.id === skillScreen.skillId);
    if (!fresh) skillScreen.mode = "list";
    else {
      drawSkillForm(fresh, people);
      return;
    }
  }
  drawSkillList(rows);
}

function drawSkillList(rows) {
  const cards = rows.map((skill) => el("button", {
    class: "card-button",
    type: "button",
    onclick: () => {
      skillScreen = { mode: "edit", skillId: skill.id };
      renderSkills();
    },
  }, [
    el("strong", {}, [skill.name]),
    el("p", { class: "meta" }, [skill.description || "Без описания"]),
    el("p", { class: "meta" }, ["Агентов: " + (skill.agent_ids || []).length]),
  ]));
  workspace.replaceChildren(el("div", { class: "stack" }, [
    el("header", { class: "row" }, [
      el("div", {}, [
        el("h1", {}, ["Навыки"]),
        el("p", { class: "lede" }, ["Текст инструкции дописывается к промпту агента. Навык не запускает скрипт и не добавляет инструмент."]),
      ]),
      el("button", {
        class: "primary",
        type: "button",
        onclick: () => {
          skillScreen = { mode: "create", skillId: "" };
          renderSkills();
        },
      }, ["Новый навык"]),
    ]),
    rows.length ? el("div", { class: "agent-grid" }, cards) : el("p", { class: "meta" }, ["Навыков пока нет."]),
  ]));
}

function drawSkillForm(skill, agents) {
  const creating = !skill;
  const bound = new Set((skill && skill.agent_ids) || []);
  const page = el("form", { class: "stack", id: "skill-form" }, [
    el("header", { class: "row" }, [
      el("div", {}, [
        el("h1", {}, [creating ? "Новый навык" : skill.name]),
        el("p", { class: "lede" }, ["Только текст. Файлы и команды сюда не входят."]),
      ]),
      el("button", { class: "ghost", type: "button", id: "skill-back" }, ["К списку"]),
    ]),
    field("Имя", el("input", { id: "skill-name", value: skill ? skill.name : "", required: true })),
    field("Описание", el("input", { id: "skill-description", value: skill ? skill.description : "" })),
    field("Текст", el("textarea", { id: "skill-body" }, [skill ? skill.body : ""])),
    agents.length
      ? checkGroup("Включить у агентов", agents.map((agent) => [agent.id, agent.name]), bound, "skill-agent")
      : el("p", { class: "meta" }, ["Агентов пока нет. Привязку можно добавить позже."]),
    el("p", { id: "skill-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить"]),
      creating ? "" : el("button", { class: "danger", type: "button", id: "skill-delete" }, ["Удалить"]),
    ]),
  ]);
  workspace.replaceChildren(page);
  page.querySelector("#skill-back").addEventListener("click", () => {
    skillScreen = { mode: "list", skillId: "" };
    renderSkills();
  });
  page.addEventListener("submit", (event) => saveSkill(event, skill));
  const remove = page.querySelector("#skill-delete");
  if (remove) remove.addEventListener("click", () => deleteSkill(skill));
}

async function saveSkill(event, skill) {
  event.preventDefault();
  const status = document.querySelector("#skill-status");
  const payload = {
    name: valueOf("#skill-name"),
    description: valueOf("#skill-description"),
    body: rawValue("#skill-body"),
  };
  if (!payload.name) {
    setStatus(status, "Укажите имя.", false);
    return;
  }
  const result = skill
    ? await api("/api/v1/skills/" + encodeURIComponent(skill.id), { method: "PATCH", body: JSON.stringify(payload) })
    : await api("/api/v1/skills", { method: "POST", body: JSON.stringify(payload) });
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  const bound = await api("/api/v1/skills/" + encodeURIComponent(result.body.id) + "/agents", {
    method: "PUT",
    body: JSON.stringify({ agent_ids: checked("skill-agent") }),
  });
  if (!bound.ok) {
    setStatus(status, bound.error, false);
    skillScreen = { mode: "edit", skillId: result.body.id };
    return;
  }
  skillScreen = { mode: "edit", skillId: result.body.id };
  await renderSkills();
  setStatus(document.querySelector("#skill-status"), "Сохранено.", true);
}

async function deleteSkill(skill) {
  if (!window.confirm("Удалить навык «" + skill.name + "»?")) return;
  const result = await api("/api/v1/skills/" + encodeURIComponent(skill.id), { method: "DELETE" });
  if (!result.ok) {
    setStatus(document.querySelector("#skill-status"), result.error, false);
    return;
  }
  skillScreen = { mode: "list", skillId: "" };
  await renderSkills();
}

function agentModelSelect(id, agent) {
  const orch = window.__orch || { connection_ids: [], agent_connections: {} };
  const catalog = window.__orchConnections || { connections: [] };
  const allowed = new Set(orch.connection_ids || []);
  const rows = (catalog.connections || []).filter((row) => allowed.has(row.id));
  const current = agent && orch.agent_connections ? (orch.agent_connections[agent.id] || "") : "";
  const options = [[
    "",
    rows.length ? "Не выбрана" : "Сначала отметьте подключения у оркестратора",
  ]];
  for (const row of rows) options.push([row.id, row.provider + " · " + row.model]);
  return selectOf(id, options, current);
}

function field(label, control) {
  return el("label", { class: "field" }, [el("span", {}, [label]), control]);
}

function selectOf(id, options, current) {
  const select = el("select", { id });
  for (const [value, label] of options) {
    const option = el("option", { value }, [label]);
    if (value === current) option.selected = true;
    select.append(option);
  }
  return select;
}

function checkGroup(title, options, selected, group) {
  return el("fieldset", { class: "card stack" }, [
    el("legend", {}, [title]),
    options.length
      ? el("div", { class: "checks" }, options.map(([value, label]) => el("label", {}, [
          el("input", { type: "checkbox", "data-group": group, value, checked: selected.has(value) }),
          el("span", {}, [label]),
        ])))
      : el("p", { class: "meta" }, ["Список пуст."]),
  ]);
}

function checked(group) {
  return [...document.querySelectorAll('input[data-group="' + group + '"]')]
    .filter((box) => box.checked)
    .map((box) => box.value);
}

function valueOf(selector) {
  const node = document.querySelector(selector);
  return node ? String(node.value || "").trim() : "";
}

function rawValue(selector) {
  const node = document.querySelector(selector);
  return node ? String(node.value || "") : "";
}

function numberOf(selector) {
  return Number(valueOf(selector));
}

function el(tag, attrs, children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "onclick") node.addEventListener("click", value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children || []) {
    if (child === "" || child == null) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
