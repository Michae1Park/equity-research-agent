import json

from era_agent.agent.loop import ANSWER_NOW, Agent
from era_agent.agent.tools import Toolbox
from era_agent.models import Response, ToolCall
from test_agent_tools import FACT, make_sec, make_store

ANSWER = {
    "answer": "Apple's R&D was $34,550 million in fiscal 2025 [1].",
    "claims": [
        {
            "id": 1,
            "value": 34550,
            "unit": "USD millions",
            "company": "AAPL",
            "fiscal_year": 2025,
            "chunk_ids": [FACT],
        }
    ],
    "abstained": False,
}
XBRL = {"company": "AAPL", "concept": "ResearchAndDevelopmentExpense", "fiscal_year": 2025}


class Scripted:
    name = "scripted"

    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    def complete(self, messages, tools=None, system=None, max_tokens=0, tool_choice=None):
        self.seen.append((list(messages), tool_choice))
        reply = self.replies.pop(0)
        calls = (
            [ToolCall(f"c{i}", n, a) for i, (n, a) in enumerate(reply)]
            if isinstance(reply, list)
            else []
        )
        return Response(reply if isinstance(reply, str) else "", calls, 10, 5, 0.0, "s", "stop")


def agent(tmp_path, replies, **kwargs) -> tuple[Agent, Scripted]:
    model = Scripted(replies)
    toolbox = Toolbox(make_store(tmp_path), None, make_sec(tmp_path))
    return Agent(model, toolbox, **kwargs), model


def test_tool_results_feed_the_next_turn_and_the_answer_is_verified(tmp_path):
    run_agent, model = agent(tmp_path, [[("xbrl_facts", XBRL)], json.dumps(ANSWER)])
    run = run_agent.run("What was Apple's R&D in fiscal 2025?")
    assert run.stop == "answered" and [s.name for s in run.tool_calls] == ["xbrl_facts"]
    tool_message = model.seen[1][0][-1]
    assert tool_message["role"] == "tool" and FACT in tool_message["content"]
    assert run.answer["claims"][0]["status"] == "verified"
    assert model.seen[0][1] == "required"


def test_calls_past_the_budget_error_and_the_model_must_answer(tmp_path):
    calls = [("calculator", {"op": "sum", "inputs": {"a": i}}) for i in range(3)]
    run_agent, model = agent(tmp_path, [calls, json.dumps(ANSWER)], max_calls=2)
    run = run_agent.run("q")
    assert [s.result.get("error") for s in run.tool_calls] == [None, None, ANSWER_NOW]
    assert model.seen[-1][1] == "none" and run.stop == "budget"


def test_a_reply_that_is_not_json_gets_one_retry(tmp_path):
    run_agent, model = agent(tmp_path, ["Let me think…", json.dumps(ANSWER)])
    assert run_agent.run("q").answer["claims"]
    assert model.seen[1][0][-1]["content"] == "Reply again with only the JSON object."
    run_agent, _ = agent(tmp_path / "b", ["no", "still no"])
    assert run_agent.run("q").answer["format_error"]


def test_text_tool_set_prompt_does_not_mention_sec_tools(tmp_path):
    run_agent, _ = agent(tmp_path, [])
    assert "xbrl_facts" in run_agent.system and "{" not in run_agent.system.split("Corpus")[0]
    run_agent.toolbox.tool_set = "text"
    run_agent.__post_init__()
    assert "xbrl" not in run_agent.system


def test_a_repeated_call_returns_an_error_and_still_counts(tmp_path):
    call = ("calculator", {"op": "sum", "inputs": {"a": 1}})
    run_agent, _ = agent(tmp_path, [[call], [call], json.dumps(ANSWER)])
    run = run_agent.run("q")
    assert run.tool_calls[0].result["result"] == 1
    assert "already made" in run.tool_calls[1].result["error"]


def test_a_long_conversation_must_answer_with_tools_off(tmp_path):
    call = [("calculator", {"op": "sum", "inputs": {"a": 1}})]
    run_agent, model = agent(tmp_path, [call, json.dumps(ANSWER)], max_context=10)
    run = run_agent.run("q")
    assert model.seen[1][1] == "none" and run.stop == "budget"


def test_tool_results_are_cut_to_the_context_left(tmp_path):
    big = [("calculator", {"op": "sum", "inputs": {f"x{i}": i for i in range(400)}})]
    run_agent, model = agent(tmp_path, [big, json.dumps(ANSWER)], max_context=200)
    run = run_agent.run("q")
    content = model.seen[1][0][-2]["content"]
    assert content.endswith("answer from what you have)") and len(content) < 700
    assert model.seen[1][1] == "none" and run.stop == "budget"


def test_tool_markup_or_a_bare_claims_list_is_not_an_answer(tmp_path):
    markup = '<tool_call>\n<function=calculator>\n<parameter=inputs>\n{"a": 1}\n</parameter>'
    for bad in (markup, json.dumps(ANSWER["claims"])):
        run_agent, model = agent(tmp_path / str(len(bad)), [bad, json.dumps(ANSWER)])
        assert run_agent.run("q").answer["claims"], bad
        assert model.seen[1][0][-1]["content"] == "Reply again with only the JSON object."


def test_the_answer_turn_after_the_budget_says_why(tmp_path):
    calls = [("calculator", {"op": "sum", "inputs": {"a": i}}) for i in range(2)]
    run_agent, model = agent(tmp_path, [calls, json.dumps(ANSWER)], max_calls=2)
    run_agent.run("q")
    assert model.seen[-1][0][-1] == {"role": "user", "content": ANSWER_NOW}


def test_context_cap_follows_server_window():
    from types import SimpleNamespace

    from era_agent.agent.loop import context_cap

    def model(window):
        return SimpleNamespace(context_window=lambda: window)

    assert context_cap(model(32768), 180000, 4000) == 32768 - 4000 - 4096
    assert context_cap(model(200000), 180000, 4000) == 171000
    assert context_cap(model(None), 180000, 4000) == 180000
    assert context_cap(SimpleNamespace(), 20000, 4000) == 20000


def test_a_failed_revision_after_review_keeps_the_reviewed_draft(tmp_path):
    uncited = dict(ANSWER, answer=ANSWER["answer"] + " That is 12.5% of sales.")
    run_agent, _ = agent(tmp_path, [[("xbrl_facts", XBRL)], json.dumps(uncited), "{}"])
    run = run_agent.run("What was Apple's R&D in fiscal 2025?")
    assert run.stop == "answered" and "12.5%" in run.answer["answer"] and not run.answer["format_error"]


def test_hidden_reasoning_tokens_do_not_fill_the_context(tmp_path):
    from era_agent.agent.loop import Step

    run_agent, _ = agent(tmp_path, [], max_context=20000)
    state = {"steps": [Step("model", 0.0, input_tokens=9000, output_tokens=8000)],
             "messages": [{"role": "assistant", "content": "", "tool_calls": []},
                          {"role": "tool", "content": "x" * 3000}]}
    assert run_agent._used(state) < 10500


def test_past_the_compaction_mark_older_turns_become_anchored_notes(tmp_path):
    big = {"op": "sum", "inputs": {"a": 1}}
    replies = [[("calculator", big)], [("calculator", dict(big, inputs={"a": 2}))],
               "## Question\nR&D\n## Findings\nR&D 34550 [model:x]", json.dumps(ANSWER)]
    run_agent, model = agent(tmp_path, replies, max_context=20000, compact=True)
    run_agent._used = lambda state: 19000 if sum(s.kind == "model" for s in state["steps"]) == 2 else 100
    run = run_agent.run("What was Apple's R&D in fiscal 2025?")
    compacted = model.seen[-1][0]
    assert [s.kind for s in run.steps].count("compact") == 1
    assert compacted[0]["content"].startswith("Question:")
    assert "R&D 34550 [model:x]" in compacted[1]["content"]
    assert compacted[2]["role"] == "assistant" and compacted[-1]["role"] == "tool"
    assert run.stop == "answered"
