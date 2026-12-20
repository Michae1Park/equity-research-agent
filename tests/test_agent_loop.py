import json

from era_agent.agent.loop import ANSWER_NOW, FORCE_ANSWER, JSON_ONLY, Agent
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
        return Response(reply if isinstance(reply, str) else "", calls, 10, 5, 0.0, "s",
                        "length" if reply is None else "stop")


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
    budget = {"code": "budget_exhausted", "message": ANSWER_NOW}
    assert [s.result.get("error") for s in run.tool_calls] == [None, None, budget]
    assert model.seen[-1][1] == FORCE_ANSWER and run.stop == "budget"


def test_a_reply_that_is_not_json_gets_one_retry(tmp_path):
    run_agent, model = agent(tmp_path, ["Let me think…", json.dumps(ANSWER)])
    assert run_agent.run("q").answer["claims"]
    assert model.seen[1][0][-1]["content"] == JSON_ONLY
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
    assert "already made" in run.tool_calls[1].result["error"]["message"]


def test_a_long_conversation_must_call_the_answer_tool(tmp_path):
    call = [("calculator", {"op": "sum", "inputs": {"a": 1}})]
    run_agent, model = agent(tmp_path, [call, json.dumps(ANSWER)], max_context=10)
    run = run_agent.run("q")
    assert model.seen[1][1] == FORCE_ANSWER and run.stop == "budget"


def test_tool_results_are_cut_to_the_context_left(tmp_path):
    big = [("calculator", {"op": "sum", "inputs": {f"x{i}": i for i in range(400)}})]
    run_agent, model = agent(tmp_path, [big, json.dumps(ANSWER)], max_context=200)
    run = run_agent.run("q")
    content = model.seen[1][0][-2]["content"]
    assert content.endswith("answer from what you have)") and len(content) < 700
    assert model.seen[1][1] == FORCE_ANSWER and run.stop == "budget"


def test_tool_markup_or_a_bare_claims_list_is_not_an_answer(tmp_path):
    markup = '<tool_call>\n<function=calculator>\n<parameter=inputs>\n{"a": 1}\n</parameter>'
    for bad in (markup, json.dumps(ANSWER["claims"])):
        run_agent, model = agent(tmp_path / str(len(bad)), [bad, json.dumps(ANSWER)])
        assert run_agent.run("q").answer["claims"], bad
        assert model.seen[1][0][-1]["content"] == JSON_ONLY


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
    assert run.stop == "answered" and "12.5%" in run.answer["answer"]
    assert not run.answer["format_error"]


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
    run_agent, model = agent(tmp_path, replies, max_context=20000, compact=True, compact_share=0)
    run_agent._used = lambda state: 19000 if model_turns(state) == 2 else 100
    run = run_agent.run("What was Apple's R&D in fiscal 2025?")
    compacted = model.seen[-1][0]
    assert [s.kind for s in run.steps].count("compact") == 1
    assert compacted[0]["content"].startswith("Question:")
    assert "R&D 34550 [model:x]" in compacted[1]["content"]
    assert compacted[2]["role"] == "assistant" and compacted[-1]["role"] == "tool"
    assert run.stop == "answered"


def model_turns(state) -> int:
    return sum(s.kind == "model" for s in state["steps"])


def compacting(tmp_path, replies, compact_after=(2,), **kwargs):
    run_agent, model = agent(tmp_path, replies, max_context=20000, compact=True, compact_share=0,
                             **kwargs)
    run_agent._used = lambda state: (19000 if model_turns(state) in compact_after
                                     and state["steps"][-1].kind != "compact" else 100)
    return run_agent, model


def calc(a):
    return [("calculator", {"op": "sum", "inputs": {"a": a}})]


def test_kept_turns_never_start_with_an_orphan_tool_result(tmp_path):
    run_agent, model = compacting(tmp_path,
                                  [calc(1), calc(2), "## Findings\nx", json.dumps(ANSWER)])
    run_agent.run("q")
    sent = model.seen[-1][0]
    for i, m in enumerate(sent):
        if m["role"] == "tool":
            assert any(p["role"] == "assistant" and p.get("tool_calls") for p in sent[:i])
    assert sent[2]["role"] == "assistant" and sent[2]["tool_calls"]


def test_empty_compaction_notes_keep_the_earlier_notes(tmp_path):
    replies = [calc(1), calc(2), "## Findings\nfirst 41 [model:a]", calc(3), "", json.dumps(ANSWER)]
    run_agent, model = compacting(tmp_path, replies, compact_after=(2, 3))
    run = run_agent.run("q")
    assert [s.kind for s in run.steps].count("compact") == 2
    assert "first 41 [model:a]" in model.seen[-1][0][1]["content"]


def test_a_second_compaction_merges_into_the_notes_not_the_old_notes_message(tmp_path):
    replies = [calc(1), calc(2), "## Findings\nfirst", calc(3), "## Findings\nfirst\nsecond",
               json.dumps(ANSWER)]
    run_agent, model = compacting(tmp_path, replies, compact_after=(2, 3))
    run_agent.run("q")
    second_prompt = model.seen[4][0][0]["content"]
    assert second_prompt.startswith("Existing notes:\n## Findings\nfirst")
    assert "Earlier turns were compacted" not in second_prompt.split("New transcript to merge:")[1]
    sent = model.seen[-1][0]
    assert sum("Earlier turns were compacted" in str(m.get("content")) for m in sent) == 1


def test_ids_from_compacted_results_can_still_be_cited(tmp_path):
    from era_agent.agent.loop import RESEARCH_ANSWER_SPEC

    run_agent, model = compacting(
        tmp_path, [[("xbrl_facts", XBRL)], calc(2), "## Findings\nR&D", json.dumps(ANSWER)])
    run = run_agent.run("q")
    assert FACT not in json.dumps([m.get("content") for m in model.seen[-1][0]][2:-2])
    run_agent.answer_spec = RESEARCH_ANSWER_SPEC
    cited = {"proposed_changes": [{"driver": "x", "evidence": [FACT]}]}
    made_up = {"proposed_changes": [{"driver": "x", "evidence": ["model:none"]}]}
    assert not run_agent._unsupported(cited, {"steps": run.steps})
    assert run_agent._unsupported(made_up, {"steps": run.steps})


def test_agents_without_compaction_never_compact(tmp_path):
    run_agent, model = agent(tmp_path, [calc(1), calc(2), json.dumps(ANSWER)], max_context=20000)
    run_agent._used = lambda state: 19000 if len(state["steps"]) > 2 else 100
    run = run_agent.run("q")
    assert "compact" not in [s.kind for s in run.steps]


def test_research_context_follows_the_served_window():
    from era_agent.agent.factory import RESEARCH
    from era_agent.agent.loop import context_cap

    class Served:
        def context_window(self):
            return 118784

    expected = 118784 - RESEARCH["max_tokens"] - 118784 // 8
    assert context_cap(Served(), RESEARCH["max_context"], RESEARCH["max_tokens"]) == expected
    assert context_cap(Served(), 20000, 4000) == 20000


def test_a_turn_cut_off_while_reasoning_is_nudged_without_using_the_format_retry(tmp_path):
    from era_agent.agent.loop import CUT_OFF

    run_agent, model = agent(tmp_path,
                             [[("xbrl_facts", XBRL)], None, "not json", json.dumps(ANSWER)])
    run = run_agent.run("q")
    assert model.seen[2][0][-1]["content"] == CUT_OFF
    assert run.stop == "answered" and run.answer["claims"][0]["status"] == "verified"


def test_repeated_cut_offs_end_as_truncated_not_answered(tmp_path):
    run_agent, _ = agent(tmp_path, [[("xbrl_facts", XBRL)], None, None, None])
    assert run_agent.run("q").stop == "truncated"


def test_research_thinks_with_the_sampling_the_model_card_gives_for_thinking():
    from era_agent.agent.factory import RESEARCH
    from era_agent.models import OpenAICompatibleModel

    model = OpenAICompatibleModel("m", thinking=True, temperature=RESEARCH["temperature"],
                                  top_p=RESEARCH["top_p"], top_k=RESEARCH["top_k"])
    assert model.temperature >= 0.6 and model.top_p == 0.95 and model._extra["top_k"] == 20
    assert model._extra["chat_template_kwargs"] == {"enable_thinking": True}


def test_reasoning_goes_back_to_the_model_on_later_tool_turns():
    from era_agent.models import ToolCall, _openai_messages

    sent = _openai_messages([{"role": "user", "content": "q"},
                             {"role": "assistant", "content": "",
                              "reasoning": "check other income first",
                              "tool_calls": [ToolCall("c1", "model_view", {})]},
                             {"role": "tool", "tool_call_id": "c1", "content": "{}"}])
    assert sent[1]["reasoning"] == "check other income first"


def test_research_caps_thinking_with_a_budget_not_only_the_output_limit():
    from era_agent.agent.factory import RESEARCH
    from era_agent.models import OpenAICompatibleModel

    model = OpenAICompatibleModel("m", thinking=True, thinking_budget=RESEARCH["thinking_budget"])
    assert model._extra["thinking_token_budget"] < RESEARCH["max_tokens"]
    plain = OpenAICompatibleModel("m", thinking=False, thinking_budget=8000)
    assert "thinking_token_budget" not in plain._extra


def test_compaction_does_not_rerun_when_it_would_free_too_little(tmp_path):
    replies = [calc(1), calc(2), "## Findings\nx", calc(3), calc(4), json.dumps(ANSWER)]
    run_agent, model = agent(tmp_path, replies, max_context=20000, compact=True)
    run_agent._used = lambda state: 19000 if model_turns(state) >= 2 else 100
    import era_agent.agent.loop as loop

    real = loop._render
    sizes = iter([30000, 30000, 10, 10, 10, 10])
    loop._render = lambda m: "x" * next(sizes, 10)
    try:
        run = run_agent.run("q")
    finally:
        loop._render = real
    assert [s.kind for s in run.steps].count("compact") == 1
