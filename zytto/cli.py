"""zytto claude [options] [claude arguments]
zytto agy [options] [agy arguments]
zytto codex [options] [codex arguments]
zytto copilot [options] [copilot arguments]
For the options of the client itself: claude --help, agy --help, codex --help, copilot --help

Runs one session of Claude Code, Antigravity CLI, Codex CLI or GitHub Copilot CLI through the local proxy. Private values are hidden by themselves. If Zytto is not sure, a window asks you.
A menu at the start lets you choose the mode: Documents, with AI, or Code, with dictionaries.
  --no-review      never ask, only hide
  --zytto-strict   also mask dates, locations, institutions and partial names in prompts and documents;
                   not with --no-review or --zytto-images
  --zytto-ai       Documents mode, without the menu: AI finds names, companies and addresses. Also used where nobody can choose,
                   as in scripts
  --zytto-code     Code mode, without the menu. ALPHA, for source code: hide every word that is in no dictionary and every long number, without AI.
                   Not with --zytto-strict, --zytto-images or --zytto-scan. See zytto config
  --zytto-max      Max mode, without the menu. ALPHA: AI and dictionaries together, with all dates and places, and without questions.
                   Not with --zytto-strict, which it includes, or --zytto-images
  --zytto-scan[=FOLDER]
                   first check the documents in the folder (default: this one) and pick the values to hide
  --zytto-images   send images and PDFs as they are, unchecked (normally only their masked text is sent);
                   Claude only
  --zytto-log      keep a copy of every request with conversation content as sent, to see what the provider gets;
                   deletes those of sessions that have ended
  --zytto-type     restore non-secret values for typing in matching Hyprland windows (Linux)
  --zytto-preview  approve the final JSON of each model request in a local window

zytto setup [--documents | --no-documents] [--models]
                   Download what is missing, or check it after an update. Asks whether to add PDFs and images.
                   --models: also the AI models for Documents and Max, which otherwise come when you first choose one of them
zytto mail         Set up your mail for the clients: only for reading, and anonymized.
zytto mcp          Choose the MCP servers to use. A new one is off until you tick it. Every start shows this list too, with your last choice.
zytto config       Choose what --zytto-code hides, such as dates, and which files with rules and words it uses.
zytto hide [WORD ...]  Always hide these words, in every mode, such as a client called Bluebird. Without a word it asks for them.
                   --list: see and remove them
zytto update       Install the newest version. Sessions only tell you when there is one (ZYTTO_NO_UPDATE_CHECK=1 turns that off).
zytto forget [--all]: remove one saved decision interactively or reset all decisions
zytto clear [--yes]  Delete everything saved on this computer: key, choices, scan history, cache, logs and leftover
                   temporary files. Asks first. The models stay.
zytto check        Look for private values that got through in the last session with --zytto-log: the same AI says
                   what it saw, and you get a report with invented values.
zytto watch [--history] [--clear]  Show complete logged model bodies, including repeated content.
zytto scan [--all] [FOLDER or FILES]: only the check; the choices apply to every later session
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from dataclasses import replace
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

from . import MODELS, STATE, WINDOWS, adapters, adopt_old_data, code as code_mode, system
from .clear import running
from .engine import Engine, SpanCache, load_key

REMOTE_FLAGS = {"--cloud", "--remote", "--teleport", "--remote-control", "--rc", "--environment"}


def say(text: str) -> None:
    print(f"\033[2m[zytto] {text}\033[0m" if sys.stderr.isatty() else f"[zytto] {text}", file=sys.stderr, flush=True)


# Every option of a session, with what it does beyond masking in the words of the line shown at the start.
IN_USE = {"--zytto-images": "images and PDFs are sent UNCHECKED", "--zytto-log": "requests are saved here in plain text",
          "--zytto-type": "real values can be typed into windows", "--no-review": "no questions about doubtful values", "--zytto-strict": "strict masking",
          code_mode.AI: "Documents mode, with AI", code_mode.OPTION: code_mode.IN_USE,
          code_mode.MAX: "Max mode, ALPHA, with AI and dictionaries, everything doubtful is hidden",
          "--zytto-preview": "every request waits for your approval"}


def summary(options: set[str]) -> str:
    from .update import source
    folder = source()
    return (f"local source in {folder}, " if folder else f"version {version('zytto')}, ") + ("; ".join(text for flag, text in IN_USE.items() if flag in options) or "standard masking with questions")


def load_engine(models: bool = True) -> tuple[Engine, bytes]:
    """models: False for a mode that works without AI."""
    if not all((MODELS / f).exists() for f in ("ocr/osd.traineddata", "fzf.exe" if WINDOWS else "fzf")):
        raise SystemExit("[zytto] setup is not complete. Run: zytto setup")
    if not models:
        key = load_key(STATE)
        return Engine([], key), key
    from .setup import offer_models
    offer_models()
    say("loading Rizzo and GLiNER2...")
    import logging
    logging.getLogger("transformers").setLevel(logging.ERROR)
    from .detectors import Gliner, Rizzo
    key = load_key(STATE)
    return Engine([Rizzo(), Gliner()], key, SpanCache(STATE / "spans.sqlite", key)), key


def _forget(args: list[str]) -> int:
    from . import scan
    with running(STATE):
        return scan.forget(args)


def _hide(args: list[str]) -> int:
    from . import hide
    with running(STATE):
        return hide.main(args)


def _scan(args: list[str]) -> int:
    from . import scan
    with running(STATE):
        engine, key = load_engine()
        return scan.main(args, engine, key, say)


# Everything but a session. Imported only when used: a session must start fast.
COMMANDS = {
    "setup": lambda args: import_module(".setup", __package__).main(args),
    "mail": lambda args: import_module(".mail", __package__).main(args),
    "mcp": lambda args: import_module(".mcp", __package__).main(args),
    "config": lambda args: import_module(".code.config", __package__).main(args),
    "update": lambda args: import_module(".update", __package__).main(args),
    "check": lambda args: import_module(".leaks", __package__).main(args),
    "watch": lambda args: import_module(".watch", __package__).main(args),
    "clear": lambda args: import_module(".clear", __package__).main(args),
    "hide": _hide,
    "forget": _forget,
    "scan": _scan,
    "pick": lambda args: import_module(".scan", __package__).answer_window(Path(args[0])),  # the review window
}


def parse(argv: list[str]) -> tuple[set[str], list[str], list[str]]:
    """(options of Zytto, folders to scan first, everything else)"""
    options, to_scan, rest = set(), [], []
    for arg in argv:
        name, _, value = arg.partition("=")
        if arg in IN_USE:
            options.add(arg)
        elif arg == "--zytto-gmail":
            say("--zytto-gmail is gone. Set up your mail once with zytto mail")
        elif name == "--zytto-scan":
            to_scan.append(value or ".")
        elif arg.startswith(("--zytto", "--anon")):
            raise SystemExit(f"[zytto] unknown option {arg}. See zytto --help")
        else:
            rest.append(arg)
    return options, to_scan, rest


def program(adapter: adapters.Adapter, args: list[str]) -> str:
    """The client itself, if it can be started with these arguments."""
    binary = adapter.find()
    if not binary:
        raise SystemExit(f"[zytto] {adapter.name} not found")
    if WINDOWS and binary.lower().endswith((".cmd", ".bat")) and any(re.search(r'[&|<>^%!"\r\n]', a) for a in args):
        # cmd.exe would run part of such an argument as a command.
        raise SystemExit(f"[zytto] {binary} is a batch file and cannot take these arguments safely. Install the native {adapter.name}, or type the prompt in the session")
    return binary


def check_options(options: set[str], adapter: adapters.Adapter) -> None:
    """Raises SystemExit if they do not go together, or do not work here."""
    images, strict, review = "--zytto-images" in options, "--zytto-strict" in options, "--no-review" not in options
    if images and not adapter.format.images:
        raise SystemExit(f"[zytto] {adapter.name} always converts PDFs and images locally")
    if "--zytto-type" in options and images:
        raise SystemExit("[zytto] typing requires local image conversion")
    if "--zytto-type" in options and (WINDOWS or system.MACOS):
        raise SystemExit("[zytto] --zytto-type works with Hyprland on Linux only")
    if strict and not review:
        raise SystemExit("[zytto] strict mode needs the review, so it cannot be combined with --no-review")
    if strict and images:
        raise SystemExit("[zytto] strict mode cannot send unchecked attachments")
    code_mode.check(options)
    if review and not options & {code_mode.OPTION, code_mode.MAX} or "--zytto-preview" in options:  # those two never ask
        if problem := system.window_problem():
            raise SystemExit(f"[zytto] {problem}. Use --no-review to mask automatically without questions")
        if "--zytto-preview" in options and not WINDOWS and not shutil.which("less"):
            raise SystemExit("[zytto] install less for preview")


def prepare(engine: Engine, key: bytes, options: set[str], to_scan: list[str], env: dict[str, str]) -> bool:
    """Everything the engine must know before the first request. False if the user cancelled the scan."""
    from . import scan
    if to_scan and code_mode.OPTION in options:
        raise SystemExit(f"[zytto] --zytto-scan needs the AI, so it cannot be combined with {code_mode.OPTION}")
    engine.strict = bool(options & {"--zytto-strict", code_mode.MAX})
    if engine.strict:
        say("strict privacy enabled")
    if to_scan and not scan.scan(engine, [Path(x).expanduser() for x in to_scan], key, say):
        return False
    if " " in Path.home().name:  # a full name, as Windows likes to call home folders
        engine.hide_always({Path.home().name: "USERNAME"})
    engine.shown.update(v.casefold() for v in scan.load()["skip"])
    if hide := scan.load()["hide"]:
        engine.hide_always(hide)
        say(f"{len(hide)} saved choices loaded for this session")
    engine.anonymize_many([("Prova di avvio del controllo locale.", True)])
    if options & {code_mode.OPTION, code_mode.MAX}:
        say(code_mode.start(engine, code_mode.MAX in options))
    if "--no-review" not in options and not engine.code:  # there everything doubtful is hidden
        engine.ask = scan.asker(env)
        say("private values are hidden by themselves, and a window asks if one is unclear")
    if "--zytto-type" in options:
        from .approve import approver
        engine.approve = approver(env)
    return True


def session(adapter: adapters.Adapter, binary: str, args: list[str], options: set[str], to_scan: list[str], env: dict[str, str], run=None) -> int:
    """Runs the client until it ends. Returns its exit status. run: starts it in another way, for zytto check."""
    from . import scan, update
    from .proxy import Proxy
    newer = update.check()
    engine, key = load_engine(models=False) if code_mode.OPTION in options else load_engine()
    if not prepare(engine, key, options, to_scan, env):
        return 1
    bodies = None
    if "--zytto-log" in options:
        from .watch import new_log
        bodies, _in_use = new_log(STATE / "bodies")  # held until the session ends
        say(f"requests are copied to {bodies}")
        say("logs of sessions that have ended are deleted")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    proxy = Proxy(engine, adapter, allow_images="--zytto-images" in options, log=STATE / adapter.log, bodies=bodies)
    proxy.log(phase="starting", pid=os.getpid(), bodies=bodies.name if bodies else None)
    if "--zytto-preview" in options:
        proxy.preview = scan.previewer(env)
    if "--no-review" not in options or proxy.preview:
        env = env | adapter.waiting
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    try:
        url = asyncio.run_coroutine_threadsafe(proxy.start(), loop).result(30)
    except Exception as e:
        proxy.log(failed=type(e).__name__)
        raise

    from . import mail, servers
    found = servers.with_choices(adapter.servers(Path.cwd(), args, env))
    adapter.asking = bool(run)
    if run:  # one question about text that others wrote: it must not reach any server
        found = [replace(s, on=False) for s in found]
    engine.receives = servers.receiving(found)
    with tempfile.TemporaryDirectory(prefix="zytto-") as folder:  # mode 0700
        command, own = adapter.command(binary, args, url, Path(folder), found)
        proxy.log(phase="listening")
        say(summary(options))
        out = servers.left_out(found)
        for text, names in (("MCP servers in use, masked. They get the names and contacts you type (zytto mcp turns them off)", {s.name for s in found if s.on and servers.plain(s.name) not in out}),
                            ("MCP servers that are off (zytto mcp turns them on)", {s.name for s in found if servers.plain(s.name) in out})):
            if names and not run:
                say(f"{text}: {', '.join(sorted(names))}")
        def news():
            if newest := newer():
                say(f"{newest} is available, you have {version('zytto')}. Update with: zytto update")
            return newest
        told = news()
        say("ready to check model requests routed through this proxy")
        env = env | own | {mail.SESSION: "1"}
        code = run(engine, command, env) if run else run_client(command, env)
        if not told:  # the answer came after the start
            news()
    try:
        asyncio.run_coroutine_threadsafe(proxy.stop(), loop).result(5)
    except Exception:  # the CLI is gone; its exit status matters more
        pass
    proxy.log(exit=code, checked_requests=proxy.count)
    if not proxy.count:
        say("WARNING: no model requests checked. Do not use sensitive data.")
    hidden = engine.stats()
    if not run:
        say(f"hidden in this session: {', '.join(f'{n} {k}' for k, n in sorted(hidden.items())) or 'nothing'}")
    if bodies:
        say("to see what got through in this session: zytto check")
    return code


def run_client(command: list[str], env: dict[str, str]) -> int:
    # The terminal sends Ctrl-C to both processes; only the CLI should react to it.
    signal.signal(signal.SIGINT, lambda *_: None)
    child = subprocess.Popen(command, env=env)
    for sig in (signal.SIGTERM, signal.SIGBREAK if WINDOWS else signal.SIGHUP):
        signal.signal(sig, lambda s, _: child.terminate() if WINDOWS else child.send_signal(s))
    code = child.wait()
    if WINDOWS:  # such as 0xC000013A after Ctrl-C, which does not fit in the signed number of os._exit
        return code - 2 ** 32 if code >= 2 ** 31 else code
    return code if code >= 0 else 128 - code


def main() -> int:
    options, to_scan, args = parse(sys.argv[1:])
    env = dict(os.environ)  # the detectors switch some libraries offline; the CLI must not inherit that
    # Otherwise Windows would start a claude.exe or tesseract.exe that lies in the project folder.
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if args else 2
    name, *rest = args
    if rest in (["--help"], ["-h"]) and (name in adapters.names() or name in COMMANDS and name not in ("watch", "check", "mail", "mcp", "config", "hide")):  # it has a text of its own
        print(__doc__)
        return 0
    if name == "check" and options:
        raise SystemExit("[zytto] zytto check takes no options")
    if name in COMMANDS:
        return COMMANDS[name](rest)
    if name not in adapters.names():
        raise SystemExit(f"[zytto] {name} is not supported yet, only {', '.join(adapters.names())}")
    return start(adapters.load(name), rest, options, to_scan, env)


def start(adapter: adapters.Adapter, rest: list[str], options: set[str], to_scan: list[str], env: dict[str, str], run=None) -> int:
    if remote := [a for a in rest if a.split("=")[0] in REMOTE_FLAGS]:
        raise SystemExit(f"[zytto] {remote[0]} runs outside this computer, so it cannot be anonymized")
    adapter.check(rest, env, options)
    binary = program(adapter, rest)
    with running(STATE):
        somebody = not run and adapter.opens(rest) and all(s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr))
        if somebody and not to_scan:
            options = code_mode.choose(options, adapter.folder(rest))
            if options is None:
                say("cancelled, nothing was started")
                return 1
        check_options(options, adapter)
        if somebody:
            from . import mcp
            mcp.ask(adapter.name, adapter.servers(Path.cwd(), rest, env))
        return session(adapter, binary, rest, options, to_scan, env, run)


def run() -> None:
    system.prepare()
    adopt_old_data()
    code = main()
    sys.stdout.flush()
    os._exit(code)  # do not wait for a scan nobody needs any more


if __name__ == "__main__":
    run()
