const SYSTEM_PATHS = {
  llm: "/system/llm/",
  agents: "/system/agents/",
  skills: "/system/skills/",
  tools: "/system/tools/",
  mcp: "/system/mcp/",
};

document.querySelector("nav").addEventListener("click", (event) => {
  const link = event.target.closest("a[data-route]");
  if (!link) return;
  event.preventDefault();
  window.__llmConnections = false;
  history.pushState({}, "", link.getAttribute("href"));
  if (token) openPanel();
});
window.addEventListener("popstate", () => {
  if (token && !app.hidden) openPanel();
});

const oldHash = (location.hash || "").replace(/^#/, "");
if (SYSTEM_PATHS[oldHash] && location.pathname === "/") {
  history.replaceState({}, "", SYSTEM_PATHS[oldHash]);
}

function renderSystem(route) {
  if (route === "agents") return renderSystemAgents();
  if (route === "skills") return renderSystemSkills();
  if (route === "tools") return renderSystemTools();
  if (route === "mcp") return renderSystemMcp();
  return renderSystemLlm();
}

async function records(kind) {
  return api("/api/v1/system/records?kind=" + encodeURIComponent(kind));
}

async function saveRecord(existing, kind, name, body) {
  if (existing) {
    return api("/api/v1/system/records/" + encodeURIComponent(existing.id), {
      method: "PATCH",
      body: JSON.stringify({ name, body }),
    });
  }
  return api("/api/v1/system/records", {
    method: "POST",
    body: JSON.stringify({ kind, name, body }),
  });
}

function pageHeader(title, lede, actions) {
  return el("header", { class: "row" }, [
    el("div", {}, [el("h1", {}, [title]), el("p", { class: "lede" }, [lede])]),
    el("div", { class: "actions" }, actions || []),
  ]);
}

function tabBar(items, current, onPick) {
  return el("div", { class: "tabs", role: "tablist" }, items.map(([id, label]) =>
    el("button", {
      type: "button",
      class: "ghost",
      role: "tab",
      "aria-selected": id === current ? "true" : "false",
      onclick: () => onPick(id),
    }, [label])
  ));
}

function closeSheet() {
  document.querySelector(".sheet")?.remove();
  document.querySelector(".sheet-back")?.remove();
}

function openSheet(title, node) {
  closeSheet();
  const back = el("button", { class: "sheet-back", type: "button", onclick: closeSheet });
  const sheet = el("aside", { class: "sheet" }, [
    el("div", { class: "row" }, [
      el("h2", {}, [title]),
      el("button", { class: "ghost", type: "button", onclick: closeSheet }, ["Закрыть"]),
    ]),
    node,
  ]);
  document.body.append(back, sheet);
}

async function renderSystemLlm() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка профилей…"]));
  const [profiles, settings, orch, connections] = await Promise.all([
    records("llm_profile"),
    records("llm_setting"),
    api("/api/v1/orchestrator"),
    api("/api/v1/connections"),
  ]);
  if (currentRoute() !== "llm" || window.__llmConnections) return;
  if (!profiles.ok || !settings.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [profiles.ok ? settings.error : profiles.error]));
    return;
  }
  const pool = (settings.body || []).find((row) => row.name === "pool") || { body: { enabled: false, fallback_when_pinned_fails: true } };
  const retry = (settings.body || []).find((row) => row.name === "retry") || {
    body: { max_attempts: 2, initial_backoff_ms: 500, max_backoff_ms: 8000, retry_on: "429,500,502,503,504" },
  };
  const tab = window.__llmTab || "profiles";
  const cards = (profiles.body || []).map((profile) => el("article", { class: "card stack card-button", onclick: () => editProfile(profile) }, [
    el("div", { class: "row" }, [
      el("strong", {}, [profile.name]),
      profile.body.active ? el("span", { class: "badge on" }, ["Активный"]) : "",
    ]),
    el("p", { class: "meta" }, [(profile.body.format || "openai") + " · " + (profile.body.model || "модель не задана")]),
    el("div", { class: "badges" }, [
      el("span", { class: profile.body.key_set ? "badge ok" : "badge warn" }, [profile.body.key_set ? "Ключ сохранён" : "Ключ не задан"]),
      profile.body.excluded ? el("span", { class: "badge" }, ["Вне пула"]) : "",
      profile.body.tripped ? el("span", { class: "badge warn" }, ["Сработал предохранитель"]) : el("span", { class: "badge ok" }, ["Исправен"]),
    ]),
  ]));
  let main;
  if (tab === "retry") main = retryForm(retry);
  else main = el("div", { class: "agent-grid" }, cards.length ? cards : [el("p", { class: "meta" }, ["Профилей пока нет."])]);
  const catalog = connections.ok ? connections.body : { connections: [] };
  const orchBody = orch.ok ? orch.body : { prompt: "", task_prompt: "", connection_ids: [], model_connection_id: "" };
  workspace.replaceChildren(el("div", { class: "stack" }, [
    orchestratorCard(orchBody, catalog),
    pageHeader(
      "LLM",
      "Формат, модель и лимиты, общие для агентов. Звезда активного профиля — та карточка, которая отмечена «Активный».",
      [
        el("button", { class: "ghost", type: "button", onclick: () => editPool(pool) }, [pool.body.enabled ? "Пул · включён" : "Настройки пула"]),
        el("button", { class: "ghost", type: "button", onclick: () => { window.__llmConnections = true; renderLlm(); } }, ["Подключения фермы"]),
        el("button", { class: "primary", type: "button", onclick: () => editProfile(null) }, ["Создать"]),
      ],
    ),
    tabBar([["profiles", "Профили моделей"], ["retry", "Повторы и пауза"]], tab, (id) => {
      window.__llmTab = id;
      renderSystemLlm();
    }),
    main,
  ]));
}

function editProfile(profile) {
  const body = (profile && profile.body) || {};
  const form = el("form", { class: "stack", id: "profile-form" }, [
    field("Имя", el("input", { id: "p-name", value: profile ? profile.name : "" })),
    field("Формат", selectOf("p-format", [
      ["openai", "OpenAI-совместимый"],
      ["anthropic", "Anthropic"],
      ["ollama", "Ollama, локально"],
      ["bedrock-gateway", "Bedrock gateway"],
    ], body.format || "openai")),
    field("Модель", el("input", { id: "p-model", value: body.model || "" })),
    field("Базовый URL", el("input", { id: "p-base", value: body.base_url || "" })),
    field("Ключ API", el("input", { id: "p-key", type: "password", placeholder: body.key_set ? "Сохранён, введите новый чтобы заменить" : "" })),
    field("Прокси", el("input", { id: "p-proxy", value: body.proxy || "" })),
    el("div", { class: "split" }, [
      field("Лимит в секунду", el("input", { id: "p-rps", type: "number", value: String(body.rps || 0) })),
      field("Лимит в минуту", el("input", { id: "p-rpm", type: "number", value: String(body.rpm || 0) })),
      field("Окно контекста, тысяч токенов", el("input", { id: "p-context", type: "number", value: String(body.context_k || 128) })),
      field("Потолок ответа", el("input", { id: "p-max", type: "number", value: String(body.max_tokens || 0) })),
    ]),
    field("Переключатель размышления", selectOf("p-thinking", [["", "Не отправлять"], ["enabled", "Включён"], ["disabled", "Выключен"]], body.thinking || "")),
    field("Усилие размышления", el("input", { id: "p-effort", value: body.effort || "", placeholder: "low, medium, high" })),
    checkLine("p-stream", "Потоковый вывод", body.stream !== false),
    checkLine("p-excluded", "Исключить из пула", Boolean(body.excluded)),
    checkLine("p-active", "Сделать активным профилем", Boolean(body.active)),
    el("p", { id: "p-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "ghost", type: "button", id: "p-test" }, ["Проверить соединение"]),
      el("button", { class: "primary", type: "submit" }, [profile ? "Сохранить" : "Создать"]),
      profile ? el("button", { class: "danger", type: "button", id: "p-delete" }, ["Удалить"]) : "",
    ]),
  ]);
  openSheet(profile ? "Профиль: " + profile.name : "Новый профиль модели", form);
  form.addEventListener("submit", (event) => storeProfile(event, profile));
  form.querySelector("#p-test").addEventListener("click", () => testProfile());
  const remove = form.querySelector("#p-delete");
  if (remove) remove.addEventListener("click", () => deleteRecord(profile, renderSystemLlm));
}

function profileBodyFromForm() {
  return {
    format: valueOf("#p-format"),
    model: valueOf("#p-model"),
    base_url: valueOf("#p-base"),
    api_key: document.querySelector("#p-key").value,
    proxy: valueOf("#p-proxy"),
    rps: Number(valueOf("#p-rps") || 0),
    rpm: Number(valueOf("#p-rpm") || 0),
    context_k: Number(valueOf("#p-context") || 0),
    max_tokens: Number(valueOf("#p-max") || 0),
    thinking: valueOf("#p-thinking"),
    effort: valueOf("#p-effort"),
    stream: document.querySelector("#p-stream").checked,
    excluded: document.querySelector("#p-excluded").checked,
    active: document.querySelector("#p-active").checked,
    tripped: false,
  };
}

async function storeProfile(event, profile) {
  event.preventDefault();
  const status = document.querySelector("#p-status");
  const name = valueOf("#p-name");
  const body = profileBodyFromForm();
  if (!name || !body.model) {
    setStatus(status, "Нужны имя и модель.", false);
    return;
  }
  const result = await saveRecord(profile, "llm_profile", name, body);
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  closeSheet();
  renderSystemLlm();
}

async function testProfile() {
  const status = document.querySelector("#p-status");
  const body = profileBodyFromForm();
  setStatus(status, "Один короткий запрос…", true);
  const result = await api("/api/v1/models/check", {
    method: "POST",
    body: JSON.stringify({
      provider: body.format === "anthropic" ? "anthropic" : body.format === "ollama" ? "ollama" : "custom",
      model: body.model,
      base_url: body.base_url,
      api_key: body.api_key,
    }),
  });
  if (!result.ok) {
    setStatus(status, result.error, false);
    return;
  }
  setStatus(status, result.body.ok ? "Ответ содержит pong." : (result.body.error || "Ответ без pong."), Boolean(result.body.ok));
}

function editPool(pool) {
  const body = pool.body || {};
  const form = el("form", { class: "stack" }, [
    checkLine("pool-enabled", "Включить пул", Boolean(body.enabled)),
    checkLine("pool-fallback", "Переключаться, даже если профиль закреплён за задачей", body.fallback_when_pinned_fails !== false),
    el("p", { class: "meta" }, ["Порядок — приоритет на карточке профиля. Исключённые профили в пул не входят. «Восстановить все» снимает предохранитель."]),
    el("p", { id: "pool-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "ghost", type: "button", id: "pool-recover" }, ["Восстановить все"]),
      el("button", { class: "primary", type: "submit" }, ["Сохранить"]),
    ]),
  ]);
  openSheet("Пул LLM · переключение", form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = await saveRecord(pool.id ? pool : null, "llm_setting", "pool", {
      enabled: document.querySelector("#pool-enabled").checked,
      fallback_when_pinned_fails: document.querySelector("#pool-fallback").checked,
    });
    const status = document.querySelector("#pool-status");
    if (!result.ok) return setStatus(status, result.error, false);
    closeSheet();
    renderSystemLlm();
  });
  form.querySelector("#pool-recover").addEventListener("click", () => recoverProfiles());
}

async function recoverProfiles() {
  const listed = await records("llm_profile");
  if (!listed.ok) return;
  await Promise.all((listed.body || []).filter((row) => row.body.tripped).map((row) =>
    saveRecord(row, "llm_profile", row.name, { tripped: false })
  ));
  closeSheet();
  renderSystemLlm();
}

function retryForm(retry) {
  const body = retry.body || {};
  const form = el("form", { class: "card stack" }, [
    el("h2", {}, ["Повторы и пауза"]),
    el("p", { class: "meta" }, ["Эти числа сохраняются. Политика повторов самого вызова модели подключится вместе с архитектурой пула."]),
    el("div", { class: "split" }, [
      field("Попыток", el("input", { id: "r-attempts", type: "number", value: String(body.max_attempts ?? 2) })),
      field("Первая пауза, мс", el("input", { id: "r-initial", type: "number", value: String(body.initial_backoff_ms ?? 500) })),
      field("Потолок паузы, мс", el("input", { id: "r-max", type: "number", value: String(body.max_backoff_ms ?? 8000) })),
      field("Повторять на кодах", el("input", { id: "r-on", value: body.retry_on || "429,500,502,503,504" })),
    ]),
    el("p", { id: "retry-status", class: "check" }),
    el("button", { class: "primary", type: "submit" }, ["Сохранить"]),
  ]);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = await saveRecord(retry.id ? retry : null, "llm_setting", "retry", {
      max_attempts: Number(valueOf("#r-attempts")),
      initial_backoff_ms: Number(valueOf("#r-initial")),
      max_backoff_ms: Number(valueOf("#r-max")),
      retry_on: valueOf("#r-on"),
    });
    setStatus(document.querySelector("#retry-status"), result.ok ? "Сохранено." : result.error, result.ok);
  });
  return form;
}

async function renderSystemAgents() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка агентов…"]));
  const [agents, tools, skills, servers, orch, connections] = await Promise.all([
    api("/api/v1/agents"),
    api("/api/v1/tools"),
    api("/api/v1/skills"),
    records("mcp_server"),
    api("/api/v1/orchestrator"),
    api("/api/v1/connections"),
  ]);
  if (currentRoute() !== "agents") return;
  if (!agents.ok || !tools.ok || !skills.ok || !servers.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, ["Не удалось загрузить агентов."]));
    return;
  }
  window.__orch = orch.ok ? orch.body : { connection_ids: [], agent_connections: {} };
  window.__orchConnections = connections.ok ? connections.body : { connections: [] };
  window.__agentBundle = { agents: agents.body || [], tools: tools.body || [], skills: skills.body || [], servers: servers.body || [] };
  const cards = window.__agentBundle.agents.map((agent) => {
    const mcpCount = window.__agentBundle.servers.filter((server) => (server.body.agent_ids || []).includes(agent.id)).length;
    return el("button", { class: "card-button", type: "button", onclick: () => editAgent(agent.id) }, [
      el("strong", {}, [agent.name]),
      el("p", { class: "meta" }, [agent.type_key]),
      el("p", { class: "meta" }, [agent.description || "Промпт, конфигурация, видимые ресурсы и привязка инструментов"]),
      el("div", { class: "badges" }, [
        el("span", { class: "badge" }, [agent.is_template ? "Встроенный" : "Свой"]),
        agent.desired_state === "DISABLED" ? el("span", { class: "badge warn" }, ["Выключен"]) : el("span", { class: "badge ok" }, [agent.actual_state]),
        el("span", { class: "badge" }, ["MCP " + mcpCount]),
        el("span", { class: "badge" }, ["Инструменты " + (agent.tools || []).length]),
      ]),
    ]);
  });
  workspace.replaceChildren(el("div", { class: "stack" }, [
    pageHeader(
      "Агенты",
      "Промпты и конфигурация встроенных агентов, плюс свои агенты диалога.",
      [el("button", { class: "primary", type: "button", onclick: createAgentDialog }, ["Создать агента"])],
    ),
    el("section", { class: "card stack" }, [
      el("h2", {}, ["Список агентов"]),
      el("p", { class: "meta" }, ["Всего: " + window.__agentBundle.agents.length]),
      cards.length ? el("div", { class: "agent-grid" }, cards) : el("p", { class: "meta" }, ["Агентов нет."]),
    ]),
  ]));
}

function createAgentDialog() {
  const form = el("form", { class: "stack" }, [
    field("Ключ", el("input", { id: "new-key", placeholder: "review_notes" })),
    el("p", { class: "meta" }, ["С маленькой буквы, дальше только маленькие буквы, цифры и подчёркивание."]),
    field("Имя", el("input", { id: "new-name" })),
    field("Описание", el("input", { id: "new-desc", placeholder: "Одна строка, что делает этот агент" })),
    el("p", { id: "new-agent-status", class: "check" }),
    el("button", { class: "primary", type: "submit" }, ["Создать"]),
  ]);
  openSheet("Свой агент", form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const typeKey = valueOf("#new-key");
    const status = document.querySelector("#new-agent-status");
    if (!/^[a-z][a-z0-9_]{0,40}$/.test(typeKey)) {
      setStatus(status, "Ключ не подходит под правило.", false);
      return;
    }
    const result = await api("/api/v1/agents", {
      method: "POST",
      body: JSON.stringify({
        name: valueOf("#new-name"),
        type_key: typeKey,
        description: valueOf("#new-desc"),
        tools: [],
        permissions: ["workspace:read"],
      }),
    });
    if (!result.ok) return setStatus(status, result.error, false);
    closeSheet();
    await renderSystemAgents();
    editAgent(result.body.id);
  });
}

function editAgent(agentId) {
  const bundle = window.__agentBundle;
  const agent = bundle.agents.find((item) => item.id === agentId);
  if (!agent) return;
  const tab = window.__agentTab || "prompt";
  const tabs = tabBar([
    ["prompt", "Конфигурация и промпт"],
    ["wrapup", "Промпт завершения"],
    ["skill", "Навыки"],
    ["tools", "Инструменты"],
    ["mcp", "MCP"],
  ], tab, (id) => {
    window.__agentTab = id;
    editAgent(agentId);
  });
  let body;
  if (tab === "wrapup") body = wrapupForm(agent);
  else if (tab === "skill") body = skillVisibility(agent);
  else if (tab === "tools") body = toolVisibility(agent);
  else if (tab === "mcp") body = mcpVisibility(agent);
  else body = promptForm(agent);
  openSheet(agent.name + "  " + agent.type_key, el("div", { class: "stack" }, [tabs, body]));
}

function promptForm(agent) {
  const form = el("form", { class: "stack" }, [
    field("Модель", agentModelSelect("a-model", agent)),
    field("Запасная модель", el("input", { id: "a-fallback", value: agent.fallback_model || "" })),
    el("div", { class: "split" }, [
      field("Шагов цикла, 0 не используется", el("input", { id: "a-steps", type: "number", value: String(agent.max_iterations) })),
      field("Длительность, секунды", el("input", { id: "a-timeout", type: "number", value: String(agent.timeout_seconds) })),
      field("Лимит токенов", el("input", { id: "a-tokens", type: "number", value: String(agent.token_limit) })),
      field("Потолок одного вызова", el("input", { id: "a-cap", type: "number", value: String(agent.per_call_token_cap) })),
    ]),
    field("Автономность", selectOf("a-autonomy", [
      ["advisory", "Совет, без записи"],
      ["assisted", "Помощь"],
      ["supervised", "Под наблюдением"],
    ], agent.autonomy)),
    field("Системный промпт", el("textarea", { id: "a-prompt" }, [agent.system_prompt || ""])),
    el("p", { class: "meta" }, ["Пустой промпт означает встроенный текст агента, если он уже задан в карточке."]),
    el("p", { id: "a-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить конфигурацию"]),
      el("button", { class: "ghost", type: "button", onclick: () => sendAgentCommand(agent.id, "enable") }, ["Включить"]),
      el("button", { class: "ghost", type: "button", onclick: () => sendAgentCommand(agent.id, "pause") }, ["Пауза"]),
      el("button", { class: "ghost", type: "button", onclick: () => sendAgentCommand(agent.id, "disable") }, ["Выключить"]),
    ]),
  ]);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = await api("/api/v1/agents/" + agent.id, {
      method: "PATCH",
      body: JSON.stringify({
        connection_id: valueOf("#a-model"),
        fallback_model: valueOf("#a-fallback"),
        max_iterations: Number(valueOf("#a-steps")),
        timeout_seconds: Number(valueOf("#a-timeout")),
        token_limit: Number(valueOf("#a-tokens")),
        per_call_token_cap: Number(valueOf("#a-cap")),
        autonomy: valueOf("#a-autonomy"),
        system_prompt: rawValue("#a-prompt"),
      }),
    });
    const status = document.querySelector("#a-status");
    if (!result.ok) return setStatus(status, result.error, false);
    setStatus(status, "Сохранено. Конфигурация запуска действует со следующего задания.", true);
    await renderSystemAgents();
    editAgent(agent.id);
  });
  return form;
}

function wrapupForm(agent) {
  const extra = agent.system_prompt || "";
  const form = el("form", { class: "stack" }, [
    el("p", { class: "meta" }, ["Текст завершения хранится в промпте отдельным хвостом. Отдельный исполнитель завершения подключится с архитектурой."]),
    field("Текст завершения", el("textarea", { id: "w-body" }, [""])),
    field("Текст при таймауте задачи", el("textarea", { id: "w-timeout" }, [""])),
    el("p", { id: "w-status", class: "check" }),
    el("button", { class: "primary", type: "submit" }, ["Сохранить"]),
  ]);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const marker = "\n\n--- wrap-up ---\n";
    const base = extra.split(marker)[0];
    const wrap = rawValue("#w-body");
    const timeout = rawValue("#w-timeout");
    const prompt = wrap || timeout
      ? base + marker + wrap + "\n\n--- timeout wrap-up ---\n" + timeout
      : base;
    const result = await api("/api/v1/agents/" + agent.id, {
      method: "PATCH",
      body: JSON.stringify({ system_prompt: prompt }),
    });
    setStatus(document.querySelector("#w-status"), result.ok ? "Сохранено." : result.error, result.ok);
  });
  const parts = extra.split("\n\n--- wrap-up ---\n");
  if (parts[1]) {
    const chunks = parts[1].split("\n\n--- timeout wrap-up ---\n");
    form.querySelector("#w-body").value = chunks[0] || "";
    form.querySelector("#w-timeout").value = chunks[1] || "";
  }
  return form;
}

function skillVisibility(agent) {
  const box = el("div", { class: "stack" }, [
    el("p", { class: "meta" }, ["Отметьте навыки, которые видит этот агент."]),
    el("div", { class: "checks" }, window.__agentBundle.skills.map((skill) => el("label", {}, [
      el("input", { type: "checkbox", "data-skill": skill.id, checked: (skill.agent_ids || []).includes(agent.id) }),
      el("span", {}, [skill.name]),
    ]))),
    el("p", { id: "skill-vis-status", class: "check" }),
    el("button", { class: "primary", type: "button", onclick: () => saveSkillVisibility(agent) }, ["Сохранить навыки"]),
  ]);
  return box;
}

async function saveSkillVisibility(agent) {
  const status = document.querySelector("#skill-vis-status");
  const jobs = [];
  for (const skill of window.__agentBundle.skills) {
    const box = document.querySelector('input[data-skill="' + skill.id + '"]');
    const ids = new Set(skill.agent_ids || []);
    if (box && box.checked) ids.add(agent.id);
    else ids.delete(agent.id);
    const before = new Set(skill.agent_ids || []);
    if (before.size === ids.size && [...ids].every((id) => before.has(id))) continue;
    jobs.push(api("/api/v1/skills/" + skill.id + "/agents", {
      method: "PUT",
      body: JSON.stringify({ agent_ids: [...ids] }),
    }));
  }
  const results = await Promise.all(jobs);
  const failed = results.find((item) => !item.ok);
  setStatus(status, failed ? failed.error : "Сохранено.", !failed);
  if (!failed) await renderSystemAgents();
}

function toolVisibility(agent) {
  return el("form", { class: "stack", onsubmit: (event) => saveAgentTools(event, agent) }, [
    el("p", { class: "meta" }, ["Отметьте инструменты рабочего дерева, которые получает агент. Оболочки среди них нет."]),
    el("div", { class: "checks" }, window.__agentBundle.tools.map((tool) => el("label", {}, [
      el("input", { type: "checkbox", "data-agent-tool": tool.key, checked: (agent.tools || []).includes(tool.key) }),
      el("span", {}, [tool.key + " — " + tool.description]),
    ]))),
    el("p", { id: "tool-vis-status", class: "check" }),
    el("button", { class: "primary", type: "submit" }, ["Сохранить инструменты"]),
  ]);
}

async function saveAgentTools(event, agent) {
  event.preventDefault();
  const tools = [...document.querySelectorAll("input[data-agent-tool]")].filter((box) => box.checked).map((box) => box.dataset.agentTool);
  const result = await api("/api/v1/agents/" + agent.id, { method: "PATCH", body: JSON.stringify({ tools }) });
  setStatus(document.querySelector("#tool-vis-status"), result.ok ? "Сохранено." : result.error, result.ok);
  if (result.ok) {
    await renderSystemAgents();
    editAgent(agent.id);
    window.__agentTab = "tools";
  }
}

function mcpVisibility(agent) {
  const servers = window.__agentBundle.servers;
  return el("div", { class: "stack" }, [
    el("p", { class: "meta" }, ["Отметьте серверы MCP, которые видит этот агент. Процесс сервера отсюда не запускается."]),
    servers.length
      ? el("div", { class: "checks" }, servers.map((server) => el("label", {}, [
          el("input", { type: "checkbox", "data-mcp": server.id, checked: (server.body.agent_ids || []).includes(agent.id) }),
          el("span", {}, [server.name]),
        ])))
      : el("p", { class: "meta" }, ["Серверов MCP ещё нет. Их добавляют в разделе MCP."]),
    el("p", { id: "mcp-vis-status", class: "check" }),
    el("button", { class: "primary", type: "button", onclick: () => saveMcpVisibility(agent) }, ["Сохранить MCP"]),
  ]);
}

async function saveMcpVisibility(agent) {
  const status = document.querySelector("#mcp-vis-status");
  const jobs = window.__agentBundle.servers.map((server) => {
    const box = document.querySelector('input[data-mcp="' + server.id + '"]');
    const ids = new Set(server.body.agent_ids || []);
    if (box && box.checked) ids.add(agent.id);
    else ids.delete(agent.id);
    return saveRecord(server, "mcp_server", server.name, { agent_ids: [...ids] });
  });
  const results = await Promise.all(jobs);
  const failed = results.find((item) => !item.ok);
  setStatus(status, failed ? failed.error : "Сохранено.", !failed);
}

async function sendAgentCommand(agentId, command) {
  const result = await api("/api/v1/agents/" + encodeURIComponent(agentId) + "/commands", {
    method: "POST",
    body: JSON.stringify({ command }),
  });
  const status = document.querySelector("#a-status");
  if (!result.ok) return setStatus(status, result.error, false);
  await renderSystemAgents();
  editAgent(agentId);
}

async function renderSystemSkills() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка навыков…"]));
  const [skills, agents] = await Promise.all([api("/api/v1/skills"), api("/api/v1/agents")]);
  if (currentRoute() !== "skills") return;
  if (!skills.ok || !agents.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [skills.ok ? agents.error : skills.error]));
    return;
  }
  window.__skillPeople = agents.body || [];
  const rows = skills.body || [];
  workspace.replaceChildren(el("div", { class: "stack" }, [
    pageHeader(
      "Навыки",
      "Библиотека навыков. Видимость выдаётся каждому агенту отдельно. Скрипты из архива не исполняются.",
      [
        el("button", { class: "primary", type: "button", onclick: () => editSkill(null) }, ["Создать навык"]),
      ],
    ),
    el("section", { class: "stack" }, [
      el("h2", {}, ["Обзор библиотеки"]),
      el("div", { class: "stats" }, [
        stat("Всего навыков", rows.length),
        stat("Всего вызовов", 0),
        stat("Не использовались", rows.length),
        stat("Промахи", 0),
      ]),
      el("p", { class: "meta" }, ["Записей вызовов ещё нет. Счётчик появится вместе с архитектурой запуска."]),
    ]),
    el("div", { class: "agent-grid" }, rows.length ? rows.map((skill) => el("button", {
      class: "card-button",
      type: "button",
      onclick: () => editSkill(skill),
    }, [
      el("strong", {}, [skill.name]),
      el("p", { class: "meta" }, [skill.description || "SKILL.md"]),
      el("p", { class: "meta" }, ["Агентов: " + (skill.agent_ids || []).length + " · вызовов пока нет"]),
    ])) : [el("p", { class: "meta" }, ["Библиотека пуста."])]),
  ]));
}

function stat(label, value) {
  return el("article", { class: "card" }, [el("p", { class: "meta" }, [label]), el("strong", {}, [String(value)])]);
}

function editSkill(skill) {
  const people = window.__skillPeople || [];
  const bound = new Set((skill && skill.agent_ids) || []);
  const form = el("form", { class: "stack" }, [
    field("Имя", el("input", { id: "s-name", value: skill ? skill.name : "" })),
    field("Описание", el("input", { id: "s-desc", value: skill ? skill.description : "" })),
    el("p", { class: "meta" }, ["Файл SKILL.md. Новые файлы и папки в этом переносе — тот же текст, без запуска."]),
    field("SKILL.md", el("textarea", { id: "s-body" }, [skill ? skill.body : ""])),
    people.length
      ? el("div", { class: "checks" }, people.map((agent) => el("label", {}, [
          el("input", { type: "checkbox", "data-group": "skill-agent", value: agent.id, checked: bound.has(agent.id) }),
          el("span", {}, [agent.name]),
        ])))
      : el("p", { class: "meta" }, ["Агентов нет."]),
    el("p", { id: "s-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить"]),
      skill ? el("button", { class: "danger", type: "button", id: "s-delete" }, ["Удалить навык"]) : "",
    ]),
  ]);
  openSheet(skill ? skill.name : "Новый навык", form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = { name: valueOf("#s-name"), description: valueOf("#s-desc"), body: rawValue("#s-body") };
    const saved = skill
      ? await api("/api/v1/skills/" + skill.id, { method: "PATCH", body: JSON.stringify(payload) })
      : await api("/api/v1/skills", { method: "POST", body: JSON.stringify(payload) });
    const status = document.querySelector("#s-status");
    if (!saved.ok) return setStatus(status, saved.error, false);
    const boundResult = await api("/api/v1/skills/" + saved.body.id + "/agents", {
      method: "PUT",
      body: JSON.stringify({ agent_ids: checked("skill-agent") }),
    });
    if (!boundResult.ok) return setStatus(status, boundResult.error, false);
    closeSheet();
    renderSystemSkills();
  });
  const remove = form.querySelector("#s-delete");
  if (remove) remove.addEventListener("click", async () => {
    await api("/api/v1/skills/" + skill.id, { method: "DELETE" });
    closeSheet();
    renderSystemSkills();
  });
}

async function renderSystemTools() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка инструментов…"]));
  const [tools, agents, custom] = await Promise.all([
    api("/api/v1/tools"),
    api("/api/v1/agents"),
    records("custom_tool"),
  ]);
  if (currentRoute() !== "tools") return;
  if (!tools.ok || !agents.ok || !custom.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, ["Не удалось загрузить инструменты."]));
    return;
  }
  window.__toolBundle = { tools: tools.body || [], agents: agents.body || [], custom: custom.body || [] };
  const tab = window.__toolTab || "system";
  const list = tab === "custom" ? customToolCards() : systemToolCards();
  workspace.replaceChildren(el("div", { class: "stack" }, [
    pageHeader(
      "Инструменты",
      "Описания и привязки системных инструментов, плюс свои инструменты: команда, скрипт или HTTP. Запуск своей команды здесь не подключён.",
      tab === "custom" ? [el("button", { class: "primary", type: "button", onclick: () => editCustomTool(null) }, ["Свой инструмент"])] : [],
    ),
    tabBar([["system", "Системные"], ["custom", "Свои"]], tab, (id) => {
      window.__toolTab = id;
      renderSystemTools();
    }),
    list,
  ]));
}

function systemToolCards() {
  return el("div", { class: "stack" }, window.__toolBundle.tools.map((tool) => el("article", { class: "card stack" }, [
    el("div", { class: "row" }, [
      el("div", {}, [
        el("h2", {}, [tool.key]),
        el("p", { class: "meta" }, [tool.description]),
        el("p", { class: "meta" }, ["Системный · нужно " + tool.permission]),
      ]),
      el("span", { class: "badge on" }, ["Включён"]),
    ]),
    el("div", { class: "checks" }, window.__toolBundle.agents.map((agent) => el("label", {}, [
      el("input", { type: "checkbox", "data-tool": tool.key, "data-agent": agent.id, checked: (agent.tools || []).includes(tool.key) }),
      el("span", {}, [agent.name]),
    ]))),
  ])).concat([
    el("p", { id: "tools-status", class: "check" }),
    el("button", { class: "primary", type: "button", onclick: saveSystemBindings }, ["Сохранить привязки"]),
  ]));
}

async function saveSystemBindings() {
  const order = window.__toolBundle.tools.map((tool) => tool.key);
  const wanted = new Map(window.__toolBundle.agents.map((agent) => [agent.id, new Set(agent.tools || [])]));
  for (const box of document.querySelectorAll("input[data-tool]")) {
    const set = wanted.get(box.dataset.agent);
    if (!set) continue;
    if (box.checked) set.add(box.dataset.tool);
    else set.delete(box.dataset.tool);
  }
  const jobs = [];
  for (const agent of window.__toolBundle.agents) {
    const next = order.filter((key) => wanted.get(agent.id).has(key));
    const before = order.filter((key) => (agent.tools || []).includes(key));
    if (next.join() === before.join()) continue;
    jobs.push(api("/api/v1/agents/" + agent.id, { method: "PATCH", body: JSON.stringify({ tools: next }) }));
  }
  const results = await Promise.all(jobs);
  const failed = results.find((item) => !item.ok);
  setStatus(document.querySelector("#tools-status"), failed ? failed.error : "Привязки сохранены.", !failed);
}

function customToolCards() {
  const rows = window.__toolBundle.custom;
  if (!rows.length) return el("p", { class: "meta" }, ["Своих инструментов нет."]);
  return el("div", { class: "agent-grid" }, rows.map((tool) => el("button", {
    class: "card-button",
    type: "button",
    onclick: () => editCustomTool(tool),
  }, [
    el("strong", {}, [tool.name]),
    el("p", { class: "meta" }, [tool.body.tool_kind || "command"]),
    el("p", { class: "meta" }, [tool.body.description || "Без описания"]),
  ])));
}

function editCustomTool(tool) {
  const body = (tool && tool.body) || { tool_kind: "command" };
  const form = el("form", { class: "stack" }, [
    field("Ключ", el("input", { id: "c-key", value: tool ? tool.name : "" })),
    field("Описание для модели", el("textarea", { id: "c-desc" }, [body.description || ""])),
    field("Тип", selectOf("c-kind", [
      ["command", "Команда"],
      ["shell", "Оболочка"],
      ["script", "Скрипт"],
      ["http", "HTTP"],
    ], body.tool_kind || "command")),
    field("Шаблон команды или скрипт", el("textarea", { id: "c-command" }, [body.command || ""])),
    field("Метод", el("input", { id: "c-method", value: body.method || "GET" })),
    field("URL", el("input", { id: "c-url", value: body.url || "" })),
    field("Заголовки", el("textarea", { id: "c-headers" }, [body.headers || ""])),
    field("Тело запроса", el("textarea", { id: "c-req" }, [body.request_body || ""])),
    el("p", { class: "meta" }, ["Шаблон сохраняется. Кнопка пробного запуска намеренно отсутствует: исполнение подключится с архитектурой."]),
    el("p", { id: "c-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить"]),
      tool ? el("button", { class: "danger", type: "button", id: "c-delete" }, ["Удалить"]) : "",
    ]),
  ]);
  openSheet(tool ? tool.name : "Свой инструмент", form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = await saveRecord(tool, "custom_tool", valueOf("#c-key"), {
      description: rawValue("#c-desc"),
      tool_kind: valueOf("#c-kind"),
      command: rawValue("#c-command"),
      method: valueOf("#c-method"),
      url: valueOf("#c-url"),
      headers: rawValue("#c-headers"),
      request_body: rawValue("#c-req"),
    });
    const status = document.querySelector("#c-status");
    if (!result.ok) return setStatus(status, result.error, false);
    closeSheet();
    window.__toolTab = "custom";
    renderSystemTools();
  });
  const remove = form.querySelector("#c-delete");
  if (remove) remove.addEventListener("click", () => deleteRecord(tool, () => { window.__toolTab = "custom"; renderSystemTools(); }));
}

async function renderSystemMcp() {
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка MCP…"]));
  const [servers, agents] = await Promise.all([records("mcp_server"), api("/api/v1/agents")]);
  if (currentRoute() !== "mcp") return;
  if (!servers.ok || !agents.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [servers.ok ? agents.error : servers.error]));
    return;
  }
  window.__mcpAgents = agents.body || [];
  const rows = servers.body || [];
  workspace.replaceChildren(el("div", { class: "stack" }, [
    pageHeader(
      "MCP",
      "Внешние серверы инструментов MCP. Видимость выдаётся каждому агенту. Команда сервера отсюда не запускается.",
      [el("button", { class: "primary", type: "button", onclick: () => editMcp(null) }, ["Добавить MCP"])],
    ),
    rows.length
      ? el("div", { class: "stack" }, rows.map((server) => mcpCard(server)))
      : el("p", { class: "meta" }, ["Серверов нет."]),
  ]));
}

function mcpCard(server) {
  const body = server.body || {};
  return el("article", { class: "card stack" }, [
    el("div", { class: "row" }, [
      el("div", {}, [
        el("h2", {}, [server.name]),
        el("p", { class: "meta" }, [(body.transport || "stdio") + (body.command ? " · " + body.command : "") + (body.url ? " · " + body.url : "")]),
      ]),
      el("span", { class: body.enabled === false ? "badge warn" : "badge ok" }, [body.enabled === false ? "Выключен" : "Включён"]),
    ]),
    el("p", { class: "meta" }, ["Инструменты ещё не обнаружены."]),
    el("div", { class: "actions" }, [
      el("button", { class: "ghost", type: "button", onclick: () => refreshMcp(server) }, ["Обновить"]),
      el("button", { class: "ghost", type: "button", onclick: () => editMcp(server) }, ["Настроить"]),
    ]),
    el("p", { id: "mcp-refresh-" + server.id, class: "check" }),
  ]);
}

async function refreshMcp(server) {
  const result = await api("/api/v1/system/mcp/" + server.id + "/refresh", { method: "POST", body: "{}" });
  const slot = document.querySelector("#mcp-refresh-" + server.id);
  setStatus(slot, result.ok ? result.body.detail : result.error, false);
}

function editMcp(server) {
  const body = (server && server.body) || { transport: "stdio", enabled: true };
  const people = window.__mcpAgents || [];
  const bound = new Set(body.agent_ids || []);
  const form = el("form", { class: "stack" }, [
    field("Имя", el("input", { id: "m-name", value: server ? server.name : "" })),
    field("Транспорт", selectOf("m-transport", [["stdio", "Локальная команда"], ["http", "Удалённый URL"]], body.transport || "stdio")),
    field("Команда", el("input", { id: "m-cmd", value: body.command || "" })),
    field("Аргументы через пробел", el("input", { id: "m-args", value: body.args || "" })),
    field("Удалённый URL", el("input", { id: "m-url", value: body.url || "" })),
    field("Таймаут, секунды", el("input", { id: "m-timeout", type: "number", value: String(body.timeout || 120) })),
    field("Заголовки или переменные, по одной строке KEY=VALUE", el("textarea", { id: "m-env" }, [body.env || ""])),
    checkLine("m-insecure", "Не проверять сертификат TLS", Boolean(body.insecure_tls)),
    checkLine("m-enabled", "Включён", body.enabled !== false),
    people.length
      ? el("div", { class: "checks" }, people.map((agent) => el("label", {}, [
          el("input", { type: "checkbox", "data-group": "mcp-agent", value: agent.id, checked: bound.has(agent.id) }),
          el("span", {}, [agent.name]),
        ])))
      : "",
    el("p", { id: "m-status", class: "check" }),
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, [server ? "Сохранить" : "Добавить"]),
      server ? el("button", { class: "danger", type: "button", id: "m-delete" }, ["Удалить"]) : "",
    ]),
  ]);
  openSheet(server ? server.name : "Сервер MCP", form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = await saveRecord(server, "mcp_server", valueOf("#m-name"), {
      transport: valueOf("#m-transport"),
      command: valueOf("#m-cmd"),
      args: valueOf("#m-args"),
      url: valueOf("#m-url"),
      timeout: Number(valueOf("#m-timeout") || 120),
      env: rawValue("#m-env"),
      insecure_tls: document.querySelector("#m-insecure").checked,
      enabled: document.querySelector("#m-enabled").checked,
      agent_ids: checked("mcp-agent"),
    });
    const status = document.querySelector("#m-status");
    if (!result.ok) return setStatus(status, result.error, false);
    closeSheet();
    renderSystemMcp();
  });
  const remove = form.querySelector("#m-delete");
  if (remove) remove.addEventListener("click", () => deleteRecord(server, renderSystemMcp));
}

async function deleteRecord(record, redraw) {
  const result = await api("/api/v1/system/records/" + record.id, { method: "DELETE" });
  if (!result.ok) return;
  closeSheet();
  redraw();
}

function checkLine(id, label, checked) {
  return el("label", { class: "agree" }, [
    el("input", { id, type: "checkbox", checked: checked }),
    el("span", {}, [label]),
  ]);
}
