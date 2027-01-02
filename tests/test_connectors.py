"""Every client must get the same anonymizer. Only the message format may differ."""
import json
import re
import unittest
from dataclasses import replace
from pathlib import Path

from bench.code import built_in
from bench.through import agy_request, anonymize_request, codex_request, copilot_request
from zytto.collect import Collector
from zytto import WINDOWS, adapters, formats, restore
from zytto.adapters import agy, codex, copilot
from zytto.check import ResidualData
from zytto.engine import Engine
from zytto.policy import PLACEHOLDER
from zytto.spans import Span
from bench import corpus

SHELL = "PowerShell" if WINDOWS else "Bash"  # what agy uses there


class Names:
    """Stands in for the models: finds the invented names, one of them only as a doubt."""
    def detect(self, text):
        return [Span(*m.span(), "PERSON", "gliner", .9) for m in re.finditer(r"Elena Bertolazzi|Marco Zanotti", text)] + \
            [Span(*m.span(), "ORG", "doubt", .6) for m in re.finditer("Falegnameria Zanotti", text)]


def through_claude(text, place, engine):
    body = {"messages": [{"role": "user", "content": "hello"}], "tools": [{"name": "Bash", "description": "Runs", "input_schema": {"type": "object"}}]}
    if place == "prompt":
        body["messages"][0]["content"] = text
        read = lambda: body["messages"][0]["content"]
    elif place == "system":
        body["system"] = [{"type": "text", "text": text}]
        read = lambda: body["system"][0]["text"]
    elif place == "tool description":
        body["tools"][0]["description"] = text
        read = lambda: body["tools"][0]["description"]
    else:
        use = {"type": "tool_use", "id": "t1", "name": "Write", "input": {"content": text if place == "tool call" else "x"}}
        result = {"type": "tool_result", "tool_use_id": "t1", "content": text if place == "tool result" else "ok"}
        body["messages"] += [{"role": "assistant", "content": [use]}, {"role": "user", "content": [result]}]
        read = lambda: use["input"]["content"] if place == "tool call" else result["content"]
    anonymize_request(body, engine)
    return read()


def through_agy(text, place, engine):
    request = {"contents": [{"role": "user", "parts": [{"text": "hello"}]}], "tools": [{"functionDeclarations": [{"name": "run_command", "description": "Runs", "parameters": {"type": "object"}}]}]}
    if place == "prompt":
        request["contents"][0]["parts"][0]["text"] = text
        read = lambda: request["contents"][0]["parts"][0]["text"]
    elif place == "system":
        request["systemInstruction"] = {"parts": [{"text": text}]}
        read = lambda: request["systemInstruction"]["parts"][0]["text"]
    elif place == "tool description":
        tool = request["tools"][0]["functionDeclarations"][0]
        tool["description"] = text
        read = lambda: tool["description"]
    else:
        call = {"name": "write_file", "id": "c1", "args": {"Content": text if place == "tool call" else "x"}}
        result = {"name": "write_file", "id": "c1", "response": {"output": text if place == "tool result" else "ok"}}
        request["contents"] += [{"role": "model", "parts": [{"functionCall": call}]}, {"role": "user", "parts": [{"functionResponse": result}]}]
        read = lambda: call["args"]["Content"] if place == "tool call" else result["response"]["output"]
    agy_request({"model": "gemini", "request": request}, engine)
    return read()


def through_codex(text, place, engine):
    prompt = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text if place == "prompt" else "hello"}]}
    tool = {"type": "function", "name": "exec_command", "description": text if place == "tool description" else "Runs", "parameters": {"type": "object"}}
    call = {"type": "function_call", "name": "write_file", "call_id": "c1", "arguments": json.dumps({"content": text if place == "tool call" else "x"})}
    result = {"type": "function_call_output", "call_id": "c1", "output": text if place == "tool result" else "ok"}
    body = {"model": "gpt", "instructions": text if place == "system" else "Be brief", "input": [prompt, *([call, result] if place in ("tool call", "tool result") else [])], "tools": [tool]}
    codex_request(body, engine)
    return {"prompt": prompt["content"][0]["text"], "system": body["instructions"], "tool description": tool["description"],
            "tool call": json.loads(call["arguments"])["content"], "tool result": result["output"]}[place]


def through_copilot(text, place, engine):
    prompt = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text if place == "prompt" else "hello"}]}
    tool = {"type": "function", "name": "powershell", "description": text if place == "tool description" else "Runs", "parameters": {"type": "object"}}
    call = {"type": "function_call", "name": "powershell", "call_id": "c1", "arguments": json.dumps({"command": text if place == "tool call" else "x"})}
    result = {"type": "function_call_output", "call_id": "c1", "output": text if place == "tool result" else "ok"}
    body = {"model": "masked-model", "instructions": text if place == "system" else "Be brief", "input": [prompt, *([call, result] if place in ("tool call", "tool result") else [])], "tools": [tool]}
    copilot_request(body, engine)
    return {"prompt": prompt["content"][0]["text"], "system": body["instructions"], "tool description": tool["description"],
            "tool call": json.loads(call["arguments"])["command"], "tool result": result["output"]}[place]


def code_engine():
    engine = Engine([], b"k" * 32)
    engine.code = built_in()
    return engine


THROUGH = {"claude": through_claude, "agy": through_agy, "codex": through_codex, "copilot": through_copilot}


class ConnectorTests(unittest.TestCase):
    def test_the_same_text_is_masked_the_same(self):
        texts = [d.text for d in corpus.load()] + [
            "Elena Bertolazzi, foglio 12, particella 345, PIN: 4821", r"C:\\Users\\Elena Bertolazzi\\nota.txt", "?to=elena.bz%40postaprova.test"]
        for place in ("prompt", "system", "tool description", "tool call", "tool result"):
            for text in texts:
                with self.subTest(place=place, text=text[:40]):
                    engines = [Engine([Names()], b"k" * 32) for _ in THROUGH]
                    for engine in engines:
                        engine.hide_always({"Quaglierini": "PERSON"})
                    sent = [through(text, place, engine) for through, engine in zip(THROUGH.values(), engines)]
                    self.assertEqual(len(set(sent)), 1, sent)
                    self.assertEqual(len({engine.restore(s) for engine, s in zip(engines, sent)}), 1)
                    if place != "tool description":  # written by programmers, so only the rules look there
                        self.assertNotIn("Elena Bertolazzi", sent[0])

    def test_all_ask_about_the_same_values(self):
        text, asked = "Falegnameria Zanotti has a new address, says Elena Bertolazzi", []
        for through in THROUGH.values():
            engine = Engine([Names()], b"k" * 32)
            engine.ask = lambda _engine, texts: asked.append(sorted(t for t in texts if "Zanotti" in t)) or {"Falegnameria Zanotti": "ORG"}
            self.assertNotIn("Zanotti", through(text, "tool result", engine))
        self.assertEqual(asked, [asked[0]] * len(THROUGH))

    def test_values_come_back_the_same(self):
        for claude_tool, agy_tool, claude_args, agy_args in (
                ("Write", "write_file", {"content": "TAG"}, {"Content": "TAG"}), (SHELL, "run_command", {"command": "echo 'TAG'"}, {"CommandLine": "echo 'TAG'"}),
                (SHELL, "run_command", {"command": "curl https://x.test/TAG"}, {"CommandLine": "curl https://x.test/TAG"}),
                ("WebSearch", "search_web", {"query": "TAG"}, {"query": "TAG"}), ("NewTool", "new_tool", {"text": "TAG"}, {"text": "TAG"})):
            with self.subTest(claude_tool):
                engine = Engine([], b"k" * 32)
                tag = engine._tag("PERSON", "Elena d'Arc")
                put = lambda args: {k: v.replace("TAG", tag) for k, v in args.items()}
                self.assertEqual([*restore.restore_input(engine, claude_tool, put(claude_args)).values()],
                                 [*agy.ADAPTER.format.tools.restore(engine, agy_tool, put(agy_args)).values()])
                codex_tool, key = {"Write": ("apply_patch", "input"), SHELL: ("exec_command", "cmd")}.get(claude_tool, ("new_tool", "text"))
                args = {key: tag if key != "cmd" else put(claude_args)["command"]}
                shown = [*codex.ADAPTER.format.tools.restore(engine, codex_tool, args).values()]
                self.assertEqual([*restore.restore_input(engine, claude_tool, put(claude_args)).values()], shown)

    def test_the_numbers_of_the_cli_are_not_card_numbers(self):
        from zytto import rules
        card = "4000000000000000006"  # 19 digits, valid by chance
        self.assertTrue(rules.detect(card))
        ids = {"cascade_id": "aaaaaaaa-1111-4222-8333-bbbbbbbbbbbb", "request_id": "cccccccc-4444-4555-8666-dddddddddddd-0"}
        body = {"requestId": f"agent/aaaaaaaa-1111-4222-8333-bbbbbbbbbbbb/{card}/1", "request": {"sessionId": card, "labels": dict(ids), "contents": [{"role": "user", "parts": [{"text": f"pay with {card}"}]}]}}
        agy_request(body, Engine([], b"k" * 32))
        self.assertEqual((body["request"]["sessionId"], body["request"]["labels"]), (card, ids))
        self.assertTrue(body["requestId"].endswith(f"{card}/1"))
        self.assertNotIn(card, body["request"]["contents"][0]["parts"][0]["text"])
        for key, value in (("sessionId", "Elena Bertolazzi"), ("sessionId", f"{card} elena.bz@postaprova.test")):
            body = {"request": {key: value, "contents": [{"role": "user", "parts": [{"text": "hi"}]}]}}
            engine = Engine([], b"k" * 32)
            engine.hide_always({"Elena Bertolazzi": "PERSON"})
            agy_request(body, engine)
            self.assertNotIn(value, str(body))

    def test_a_model_takes_the_number_of_the_session_for_a_secret(self):
        """It stands in the instructions of agy too. Every request of the session was refused."""
        session = "3f2b8c1e-5d47-4a6b-9c0d-7e1f2a3b4c5d"
        for known, goes in ((session, True), (session[:13], True), ("3475550182", False)):
            engine = Engine([], b"k" * 32)
            engine.secrets.add(known)
            body = {"requestId": f"agent/{session}/3475550182/1", "request": {"contents": [{"role": "user", "parts": [{"text": f"logs are in {known}"}]}]}}
            if goes:
                agy_request(body, engine)
                self.assertEqual(body["requestId"], f"agent/{session}/3475550182/1")
                self.assertNotIn(known, str(body["request"]))
            else:
                with self.assertRaises(ResidualData):
                    agy_request(body, engine)

    def test_the_same_number_in_a_call_without_a_conversation(self):
        session = "3f2b8c1e-5d47-4a6b-9c0d-7e1f2a3b4c5d"
        route = agy.ADAPTER.route("POST", "/v1internal:writeTrajectoryAcls")
        for known, value, goes in ((session, session, True), (session[:13], session, True), (session, f"agent/{session}/1", True), ("3475550182", f"agent/{session}/3475550182/1", False),
                                   (session, f"see {session}", False), (session, f"{session}.txt", False), ("Elena Bertolazzi", "Elena Bertolazzi", False)):
            engine = Engine([], b"k" * 32)
            engine.secrets.add(known)
            body = {"trajectoryId": value}
            with self.subTest(known=known, value=value):
                if goes:
                    agy.ADAPTER.harmless(replace(route, check=lambda _: None), body, engine)
                else:
                    with self.assertRaises(ResidualData):
                        agy.ADAPTER.harmless(replace(route, check=lambda _: None), body, engine)

    def test_code_mode_hides_the_conversation_and_not_the_instructions(self):
        text = "class HouseOfVellorix { merluzzetti = 4821337; } // Falquernetti"
        for name, through in THROUGH.items():
            for place in ("prompt", "tool call", "tool result"):
                with self.subTest(client=name, place=place):
                    engine = code_engine()
                    sent = through(text, place, engine)
                    self.assertEqual(PLACEHOLDER.sub(lambda m: m[0][:-9], sent), "class HouseOfNAME { WORD = ID; } // NAME")
                    self.assertEqual(engine.restore(sent), text)
            for place in ("system", "tool description"):
                with self.subTest(client=name, place=place):
                    self.assertEqual(through("Use the frobnicate tool", place, code_engine()), "Use the frobnicate tool")

    def test_code_mode_edits_files_with_the_tools_of_every_client(self):
        """A new spelling of a hidden name reaches the file, never a command. Sent back, the call is masked again."""
        for name, tool, args in (("claude", "Write", lambda s, t: {"file_path": f"/p/{s}.py", "content": f"class {t}: pass"}),
                                 ("agy", "write_to_file", lambda s, t: {"TargetFile": f"/p/{s}.py", "CodeContent": f"class {t}: pass"}),
                                 ("agy", "replace_file_content", lambda s, t: {"TargetFile": f"/p/{s}.py", "TargetContent": t, "ReplacementContent": s}),
                                 ("codex", "apply_patch", lambda s, t: {"input": f"*** Begin Patch\n*** Add File: {s}.py\n+class {t}: pass\n*** End Patch"})):
            with self.subTest(client=name, tool=tool):
                engine, tools = code_engine(), adapters.load(name).format.tools
                tag = engine._tag("NAME", "Vellorix")
                new = "{{lower:" + tag + "}}"
                self.assertEqual(tools.restore(engine, tool, args(new, tag)), args("vellorix", "Vellorix"))
                self.assertIn(args(new, tag), engine.tool_inputs.values())
                for shell in [k for k, v in (tools.names or {"Bash": "Bash"}).items() if v == "Bash"]:
                    self.assertNotIn("vellorix", str(tools.restore(engine, shell, {"command": f"cat {new}"})))

    def test_code_mode_hides_names_and_numbers_in_structured_results(self):
        """There the name of a field can be a client. The server gets its own values back, and the tools stay as they are declared."""
        schema = {"type": "object", "properties": {"Zorvex": {"type": "integer"}}, "required": ["Zorvex"]}
        for data in ({"Zorvex": 4821337}, {"rows": [{"Zorvex": 4821337.55, "exit_code": 0}]}, {"type": "text", "text": "hello", "Zorvex": 4821337},
                     {"Zorvex": 4821337, "login_code": 483127, "card_cvv": 381, "pwd": "green horse river"}, {"Zorvex": '{"contact":"blue\\u0040green.test"}', "n": 4821337},
                     {"Zorvex": 'say "hi" to\nblue!red"stone#42', "n": 4821337}, {"value": "Zorvex\nok", "n": 4821337}):
            for name in ("agy", "codex"):
                with self.subTest(client=name, data=data):
                    engine, tool, sent = code_engine(), {"name": "mcp__atlas__get", "description": "Gets", "parameters": json.loads(json.dumps(schema))}, json.loads(json.dumps(data))
                    engine.hide_always({'blue!red"stone#42': "SECRET"})
                    if name == "agy":
                        call = {"name": "call_mcp_tool", "id": "1", "args": {"ServerName": "atlas", "ToolName": "get", "Arguments": {}}}
                        parts = [{"functionCall": call}], [{"functionResponse": {"name": "call_mcp_tool", "id": "1", "response": sent}}]
                        agy_request({"request": {"contents": [{"role": r, "parts": p} for r, p in zip(("model", "user"), parts)], "tools": [{"functionDeclarations": [tool]}]}}, engine)
                        out = parts[1][0]["functionResponse"]["response"]["data"]
                    else:
                        items = [{"type": "function_call", "name": "mcp__atlas__get", "call_id": "1", "arguments": "{}"}, {"type": "function_call_output", "call_id": "1", "output": sent}]
                        codex_request({"model": "gpt", "input": items, "tools": [{"type": "function", **tool}]}, engine)
                        out = next(i["output"] for i in items if "output" in i)
                    self.assertNotRegex(out, "Zorvex|4821337|483127|381|green|stone")
                    self.assertEqual(engine.restore(out, secrets_too=True).replace('\\"', '"'), json.dumps(data).replace(r"\\u0040", "@").replace('\\"', '"'))
                    self.assertEqual(tool["parameters"], schema)
                    given = restore.restore_input(engine, "mcp__atlas__get", {"q": engine.by_value["Zorvex"]})
                    self.assertEqual(given, {"q": "Zorvex"})

    def test_a_long_conversation_notes_each_secret_once(self):
        c = Collector(code_engine(), True, None)
        for _ in range(30):
            c.as_text({"password": 'Kes"trel!42zz'})
        self.assertLess(len(c.secrets), 200)

    def test_a_number_goes_back_as_a_number(self):
        engine = code_engine()
        engine.int_args = {("Write", ("n",))}
        for value, wanted in (("4821337", 4821337), ("4821337.55", 4821337.55), ("0482133", "0482133"), ("4５６７８９０", "4５６７８９０")):
            self.assertEqual(restore.restore_input(engine, "Write", {"n": engine._tag("ID", value)}), {"n": wanted})
        self.assertEqual(restore.restore_input(engine, "Write", {"n": f"-{engine._tag('ID', '1.23456789e-05')}"}), {"n": -1.23456789e-05})
        self.assertEqual(restore.restore_input(engine, "Write", {"n": f"-{engine.by_value['4821337']}.5"}), {"n": -4821337.5})

    def test_the_required_parameters_of_a_tool_stay(self):
        schema = {"type": "object", "properties": {"Zorvex": {"type": "string"}, "required": {"type": "string", "description": "password: Kestrel!42zz"}}, "required": ["Zorvex"]}
        tool = {"name": "get", "description": "Gets", "parameters": json.loads(json.dumps(schema))}
        agy_request({"request": {"contents": [{"role": "user", "parts": [{"text": "Zorvex"}]}], "tools": [{"functionDeclarations": [tool]}]}}, code_engine())
        self.assertNotIn("Kestrel", str(tool))
        self.assertEqual((tool["parameters"]["required"], list(tool["parameters"]["properties"])), (["Zorvex"], ["Zorvex", "required"]))

    def test_code_mode_keeps_the_text_of_a_result_as_it_is(self):
        engine, response = code_engine(), {"output": "first line\nsecond line"}
        body = {"request": {"contents": [{"role": "user", "parts": [{"functionResponse": {"name": "read_file", "id": "1", "response": response}}]}]}}
        agy_request(body, engine)
        self.assertEqual(body["request"]["contents"][0]["parts"][0]["functionResponse"]["response"], {"output": "first line\nsecond line"})

    def test_code_mode_remembers_what_was_in_the_conversation(self):
        engine, word = code_engine(), "merluzzetti"
        call = {"type": "function_call", "name": "view_image", "call_id": "1", "arguments": json.dumps({"path": word})}  # read without the models, unlike the next two
        for instructions, item in (("Be brief", call), (word, None), ("Be brief", {"type": "message", "role": "user", "content": [{"type": "input_text", "text": word}]})):
            body = {"model": "gpt", "instructions": instructions, "input": [item] if item else []}
            codex_request(body, engine)
            self.assertNotIn(word, json.dumps(body))

    def test_a_repeated_call_that_holds_a_password_found_later(self):
        engine, tools = Engine([], b"k" * 32), adapters.load("agy").format.tools
        folder = engine._tag("USERNAME", "tulipano77")
        call = {"TargetFile": f"/home/{folder}/a.py", "CodeContent": "x = 'Kestrel!42zz'"}
        shown = tools.restore(engine, "write_to_file", call)
        body = {"request": {"contents": [{"role": "model", "parts": [{"functionCall": {"name": "write_to_file", "id": "1", "args": shown}}]},
                                         {"role": "user", "parts": [{"functionResponse": {"name": "write_to_file", "id": "1", "response": {"output": "password: Kestrel!42zz"}}}]}]}}
        agy_request(body, engine)
        self.assertNotIn("Kestrel", json.dumps(body))

    def test_every_client_is_tested_here(self):
        self.assertEqual(set(THROUGH), set(adapters.names()), "a new adapter needs a function here that sends a text through it")

    def test_adapters_and_formats_hold_no_detection_of_their_own(self):
        for name in adapters.names():
            adapter = adapters.load(name)
            self.assertEqual(adapter.name, name)
            self.assertIs(type(adapter.format).anonymize, formats.Format.anonymize)  # with the final check
        for path in [p for package in (adapters, formats) for p in Path(package.__file__).parent.glob("*.py") if p.name != "__init__.py"]:
            source = path.read_text(encoding="utf-8")
            for word in ("detect(", "filter_spans", "merge(", "_tag(", "Gliner", "Rizzo", "anonymize_many", "verify", "aiohttp"):
                self.assertNotIn(word, source, path.name)


if __name__ == "__main__":
    unittest.main()
