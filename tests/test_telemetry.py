import sqlite3
from types import SimpleNamespace

from era_agent import telemetry
from era_agent.models import Response, _reasoning


def test_reasoning_text_is_read_from_the_server_message():
    assert _reasoning(SimpleNamespace(reasoning_content="think", model_extra={})) == "think"
    assert _reasoning(SimpleNamespace(model_extra={"reasoning": "think"})) == "think"
    assert _reasoning(SimpleNamespace(model_extra={})) == ""


def test_the_call_log_keeps_the_reasoning_and_upgrades_old_logs(tmp_path, monkeypatch):
    path = tmp_path / "telemetry.db"
    old = sqlite3.connect(path)
    old.executescript(telemetry.SCHEMA)
    old.close()
    monkeypatch.setenv("ERA_TELEMETRY_DB", str(path))
    monkeypatch.setattr(telemetry, "_conn", None)

    class Model:
        name = "m"

        @telemetry.logged_complete
        def complete(self, messages, tools=None, system=None, max_tokens=0, tool_choice=None):
            return Response("", [], 1, 2, 0.1, "m", "length", reasoning="step by step")

    with telemetry.run("test"):
        Model().complete([{"role": "user", "content": "q"}])
    row = sqlite3.connect(path).execute("select reasoning, stop_reason from llm_calls").fetchone()
    assert row == ("step by step", "length")
