const THEME_KEY = "aifarm.theme";
const TASK_LABEL = {
  orchestrate: "Задача",
  research_service: "Разбор сервиса",
  prepare_patch: "Правка",
  validate_patch: "Проверка",
};
const FINDING_STATUS = {
  hypothesis: "гипотеза",
  confirmed: "подтверждена",
  rejected: "отклонена",
};

let operateTimer = 0;
let operateSeq = 0;
let logQuery = "";
let logLevel = "all";
let logFollow = true;
let logRows = [];

function stopOperate() {
  if (operateTimer) clearInterval(operateTimer);
  operateTimer = 0;
}

function armOperate(route, draw, wait) {
  stopOperate();
  operateTimer = setInterval(() => {
    if (document.hidden || currentRoute() !== route) {
      stopOperate();
      return;
    }
    if (document.querySelector(".sheet")) return;
    draw();
  }, wait || 5000);
}

function applyTheme(mode) {
  if (mode !== "dark" && mode !== "system") mode = "light";
  try { localStorage.setItem(THEME_KEY, mode); } catch (error) { /* private mode */ }
  const dark = mode === "dark" || (mode === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.setAttribute("data-theme-mode", mode);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
}

if (window.matchMedia) {
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (document.documentElement.getAttribute("data-theme-mode") === "system") applyTheme("system");
  });
}

async function loadWho() {
  const result = await api("/api/v1/profile");
  const who = document.querySelector("#who");
  if (who && result.ok && result.body && result.body.display_name) who.textContent = result.body.display_name;
}

function taskLabel(type) {
  return TASK_LABEL[type] || type || "Задача";
}

function statusLabel(status) {
  return (typeof TASK_STATUS === "object" && TASK_STATUS[status]) || status || "";
}

function serviceName(task, services) {
  const named = task.input && task.input.service;
  if (named) return String(named);
  const found = (services || []).find((item) => item.id === task.service_id);
  return found ? found.name : "";
}

function cardText(task) {
  const input = task.input || {};
  return String(input.operator_prompt || input.brief || "");
}

function outcomeText(task) {
  const output = task.output || {};
  const bits = [];
  if (output.say) bits.push(String(output.say));
  if (task.error) bits.push(String(task.error));
  const finding = output.finding;
  if (finding && typeof finding === "object") {
    if (finding.location) bits.push(String(finding.location));
    if (finding.root_cause) bits.push(String(finding.root_cause));
  }
  return bits.join("\n");
}

function stamp(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString("ru-RU", { hour12: false });
}

function rootsOf(tasks) {
  const ids = new Set(tasks.map((task) => task.id));
  return tasks
    .filter((task) => !task.parent_id || !ids.has(task.parent_id))
    .slice()
    .sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
}

function childrenOf(tasks, parentId) {
  return tasks
    .filter((task) => task.parent_id === parentId)
    .slice()
    .sort((a, b) => String(a.created_at || "").localeCompare(String(b.created_at || "")));
}

function findingsFor(findings, taskId) {
  return (findings || []).filter((item) => item.task_id === taskId);
}

async function renderTasks(quiet) {
  const seq = ++operateSeq;
  if (!quiet) workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка задач…"]));
  const [tasks, services, templates] = await Promise.all([
    api("/api/v1/tasks"),
    api("/api/v1/services"),
    api("/api/v1/system/records?kind=task_template"),
  ]);
  if (seq !== operateSeq || currentRoute() !== "tasks") return;
  if (document.querySelector(".sheet")) {
    armOperate("tasks", () => renderTasks(true));
    return;
  }
  if (!tasks.ok || !services.ok || !templates.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [tasks.error || services.error || templates.error]));
    return;
  }
  const rows = tasks.body || [];
  const serviceRows = services.body || [];
  const templateRows = templates.body || [];
  const cards = rootsOf(rows).map((task) => taskCard(task, childrenOf(rows, task.id), serviceRows, [], "tasks"));
  workspace.replaceChildren(el("div", { class: "stack" }, [
    pageHeader("Задачи", "Шаблон подставляет сервис и текст. Создание сразу отдаёт карточку оркестратору.", [
      el("button", { class: "ghost", type: "button", onclick: () => openTemplates(templateRows, serviceRows) }, ["Шаблоны"]),
      el("button", { class: "primary", type: "button", onclick: () => openTaskForm(templateRows, serviceRows, null) }, ["Новая задача"]),
    ]),
    cards.length ? el("div", { class: "stack" }, cards) : el("section", { class: "card" }, [
      el("p", { class: "meta" }, ["Задач пока нет. Создайте шаблон или новую задачу."]),
    ]),
  ]));
  armOperate("tasks", () => renderTasks(true));
}

function taskCard(task, children, services, findings, mode) {
  const bits = [
    el("div", { class: "row" }, [
      el("div", {}, [
        el("h2", {}, [taskLabel(task.task_type)]),
        el("p", { class: "meta" }, [[serviceName(task, services), stamp(task.created_at)].filter(Boolean).join(" · ")]),
      ]),
      el("span", { class: "badge" }, [statusLabel(task.status)]),
    ]),
  ];
  const text = cardText(task);
  if (text) bits.push(el("p", { class: "pre" }, [text]));
  if (mode === "findings") {
    const ended = outcomeText(task);
    if (ended) bits.push(el("p", { class: "pre" }, [ended]));
    const own = findingsFor(findings, task.id).map(findingRow);
    if (own.length) bits.push(el("div", { class: "stack" }, own));
  }
  if (children.length) {
    bits.push(el("div", { class: "nested" }, children.map((child) => childBlock(child, services, findings, mode))));
  }
  return el("section", { class: "card stack" }, bits);
}

function childBlock(task, services, findings, mode) {
  const goal = (task.input && (task.input.orchestrator_goal || task.input.brief)) || "";
  const bits = [
    el("div", { class: "row" }, [
      el("strong", {}, [taskLabel(task.task_type)]),
      el("span", { class: "badge" }, [statusLabel(task.status)]),
    ]),
  ];
  if (goal) bits.push(el("p", { class: "meta pre" }, [String(goal)]));
  if (mode === "findings") {
    const ended = outcomeText(task);
    if (ended) bits.push(el("p", { class: "pre" }, [ended]));
    findingsFor(findings, task.id).forEach((item) => bits.push(findingRow(item)));
  } else if (task.error) {
    bits.push(el("p", { class: "meta" }, [task.error]));
  }
  return el("div", { class: "stack" }, bits);
}

function findingRow(item) {
  return el("div", { class: "finding stack" }, [
    el("div", { class: "badges" }, [
      el("span", { class: "badge" }, [FINDING_STATUS[item.status] || item.status || ""]),
      item.severity ? el("span", { class: "badge" }, [item.severity]) : "",
    ]),
    el("p", { class: "meta" }, [item.location || ""]),
    item.root_cause ? el("p", {}, [item.root_cause]) : "",
    item.evidence ? el("p", { class: "pre" }, [item.evidence]) : "",
    item.recommendation ? el("p", { class: "meta" }, [item.recommendation]) : "",
  ]);
}

function openTaskForm(templates, services, preset) {
  const templateOptions = [["", "Без шаблона"]].concat(templates.map((item) => [item.id, item.name]));
  const serviceOptions = [["", "Выберите сервис"]].concat(services.map((item) => [item.id, item.name]));
  const templateSelect = selectOf("task-template", templateOptions, preset ? preset.id : "");
  const serviceSelect = selectOf("task-service", serviceOptions, preset ? (preset.body.service_id || "") : "");
  const text = el("textarea", { id: "task-text" }, []);
  text.value = preset ? (preset.body.text || "") : "";
  templateSelect.addEventListener("change", () => {
    const chosen = templates.find((item) => item.id === templateSelect.value);
    if (!chosen) return;
    serviceSelect.value = chosen.body.service_id || "";
    text.value = chosen.body.text || "";
  });
  const status = el("p", { id: "task-open-status", class: "check" });
  const form = el("form", { class: "stack" }, [
    field("Шаблон", templateSelect),
    field("Сервис", serviceSelect),
    field("Текст карточки", text),
    services.length ? "" : el("p", { class: "meta" }, ["Сначала нужен сервис в ферме."]),
    status,
    el("button", { class: "primary", type: "submit" }, ["Создать задачу"]),
  ]);
  openSheet("Новая задача", form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const serviceId = serviceSelect.value;
    const card = text.value.trim();
    if (!serviceId || !card) {
      status.textContent = "Нужны сервис и текст карточки.";
      status.className = "check bad";
      return;
    }
    status.textContent = "Оркестратор разбирает карточку…";
    status.className = "check";
    const result = await api("/api/v1/tasks/open", {
      method: "POST",
      body: JSON.stringify({ service_id: serviceId, text: card }),
    });
    if (!result.ok) {
      status.textContent = result.status === 409
        ? "Модель оркестратора не настроена. Задача не создана."
        : result.error;
      status.className = "check bad";
      return;
    }
    if (!result.body.task_id) {
      const failed = (result.body.assignments || []).map((item) => item.error).filter(Boolean).join(" ");
      status.textContent = failed || result.body.say || "Задача не создана.";
      status.className = "check bad";
      return;
    }
    closeSheet();
    renderTasks();
  });
}

function openTemplates(templates, services) {
  const list = el("div", { id: "template-list", class: "stack" });
  const name = el("input", { id: "template-name" });
  const serviceSelect = selectOf(
    "template-service",
    [["", "Выберите сервис"]].concat(services.map((item) => [item.id, item.name])),
    "",
  );
  const text = el("textarea", { id: "template-text" });
  const status = el("p", { id: "template-status", class: "check" });
  let editing = null;
  function paint() {
    list.replaceChildren(templates.length
      ? el("div", { class: "stack" }, templates.map((item) => el("div", { class: "row" }, [
          el("div", {}, [
            el("strong", {}, [item.name]),
            el("p", { class: "meta" }, [serviceName({ service_id: item.body.service_id, input: {} }, services)]),
          ]),
          el("div", { class: "actions" }, [
            el("button", { class: "ghost", type: "button", onclick: () => fill(item) }, ["Изменить"]),
            el("button", { class: "ghost", type: "button", onclick: () => { closeSheet(); openTaskForm(templates, services, item); } }, ["Создать задачу"]),
            el("button", { class: "danger", type: "button", onclick: () => removeTemplate(item) }, ["Удалить"]),
          ]),
        ])))
      : el("p", { class: "meta" }, ["Шаблонов пока нет."]));
  }
  function fill(item) {
    editing = item;
    name.value = item.name;
    serviceSelect.value = item.body.service_id || "";
    text.value = item.body.text || "";
    status.textContent = "";
  }
  async function removeTemplate(item) {
    if (!window.confirm("Удалить шаблон «" + item.name + "»?")) return;
    const result = await api("/api/v1/system/records/" + encodeURIComponent(item.id), { method: "DELETE" });
    status.textContent = result.ok ? "Шаблон удалён." : result.error;
    status.className = result.ok ? "check ok" : "check bad";
    if (!result.ok) return;
    const index = templates.findIndex((row) => row.id === item.id);
    if (index >= 0) templates.splice(index, 1);
    if (editing && editing.id === item.id) editing = null;
    paint();
  }
  const form = el("form", { class: "stack" }, [
    field("Название", name),
    field("Сервис", serviceSelect),
    field("Текст карточки", text),
    status,
    el("div", { class: "actions" }, [
      el("button", { class: "primary", type: "submit" }, ["Сохранить шаблон"]),
      el("button", { class: "ghost", type: "button", onclick: () => { editing = null; form.reset(); text.value = ""; } }, ["Новый шаблон"]),
    ]),
    el("h2", {}, ["Список"]),
    list,
  ]);
  openSheet("Шаблоны задач", form);
  paint();
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = { service_id: serviceSelect.value, text: text.value };
    const result = editing
      ? await api("/api/v1/system/records/" + encodeURIComponent(editing.id), {
          method: "PATCH",
          body: JSON.stringify({ name: name.value.trim(), body }),
        })
      : await api("/api/v1/system/records", {
          method: "POST",
          body: JSON.stringify({ kind: "task_template", name: name.value.trim(), body }),
        });
    if (!result.ok) {
      status.textContent = result.error;
      status.className = "check bad";
      return;
    }
    const index = templates.findIndex((row) => row.id === result.body.id);
    if (index >= 0) templates[index] = result.body;
    else templates.push(result.body);
    templates.sort((a, b) => a.name.localeCompare(b.name, "ru"));
    editing = result.body;
    status.textContent = "Шаблон сохранён. Уже созданные задачи не меняются.";
    status.className = "check ok";
    paint();
  });
}

function findingsView() {
  return new URLSearchParams(location.search).get("view") === "flat" ? "flat" : "grouped";
}

async function renderFindings(quiet) {
  const seq = ++operateSeq;
  if (!quiet) workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка находок…"]));
  const [tasks, services, findings] = await Promise.all([
    api("/api/v1/tasks"),
    api("/api/v1/services"),
    api("/api/v1/findings"),
  ]);
  if (seq !== operateSeq || currentRoute() !== "findings") return;
  if (!tasks.ok || !services.ok || !findings.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [tasks.error || services.error || findings.error]));
    return;
  }
  const view = findingsView();
  const taskRows = tasks.body || [];
  const serviceRows = services.body || [];
  const findingRows = findings.body || [];
  const body = view === "flat"
    ? flatFindings(taskRows, serviceRows, findingRows)
    : groupedFindings(taskRows, serviceRows, findingRows);
  workspace.replaceChildren(el("div", { class: "stack" }, [
    pageHeader("Находки", "По задачам видно, чем закончилась каждая карточка.", []),
    tabBar(
      [["grouped", "По задачам"], ["flat", "Все находки"]],
      view,
      (next) => {
        history.pushState({}, "", "/function/findings/" + (next === "flat" ? "?view=flat" : "?view=grouped"));
        renderFindings();
      },
    ),
    body,
  ]));
  armOperate("findings", () => renderFindings(true));
}

function groupedFindings(tasks, services, findings) {
  const cards = rootsOf(tasks).map((task) => taskCard(task, childrenOf(tasks, task.id), services, findings, "findings"));
  if (!cards.length) return el("section", { class: "card" }, [el("p", { class: "meta" }, ["Задач пока нет."])]);
  return el("div", { class: "stack" }, cards);
}

function flatFindings(tasks, services, findings) {
  if (!findings.length) return el("section", { class: "card" }, [el("p", { class: "meta" }, ["Находок пока нет."])]);
  const byId = new Map(tasks.map((task) => [task.id, task]));
  return el("section", { class: "card stack" }, findings.map((item) => {
    const task = byId.get(item.task_id);
    const title = task ? taskLabel(task.task_type) : "Задача";
    const service = task ? serviceName(task, services) : "";
    return el("div", { class: "finding stack" }, [
      el("div", { class: "row" }, [
        el("strong", {}, [[title, service].filter(Boolean).join(" · ")]),
        el("span", { class: "badge" }, [FINDING_STATUS[item.status] || item.status || ""]),
      ]),
      el("p", { class: "meta" }, [[item.severity, item.location].filter(Boolean).join(" · ")]),
      item.root_cause ? el("p", {}, [item.root_cause]) : "",
      item.evidence ? el("p", { class: "pre" }, [item.evidence]) : "",
      item.recommendation ? el("p", { class: "meta" }, [item.recommendation]) : "",
    ]);
  }));
}

function logBlob(row) {
  return [stamp(row.created_at), row.level, row.tag, row.text].join(" ").toLowerCase();
}

function paintLogs(rows) {
  const list = document.querySelector("#log-lines");
  const box = document.querySelector("#log-list");
  if (!list || !box) return;
  const query = logQuery.trim().toLowerCase();
  const shown = rows.filter((row) => {
    if (logLevel !== "all" && row.level !== logLevel) return false;
    return !query || logBlob(row).includes(query);
  });
  list.replaceChildren(...(shown.length
    ? shown.map((row) => el("div", { class: "log-line " + (row.level || "info") }, [
        el("span", { class: "log-time" }, [stamp(row.created_at)]),
        el("span", {}, [row.level || ""]),
        el("span", {}, [row.tag || ""]),
        el("span", { class: "log-text" }, [row.text || ""]),
      ]))
    : [el("p", { class: "meta" }, [query || logLevel !== "all" ? "Ничего не найдено." : "Журнал пуст. Строки появятся, когда ферма начнёт работу."])]));
  if (logFollow) box.scrollTop = box.scrollHeight;
}

async function renderLogs(quiet) {
  const seq = ++operateSeq;
  if (!quiet) workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка журнала…"]));
  const result = await api("/api/v1/logs?limit=1000");
  if (seq !== operateSeq || currentRoute() !== "logs") return;
  if (!result.ok) {
    workspace.replaceChildren(el("p", { class: "error" }, [result.error]));
    return;
  }
  logRows = result.body || [];
  if (!(quiet && document.querySelector("#log-lines"))) {
    const search = el("input", { id: "log-search", type: "search", value: logQuery, placeholder: "Фильтр по тексту или метке" });
    search.addEventListener("input", () => {
      logQuery = search.value;
      paintLogs(logRows);
    });
    const levels = el("div", { class: "tabs", role: "tablist" }, ["all", "info", "warn", "error"].map((level) =>
      el("button", {
        type: "button",
        class: "ghost",
        role: "tab",
        "aria-selected": logLevel === level ? "true" : "false",
        onclick: () => {
          logLevel = level;
          for (const button of levels.querySelectorAll("button")) {
            button.setAttribute("aria-selected", button.dataset.level === level ? "true" : "false");
          }
          paintLogs(logRows);
        },
      }, [level === "all" ? "Все" : level])
    ));
    for (const [button, level] of [...levels.querySelectorAll("button")].map((button, index) => [button, ["all", "info", "warn", "error"][index]])) {
      button.dataset.level = level;
    }
    const follow = el("button", { class: "ghost", type: "button" }, [logFollow ? "Пауза" : "Вниз"]);
    follow.addEventListener("click", () => {
      logFollow = !logFollow;
      follow.textContent = logFollow ? "Пауза" : "Вниз";
      if (logFollow) paintLogs(logRows);
    });
    const box = el("section", { id: "log-list", class: "card log-tail" }, [el("div", { id: "log-lines" })]);
    box.addEventListener("scroll", () => {
      const nearEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 48;
      logFollow = nearEnd;
      follow.textContent = logFollow ? "Пауза" : "Вниз";
    });
    workspace.replaceChildren(el("div", { class: "stack" }, [
      pageHeader("Журнал", "Живой журнал фермы: задачи, модель, инструменты, ошибки.", [follow]),
      el("div", { class: "actions" }, [search, levels]),
      box,
    ]));
  }
  paintLogs(logRows);
  armOperate("logs", () => renderLogs(true), 2000);
}

async function renderSettings() {
  const seq = ++operateSeq;
  stopOperate();
  workspace.replaceChildren(el("p", { class: "lede" }, ["Загрузка настроек…"]));
  const profile = await api("/api/v1/profile");
  if (seq !== operateSeq || currentRoute() !== "settings") return;
  const name = el("input", { id: "profile-name", value: profile.ok ? (profile.body.display_name || "") : "" });
  const profileStatus = el("p", { class: "check" });
  const profileForm = el("form", { class: "stack" }, [
    field("Отображаемое имя", name),
    el("p", { class: "meta" }, ["Имя на форме входа остаётся operator. Здесь меняется подпись в боковой панели."]),
    profileStatus,
    el("button", { class: "primary", type: "submit" }, ["Сохранить профиль"]),
  ]);
  profileForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = await api("/api/v1/profile", {
      method: "PUT",
      body: JSON.stringify({ display_name: name.value.trim() }),
    });
    profileStatus.textContent = result.ok ? "Имя сохранено." : result.error;
    profileStatus.className = result.ok ? "check ok" : "check bad";
    if (result.ok) {
      const who = document.querySelector("#who");
      if (who) who.textContent = result.body.display_name;
    }
  });
  const mode = document.documentElement.getAttribute("data-theme-mode") || "light";
  const theme = el("div", { class: "checks" }, [
    ["light", "Светлая"],
    ["dark", "Тёмная"],
    ["system", "Как в системе"],
  ].map(([value, label]) => el("label", {}, [
    el("input", { type: "radio", name: "theme-mode", value, checked: mode === value }),
    el("span", {}, [label]),
  ])));
  theme.addEventListener("change", (event) => {
    const picked = event.target && event.target.value;
    if (picked) applyTheme(picked);
  });
  const current = el("input", { id: "password-current", type: "password", autocomplete: "current-password" });
  const next = el("input", { id: "password-next", type: "password", autocomplete: "new-password" });
  const again = el("input", { id: "password-again", type: "password", autocomplete: "new-password" });
  const passwordStatus = el("p", { class: "check" });
  const passwordForm = el("form", { class: "stack" }, [
    field("Текущий пароль", current),
    field("Новый пароль", next),
    field("Новый пароль ещё раз", again),
    el("p", { class: "meta" }, ["Пароль панели хранится отдельно от токена API. Воркер продолжает ходить с тем же токеном. Новый пароль — от 8 до 200 символов."]),
    passwordStatus,
    el("button", { class: "primary", type: "submit" }, ["Сменить пароль"]),
  ]);
  passwordForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (next.value !== again.value) {
      passwordStatus.textContent = "Новый пароль и повтор не совпадают.";
      passwordStatus.className = "check bad";
      return;
    }
    const result = await api("/api/v1/password", {
      method: "POST",
      body: JSON.stringify({ current_password: current.value, new_password: next.value }),
    });
    passwordStatus.textContent = result.ok ? "Пароль изменён. Токен API остался прежним." : result.error;
    passwordStatus.className = result.ok ? "check ok" : "check bad";
    if (result.ok) passwordForm.reset();
  });
  workspace.replaceChildren(el("div", { class: "stack" }, [
    pageHeader("Настройки", "Тема, имя в панели и пароль входа.", []),
    el("section", { class: "card stack" }, [el("h2", {}, ["Тема"]), theme]),
    el("section", { class: "card stack" }, [el("h2", {}, ["Профиль"]), profileForm]),
    el("section", { class: "card stack" }, [el("h2", {}, ["Смена пароля"]), passwordForm]),
  ]));
}

start();
