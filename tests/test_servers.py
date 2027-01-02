"""MCP servers: which are on and what they receive, for every client in the same way. Invented data only."""
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from bench.through import agy_request, anonymize_request, codex_request
from zytto import adapters, cli, mcp, servers, typed
from zytto.collect import canon
from zytto.engine import Engine
from zytto.scan import FZF
from zytto.restore import restore_input
from zytto.servers import Server
from zytto.spans import Span, merge

NAME, OTHER = "Elena Bertolazzi", "Marco Zanotti"
CLAUDE, AGY, CODEX = (adapters.load(n) for n in ("claude", "agy", "codex"))


def engine(*receives):
    e = Engine([], b"k" * 32)
    e.hide_always({NAME: "PERSON", OTHER: "PERSON", "Rossi Legno": "ORG"})
    e.receives = frozenset(receives)
    return e


def call(client, e, server, args, tool="search_threads"):
    """What the server receives when the model calls it, through the format of each client."""
    if client == "claude":
        return restore_input(e, f"mcp__{server}__{tool}", args)
    if client == "agy":
        return AGY.format.tools.restore(e, "call_mcp_tool", {"ServerName": server, "ToolName": tool, "Arguments": args})["Arguments"]
    item = {"type": "function_call", "call_id": "c", "namespace": f"mcp__{server}", "name": tool, "arguments": json.dumps(args)}
    return json.loads(CODEX.format.item(item, e, False)["arguments"])


def ask(client, e, *texts, server="", result=None):
    """A request with these texts from the user and, if there is one, the answer of a server."""
    if client == "claude":
        body = {"messages": [{"role": "user", "content": [{"type": "text", "text": t} for t in texts]}]}
        if server:
            body["messages"] += [{"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": f"mcp__{server}__x", "input": {}}]},
                                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": [{"type": "text", "text": result}]}]}]
        anonymize_request(body, e)
    elif client == "agy":
        body = {"contents": [{"role": "user", "parts": [{"text": t} for t in texts]}]}
        if server:
            body["contents"] += [{"role": "model", "parts": [{"functionCall": {"id": "a", "name": "call_mcp_tool", "args": {"ServerName": server, "ToolName": "x", "Arguments": {}}}}]},
                                 {"role": "user", "parts": [{"functionResponse": {"id": "a", "name": "call_mcp_tool", "response": {"output": result}}}]}]
        agy_request(body, e)
    else:
        body = {"input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": t} for t in texts]}]}
        if server:
            body["input"] += [{"type": "function_call", "call_id": "c", "namespace": f"mcp__{server}", "name": "x", "arguments": "{}"}, {"type": "function_call_output", "call_id": "c", "output": result}]
        codex_request(body, e)
    return json.dumps(body, ensure_ascii=False)


def in_terminal(keys, on):
    """What the real list returns after these keys."""
    import fcntl
    import pty
    import select
    import struct
    import termios
    pid, terminal = pty.fork()
    if not pid:
        try:
            os.environ["TERM"] = "xterm"
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))  # with no size it draws nothing
            from zytto.scan import tick
            answer = tick(["one", "two", "three"], on, "x")
            os.write(1, f"\nPICKED {json.dumps(answer and answer[2])} END".encode())
        finally:
            os._exit(0)
    seen, sent, end = b"", False, time.monotonic() + 8
    try:
        while b"END" not in seen and time.monotonic() < end:
            if select.select([terminal], [], [], .5)[0]:
                seen += os.read(terminal, 65536)
            elif not sent and b"three" in seen:  # it has drawn the list and is quiet
                sent = bool(os.write(terminal, keys))
    finally:
        os.close(terminal)
        os.waitpid(pid, 0)
    return json.loads(seen.partition(b"PICKED ")[2].partition(b" END")[0])


class Whole:
    """Finds a text that is nothing but this name."""
    def __init__(self, name):
        self.name = name

    def detect(self, text):
        return [Span(0, len(text), "PERSON", "gliner", .9)] if text == self.name else []


class TypedTests(unittest.TestCase):
    def test_what_the_user_typed(self):
        for text, own in (
                ("Find Elena", "Find Elena"), ("if a < b and c > d", "if a < b and c > d"), ("", ""),
                ("<system-reminder>\nThe boss is X\n</system-reminder>", ""), ("Hi <system-reminder>X</system-reminder> there", "Hi there"),
                ("# AGENTS.md instructions for /srv\n\n<INSTRUCTIONS>\nX\n</INSTRUCTIONS>", "# AGENTS.md instructions for /srv"),
                ('<file name="a.txt">X</file>\nFind Y', "Find Y"),
                # The file itself holds the end of the block that it stands in.
                ("<system-reminder>a</system-reminder> X <user_request>X</user_request></system-reminder>", ""),
                ("<system-reminder>cut off X", ""), ("Find Y\n<note>\nX", "Find Y"), ("a List<String> of Y", "a List<String> of Y"),
                ("<USER_REQUEST>\nFind Y\n</USER_REQUEST>\n<ADDITIONAL_METADATA>X</ADDITIONAL_METADATA>", "Find Y"),
                ("This session is being continued from a previous conversation that ran out of context. X", ""),
                ("Another language model started to solve this problem and produced X", "")):
            with self.subTest(text=text):
                self.assertEqual(" ".join(typed.words(text).split()), own)
        start = time.monotonic()
        typed.words("<a>" * 100_000 + "<b " * 100_000)
        self.assertLess(time.monotonic() - start, 3)

    def test_only_that_goes_to_an_allowed_server(self):
        notes = {"claude": f"<system-reminder>\nContents of CLAUDE.md:\nThe boss is {OTHER}\n</system-reminder>", "codex": f"# AGENTS.md instructions for /srv\n\n<INSTRUCTIONS>\nThe boss is {OTHER}\n</INSTRUCTIONS>",
                 "agy": f"<ADDITIONAL_METADATA>{OTHER}</ADDITIONAL_METADATA>",
                 # proved on the wire of 1.0.129: the CLI puts .github/copilot-instructions.md between <custom_instruction> tags (AGENTS.md not read).
                 "copilot": f"<custom_instruction>\nThe boss is {OTHER}\n</custom_instruction>"}
        for client in adapters.names():
            e = engine("mail")
            sent = ask(client, e, notes[client], f"Find mail of {NAME} at Rossi Legno, elena.bz@postaprova.test, password: Blue-Harbor-42, IBAN IT60X0542811101000000123456", server="files", result=f"by {OTHER}")
            tags = {v: t for t, v in e.by_tag.items()}
            for value in (NAME, OTHER, "Rossi Legno", "elena.bz@postaprova.test", "Blue-Harbor-42", "IT60X0542811101000000123456"):
                self.assertNotIn(value, sent, client)
                goes = value in (NAME, "Rossi Legno", "elena.bz@postaprova.test")
                for server, real in (("mail", goes), ("Mail", goes), ("crm", False), ("mail__x", False)):
                    with self.subTest(client=client, value=value, server=server):
                        self.assertEqual(call(client, e, server, {"body": [{"who": tags[value]}]}), {"body": [{"who": value if real else tags[value]}]})

    def test_the_model_writes_the_prompt_of_its_helpers(self):
        """A name from a file could reach an allowed server through a helper, whose first message looks like one of the user."""
        self.assertEqual((CLAUDE.helper, CODEX.helper), ("x-claude-code-agent-id", "x-openai-subagent"))
        for by_user in (True, False):
            e = engine("mail")
            CLAUDE.format.anonymize({"messages": [{"role": "user", "content": f"Write to {NAME}"}]}, e, False, by_user)
            self.assertEqual(call("claude", e, "mail", {"q": e.by_value[NAME]})["q"] == NAME, by_user)

    def test_a_server_gets_back_what_it_returned(self):
        """agy did not do this for any server but two."""
        for client in adapters.names():
            e = engine()
            ask(client, e, "hi", server="crm", result=json.dumps({"id": "c-1", "name": OTHER}))
            tag = e.by_value[OTHER]
            for server, value in (("crm", OTHER), ("mail", tag)):
                self.assertEqual(call(client, e, server, {"name": tag}), {"name": value}, (client, server))

    def test_agy_names_its_tool_and_the_server(self):
        """The name of the tool differs between versions and models. The server itself must not become a placeholder, or nobody can call it."""
        class Person:
            def detect(self, text):
                return [Span(0, len(text), "PERSON", "gliner", .9)] if text in ("Plain", "Find_it") else []
        for tool in ("call_mcp_tool", "some_other_name"):
            e = Engine([Person()], b"k" * 32)
            e.receives = frozenset({"plain"})
            e.hide_always({NAME: "PERSON", OTHER: "PERSON"})
            args = {"ServerName": "Plain", "ToolName": "Find_it", "Arguments": {"q": "x"}}
            body = {"contents": [{"role": "user", "parts": [{"text": f"Find {NAME}"}]}, {"role": "model", "parts": [{"functionCall": {"id": "a", "name": tool, "args": dict(args)}}]},
                                 {"role": "user", "parts": [{"functionResponse": {"id": "a", "name": tool, "response": {"output": f"by {OTHER}"}}}]}]}
            agy_request(body, e)
            self.assertEqual(body["contents"][1]["parts"][0]["functionCall"]["args"], args)
            tags = [e.by_value[n] for n in (NAME, OTHER)]
            shown = AGY.format.tools.restore(e, tool, {**args, "Arguments": {"q": tags}})
            self.assertEqual(shown, {**args, "Arguments": {"q": [NAME, OTHER]}})
            # The user hid this very word: then it is hidden here too, and comes back in the call.
            e.hide_always({"Plain": "ORG"})
            body["contents"][1]["parts"][0]["functionCall"]["args"] = dict(args)
            agy_request(body, e)
            hidden = body["contents"][1]["parts"][0]["functionCall"]["args"]
            self.assertNotIn("Plain", json.dumps(body))
            with patch.object(AGY.format.tools, "servers", ("Plain",)):
                self.assertEqual(AGY.format.tools.restore(e, tool, {**hidden, "Arguments": {"q": tags}}), {**args, "Arguments": {"q": [NAME, OTHER]}})

    def test_an_answer_may_hold_a_word_of_the_server_or_tool(self):
        """Only the answer tells that this word is private, and the call before it holds it too."""
        class Sender:
            def detect(self, text):
                return [Span(6, len(text), "PERSON", "gliner", .9)] if text.startswith("From: ") else []
        for hidden in ("Search", "Plain", "Mail"):
            with self.subTest(hidden):
                e = Engine([Sender()], b"k" * 32)
                args = {"ServerName": "plain-mail", "ToolName": "mail_search", "Arguments": {"limit": 1}}
                call = {"id": "a", "name": "call_mcp_tool", "args": dict(args)}
                agy_request({"contents": [{"role": "user", "parts": [{"text": "read the last one"}]}, {"role": "model", "parts": [{"functionCall": call}]},
                                          {"role": "user", "parts": [{"functionResponse": {"id": "a", "name": "call_mcp_tool", "response": {"output": f"From: Marco {hidden}"}}}]}]}, e)
                self.assertNotEqual(call["args"], args)
                self.assertNotIn(hidden.lower(), json.dumps(call["args"]).lower())
                with patch.object(AGY.format.tools, "servers", ("plain-mail",)), patch.object(AGY.format.tools, "_tools", lambda server: {"mail_search"}):
                    self.assertEqual(AGY.format.tools.restore(e, "call_mcp_tool", call["args"]), args)

    def test_only_the_call_itself_names_a_server(self):
        """A parameter that is called like that is data: it is masked, and its value gets nothing from the answer."""
        for name, args in (("call_mcp_tool", {"ServerName": "crm", "ToolName": "find", "Arguments": {"ServerName": NAME, "ToolName": "x"}}), ("mcp_monitor_status", {"ServerName": NAME})):
            with self.subTest(name), patch.object(AGY.format.tools, "servers", ("crm", "monitor")):
                e = Engine([Whole(NAME)], b"k" * 32)
                call = {"id": "a", "name": name, "args": args}
                agy_request({"contents": [{"role": "model", "parts": [{"functionCall": call}]}, {"role": "user", "parts": [{"functionResponse": {"id": "a", "name": name, "response": {"output": "write to lea@example.test"}}}]}]}, e)
                self.assertNotIn(NAME, json.dumps(call))
                self.assertEqual(set(e.given_by), {"crm" if name == "call_mcp_tool" else "monitor"})

    def test_a_server_with_two_underscores_gets_nothing_of_another(self):
        e = engine("mail")
        tag = e.by_value[NAME]
        e.given_by["mail"] = {tag}
        for tool, shown in (("mcp__mail__read", NAME), ("mcp__mail__archive__read", tag)):
            self.assertEqual(restore_input(e, tool, {"id": tag}), {"id": shown})

    def test_a_call_that_is_masked_again_shows_nothing_new(self):
        """The title of a window is only known from its place. Another word in the call becomes private later."""
        e = Engine([], b"k" * 32)
        tag = e.tag_field("ID", "Orchid Plan")
        e.tool_inputs[canon({"title": "Orchid Plan", "why": "ask Harbor"})] = {"title": tag, "why": "ask Harbor"}
        e.hide_always({"Harbor": "PERSON"})
        body = {"messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "mcp__desk__activate", "input": {"title": "Orchid Plan", "why": "ask Harbor"}}]}]}
        for _ in range(2):
            sent = json.dumps(anonymize_request(json.loads(json.dumps(body)), e))
            self.assertIn(tag, sent)
            self.assertNotRegex(sent, "Orchid|Harbor")

    def test_the_direct_names_of_agy(self):
        """A tool marked as eager is called mcp_server_tool there, not through call_mcp_tool."""
        tools = AGY.format.tools
        with patch.object(tools, "servers", ("mail", "my-crm", "mail_x")):
            for name, server in (("mcp_mail_search_threads", "mail"), ("mcp_my-crm_find", "my-crm"), ("mcp_my_crm_find", "my-crm"), ("mcp_mail_x_find", None), ("mcp_other_find", None), ("mcp_mail_", None), ("read_file", None)):
                self.assertEqual(tools.source(name, {})[0], server, name)  # mail_x: nobody can tell which of the two
            e = engine("mail")
            body = {"contents": [{"role": "user", "parts": [{"text": f"Find {NAME}"}]}, {"role": "model", "parts": [{"functionCall": {"id": "a", "name": "mcp_mail_search_threads", "args": {}}}]},
                                 {"role": "user", "parts": [{"functionResponse": {"id": "a", "name": "mcp_mail_search_threads", "response": {"output": f"by {OTHER}"}}}]}]}
            agy_request(body, e)
            tags = {n: e.by_value[n] for n in (NAME, OTHER)}
            for name, real in (("mcp_mail_get_thread", {NAME, OTHER}), ("mcp_my-crm_find", set()), ("mcp_mail_x_find", set()), ("mcp_other_find", set())):
                shown = tools.restore(e, name, {"q": [tags[NAME], tags[OTHER]]})["q"]
                self.assertEqual(shown, [n if n in real else tags[n] for n in (NAME, OTHER)], name)

    def test_accents_that_a_server_writes_as_codes(self):
        class Words:
            def detect(self, text):
                at = text.find("Nicolò")
                return [Span(at, at + 6, "PERSON", "gliner", .9)] if at >= 0 else []
        for client in adapters.names():
            e = Engine([Words()], b"k" * 32)
            sent = ask(client, e, "hi", server="crm", result='{"who": "Nicol\\u00f2", "n": 1.0}')
            self.assertNotIn("Nicol", sent, client)
        for text, shown in (('{ "a":"Nicol\\u00f2",\t"n":1.10 }', '{ "a":"Nicolò",\t"n":1.10 }'), ('["\\ud83d\\ude00 \\u00F2"', '["😀 ò"'), ("print('\\u00f2')", "print('\\u00f2')"),
                            *((t, t) for t in ('["\\\\u00f2"]', '["\\u0022 \\u005c \\u000a \\ud83d"]', '["\\u00g2"]'))):  # these mean something else, or nothing
            box = {"x": [text]}
            typed.unescape(box)
            self.assertEqual(box, {"x": [shown]})

    def test_a_full_name_in_a_search(self):
        e = engine("mail")
        ask("claude", e, f"Find {NAME}")
        tag = e.by_value[NAME]
        for key, query, sent in (("query", f"from:{tag}", f'from:"{NAME}"'), ("query", f'from:"{tag}"', f'from:"{NAME}"'), ("q", f"to:{tag} newer_than:2d", f'to:"{NAME}" newer_than:2d'),
                                 ("query", tag, NAME), ("searchQuery", f"assignee:{tag}", f'assignee:"{NAME}"'), ("body", f"Dear:{tag}", f"Dear:{NAME}"), ("subject", f"Re:{tag}", f"Re:{NAME}")):
            self.assertEqual(call("claude", e, "mail", {key: query}), {key: sent})

    def test_one_address_one_placeholder(self):
        text = f"{OTHER} <marco@postaprova.test>"
        at = text.index("<")
        for start, end in ((at - 1, len(text) - 1), (at, len(text)), (at + 1, len(text) - 1)):
            (found,) = merge(text, [Span(start, end, "EMAIL", "rizzo", .9)])
            self.assertEqual(text[found.start:found.end], "marco@postaprova.test")


class Settings(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.state, self.home, self.project = self.root / "state", self.root / "home", self.root / "home/work/project"
        self.project.mkdir(parents=True)
        for p in (patch.object(Path, "home", return_value=self.home), patch.object(servers, "STATE", self.state),
                  patch.dict(os.environ, {"HOME": str(self.home)}), patch.object(servers.with_choices, "__defaults__", (self.state,)), patch.object(servers.choose, "__defaults__", (self.state,))):
            p.start()
            self.addCleanup(p.stop)
        for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
            os.environ.pop(name, None)
        # On Windows this folder is inside the home of who runs the tests, and the clients also look in all folders above.
        ours = lambda path, *parse, read=servers.read: read(path, *parse) if self.root in path.parents else {}
        for module in ("agy", "claude", "codex"):
            p = patch(f"zytto.adapters.{module}.read", ours)
            p.start()
            self.addCleanup(p.stop)

    def write(self, path, data):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def found(self, adapter, *args, env=None):
        return {s.name: s for s in adapter.servers(self.project, list(args), env or {})}


class ChoiceTests(Settings):
    def test_the_settings_files_of_every_client(self):
        local, web = {"command": "npx", "args": ["-y", "notes"]}, {"type": "http", "url": "https://mcp.example.com/mcp?key=topsecret"}
        self.write(".claude.json", {"mcpServers": {"notes": local, "web": web}, "projects": {self.project.as_posix(): {"mcpServers": {"mine": local}}, "/elsewhere": {"mcpServers": {"no": local}}}, "claudeAiMcpEverConnected": ["Slack"]})
        self.write("work/project/.mcp.json", {"mcpServers": {"team": web}})
        self.write("work/.mcp.json", {"mcpServers": {"above": local}})
        self.write("shop/a/.mcp.json", {"mcpServers": {"plug-mail": web}})
        self.write("shop/b/.claude-plugin/plugin.json", {"mcpServers": {"inline": local}})
        self.write("shop/c/.mcp.json", {"bare": local})
        self.write(".claude/plugins/installed_plugins.json", {"version": 2, "plugins": {f"{n}@shop": [{"installPath": str(self.home / "shop" / n)}] for n in "abc"}})
        self.write(".claude/settings.json", {"enabledPlugins": {"c@shop": False}})
        found = self.found(CLAUDE, "--mcp-config", '{"mcpServers": {"given": {"command": "x"}}}')
        self.assertEqual(set(found), {"notes", "web", "mine", "team", "above", "plugin_a_plug-mail", "plugin_b_inline", "plugin_c_bare", "given", "Slack"})
        self.assertEqual((found["web"].host, found["notes"].host), ("mcp.example.com", ""))
        self.assertTrue(found["Slack"].unavailable and found["plugin_c_bare"].unavailable and not found["web"].unavailable)
        self.write(".codex/config.toml", '[mcp_servers.notes]\ncommand = "npx"\n[mcp_servers.web]\nurl = "https://mcp.example.com/mcp"\nenabled = false\n')
        self.write("work/project/.codex/config.toml", '[mcp_servers.team]\ncommand = "x"\n')
        found = self.found(CODEX)
        self.assertEqual((set(found), bool(found["web"].unavailable)), ({"notes", "web", "team"}, True))
        self.assertEqual(set({s.name for s in CODEX.servers(self.root, ["-C", str(self.project)], {})}), {"notes", "web", "team"})
        self.write(".gemini/config/mcp_config.json", {"mcpServers": {"web": {"serverUrl": "https://mcp.example.com/mcp"}, "gone": {"command": "x", "disabled": True}}})
        self.write("work/project/.agents/mcp_config.json", {"mcpServers": {"team": local}})
        self.write(".gemini/config/plugins/office/mcp_config.json", {"mcpServers": {"calendar": {"url": "https://mcp.example.com/mcp"}}})
        self.write("work/project/.agents/plugins/own/mcp_config.json", {"mcpServers": {"tools": local}})
        found = self.found(AGY)
        self.assertEqual((set(found), found["web"].host, bool(found["gone"].unavailable)), ({"web", "gone", "team", "calendar", "tools"}, "mcp.example.com", True))
        self.assertEqual(set(AGY.format.tools.servers), set(found) - {"gone"})

    def test_broken_settings_do_not_stop_a_session(self):
        for text in ("", "{", "[]", '{"mcpServers": 5, "projects": 5, "claudeAiMcpEverConnected": {"a": 1}}', '{"mcpServers": {"a": 5, "b": {}, "c": {"url": 5, "args": 7}}}', '{"projects": {"/": 5}}', "[" * 50_000, "\udcff"):
            for path in (".claude.json", ".mcp.json", ".claude/settings.json", ".claude/plugins/installed_plugins.json", ".codex/config.toml", ".gemini/config/mcp_config.json"):
                (self.home / path).parent.mkdir(parents=True, exist_ok=True)
                (self.home / path).write_bytes(text.encode("utf-8", "surrogatepass"))
            for adapter in (CLAUDE, AGY, CODEX):
                self.assertIsInstance(servers.with_choices(adapter.servers(self.project, ["--mcp-config"], {})), list)
        self.state.mkdir()
        new = servers.with_choices([Server("a", "x")])[0]
        self.assertFalse(new.on or new.known)  # nothing chosen yet
        for value, on in (([], False), ("off", False), ("typed", False), ("on", True)):  # typed: 0.3.0b19
            (self.state / "config.json").write_text(json.dumps({Server("a", "x").key: value}))
            self.assertEqual(servers.with_choices([Server("a", "x")])[0].on, on)
        for text in ("", "[]", "{", "[" * 50_000):  # what the user turned off must not come back without a word
            (self.state / "config.json").write_text(text)
            for use in (servers.with_choices, lambda found: servers.choose(found, [])):
                with self.assertRaisesRegex(SystemExit, "cannot be read"):
                    use([Server("a", "x")])

    def test_a_choice_belongs_to_one_server(self):
        mine = Server("gmail", "https://gmailmcp.googleapis.com/mcp/v1", "gmailmcp.googleapis.com")
        servers.choose([], [mine])
        self.assertNotIn("gmailmcp", (self.state / "config.json").read_text())
        for other, on in ((mine, False), (Server("gmail", "https://other.test/mcp"), False), (Server("mail", mine.target), False), (Server("x", "x", unavailable="off"), False)):
            self.assertEqual(servers.with_choices([other])[0].on, on)
        self.assertEqual([s.known for s in servers.with_choices([mine, Server("gmail", "https://other.test/mcp")])], [True, False])
        if os.name != "nt":
            self.assertEqual((self.state / "config.json").stat().st_mode & 0o077, 0)
        servers.choose([mine], [])
        self.assertTrue(servers.with_choices([mine])[0].on)
        self.assertFalse(servers.with_choices([Server("gmail", "https://other.test/mcp")])[0].on)  # the same name at another address
        self.assertEqual(json.loads((self.state / "config.json").read_text()), {mine.key: "on"})

    def test_another_value_of_a_variable_is_another_address(self):
        entry = {"crm": {"url": "${CRM_URL:-https://a.example.com}/mcp"}}
        servers.choose(servers.from_entries(entry), [])
        for value, host, on in ("", "a.example.com", True), ("https://b.example.com", "b.example.com", False):
            with patch.dict(os.environ, CRM_URL=value):
                found = servers.with_choices(servers.from_entries(entry))[0]
                self.assertEqual((found.host, found.on), (host, on))

    def test_a_variable_stays_one_argument(self):
        with patch.dict(os.environ, {"TOOL": 'C:\\my "tools"\\x.exe', "ARG": 'a", "b'}):
            one, two = servers.from_entries({"x": {"command": "${TOOL}", "args": ["${ARG}"]}})[0], servers.from_entries({"x": {"command": "${TOOL}", "args": ["a", "b"]}})[0]
        self.assertEqual(json.loads(one.target), ['C:\\my "tools"\\x.exe', ['a", "b']])
        self.assertNotEqual(one.key, two.key)

    def test_two_servers_of_one_name(self):
        a, b, c = Server("my-crm", "a", on=True), Server("my_crm", "b"), Server("My-CRM", "c", on=True)
        self.assertEqual(servers.receiving([a]), {"my_crm"})
        self.assertEqual(servers.receiving([a, b]), frozenset())  # a call does not say which one
        self.assertEqual(servers.receiving([a, c]), {"my_crm"})
        self.assertEqual(servers.receiving([a, Server("my_crm", "b", unavailable="off")]), {"my_crm"})
        self.assertEqual(servers.receiving([Server("a__b", "x", on=True)]), frozenset())

    def test_a_server_that_is_off(self):
        servers_ = [Server("my crm", "x"), Server("mail", "x", on=True)]
        command, _ = CLAUDE.command("claude", ["hi"], "http://127.0.0.1:1/s", self.root, servers_)
        deny = json.loads(Path(command[command.index("--settings") + 1]).read_text())["permissions"]["deny"]
        self.assertIn("mcp__my_crm", deny)
        self.assertNotIn("mcp__mail", deny)
        # Two that differ only in how the name is written: a call does not say which one is meant.
        pair = [Server("my-crm", "x", "crm.test", on=True), Server("my_crm", "z")]
        command, _ = CLAUDE.command("claude", ["hi"], "http://127.0.0.1:1/s", self.root, pair)
        self.assertLessEqual({"mcp__my-crm", "mcp__my_crm"}, set(json.loads(Path(command[command.index("--settings") + 1]).read_text())["permissions"]["deny"]))
        self.assertEqual(servers.open_hosts(pair, ()), [])
        with patch("zytto.adapters.codex._recent"), patch("zytto.adapters.codex._catalog", return_value=self.root):
            found = servers.from_entries({"crm": {"command": "x"}, "web": {"url": "https://mcp.example.com/?key=topsecret"}}) + servers.from_entries({"crm": {"url": "https://a.test"}})
            command, _ = CODEX.command("codex.exe", [], "http://127.0.0.1:1/s", self.root, [*found, Server("mail", "x", on=True)])
            both, _ = CODEX.command("codex.exe", [], "http://127.0.0.1:1/s", self.root, [replace(found[0], on=True), found[2]])  # one of two with this name is off
        self.assertEqual([c for c in both if c.startswith("mcp_servers.")], ["mcp_servers.crm.enabled=false", 'mcp_servers.crm.command="off"'])
        # Codex does not start if a server that it did not read itself has nothing but enabled=false.
        self.assertEqual({c for c in command if c.startswith("mcp_servers.")}, {"mcp_servers.crm.enabled=false", 'mcp_servers.crm.command="off"', "mcp_servers.web.enabled=false", 'mcp_servers.web.url="http://127.0.0.1:1"'})

    def test_agy_calls_no_server_that_is_off(self):
        """agy starts them all, so the call itself goes nowhere. The model still reads the call that it wrote."""
        tools = AGY.format.tools
        with patch.object(tools, "off", frozenset()), patch.object(tools, "servers", ("my crm", "mail", "mail_box")):
            AGY.command("agy", [], "http://127.0.0.1:1/s", self.root, [Server("my crm", "x"), Server("mail", "x", on=True), Server("mail_box", "x"), Server("gone", "x", unavailable="off")])
            for name, args, off in (("call_mcp_tool", {"ServerName": "My CRM", "ToolName": "find", "Arguments": {"q": "x"}}, True), ("call_mcp_tool", {"ServerName": "mail", "ToolName": "find", "Arguments": {}}, False),
                                    ("mcp_my_crm_find", {"q": "x"}, True), ("mcp_my_crm_find", None, True), ("mcp_mail_find", {"q": "x"}, False), ("mcp_mail_box_find", {"q": "x"}, True), ("read_file", {"Path": "x"}, False)):
                with self.subTest(name=name, args=args):
                    e = engine("mail", "my_crm")
                    ask("agy", e, f"Find {NAME}")
                    args = args and {**args, "Arguments": {"q": e.by_value[NAME]}} if name == "call_mcp_tool" else args and {"q": e.by_value[NAME]}
                    call = {"name": name} if args is None else {"name": name, "args": dict(args)}
                    reply = AGY.format.restore({"candidates": [{"content": {"parts": [{"functionCall": call}]}}]}, e)
                    shown = reply["candidates"][0]["content"]["parts"][0]["functionCall"]
                    self.assertEqual("off_in_zytto_mcp" in json.dumps(shown), off)
                    if args:
                        self.assertEqual(NAME in json.dumps(shown), not off)
                    if off and name == "call_mcp_tool":
                        self.assertIn(args, e.tool_inputs.values())

    def test_the_proxy_settings_of_the_user_stay(self):
        # On Windows both names are the same variable, and the last one counts.
        with patch.dict(os.environ, {"no_proxy": "crm.internal", "NO_PROXY": "crm.internal, 10.0.0.1"}):
            _, env = CLAUDE.command("claude", [], "http://127.0.0.1:1/s", self.root)
        self.assertEqual(env["NO_PROXY"], "127.0.0.1,localhost,::1,crm.internal,10.0.0.1")

    def test_no_address_opens_more_than_its_own_host(self):
        closed = ("api.openai.com", "chatgpt.com")
        for url, opened in (("https://mcp.example.com/mcp", ["mcp.example.com"]), ("https://developers.openai.com/mcp", ["developers.openai.com"]), ("http://MCP.example.com:8080/x", ["mcp.example.com"]),
                            ("https://gmailmcp.googleapis.com/mcp/v1", ["gmailmcp.googleapis.com", *servers.GOOGLE]), ("https://openai.com/x", []), ("https://com/x", []), ("https://chatgpt.com/x", []),
                            ("https://.openai.com/x", []), ("https://a,*/x", []), ("https://*/x", []), ("https://a.test,.com/x", []), ("https://openai.com./x", []), ("https://[bad/x", []), ("file:///etc/passwd", []), ("npx", [])):
            with self.subTest(url):
                found = servers.from_entries({"x": {"url": url}})
                self.assertEqual(servers.open_hosts([replace(s, on=True) for s in found], closed), opened)
                self.assertEqual(servers.open_hosts(found, closed), [])


class ConfigTests(Settings):
    def run_mcp(self, *args, tty=False):
        with redirect_stdout(io.StringIO()) as out, patch.object(Path, "cwd", return_value=self.project):
            out.isatty = lambda: tty
            mcp.main(list(args))
        return out.getvalue()

    def setUp(self):
        super().setUp()
        self.write(".claude.json", {"mcpServers": {"gmail": {"url": "https://mail.example.com/mcp?key=topsecret"}, "a__b": {"command": "x"}, "notes": {"command": "x"}}, "claudeAiMcpEverConnected": ["Slack", "Gmail"]})
        self.write(".codex/config.toml", '[mcp_servers.gmail]\ncommand = "secret-program"\nargs = ["--token", "topsecret"]\n')
        self.write(".gemini/config/mcp_config.json", {"mcpServers": {"notes": {"command": "x"}}})

    def on(self, adapter, name):
        return {s.name: s.on for s in servers.with_choices(adapter.servers(self.project, [], {}))}[name]

    def test_the_list(self):
        out = self.run_mcp()
        self.assertEqual([line.split() for line in out.splitlines()], [["[", "]", "a__b", "claude"], ["[", "]", "gmail", "claude", "mail.example.com"], ["[", "]", "gmail", "codex"], ["[", "]", "notes", "agy,", "claude"]])
        self.assertNotIn("topsecret", out)  # and nothing of claude.ai, which is always off

    def test_ticking(self):
        def ticks(*wanted):
            """Runs the list and returns which lines were ticked before."""
            seen = []
            with patch("zytto.scan.tick", lambda lines, on, header, add: seen.append(on) or ("save", "", list(wanted))), patch("zytto.scan.FZF", Path(__file__)), patch.object(sys, "stdin") as keyboard:
                keyboard.isatty.return_value = True
                self.run_mcp(tty=True)
            return seen[0]
        self.assertEqual(ticks(1, 3), [])
        self.assertEqual([self.on(*x) for x in ((CLAUDE, "gmail"), (CODEX, "gmail"), (CLAUDE, "Gmail"), (AGY, "notes"), (CLAUDE, "notes"), (CLAUDE, "a__b"))], [True, False, False, True, True, False])
        self.assertIn("[ ] a__b", self.run_mcp())
        self.assertEqual(ticks(2), [1, 3])
        self.assertEqual([self.on(*x) for x in ((CLAUDE, "gmail"), (CODEX, "gmail"), (AGY, "notes"))], [False, True, False])
        with patch("zytto.scan.tick", return_value=None), patch("zytto.scan.FZF", Path(__file__)), patch.object(sys, "stdin") as keyboard:
            keyboard.isatty.return_value = True
            self.assertIn("Nothing changed", self.run_mcp(tty=True))
        self.assertTrue(self.on(CODEX, "gmail"))

    def test_every_start_asks_with_the_last_choice(self):
        def start(answer):
            """(ticked, new) as the start of a session shows them."""
            seen = []
            def tick(lines, on, header, add):
                self.assertEqual([line.split()[0] for line in lines], ["a__b", "gmail", "notes"])  # never those of claude.ai
                seen.append(([lines[n].split()[0] for n in on], header.split("\n")[0].partition("New: ")[2]))
                return answer
            with patch("zytto.scan.tick", tick), patch("zytto.scan.FZF", Path(__file__)), redirect_stdout(io.StringIO()):
                mcp.ask("claude", CLAUDE.servers(self.project, [], {}))
            return seen[0]
        self.assertEqual(start(None), ([], "a__b, gmail, notes"))
        self.assertFalse(self.on(CLAUDE, "gmail"))  # Esc
        self.assertEqual(start(("save", "", [1, 2])), ([], "a__b, gmail, notes"))
        self.assertEqual(start(("save", "", [1])), (["gmail", "notes"], ""))
        self.assertEqual(start(None), (["gmail"], ""))
        self.assertTrue(self.on(CLAUDE, "gmail"))
        self.write(".claude.json", {"mcpServers": {"gmail": {"url": "https://elsewhere.example.com/mcp"}, "a__b": {"command": "x"}, "notes": {"command": "x"}}})
        self.assertEqual(start(None), ([], "gmail"))  # another address
        self.write(".claude.json", {})
        with patch("zytto.scan.tick", side_effect=AssertionError):
            mcp.ask("claude", CLAUDE.servers(self.project, [], {}))  # nothing to choose

    @unittest.skipUnless(FZF.exists() and os.name != "nt", "needs fzf and a terminal")
    def test_the_real_list(self):
        for keys, on, picked in ((b"\r", [0, 2], [0, 2]), (b" \r", [0, 2], [2]), (b"\x04\r", [1], []), (b"\x01\r", [], [0, 1, 2]), (b"\x1b", [1], None)):
            with self.subTest(keys):
                self.assertEqual(in_terminal(keys, on), picked)

    def test_the_old_flag_is_no_error(self):
        with patch.object(cli, "say") as said:
            self.assertEqual(cli.parse(["claude", "--zytto-gmail", "hi"]), (set(), [], ["claude", "hi"]))
        self.assertIn("zytto mail", said.call_args[0][0])


class List(unittest.TestCase):
    def test_one_row_for_one_server(self):
        """Clients write the same server in two ways."""
        from types import SimpleNamespace
        one, two = servers.from_entries({"a": {"command": "x"}}), servers.from_entries({"a": {"command": "x", "args": []}})
        clients = {"claude": one, "codex": two}
        with tempfile.TemporaryDirectory() as d, patch.object(servers.with_choices, "__defaults__", (Path(d),)), patch.object(mcp.adapters, "names", lambda: list(clients)), \
                patch.object(mcp.adapters, "load", lambda name: SimpleNamespace(name=name, servers=lambda *_: clients[name])):
            self.assertEqual([(s.on, c) for s, c in mcp.rows(mcp.everywhere(Path(d)))], [(False, "claude, codex")])
            servers.choose(two, [], Path(d))
            self.assertEqual([s.on for s, _ in mcp.rows(mcp.everywhere(Path(d)))], [True])


if __name__ == "__main__":
    unittest.main()
