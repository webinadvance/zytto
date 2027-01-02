"""What would lead the Copilot CLI around the proxy, all of it named by `copilot --help` of 1.0.129."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zytto.adapters import Route
from zytto.adapters import copilot
from zytto.adapters.copilot import ADAPTER


class ClientTests(unittest.TestCase):
    def test_what_leads_around_the_proxy_is_refused(self):
        for args in (["--yolo"], ["--allow-all"], ["--connect"], ["--acp"], ["--share-gist"], ["--model", "x"],
                     ["--additional-mcp-config", "x"], ["--enable-all-github-mcp-tools"], ["--provider", "x"], ["--auto-tier", "x"],
                     ["--allow-tool", "view", "--yolo"], ["--available-tools", "view", "--allow-all"], ["--secret-env-vars", "A", "--connect"],  # a list of tools ends at the next flag, it never eats it
                     ["api"], ["app"], ["login"], ["update"], ["mcp"], ["sessions"], ["workflow"]):
            with self.subTest(args=args), mock.patch.object(copilot, "_policy", return_value=None), self.assertRaises(SystemExit):
                ADAPTER.check(args, {}, set())
        for args in ([], ["-p", "fix the bug"], ["--prompt", "fix it"], ["--sync-session=off"], ["--allow-tool", "view", "fix it"], ["--mode", "agent"]):
            with self.subTest(args=args):
                with mock.patch.object(copilot, "_policy", return_value=None):
                    ADAPTER.check(args, {}, set())
        for env in ({"COPILOT_PROVIDER_BASE_URL": "https://x.test"}, {"COPILOT_PROVIDERS_CONFIG": "c"}, {"COPILOT_MODEL": "m"},
                    {"COPILOT_OFFLINE": "true"}, {"COPILOT_HOME": "h"}, {"COPILOT_ALLOW_ALL": "1"},
                    {"copilot_Providers_Config": "c"}, {"Copilot_home": "h"}):  # Windows spells its variables however it likes
            with self.subTest(env=env), mock.patch.object(copilot, "_policy", return_value=None), self.assertRaises(SystemExit):
                ADAPTER.check([], dict(env), set())

    def test_tokens_and_telemetry_never_reach_the_session(self):
        env = {"GITHUB_TOKEN": "g", "GH_TOKEN": "h", "GH_HOST": "x", "OTEL_EXPORTER_OTLP_ENDPOINT": "https://x.test", "COPILOT_OTEL_LOGS": "1",
               "GITHUB_COPILOT_PROMPT_MODE_EXTENSIONS": "1", "Github_Token": "w", "copilot_home_bad": "k", "PATH": "keep"}
        with mock.patch.object(copilot, "_policy", return_value=None):
            ADAPTER.check([], env, set())
        self.assertEqual(env, {"copilot_home_bad": "k", "PATH": "keep"}, "check() gets the dict the CLI later merges, so deleting here deletes for the session")
        # copilot_home_bad is not the own variable: the name differs, not just the capitals — that one belongs to the user

    def test_how_it_starts(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(copilot, "_policy", return_value=None), \
             mock.patch.object(copilot.subprocess, "run", return_value=mock.Mock(stdout=b"1.0.129")), \
             mock.patch.dict(copilot.os.environ, {copilot.UPSTREAM: "https://model.example.test/v1", copilot.MODEL: "masked-model"}):
            command, env = ADAPTER.command("copilot", [], "http://127.0.0.1:9/v1k", Path(folder))
            providers = json.loads((Path(folder) / "providers.json").read_text(encoding="utf-8"))
        provider = providers["providers"][0]
        self.assertEqual(provider["baseUrl"], "http://127.0.0.1:9/v1k/v1")
        self.assertEqual(provider["wireApi"], "responses")
        self.assertEqual(provider["transport"], "http")  # websockets would move the model traffic into a socket no proxy ever sees
        self.assertEqual(provider["apiKey"], "***")  # a stand-in on purpose: the file lies in plain text, the real key appears only at address()
        self.assertEqual(providers["models"], [{"id": "masked-model", "provider": "zytto"}])
        self.assertEqual(env["COPILOT_MODEL"], "zytto/masked-model")
        self.assertEqual(env["COPILOT_OFFLINE"], "true")
        self.assertTrue(env["COPILOT_PROVIDERS_CONFIG"][1] == ":", str(Path(folder))[:2])  # a native C:\... or \\...\ path, the CLI ignores the other kind
        self.assertEqual(command[:2], ["copilot", "--disable-builtin-mcps"])

    def test_only_the_chat_route_is_named(self):
        self.assertIsNotNone(ADAPTER.route("POST", "/v1/responses"))
        for method, path in (("GET", "/v1/responses"), ("POST", "/v1/chat/completions"), ("GET", "/v1/models"), ("POST", "/v1/responses/compact")):
            with self.subTest(method=method, path=path):
                self.assertIsNone(ADAPTER.route(method, path))

    def test_the_key_replaces_the_name_the_client_sent(self):
        route = Route("chat", "https://model.example.test/v1/responses", ADAPTER.format)
        for name in ("authorization", "Authorization"):
            with self.subTest(name=name):
                ADAPTER.key = "real"
                headers = {name: "Bearer ***", "accept": "*/*"}
                try:
                    self.assertEqual(ADAPTER.address(route, headers), route.url)
                    self.assertEqual(headers, {name: "Bearer real", "accept": "*/*"})  # replaced, not added: a second one would ride along
                finally:
                    ADAPTER.key = ""
        ADAPTER.address(route, headers := {"authorization": "Bearer ***"})  # without a key of the user even the stand-in stays home
        self.assertEqual(headers, {})
