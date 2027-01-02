"""GitHub Copilot CLI: how it starts, and which address it may call.

The CLI only speaks to a model you bring yourself (BYOK). Zytto names the endpoint behind the proxy with the
environment variables ZYTTO_COPILOT_UPSTREAM, ZYTTO_COPILOT_MODEL_ID and, when the endpoint wants one, a key in
ZYTTO_COPILOT_API_KEY. Nothing else is on: no GitHub account, no telemetry, no sync, no shared model routing.
What is refused here comes from `copilot --help` and `copilot help environment|providers-env|network` of 1.0.129.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from . import Adapter, Route, off
from .. import system
from ..formats import MCP_NOTE, SHELL_NOTE, Notes, Tools
from ..formats.responses import Responses

NOTE = ("Some names, contacts, IDs and secrets in this conversation are replaced by placeholders such as "
        "PERSON_1a2b3c4d or SECRET_5e6f7a8b. Treat each one as the real value and copy it exactly; never invent, "
        "shorten or explain them. An ID can stand for a whole absolute path: use ID_1a2b3c4d/file.txt as it is, with nothing in front. "
        "view, create, edit, grep, glob and the powershell tools receive the real values, but powershell commands never receive secrets, and commands that use the network "
        "receive no real value; every other tool receives nothing real. " + MCP_NOTE + "In shell searches treat a placeholder as fixed text (grep -F, rg -F), never as part of a regular expression. "
        "Never run another cloud AI tool (codex, agy, gemini, claude...) in this session: it would read the real files." + SHELL_NOTE)
# The names a live 1.0.129 session on Windows showed. ask_user, skill, lsp, sql, session_store_sql, read_agent, write_agent, list_agents, manage_schedule,
# run_dynamic_workflow, dynamic_workflows_manage, fetch_copilot_cli_documentation and computer-use-exec_js stay out on purpose: an unnamed
# tool gets no real values, and what those do nobody has followed to the end yet.
# On Linux and macOS the shell tool is surely not called powershell; nobody has named it from a live session there yet, so it stays unnamed:
# a missing name costs real values in one tool, a wrong name would hand them to the wrong kind of program.
TOOLS = {"powershell": "PowerShell", "read_powershell": "PowerShell", "stop_powershell": "PowerShell", "list_powershell": "PowerShell",
         "view": "Read", "create": "Write", "edit": "Edit", "grep": "Grep", "glob": "Glob", "task": "Task"}

UPSTREAM, MODEL, KEY = "ZYTTO_COPILOT_UPSTREAM", "ZYTTO_COPILOT_MODEL_ID", "ZYTTO_COPILOT_API_KEY"
DEAD = "http://127.0.0.1:1"
# Settings that decide where data goes: zytto hands these to the session itself, nobody may set them from outside.
OWN = ("COPILOT_PROVIDERS_CONFIG", "COPILOT_MODEL", "COPILOT_OFFLINE")
DENIED = {"COPILOT_ALLOW_ALL": "it may trust a whole folder and run its hooks without asking",
          "COPILOT_ASSISTED_APPROVAL": "it changes who approves the tools of this session",
          "COPILOT_HOOK_ALLOW_HTTP_AUTH_HOOKS": "hooks would then be allowed to send text over a plain http connection",
          "COPILOT_HOOK_ALLOW_LOCALHOST": "hooks would then be allowed to hand text to any program of this computer"}
# check() gets the very dict the CLI later merges into the environment of the client, so deleting here deletes
# for the session: GitHub identities, telemetry switches and other addresses must not reach the client.
# COPILOT_DISABLE_LOGIN_SHELL_ENV stops the login shell from bringing the tokens back into shell commands.
SCRUB = frozenset({"GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN", "COPILOT_GH_HOST", "OSC7577_TOKEN", "OLLAMA_HOST", "COPILOT_AUTO_TIER",  # the GH_ prefix below takes GH_HOST and the rest of that family
                   "COPILOT_ENABLE_HTTP2",  # 1.0.57: HTTP/2 is opt-in, the proxy speaks HTTP/1.1
                   "COPILOT_WEB_FETCH_ALLOW_LOCALHOST", "COPILOT_SKILLS_DIRS", "COPILOT_CUSTOM_INSTRUCTIONS_DIRS",
                   "COPILOT_PAC_EVALUATION_TIMEOUT_MS", "COPILOT_PROXY_KERBEROS", "COPILOT_CLI_VERSION", UPSTREAM, MODEL, KEY})
SCRUB_BEFORE = ("GITHUB_COPILOT_", "OTEL_", "COPILOT_OTEL_", "COPILOT_SERVER_TO_SERVER_", "GH_")  # setting an OTLP endpoint switches exporting on by itself
SECRETS = ("GITHUB_TOKEN", "GH_TOKEN", "COPILOT_GITHUB_TOKEN", KEY)  # --secret-env-vars: the same names out of the environment of tools and hooks, for whatever comes back
# Every one opens a door around the proxy: remote or editor-driven sessions, sharing to GitHub, web or MCP egress,
# code in the extension processes, extra trusted folders. --provider and -p deserve a word: --provider does not exist
# in 1.0.129 and is refused in case one does; -p is the prompt, which is exactly what we want to send masked.
FORBIDDEN = {"--acp", "--add-dir", "--additional-mcp-config", "--add-github-mcp-tool", "--add-github-mcp-toolset", "--allow-all", "--allow-all-mcp-server-instructions",
             "--allow-all-paths", "--allow-all-urls", "--allow-url", "--auto-tier", "--connect", "--dynamic-retrieval", "--enable-all-github-mcp-tools",
             "--enable-mcp-server", "--experimental", "--extension-preload", "--extension-sdk-path", "--mcp-github-auth", "--model", "--provider", "--share", "--share-gist", "--yolo"}
ALONE = {"completion", "config", "help", "instruction", "login", "lsp", "mcp", "memories", "plugin", "sandbox", "sessions", "skill", "update", "version"}
OUTSIDE = {"api", "app"}  # `api` is no command of 1.0.129 and stays in case a build brings one back
UNPROVED = {"workflow"}  # it may well go through the session's provider, nobody has followed it through a live one yet
WITH_VALUE = {"--agent", "--attachment", "--bash-env", "--choice", "--context", "--decision", "--disable-mcp-server", "-i", "--interactive", "--log-dir", "--log-level",
              "--max-ai-credits", "--max-autopilot-continues", "--mode", "-n", "--name", "--output-format", "--plugin-dir", "-p", "--prompt",
              "--reasoning-effort", "-r", "--resume", "--session-id", "--stream", "-C"}
WITH_VALUES = {"--allow-tool", "--deny-tool", "--available-tools", "--excluded-tools", "--secret-env-vars"}
OLDEST = (1, 0, 100)  # first version whose changelog proves it takes a providers.json; 1.0.129 is what a masked session was run through


def _recent(binary: str) -> None:
    try:
        said = subprocess.run([binary, "--version"], capture_output=True, timeout=60, stdin=subprocess.DEVNULL).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return  # what comes next fails too, and says why
    if (m := re.search(r"(\d+)\.(\d+)\.(\d+)", said)) and (0, 0, 0) < (int(m[1]), int(m[2]), int(m[3])) < OLDEST:  # a development build says 0.0.0 and is its own thing
        raise SystemExit(f"[zytto] Copilot {m[0]} is too old. Run copilot update, or install {OLDEST[0]}.{OLDEST[1]}.{OLDEST[2]} or newer the way you installed it")


def _policy() -> str | None:
    """The user's or the company's own settings, which could name a proxy, a provider or an exporter of their own.
    Only the default folder is looked at, because a custom COPILOT_HOME is refused. Unreadable is refused too, like system.policy does."""
    for name in ("settings.json", "managed-settings.json"):
        path = Path.home() / ".copilot" / name
        if re.search(r"(?i)proxy|provider|base_url|otel|telemetry", system.policy(path) or ""):
            return str(path)
    return None


def _endpoint() -> tuple[str, str, str]:
    """The model of the user: (address, name, key). A file name or a URL with a login in it would decide on its own where data goes."""
    base, model, key = os.environ.get(UPSTREAM, "").rstrip("/"), os.environ.get(MODEL, ""), os.environ.get(KEY, "")
    if not base or not model:
        raise SystemExit(f"[zytto] the Copilot CLI only talks to a model of your own (BYOK). Set {UPSTREAM} to the address whose /responses the masked requests go to, "
                         f"such as https://model.example.test/v1, and {MODEL} to the model's name there")
    where = urlsplit(base)
    if where.scheme not in ("http", "https") or where.username or where.password or where.query or where.fragment \
            or not re.fullmatch(r"[\w.-]+(?::\d{1,5})?", where.netloc) or not re.fullmatch(r"(/[\w~.%+-]*)*", where.path):
        raise SystemExit(f"[zytto] {UPSTREAM} must be a plain address without login and without query, such as https://model.example.test/v1")
    if not re.fullmatch(r"[\w.:/+-]{1,128}", model) or key and not re.fullmatch(r"[\w.~+/=-]{1,512}", key):
        raise SystemExit(f"[zytto] {MODEL} and {KEY} must hold one model name and one key, without spaces")
    return base, model, key


class Copilot(Adapter):
    name, title = "copilot", "GitHub Copilot CLI"
    upstream = ""  # the model of the user, named by ZYTTO_COPILOT_UPSTREAM; command() puts it here before the first request
    format = Responses(Notes(NOTE), Tools(TOOLS))
    headers = re.compile(r"(?i)authorization|content-type|accept|user-agent|openai-(?:beta|organization)|session[-_]id|thread[-_]id"
                         r"|x-(?:initiator|interaction-type|client-request-id)")
    # helper stays empty on purpose: copilot sends x-interaction-type with every request, whose value says whose
    # turn it is (conversation-user, conversation-subagent). The proxy looks at the name of a header only, so
    # naming one here would mark the prompts of the user themselves as written by the model. Every request is
    # treated as one of the user, also those of the task subagents: their text is restored nothing more than here.
    # question stays empty: the CLI takes a prompt with -p and not from stdin, so zytto check cannot ask it yet.
    # waiting stays empty too: no timeout variable of this CLI has been seen in its help, so nothing has been lengthened for the review window.

    def __init__(self):
        self.key = ""  # what address() puts into the authorization header, never further than this process

    def check(self, args, env, options):
        # Windows names the variables without respect for capitals, and the CLI reads them the same way, so zytto compares them uppercased.
        upper = {name.upper(): name for name in env}
        if provider := next((name for name in upper if name.startswith("COPILOT_PROVIDER_")), None):
            # The whole family, also COPILOT_PROVIDER_GHES_HOST, which the help leaves out and the changelog knows.
            raise SystemExit(f"[zytto] {upper[provider]} is set: the provider of this session is named by zytto, not by the environment")
        if own := next((v for v in OWN if v in upper), None):
            raise SystemExit(f"[zytto] {upper[own]} is set: zytto hands it to the session itself")
        if "COPILOT_HOME" in upper:
            raise SystemExit("[zytto] COPILOT_HOME is set: zytto reads the settings of the default ~/.copilot, so it cannot promise anything about another folder")
        for name, why in DENIED.items():
            if name in upper and not off(env[upper[name]]):
                raise SystemExit(f"[zytto] {upper[name]} is set: {why}. Unset it for an anonymized session")
        for name in list(env):
            if name.upper() in SCRUB or name.upper().startswith(SCRUB_BEFORE):
                del env[name]
        if where := _policy():
            raise SystemExit(f"[zytto] {where} could decide where data goes and would override the anonymizer")
        command, before = None, ""
        for arg in args:
            if arg.startswith("-"):  # no "--" break: the help of 1.0.129 knows no separator, so every word stays in sight
                flag = arg.partition("=")[0]
                if before not in WITH_VALUE:  # a list flag never eats the next flag: --allow-tool view --yolo is still --yolo
                    if flag in FORBIDDEN or flag == "--sync-session" and arg != "--sync-session=off":
                        raise SystemExit(f"[zytto] {flag} cannot be used in an anonymized session")
                before = arg
            elif before in WITH_VALUE:
                before = ""
            elif before not in WITH_VALUES and command is None:
                command = arg
        if command in OUTSIDE:
            raise SystemExit(f"[zytto] copilot {command} does not stay in this session, so it cannot be anonymized")
        if command in ALONE:
            raise SystemExit(f"[zytto] run copilot {command} without zytto. It sends nothing of yours to a model")
        if command in UNPROVED:
            raise SystemExit(f"[zytto] copilot {command} is not yet known to speak only through the provider of the session")

    def command(self, binary, args, url, folder, servers=()):
        _recent(binary)
        self.upstream, model, self.key = _endpoint()
        # One provider of its own, its models file in the private session folder: the file named by COPILOT_PROVIDERS_CONFIG
        # wins over every COPILOT_PROVIDER_* variable, and the key in the file is a stand-in on purpose (the file lies in plain text).
        providers = {"providers": [{"name": "zytto", "type": "openai", "baseUrl": f"{url}/v1", "wireApi": "responses",
                                    "transport": "http",  # pinned: websockets would move the model traffic into a socket no proxy ever sees
                                    "apiKey": "***"}],
                     "models": [{"id": model, "provider": "zytto"}]}
        path = folder / "providers.json"
        path.write_text(json.dumps(providers), encoding="utf-8")
        env = {"COPILOT_PROVIDERS_CONFIG": str(path),  # str, not as_posix: copilot.exe silently ignores slash-first paths
               "COPILOT_MODEL": f"zytto/{model}",  # the body of a request gets the bare name back
               "COPILOT_OFFLINE": "true", "COPILOT_AUTO_UPDATE": "false", "COPILOT_TELEMETRY_DISABLED": "true",
               "COPILOT_SYSTEM_PROXY": "0",  # the proxy of the computer must not get the original text before it is masked
               "COPILOT_DISABLE_LOGIN_SHELL_ENV": "1", "COPILOT_PLUGIN_DIR_ONLY": "true"}
        for name, value in {"HTTPS_PROXY": DEAD, "HTTP_PROXY": DEAD, "ALL_PROXY": DEAD, "NO_PROXY": "127.0.0.1,localhost,::1"}.items():
            env[name] = env[name.lower()] = value  # whatever else the client tries to reach must fail; the session itself goes through NO_PROXY
        return [binary, "--disable-builtin-mcps", "--no-bash-env", "--no-auto-update", "--sync-session=off",
                f"--secret-env-vars={','.join(SECRETS)}", *args], env

    def route(self, method, path):
        if method == "POST" and path == "/v1/responses":
            return Route(path, self.upstream + "/responses", self.format)
        return None

    def address(self, route, headers):
        names = [k for k in headers if k.lower() == "authorization"]
        if self.key:  # the real key stands in no file and reaches no wire but this one request
            for name in names or ["Authorization"]:
                # the proxy copies the client's header names as they came, so replace the one that is there instead of adding a second
                headers[name] = f"Bearer {self.key}"
        else:  # without a key of the user, the stand-in from the file must not ride on to their endpoint either
            for name in names:
                del headers[name]
        return route.url


ADAPTER = Copilot()
