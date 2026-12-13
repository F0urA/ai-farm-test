"""Slash-command handlers. Each one calls the REST API or says the API has no such operation."""

from __future__ import annotations

import shlex
from datetime import datetime

from rich.markdown import Markdown

from aifarm.cli.client import ApiError
from aifarm.cli.registry import CommandSpec, Registry
from aifarm.cli.render import money, table
from aifarm.cli.sanitize import plain
from aifarm.cli.sessions import create_session, delete_session, export_session, get_session, list_sessions, save_session


def build_registry() -> Registry:
    registry = Registry()
    specs = [
        CommandSpec("help", "List commands.", "/help [name]", cmd_help, examples=("/help", "/help agents")),
        CommandSpec("status", "Show the farm as the API reports it.", "/status", cmd_status),
        CommandSpec("clear", "Clear the screen.", "/clear", cmd_clear),
        CommandSpec("refresh", "Reload cached names for completion.", "/refresh", cmd_refresh),
        CommandSpec("settings", "Show local CLI settings. Tokens are not printed.", "/settings", cmd_settings),
        CommandSpec("config", "Same as /settings.", "/config", cmd_settings),
        CommandSpec("doctor", "Check API, auth, version, worker heartbeat, and the dialogue model.", "/doctor", cmd_doctor),
        CommandSpec("version", "Client and server versions.", "/version", cmd_version),
        CommandSpec("exit", "Leave the CLI. The farm keeps running.", "/exit", cmd_exit),
        CommandSpec("agents", "Table of agents.", "/agents", cmd_agents),
        CommandSpec("agent", "Select an agent as the prompt context.", "/agent <name>", cmd_agent),
        CommandSpec("create", "Create a disabled agent from prompts.", "/create", cmd_create),
        CommandSpec("clone", "Clone an agent. The copy stays disabled.", "/clone <name> <new-name>", cmd_clone),
        CommandSpec("enable", "Enable an agent.", "/enable <name>", cmd_enable),
        CommandSpec("disable", "Disable an agent.", "/disable <name>", cmd_disable),
        CommandSpec("pause", "Pause an agent.", "/pause <name>", cmd_pause),
        CommandSpec("resume", "Resume a paused agent.", "/resume <name>", cmd_resume),
        CommandSpec("delete", "Soft-delete an agent after confirmation.", "/delete <name>", cmd_delete),
        CommandSpec(
            "restart",
            "Not available.",
            "/restart",
            cmd_unavailable,
            available=False,
            unavailable_reason="The API has no restart command. /disable and /enable are separate operations and do not rewind a running task.",
        ),
        CommandSpec("tasks", "Table of tasks.", "/tasks [status]", cmd_tasks),
        CommandSpec("task", "One task, including output and error.", "/task <id-prefix>", cmd_task),
        CommandSpec("queue", "Tasks still pending.", "/queue", cmd_queue),
        CommandSpec("cancel", "Cancel a task through the API.", "/cancel <id-prefix>", cmd_cancel),
        CommandSpec("history", "Audit events stored by the API.", "/history", cmd_history),
        CommandSpec("results", "Outputs of finished tasks.", "/results", cmd_results),
        CommandSpec("models", "Models currently assigned to agents, plus the local dialogue model.", "/models", cmd_models),
        CommandSpec("model", "Set the dialogue model for this CLI only.", "/model <name>", cmd_model),
        CommandSpec(
            "providers",
            "API keys and subscription sign-ins the server can store.",
            "/providers [remove <id>]",
            cmd_providers,
        ),
        CommandSpec("budget", "Token and cost totals. Unknown cost is not shown as zero.", "/budget", cmd_budget),
        CommandSpec("usage", "Same numbers as /budget.", "/usage", cmd_budget),
        CommandSpec("services", "Registered lab services.", "/services", cmd_services),
        CommandSpec("profiles", "Profile names.", "/profiles", cmd_profiles),
        CommandSpec("profile", "Preview a profile, then apply it only after confirmation.", "/profile <name>", cmd_profile),
        CommandSpec(
            "logs",
            "Not available.",
            "/logs",
            cmd_unavailable,
            available=False,
            unavailable_reason="The API does not expose process logs. /history shows audit rows that were actually stored.",
        ),
        CommandSpec("events", "Audit rows since the previous /events in this session.", "/events", cmd_events),
        CommandSpec("approvals", "Approvals stored by the API.", "/approvals", cmd_approvals),
        CommandSpec("stop", "Turn on the kill switch after you type stop.", "/stop", cmd_stop),
        CommandSpec("new", "Start a new local chat session.", "/new [title]", cmd_new),
        CommandSpec("sessions", "Local chat sessions.", "/sessions", cmd_sessions),
        CommandSpec("session", "Resume a local chat session.", "/session <id>", cmd_session),
        CommandSpec("rename", "Rename the current local session.", "/rename <title>", cmd_rename),
        CommandSpec("export", "Print the local session as markdown or json.", "/export [md|json]", cmd_export),
    ]
    for spec in specs:
        registry.add(spec)
    return registry


def parse_line(line: str) -> tuple[str, list[str]] | None:
    text = line.strip()
    if not text.startswith("/"):
        return None
    try:
        parts = shlex.split(text[1:])
    except ValueError as exc:
        raise ApiErrorMessage(str(exc)) from exc
    if not parts:
        raise ApiErrorMessage("empty command")
    return parts[0], parts[1:]


class ApiErrorMessage(Exception):
    pass


def dispatch(shell, line: str) -> bool:
    """Run one slash command. Return False when the operator asked to leave."""

    parsed = parse_line(line)
    if parsed is None:
        return True
    name, args = parsed
    spec = shell.registry.get(name)
    if spec is None:
        shell.warn(f"unknown command /{name}. Try /help.")
        return True
    if not spec.available:
        shell.warn(f"/{name} is unavailable. {spec.unavailable_reason}")
        return True
    try:
        return spec.handler(shell, args) is not False
    except ApiErrorMessage as exc:
        shell.warn(str(exc))
        return True
    except Exception as exc:
        from aifarm.cli.client import ApiError

        if isinstance(exc, ApiError):
            shell.warn(_hint(exc))
            return True
        if shell.debug:
            shell.console.print_exception()
        else:
            shell.warn(f"{exc.__class__.__name__}: {exc}")
        return True


def _hint(exc) -> str:
    if exc.status == 0:
        return f"{exc.detail}. The CLI is still open. Check the URL with /doctor."
    if exc.status == 401:
        return "The API rejected the token. Run aifarm connect again. The token is not printed here."
    if exc.status == 409:
        return exc.detail
    return f"API {exc.status}: {exc.detail}"


def cmd_unavailable(shell, args: list[str]) -> None:
    shell.warn("This command is not available.")


def cmd_help(shell, args: list[str]) -> None:
    if args:
        spec = shell.registry.get(args[0].lstrip("/"))
        if spec is None:
            shell.warn("No such command.")
            return
        state = "available" if spec.available else "unavailable"
        shell.console.print(f"/{spec.name}  {spec.summary}  [{state}]")
        shell.console.print(spec.usage)
        if spec.unavailable_reason:
            shell.console.print(spec.unavailable_reason)
        for example in spec.examples:
            shell.console.print(example)
        return
    rows = []
    for spec in shell.registry.all():
        rows.append([f"/{spec.name}", "yes" if spec.available else "no", spec.summary])
    shell.console.print(table("Commands", ["Command", "Available", "What it does"], rows))


def cmd_status(shell, args: list[str]) -> None:
    shell.print_banner(narrow=shell.narrow)


def cmd_clear(shell, args: list[str]) -> None:
    shell.console.clear()


def cmd_refresh(shell, args: list[str]) -> None:
    shell.refresh_cache()
    shell.note(f"Cached {len(shell.cache.get('agents', []))} agents and {len(shell.cache.get('tasks', []))} tasks.")


def cmd_settings(shell, args: list[str]) -> None:
    shell.console.print(
        f"connection={shell.connection_name} url={shell.client.base_url} language={shell.language} "
        f"theme={shell.theme} dialog_model={shell.dialog_model or '(unset)'} token=stored"
    )


def cmd_doctor(shell, args: list[str]) -> None:
    try:
        health = shell.client.health()
    except Exception as exc:
        from aifarm.cli.client import ApiError

        if isinstance(exc, ApiError):
            shell.warn(_hint(exc))
            return
        raise
    shell.note(f"health={health.get('status')} server_version={health.get('version', 'unknown')}")
    try:
        control = shell.client.control()
    except Exception as exc:
        from aifarm.cli.client import ApiError

        if isinstance(exc, ApiError):
            shell.warn(_hint(exc))
            return
        raise
    shell.note("auth=ok")
    client_version = _client_version()
    server_version = str(control.get("version") or health.get("version") or "")
    if server_version and server_version.split(".", 1)[0] != client_version.split(".", 1)[0]:
        shell.warn(f"version mismatch: client {client_version}, server {server_version}")
    else:
        shell.note(f"version compatible ({client_version} / {server_version or 'unknown'})")
    shell.note(f"worker={_worker_text(control.get('worker_heartbeat'))}")
    dialogue = control.get("dialogue") or {}
    shell.note(
        f"gateway provider={dialogue.get('provider') or '-'} model={dialogue.get('model') or '-'} "
        f"key={'set' if dialogue.get('key_set') else 'missing'}"
    )
    last = dialogue.get("last_check")
    if not last:
        shell.note("provider check: not run")
    else:
        shell.note(f"provider check: {'ok' if last.get('ok') else 'failed'} ({last.get('detail', '')})")
    if not dialogue.get("configured"):
        shell.warn("Dialogue model is not configured. Chat will not invent an answer. Use /model.")


def cmd_version(shell, args: list[str]) -> None:
    server = ""
    try:
        server = str(shell.client.health().get("version") or "")
    except Exception:
        server = "unreachable"
    shell.note(f"client {_client_version()}  server {server}")


def cmd_exit(shell, args: list[str]) -> bool:
    shell.note("CLI closed. Backend, worker, and tasks keep running.")
    return False


def cmd_agents(shell, args: list[str]) -> None:
    shell.console.print(table("Agents", ["Name", "Id", "Type", "Model", "Desired", "Actual", "Task", "Tokens", "Cost", "Error"], _agent_rows(shell)))


def cmd_agent(shell, args: list[str]) -> None:
    agent = _resolve_agent(shell, args[0] if args else "")
    if agent is None:
        return
    shell.context_agent = agent
    if shell.session is not None:
        shell.session["context_agent"] = agent.get("id")
        save_session(shell.session)
    shell.note(f"Context is {agent.get('name')}. This does not start a task or change the agent.")
    shown = {key: agent.get(key) for key in ("name", "id", "type_key", "model", "desired_state", "actual_state", "tools", "token_limit", "budget_limit_micro")}
    shell.console.print(plain(str(shown), secrets=shell.secrets))


def cmd_create(shell, args: list[str]) -> None:
    if not shell.interactive:
        shell.warn("/create needs an interactive terminal.")
        return
    name = shell.ask("Name")
    types = sorted({item.get("type_key", "") for item in shell.client.agents()})
    shell.note("Specializations already on the server: " + ", ".join(types))
    type_key = shell.ask("Specialization (type_key)")
    description = shell.ask("Description", default="")
    model = shell.ask("Model name (uses the server's single endpoint, not a new provider)")
    token_limit = int(shell.ask("Token limit", default="4000") or "4000")
    budget = int(shell.ask("Money budget micro-units, 0 means no money cap", default="0") or "0")
    timeout = int(shell.ask("Timeout seconds", default="60") or "60")
    iterations = int(shell.ask("Max iterations", default="4") or "4")
    tools = [part for part in shell.ask("Tools, comma separated", default="list_tree,read_file,search").split(",") if part]
    payload = {
        "name": name,
        "type_key": type_key,
        "description": description,
        "model": model,
        "token_limit": token_limit,
        "budget_limit_micro": budget,
        "timeout_seconds": timeout,
        "max_iterations": iterations,
        "tools": tools,
    }
    shell.console.print_json(data=payload | {"desired_state": "DISABLED"})
    if not shell.confirm("Create this disabled agent?"):
        shell.note("Not created.")
        return
    created = shell.client.create_agent(payload)
    shell.note(f"Created {created.get('name')} id={created.get('id')} actual={created.get('actual_state')}")
    shell.refresh_cache()


def cmd_clone(shell, args: list[str]) -> None:
    if len(args) < 2:
        shell.warn("Usage: /clone <name> <new-name>")
        return
    agent = _resolve_agent(shell, args[0])
    if agent is None:
        return
    created = shell.client.clone_agent(agent["id"], args[1])
    shell.note(f"Clone {created.get('name')} is {created.get('actual_state')}.")
    shell.refresh_cache()


def cmd_enable(shell, args: list[str]) -> None:
    _simple_command(shell, args, "enable")


def cmd_disable(shell, args: list[str]) -> None:
    _simple_command(shell, args, "disable")


def cmd_pause(shell, args: list[str]) -> None:
    _simple_command(shell, args, "pause")


def cmd_resume(shell, args: list[str]) -> None:
    _simple_command(shell, args, "resume")


def cmd_delete(shell, args: list[str]) -> None:
    agent = _resolve_agent(shell, args[0] if args else _context_name(shell))
    if agent is None:
        return
    if not shell.confirm(f"Delete {agent.get('name')}? This is a soft delete."):
        shell.note("Not deleted.")
        return
    updated = shell.client.delete_agent(agent["id"])
    shell.note(f"Server says desired={updated.get('desired_state')} actual={updated.get('actual_state')}")
    if shell.context_agent and shell.context_agent.get("id") == agent.get("id"):
        shell.context_agent = None
    shell.refresh_cache()


def cmd_tasks(shell, args: list[str]) -> None:
    rows = _task_rows(shell, status=args[0] if args else None)
    shell.console.print(table("Tasks", ["Id", "Type", "Status", "Agent", "Duration", "Error"], rows))


def cmd_task(shell, args: list[str]) -> None:
    task = _resolve_task(shell, args[0] if args else "")
    if task is None:
        return
    shell.console.print(plain(f"{task.get('id')} {task.get('status')} error={task.get('error')}", secrets=shell.secrets))
    shell.console.print(plain(str(task.get("output")), secrets=shell.secrets))


def cmd_queue(shell, args: list[str]) -> None:
    cmd_tasks(shell, ["pending"])


def cmd_cancel(shell, args: list[str]) -> None:
    task = _resolve_task(shell, args[0] if args else "")
    if task is None:
        return
    if not shell.confirm(f"Cancel task {task.get('id')}?"):
        shell.note("Not cancelled.")
        return
    updated = shell.client.cancel_task(task["id"])
    shell.note(f"Server status={updated.get('status')}")


def cmd_history(shell, args: list[str]) -> None:
    rows = []
    for event in shell.client.audit()[:30]:
        rows.append([event.get("created_at", ""), event.get("action", ""), event.get("entity_type", ""), event.get("entity_id", "")])
    shell.console.print(table("Audit", ["When", "Action", "Type", "Id"], rows, secrets=shell.secrets))


def cmd_results(shell, args: list[str]) -> None:
    rows = []
    for task in shell.client.tasks():
        if task.get("status") not in {"succeeded", "failed", "interrupted", "cancelled"}:
            continue
        rows.append([str(task.get("id", ""))[:8], task.get("status"), plain(str(task.get("output"))[:80], secrets=shell.secrets)])
    shell.console.print(table("Results", ["Id", "Status", "Output"], rows, secrets=shell.secrets))


def cmd_models(shell, args: list[str]) -> None:
    rows = []
    seen = set()
    for agent in shell.client.agents():
        model = agent.get("model")
        if model in seen:
            continue
        seen.add(model)
        rows.append([model, "agent assignment", "server endpoint"])
    rows.append([shell.dialog_model or "(unset)", "this CLI dialogue only", "does not change agents"])
    shell.console.print(table("Models", ["Model", "Used for", "Provider"], rows))
    shell.note("The dialogue provider is separate from the model stored on each agent.")


def cmd_model(shell, args: list[str]) -> None:
    if args and args[0] == "agent":
        _model_agent(shell, args[1:])
        return
    if args and args[0] == "check":
        result = shell.client.check_model({})
        shell.note(
            f"ok={result.get('ok')} model={result.get('model')} "
            f"tokens={result.get('prompt_tokens')}+{result.get('completion_tokens')} "
            f"cost={result.get('cost_micro') if result.get('cost_micro') is not None else 'unknown'} "
            f"elapsed_ms={result.get('elapsed_ms')} error={result.get('error', '')}"
        )
        return
    if args and args[0] == "show":
        _model_show(shell)
        return
    if not args and shell.interactive:
        _model_wizard(shell)
        return
    _model_show(shell)


def _model_show(shell) -> None:
    catalog = shell.client.models()
    dialogue = catalog.get("dialogue") or {}
    shell.note(
        f"dialogue provider={dialogue.get('provider') or '-'} model={dialogue.get('model') or '-'} "
        f"key={'set' if dialogue.get('key_set') else 'missing'} fallback={dialogue.get('fallback_model') or '-'}"
    )
    rows = [
        [item.get("id"), item.get("auth") or "api", item.get("label")]
        for item in catalog.get("providers") or []
    ]
    shell.console.print(table("Providers", ["Id", "Auth", "Name"], rows))
    agent_rows = [[item.get("name"), item.get("model"), item.get("fallback_model") or ""] for item in catalog.get("agents") or []]
    shell.console.print(table("Agent models", ["Agent", "Model", "Fallback"], agent_rows))
    shell.note("Changing the dialogue model does not change these agent rows.")


def _chatgpt_sign_in(shell, spec: dict) -> None:
    from aifarm.cli.chatgpt_login import sign_in

    shell.note("A browser opens on this machine. Allow ChatGPT plan usage. Nothing is pasted, and the token is not printed.")
    try:
        signed = sign_in()
    except Exception as exc:
        shell.warn(str(exc))
        return
    if not signed.get("plan_usage"):
        shell.warn("Signed in, but plan usage was not granted. Nothing was saved.")
        return
    for row in signed.get("models") or []:
        shell.note(f"{row.get('slug')}  {row.get('display_name')}")
    model = shell.ask("Model slug from the list above")
    if not model:
        shell.warn("No model selected. Nothing was saved.")
        return
    if not shell.confirm("Save this ChatGPT sign-in as the lead model? Agent models stay unchanged."):
        shell.note("Not saved.")
        return
    saved = shell.client.save_connection(
        {
            "provider": "chatgpt",
            "model": model,
            "base_url": spec.get("default_base_url") or "",
            "fallback_model": "",
            "chatgpt": signed["chatgpt"],
            "use_for_dialogue": True,
        }
    )
    shell.dialog_model = saved.get("model") or model
    shell.save_dialog_model()
    shell.note("ChatGPT plan usage saved for the lead model. The token was not shown.")


def _model_agent(shell, args: list[str]) -> None:
    if len(args) < 2:
        shell.warn("Usage: /model agent <name> <model>")
        return
    agent = _resolve_agent(shell, args[0])
    if agent is None:
        return
    if not shell.confirm(f"Set only {agent.get('name')} to model {args[1]}?"):
        shell.note("Not changed.")
        return
    updated = shell.client.patch_agent(agent["id"], {"model": args[1]})
    shell.note(f"Server model for {updated.get('name')} is {updated.get('model')}. Dialogue model was not changed.")


def _model_wizard(shell) -> None:
    catalog = shell.client.models()
    providers = catalog.get("providers") or []
    if shell.answers:
        chosen = shell.answers.pop(0)
    else:
        from prompt_toolkit.shortcuts import radiolist_dialog

        chosen = radiolist_dialog(
            title="Provider",
            text="API key, or a subscription sign-in. A chat plan is not an API key.",
            values=[(item["id"], f"{item['label']} — {item['note']}") for item in providers],
        ).run()
    spec = next((item for item in providers if item["id"] == chosen), None)
    if spec is None:
        shell.warn("No provider selected.")
        return
    shell.note(spec["note"])
    if spec.get("sign_in") == "chatgpt":
        _chatgpt_sign_in(shell, spec)
        return
    if spec.get("sign_in") == "grok":
        _grok_sign_in(shell)
        return
    if spec.get("sign_in") in {"openrouter", "poe"}:
        mode = shell.ask("sign-in or key", default="sign-in")
        if mode.strip().lower() in {"sign-in", "signin", "account"}:
            _account_sign_in(shell, spec["id"])
            return
    base_url = shell.ask("Base URL", default=spec.get("default_base_url") or "")
    model = shell.ask("Model name")
    fallback = shell.ask("Fallback model on the same provider", default="")
    api_key = None
    if spec.get("key_required"):
        api_key = shell.ask_secret("API key")
        if not api_key:
            shell.warn("No key entered. Nothing was saved.")
            return
    body = {
        "provider": spec["id"],
        "model": model,
        "base_url": base_url,
        "fallback_model": fallback,
        "api_key": api_key,
    }
    shell.note("One short live check will ask the provider to reply pong.")
    result = shell.client.check_model(body)
    shell.note(
        f"ok={result.get('ok')} text={result.get('text') or result.get('error')} "
        f"elapsed_ms={result.get('elapsed_ms')}"
    )
    if not shell.confirm("Save this as the dialogue model? Other agents stay unchanged."):
        shell.note("Not saved.")
        return
    body["use_for_dialogue"] = True
    saved = shell.client.save_connection(body)
    shell.dialog_model = saved.get("model") or model
    shell.save_dialog_model()
    shell.note("Dialogue model saved. The key is not shown.")


def cmd_providers(shell, args: list[str]) -> None:
    if args[:1] == ["remove"]:
        if len(args) != 2:
            shell.warn("Usage: /providers remove <id>")
            return
        if not shell.confirm("Remove this saved connection? The secret is deleted."):
            shell.note("Not removed.")
            return
        shell.client.delete_connection(args[1])
        shell.note("Connection removed.")
        return
    catalog = shell.client.connections()
    rows = [
        [item.get("id"), item.get("auth") or "api", item.get("sign_in") or "-", item.get("label")]
        for item in catalog.get("providers") or []
    ]
    shell.console.print(table("Providers", ["Id", "Auth", "Sign-in", "Name"], rows))
    saved = [
        [
            item.get("id"),
            item.get("provider"),
            item.get("model") or "-",
            "yes" if item.get("ready") else "no",
            "yes" if item.get("selected") else "",
        ]
        for item in catalog.get("connections") or []
    ]
    shell.console.print(table("Connections", ["Id", "Provider", "Model", "Ready", "Dialogue"], saved))
    shell.note("A chat plan is not an API key. Agent cards are unchanged until /model agent.")


def _grok_sign_in(shell) -> None:
    import time

    started = shell.client.connection_sign_in({"provider": "grok", "action": "start"})
    shell.note("Sign in with Grok. Open the URL and confirm the code. The token is not printed.")
    shell.note(str(started.get("verification_uri") or ""))
    shell.note("Code: " + str(started.get("user_code") or ""))
    deadline = time.time() + int(started.get("expires_in") or 600)
    interval = max(1, int(started.get("interval") or 5))
    attempt = str(started.get("attempt_id") or "")
    while time.time() < deadline:
        time.sleep(interval)
        status = shell.client.connection_sign_in({"provider": "grok", "action": "poll", "attempt_id": attempt})
        if status.get("status") == "authorized":
            _finish_sign_in(shell, "grok", attempt)
            return
        interval = max(1, int(status.get("interval") or interval))
    shell.client.connection_sign_in({"provider": "grok", "action": "cancel", "attempt_id": attempt})
    shell.warn("Grok sign-in timed out. Nothing was saved.")


def _account_sign_in(shell, provider: str) -> None:
    from aifarm.cli.account_login import Loopback

    import webbrowser

    loop = Loopback()
    started = None
    try:
        started = shell.client.connection_sign_in(
            {"provider": provider, "action": "start", "redirect_uri": loop.redirect}
        )
        url = str(started.get("authorization_url") or "")
        shell.note("Continue in the browser. The key is not printed.")
        shell.note(url)
        webbrowser.open(url)
        code = loop.wait(str(started.get("state") or ""))
    except Exception as exc:
        shell.warn(str(exc))
        if isinstance(started, dict) and started.get("attempt_id"):
            try:
                shell.client.connection_sign_in(
                    {"provider": provider, "action": "cancel", "attempt_id": started["attempt_id"]}
                )
            except Exception:
                pass
        return
    finally:
        loop.close()
    exchanged = shell.client.connection_sign_in(
        {
            "provider": provider,
            "action": "exchange",
            "attempt_id": started.get("attempt_id"),
            "code": code,
            "state": started.get("state"),
        }
    )
    _finish_sign_in(shell, provider, str(exchanged.get("attempt_id") or started.get("attempt_id") or ""))


def _finish_sign_in(shell, provider: str, attempt_id: str) -> None:
    model = shell.ask("Model name")
    if not model:
        shell.client.connection_sign_in({"provider": provider, "action": "cancel", "attempt_id": attempt_id})
        shell.warn("No model selected. Nothing was saved.")
        return
    if not shell.confirm("Save this sign-in as the dialogue model? Agent models stay unchanged."):
        shell.client.connection_sign_in({"provider": provider, "action": "cancel", "attempt_id": attempt_id})
        shell.note("Not saved.")
        return
    saved = shell.client.connection_sign_in(
        {
            "provider": provider,
            "action": "finish",
            "attempt_id": attempt_id,
            "model": model,
            "use_for_dialogue": True,
        }
    )
    shell.dialog_model = saved.get("model") or model
    shell.save_dialog_model()
    shell.note("Sign-in saved. The secret was not shown.")
    result = shell.client.check_model({})
    shell.note(
        f"ok={result.get('ok')} text={result.get('text') or result.get('error')} elapsed_ms={result.get('elapsed_ms')}"
    )


def cmd_budget(shell, args: list[str]) -> None:
    report = shell.client.usage()
    farm = report.get("farm") or {}
    shell.note(
        f"tokens in={farm.get('prompt_tokens')} out={farm.get('completion_tokens')} "
        f"known_cost_micro={money(farm.get('cost_known_micro'))} cost={money(farm.get('cost_micro'))} "
        f"unknown_calls={farm.get('unknown_cost_calls')}"
    )
    rows = []
    for row in report.get("by_agent") or []:
        rows.append([row.get("key"), row.get("prompt_tokens"), row.get("completion_tokens"), money(row.get("cost_micro"))])
    shell.console.print(table("Usage by agent", ["Agent", "In", "Out", "Cost"], rows))


def cmd_services(shell, args: list[str]) -> None:
    rows = [[item.get("name"), item.get("stack"), item.get("analysis_enabled")] for item in shell.client.services()]
    shell.console.print(table("Services", ["Name", "Stack", "Analysis"], rows))


def cmd_profiles(shell, args: list[str]) -> None:
    rows = [[item.get("name")] for item in shell.client.profiles()]
    shell.console.print(table("Profiles", ["Name"], rows))


def cmd_profile(shell, args: list[str]) -> None:
    if not args:
        shell.warn("Usage: /profile <name>")
        return
    preview = shell.client.preview_profile(args[0])
    rows = []
    for change in preview.get("changes") or []:
        rows.append([change.get("name"), change.get("from_actual"), change.get("target_desired"), change.get("command")])
    shell.console.print(table(f"Preview {args[0]}", ["Agent", "Actual now", "Target desired", "Command"], rows))
    shell.note("Tasks already running keep going until the lifecycle command cancels or pauses them.")
    if not shell.confirm(f"Apply profile {args[0]}?"):
        shell.note("Not applied.")
        return
    result = shell.client.apply_profile(args[0])
    shell.note(f"Applied. errors={result.get('errors')}")
    shell.refresh_cache()


def cmd_events(shell, args: list[str]) -> None:
    rows = shell.client.audit()
    fresh = []
    for event in rows:
        stamp = str(event.get("created_at") or "")
        if shell.events_cursor and stamp <= shell.events_cursor:
            continue
        fresh.append(event)
    if rows:
        stamps = [str(event.get("created_at") or "") for event in rows]
        shell.events_cursor = max(stamps)
    if not fresh:
        shell.note("No new audit events.")
        return
    for event in reversed(fresh[:40]):
        shell.console.print(plain(
            f"[{event.get('created_at', '')}] {event.get('action')} {event.get('entity_type')} {event.get('entity_id')}",
            secrets=shell.secrets,
        ))


def cmd_approvals(shell, args: list[str]) -> None:
    rows = [[item.get("id"), item.get("status"), item.get("task_id")] for item in shell.client.approvals()]
    shell.console.print(table("Approvals", ["Id", "Status", "Task"], rows))


def cmd_stop(shell, args: list[str]) -> None:
    shell.warn("This turns on the farm kill switch. It is not Ctrl+C. Protected services are not part of this command.")
    typed = shell.ask("Type stop to confirm", default="")
    if typed != "stop":
        shell.note("Not stopped.")
        return
    result = shell.client.kill()
    shell.note(f"Server kill_switch={result.get('kill_switch')}")


def cmd_new(shell, args: list[str]) -> None:
    title = " ".join(args) or "session"
    shell.session = create_session(shell.connection_name, title)
    shell.context_agent = None
    shell.note(f"Session {shell.session['id']} {title}")


def cmd_sessions(shell, args: list[str]) -> None:
    rows = [[item.get("id"), item.get("title"), item.get("updated_at")] for item in list_sessions()]
    shell.console.print(table("Sessions", ["Id", "Title", "Updated"], rows))


def cmd_session(shell, args: list[str]) -> None:
    if args and args[0] == "clear":
        if shell.session is None:
            shell.warn("No session.")
            return
        if not shell.confirm("Clear this session's messages?"):
            shell.note("Not cleared.")
            return
        from aifarm.cli.sessions import clear_messages

        clear_messages(shell.session)
        shell.note("Messages cleared. Server tasks were not touched.")
        return
    if not args:
        shell.warn("Usage: /session <id> or /session clear")
        return
    found = get_session(args[0])
    if found is None:
        shell.warn("No local session with that id.")
        return
    shell.session = found
    shell.note(f"Resumed {found['id']} {found.get('title')}")


def cmd_rename(shell, args: list[str]) -> None:
    if shell.session is None or not args:
        shell.warn("Usage: /rename <title> inside a session.")
        return
    shell.session["title"] = " ".join(args)
    save_session(shell.session)
    shell.note("Renamed.")


def cmd_export(shell, args: list[str]) -> None:
    if shell.session is None:
        shell.warn("No session.")
        return
    kind = "json" if args and args[0] == "json" else "md"
    shell.console.print(export_session(shell.session, kind), markup=False)


def _simple_command(shell, args: list[str], command: str) -> None:
    agent = _resolve_agent(shell, args[0] if args else _context_name(shell))
    if agent is None:
        return
    updated = shell.client.command(agent["id"], command)
    shell.note(
        f"Server confirmed {updated.get('name')} desired={updated.get('desired_state')} actual={updated.get('actual_state')}"
    )
    shell.refresh_cache()
    if shell.context_agent and shell.context_agent.get("id") == updated.get("id"):
        shell.context_agent = updated


def _resolve_agent(shell, token: str):
    agents = shell.client.agents()
    if not token and shell.context_agent:
        return shell.context_agent
    matches = [
        agent
        for agent in agents
        if agent.get("name") == token or str(agent.get("id", "")).startswith(token) or agent.get("type_key") == token
    ]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        shell.warn(f"No agent matches {token!r}.")
        return None
    shell.warn("That matches more than one agent. Use the name or an id prefix.")
    return None


def _resolve_task(shell, token: str):
    matches = [task for task in shell.client.tasks() if str(task.get("id", "")).startswith(token)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        shell.warn("No task matches that prefix.")
        return None
    shell.warn("That prefix matches more than one task.")
    return None


def _agent_rows(shell) -> list[list[object]]:
    agents = shell.client.agents()
    tasks = shell.client.tasks()
    usage = {row.get("key"): row for row in (shell.client.usage().get("by_agent") or [])}
    current = {}
    errors = {}
    for task in tasks:
        agent_id = task.get("assigned_agent_id")
        if task.get("status") in {"running", "claimed"}:
            current[agent_id] = str(task.get("id", ""))[:8]
        if task.get("error") and agent_id not in errors:
            errors[agent_id] = task.get("error")
    rows = []
    for agent in agents:
        if agent.get("deleted_at"):
            continue
        spent = usage.get(agent.get("id")) or {}
        rows.append(
            [
                agent.get("name"),
                str(agent.get("id", ""))[:8],
                agent.get("type_key"),
                agent.get("model"),
                agent.get("desired_state"),
                agent.get("actual_state"),
                current.get(agent.get("id"), ""),
                (spent.get("prompt_tokens") or 0) + (spent.get("completion_tokens") or 0),
                money(spent.get("cost_micro")),
                errors.get(agent.get("id"), ""),
            ]
        )
    return rows


def _task_rows(shell, status: str | None) -> list[list[object]]:
    names = {agent.get("id"): agent.get("name") for agent in shell.client.agents()}
    rows = []
    for task in shell.client.tasks():
        if status and task.get("status") != status:
            continue
        rows.append(
            [
                str(task.get("id", ""))[:8],
                task.get("task_type"),
                task.get("status"),
                names.get(task.get("assigned_agent_id"), ""),
                _duration(task),
                task.get("error") or "",
            ]
        )
    return rows


def _duration(task: dict) -> str:
    start = _parse_time(task.get("started_at"))
    end = _parse_time(task.get("finished_at")) or datetime.now().astimezone()
    if start is None:
        return "--"
    seconds = int((end - start).total_seconds())
    if seconds < 0:
        return "--"
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _context_name(shell) -> str:
    if shell.context_agent:
        return str(shell.context_agent.get("name") or "")
    return ""


def _worker_text(heartbeat) -> str:
    if not heartbeat:
        return "no heartbeat (the API has not seen a worker tick)"
    parsed = _parse_time(heartbeat)
    if parsed is None:
        return f"heartbeat {heartbeat}"
    age = int((datetime.now().astimezone() - parsed).total_seconds())
    if age > 30:
        return f"stale ({age}s since last tick)"
    return f"tick {age}s ago"


def _client_version() -> str:
    from aifarm import __version__

    return __version__
