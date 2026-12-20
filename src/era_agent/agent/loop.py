import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from era_agent.agent.schema import problems as schema_problems
from era_agent.agent.schema import strict
from era_agent.agent.tools import Toolbox, tool_error
from era_agent.generation.answers import finalize, unparsed
from era_agent.generation.generate import corpus_table
from era_agent.generation.verify import numbers_in, unit_scale
from era_agent.models import Model, ToolSpec, parse_json
from era_agent.prompts import DEFAULT_SET, PROMPTS, agent_prompt
from era_agent.research.refs import Resolver

PROMPT = PROMPTS / "agent.md"
SEC_GUIDANCE = (
    "- xbrl_facts gives a figure as the company tagged it in XBRL; cite its xbrl_id. Prefer "
    "it for standard line items (revenue, net income, R&D), and the 10-K text (search_filings) "
    "for anything else or when the concept isn't found. It covers any SEC registrant.\n"
    "- edgar_filings answers which filings exist and when (dates, accessions); it has no "
    "financial data.\n"
)
ANSWER_NOW = "Tool budget used up. Call the answer tool now with what you have."
JSON_ONLY = "Submit your answer by calling the answer tool."
ANSWER = "answer"
NULLABLE_STRING = {"type": ["string", "null"]}
ANSWER_DOC = "Submit your final answer. Call it once, alone, when you are done; it ends your turn."


def answer_tool(properties: dict, required: list[str]) -> ToolSpec:
    return ToolSpec(ANSWER, ANSWER_DOC,
                    strict({"type": "object", "properties": properties, "required": required}))


ANSWER_SPEC = ToolSpec(
    ANSWER,
    ANSWER_DOC,
    strict({
        "type": "object",
        "properties": {
            "answer": {"type": "string",
                       "description": "The answer in plain language, citing claims as [1], [2]"},
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "text": {"type": "string"},
                        "value": {"type": ["number", "null"]},
                        "unit": NULLABLE_STRING,
                        "company": NULLABLE_STRING,
                        "period": NULLABLE_STRING,
                        "fiscal_year": {"type": ["integer", "null"]},
                        "chunk_ids": {"type": "array", "items": {"type": "string"}},
                        "calculation": {"type": ["object", "null"]},
                    },
                    "required": ["id", "text", "value", "chunk_ids"],
                },
            },
            "table": {"type": ["object", "null"]},
            "scope_notice": NULLABLE_STRING,
            "abstained": {"type": "boolean"},
            "assumptions": {"type": "array", "items": {"type": "object", "properties": {
                "driver": {"type": "string"}, "value": {"type": ["number", "null"]},
                "source": NULLABLE_STRING},
                "required": ["driver"]},
                "description": "The model drivers behind the model numbers in the answer"},
        },
        "required": ["answer", "claims", "abstained"],
    }),
)
IDS = {"type": "array", "items": {"type": "string"},
       "description": "ids from tool results that support it"}
RESEARCH_FIELDS = {
    "view": {"type": "string",
             "description": "Your view and the reasoning behind it, citing claims as [1], [2]"},
    "assumptions_at_risk": {"type": "array", "items": {"type": "object", "properties": {
        "driver": {"type": "string"}, "current": {"type": ["number", "null"]},
        "why": {"type": "string"}, "evidence": IDS}, "required": ["driver", "why", "evidence"]}},
    "proposed_changes": {"type": "array", "items": {"type": "object", "properties": {
        "driver": {"type": "string"}, "from": {"type": "number"}, "to": {"type": "number"},
        "scenario_version": {"type": ["string", "null"]}, "why": {"type": "string"},
        "evidence": IDS},
        "required": ["driver", "from", "to", "why", "evidence"]}},
    "would_change_my_mind": {"type": "string"},
    "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
}
RESEARCH_CARRIED = ("proposed_changes", "assumptions_at_risk")


def carry_over(reply: str, draft: str, fields: tuple[str, ...]) -> str:
    try:
        revised, earlier = json.loads(reply), json.loads(draft)
    except (TypeError, ValueError):
        return reply
    if not isinstance(revised, dict) or not isinstance(earlier, dict):
        return reply
    kept = {f: earlier[f] for f in fields if revised.get(f) is None and earlier.get(f)}
    return json.dumps(revised | kept, ensure_ascii=False) if kept else reply


RESEARCH_ANSWER_SPEC = ToolSpec(ANSWER, ANSWER_DOC, strict({
    **ANSWER_SPEC.parameters,
    "properties": {**ANSWER_SPEC.parameters["properties"], **RESEARCH_FIELDS},
    "required": [*ANSWER_SPEC.parameters["required"], "view", "confidence"],
}))
CALLS_LEFT = " [tool calls left: {left}]"
FORCE_ANSWER = {"type": "function", "function": {"name": ANSWER}}
REPEATED = "You already made this exact call; its result is above. Use it, or answer."
CONTEXT_FULL = " …(cut: the context is full; answer from what you have)"
REVIEW = ("Before this answer is final, fix these problems:\n{problems}\nEvery number in "
          "\"answer\" needs its own claim whose \"value\" is that number as the tool or calculator "
          "gave it, citing the ids that hold it (a calculated number cites its calculator call and "
          "its inputs' ids). Call tools if you need to, then call the answer tool again with the "
          "corrected answer.")
LABELS = re.compile(r"\[\d+\]|\b(?=\w*[A-Za-z])(?=\w*\d)\w+\b|\b(?:19|20)\d\d\b")
MATCH_TOLERANCE = 0.005
SMALL_COUNT = 100
CHARS_PER_TOKEN = 3
COMPACT_AT = 0.85
MIN_COMPACT_SHARE = 0.25
MAX_CUTS = 2
CUT_OFF = ("Your last turn used all its output room on reasoning and did nothing. Reason briefly, "
           "then act: call a tool or the answer tool.")
COMPACT_SYSTEM = (
    "You keep the working notes of an equity research analyst whose conversation is being "
    "compacted. Merge the new transcript into the existing notes and return the full updated notes "
    "under exactly these headings:\n## Question\n## Findings (each with its exact numbers and the "
    "ids that support it)\n## Drivers examined (driver, current value, what the evidence says)\n"
    "## Scenarios run (version, changes, result)\n## Open questions and next steps\nKeep every id "
    "and number exactly as written; drop nothing already in the notes unless the transcript "
    "contradicts it. Do not answer the question.")
COMPACTED = ("Earlier turns were compacted into these notes; the question above is unchanged. "
             "Tool results summarised here are still valid evidence and their ids may be cited."
             "\n\n{notes}")
MIN_RESULT_CHARS = 400


@dataclass
class Step:
    kind: str
    seconds: float
    name: str = ""
    arguments: dict | None = None
    result: dict | None = None
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Run:
    answer: dict
    steps: list[Step] = field(default_factory=list)
    seconds: float = 0.0
    stop: str = ""
    reply: str = ""

    @property
    def tool_calls(self) -> list[Step]:
        return [s for s in self.steps if s.kind == "tool"]


class State(TypedDict):
    messages: list[dict]
    steps: list[Step]
    calls: int
    turns: int
    retried: bool
    reviewed: bool
    draft: str
    cuts: int
    notes: str
    reply: str
    stop: str


def build_system(toolbox: Toolbox, max_calls: int, prompt=PROMPT,
                 prompt_set: str = DEFAULT_SET) -> str:
    if toolbox.tool_set in ("ask", "research"):
        nongaap = (toolbox.tool_set == "research"
                   and toolbox.book.settings["forecast"].get("nongaap"))
        default = agent_prompt(f"{toolbox.tool_set}{'-nongaap' if nongaap else ''}.md", prompt_set)
        return (
            (default if prompt == PROMPT else prompt).read_text()
            .replace("{as_of}", toolbox.asof.date.isoformat())
            .replace("{max_calls}", str(max_calls))
            .replace("{coverage}", coverage_table(toolbox.store))
        )
    full = toolbox.tool_set == "full"
    return (
        prompt.read_text()
        .replace("{tool_guidance}", SEC_GUIDANCE if full else "")
        .replace("{max_calls}", str(max_calls))
        .replace("{xbrl_ids}", " or xbrl_id values, or a filing's accession_no" if full else "")
        .replace("{corpus}", corpus_table(toolbox.store))
    )


def coverage_table(store) -> str:
    lines = ["Coverage (latest period of each form filed before today; earliest period):"]
    by_company: dict[str, list] = {}
    names = {}
    for f in store.filings():
        names[f.ticker] = f.company_name
        by_company.setdefault(f.ticker, []).append(f)
    for ticker, filings in sorted(by_company.items()):
        latest = {}
        for f in sorted(filings, key=lambda f: f.filing_date):
            fy, fp = f.fiscal_year, f.fiscal_period
            latest[f.form] = f"{f'FY{fy}' if fp == 'FY' else f'{fy}{fp}'} (filed {f.filing_date})"
        earliest = min(f.period_end_date for f in filings)
        forms = "; ".join(f"{f} {latest[f]}" for f in ("ER", "10-Q", "10-K", "DEF14A")
                          if f in latest)
        also = _also_known_as(ticker, names[ticker])
        lines.append(f"- {ticker} {names[ticker]}{also}: {forms}; from {earliest}")
    return "\n".join(lines)


def _also_known_as(ticker: str, name: str) -> str:
    from era_agent.corpus import company_by_ticker

    try:
        aliases = [a for a in company_by_ticker(ticker).aliases if a.lower() not in name.lower()]
    except KeyError:
        return ""
    return f" (also {', '.join(aliases)})" if aliases else ""


def context_cap(model, max_context: int, max_tokens: int) -> int:
    window = getattr(model, "context_window", lambda: None)()
    return min(max_context, window - max_tokens - window // 8) if window else max_context


@dataclass
class Agent:
    model: Model
    toolbox: Toolbox
    max_calls: int = 12
    max_turns: int = 20
    max_tokens: int = 4000
    result_chars: int = 16000
    max_context: int = 20000
    prompt: Path = PROMPT
    prompt_set: str = DEFAULT_SET
    answer_spec: ToolSpec = field(default_factory=lambda: ANSWER_SPEC)
    review: bool = True
    compact: bool = False
    compact_share: float = MIN_COMPACT_SHARE

    def __post_init__(self):
        if self.toolbox.tool_set == "research" and self.answer_spec is ANSWER_SPEC:
            self.answer_spec = RESEARCH_ANSWER_SPEC
        self.max_context = context_cap(self.model, self.max_context, self.max_tokens)
        self.system = build_system(self.toolbox, self.max_calls, self.prompt, self.prompt_set)
        graph = StateGraph(State)
        graph.add_node("model", self._model)
        graph.add_node("tools", self._tools)
        graph.add_edge(START, "model")
        graph.add_conditional_edges(
            "model", self._route, {"tools": "tools", "model": "model", END: END}
        )
        graph.add_edge("tools", "model")
        self.graph = graph.compile()

    def run(self, question: str, history: list[dict] | None = None) -> Run:
        start = time.perf_counter()
        state = self.graph.invoke(
            {
                "messages": [*(history or []),
                             {"role": "user", "content": f"Question: {question}"}],
                "steps": [],
                "calls": 0,
                "turns": 0,
                "retried": False,
                "reviewed": False,
                "draft": "",
                "cuts": 0,
                "notes": "",
                "reply": "",
                "stop": "",
            },
            {"recursion_limit": 2 * self.max_turns + 5},
        )
        raw = parse_answer(state["reply"])
        answer = finalize(raw, self.toolbox.store, self.toolbox.sec, self.toolbox.book)
        return Run(answer, state["steps"], round(time.perf_counter() - start, 3), state["stop"],
                   state["reply"])


    def _used(self, state: State) -> int:
        last = next((s for s in reversed(state["steps"]) if s.kind in ("model", "compact")), None)
        if last is None:
            return 0
        if last.kind == "compact":
            rendered = sum(len(_render(m)) for m in state["messages"])
            return rendered // CHARS_PER_TOKEN + len(self.system) // CHARS_PER_TOKEN
        since = 0
        for message in reversed(state["messages"]):
            since += (len(json.dumps(message.get("tool_calls") or "", default=str))
                      + len(str(message.get("content") or ""))
                      + len(message.get("reasoning") or ""))
            if message["role"] == "assistant":
                break
        return last.input_tokens + since // CHARS_PER_TOKEN

    def _compact(self, state: State) -> dict:
        messages = state["messages"]
        question = next(i for i, m in enumerate(messages) if m["role"] == "user"
                        and str(m.get("content") or "").startswith("Question:"))
        tail = max(i for i, m in enumerate(messages) if m["role"] == "assistant")
        older = [m for m in messages[question + 1:tail]
                 if not str(m.get("content") or "").startswith("Earlier turns were compacted")]
        transcript = "\n\n".join(_render(m) for m in older)
        if len(transcript) // CHARS_PER_TOKEN < self.compact_share * self.max_context:
            return {}
        prompt = (f"Existing notes:\n{state['notes'] or '(none yet)'}\n\n"
                  f"{messages[question]['content']}\n\nNew transcript to merge:\n{transcript}")
        started = time.perf_counter()
        response = self.model.complete([{"role": "user", "content": prompt}], system=COMPACT_SYSTEM,
                                       max_tokens=self.max_tokens)
        notes = response.text.strip() or state["notes"]
        step = Step("compact", round(time.perf_counter() - started, 3), text=notes,
                    input_tokens=response.input_tokens, output_tokens=response.output_tokens)
        kept = [*messages[:question + 1],
                {"role": "user", "content": COMPACTED.format(notes=notes)}, *messages[tail:]]
        return {"messages": kept, "notes": notes, "steps": state["steps"] + [step]}

    def _model(self, state: State) -> dict:
        if self.compact and self._used(state) >= COMPACT_AT * self.max_context:
            state = state | self._compact(state)
        over = (
            state["calls"] >= self.max_calls
            or state["turns"] >= self.max_turns - 1
            or self._used(state) >= self.max_context
        )
        messages = state["messages"]
        if over and messages[-1]["role"] != "user":
            messages = messages + [{"role": "user", "content": ANSWER_NOW}]
        first = state["turns"] == 0
        later = [] if first else [self.answer_spec]
        tools = [self.answer_spec] if over else self.toolbox.specs + later
        started = time.perf_counter()
        response = self.model.complete(
            messages,
            tools=tools,
            system=self.system,
            max_tokens=self.max_tokens,
            tool_choice=FORCE_ANSWER if over else ("required" if first else None),
        )
        step = Step(
            "model",
            round(time.perf_counter() - started, 3),
            text=response.text,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
        )
        messages = messages + [response.message()]
        update = {
            "messages": messages,
            "notes": state.get("notes", ""),
            "steps": state["steps"] + [step],
            "turns": state["turns"] + 1,
            "reply": response.text,
            "stop": "",
        }
        submitted = next((c for c in response.tool_calls if c.name == ANSWER), None)
        if response.tool_calls and not submitted and not over:
            return update
        empty = not response.tool_calls and not response.text.strip()
        if response.stop_reason == "length" and empty:
            if state.get("cuts", 0) < MAX_CUTS:
                return update | {"messages": messages + [{"role": "user", "content": CUT_OFF}],
                                 "cuts": state.get("cuts", 0) + 1, "stop": "retry"}
            if state.get("draft"):
                return update | {"reply": state["draft"], "stop": "answered"}
            return update | {"stop": "truncated"}
        if submitted:
            step.name, step.arguments = ANSWER, submitted.arguments
            raw = submitted.arguments if isinstance(submitted.arguments, dict) else {}
            found = ([submitted.error] if submitted.error
                     else schema_problems(raw, self.answer_spec.parameters))
            update["reply"] = json.dumps(raw, ensure_ascii=False)
            if found:
                raw = {**raw, "format_error": True}
        else:
            raw = parse_answer(response.text)
            found = ["no answer tool call"] if raw.get("format_error") else []

        def back(content: str) -> list[dict]:
            if not response.tool_calls:
                return [{"role": "user", "content": content}]
            return [{"role": "tool", "tool_call_id": c.id,
                     "content": content if c is submitted else json.dumps(tool_error(
                         "not_run", "not run: the answer call ends the turn"))}
                    for c in response.tool_calls]

        if found and state.get("draft"):
            return update | {"reply": state["draft"], "stop": "answered"}
        if found:
            if not state["retried"] and not over:
                problems = "; ".join(map(str, found))
                content = (json.dumps(tool_error("bad_answer", problems, JSON_ONLY))
                           if submitted else JSON_ONLY)
                return update | {"messages": messages + back(content), "retried": True,
                                 "stop": "retry"}
        elif self.review and not over and not state["reviewed"]:
            problems = self._problems(raw, state)
            if problems:
                review = REVIEW.format(problems="\n".join(problems))
                content = json.dumps(tool_error("answer_review", review)) if submitted else review
                return update | {"messages": messages + back(content), "reviewed": True,
                                 "draft": update["reply"], "stop": "retry"}
        if state.get("draft") and self.answer_spec is RESEARCH_ANSWER_SPEC:
            update["reply"] = carry_over(update["reply"], state["draft"], RESEARCH_CARRIED)
        return update | {"stop": "budget" if over else "answered"}

    def _problems(self, raw: dict, state: State | None = None) -> list[str]:
        answer = finalize(raw, self.toolbox.store, self.toolbox.sec, self.toolbox.book)
        problems = [f"- Claim {c['id']} ({c['value']} {c['unit'] or ''}): {c['status_reason']}"
                    for c in answer["claims"] if c["status"] == "unverified"]
        claimed = [c for c in answer["claims"] if isinstance(c["value"], (int, float))]
        text = answer["answer"] + ("\n" + raw["view"] if isinstance(raw.get("view"), str) else "")
        problems += self._unsupported(raw, state)
        for number in numbers_in(LABELS.sub(" ", text)):
            if _plain_count(number):
                continue
            if not any(_same_number(number, c) for c in claimed):
                problems.append(f"- \"{number.span}\" in the answer has no claim with that value.")
        return problems

    def _unsupported(self, raw: dict, state: State | None) -> list[str]:
        if self.answer_spec is not RESEARCH_ANSWER_SPEC or state is None:
            return []
        seen = "\n".join(json.dumps(s.result, ensure_ascii=False, default=str)
                         for s in state["steps"] if s.kind == "tool")
        out = []
        for kind in ("assumptions_at_risk", "proposed_changes"):
            for item in raw.get(kind) or []:
                if not isinstance(item, dict):
                    continue
                cited = [e for e in item.get("evidence") or [] if isinstance(e, str)]
                if not cited:
                    out.append(f"- {kind} {item.get('driver')}: cite the ids that support it "
                               "in \"evidence\".")
                for e in cited:
                    if e not in seen and not self._resolves(e):
                        out.append(f"- {kind} {item.get('driver')}: \"{e}\" is not an id any "
                                   "tool returned.")
        return out

    def _resolves(self, ref: str) -> bool:
        try:
            resolver = Resolver(self.toolbox.store, self.toolbox.sec, self.toolbox.book)
            return resolver.resolve(ref) is not None
        except Exception:  # noqa: BLE001
            return False

    def _route(self, state: State) -> str:
        if state["stop"] == "retry":
            return "model"
        if state["stop"]:
            return END
        last = state["messages"][-1]
        return "tools" if last["role"] == "assistant" and last.get("tool_calls") else END

    def _tools(self, state: State) -> dict:
        messages, steps, calls = list(state["messages"]), list(state["steps"]), state["calls"]
        made = {_key(s.name, s.arguments) for s in steps if s.kind == "tool"}
        room = (self.max_context - self._used(state)) * CHARS_PER_TOKEN
        for call in messages[-1]["tool_calls"]:
            started = time.perf_counter()
            if call.error:
                result = tool_error("unparseable_call", call.error)
            elif calls >= self.max_calls:
                result = tool_error("budget_exhausted", ANSWER_NOW)
            elif _key(call.name, call.arguments) in made:
                result = tool_error("repeated_call", REPEATED)
            else:
                result = self.toolbox.call(call.name, call.arguments)
            calls += 1
            made.add(_key(call.name, call.arguments))
            steps.append(
                Step(
                    "tool",
                    round(time.perf_counter() - started, 3),
                    call.name,
                    call.arguments,
                    result,
                )
            )
            content = json.dumps(result, ensure_ascii=False)
            fit = max(room, MIN_RESULT_CHARS)
            if len(content) > min(self.result_chars, fit):
                note = CONTEXT_FULL if fit < self.result_chars else " …(cut; narrow the call)"
                content = content[: min(self.result_chars, fit)] + note
            room -= len(content)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
        if self.toolbox.tool_set == "research":
            messages[-1] = messages[-1] | {"content": messages[-1]["content"]
                                           + CALLS_LEFT.format(left=max(self.max_calls - calls, 0))}
        return {"messages": messages, "steps": steps, "calls": calls}


def _field(call, name: str):
    return getattr(call, name) if hasattr(call, name) else call.get(name)


def _render(message: dict) -> str:
    calls = "".join(f"\n[call {_field(c, 'name')} "
                    f"{json.dumps(_field(c, 'arguments'), default=str)}]"
                    for c in message.get("tool_calls") or [])
    return f"{message['role']}: {message.get('content') or ''}{calls}"


def parse_answer(text: str) -> dict:
    if "<tool_call>" not in text:
        try:
            raw = parse_json(text)
            if isinstance(raw, dict) and "answer" in raw:
                return raw
        except ValueError:
            pass
    return unparsed(text)


def _plain_count(number) -> bool:
    return (number.decimals == 0 and not number.percent and number.scale is None
            and "$" not in number.span and abs(number.value) < SMALL_COUNT)


def _same_number(number, claim: dict) -> bool:
    value = claim["value"]
    if abs(abs(number.value) - abs(value)) <= MATCH_TOLERANCE:
        return True
    scale = unit_scale(claim.get("unit"))
    if not (number.scale and scale):
        return False
    gap = abs(abs(number.value * number.scale) - abs(value * scale))
    return gap <= MATCH_TOLERANCE * number.scale


def _key(name: str, arguments: dict | None) -> str:
    return json.dumps([name, arguments], sort_keys=True)


def agent_from_settings(
    settings: dict,
    tool_set: str | None = None,
    max_calls: int | None = None,
    live: bool = False,
    model: str | None = None,
) -> Agent:
    from era_agent.agent.tools import toolbox_from_settings
    from era_agent.models import get_model

    generation, config = settings["generation"], settings["agent"]
    toolbox = toolbox_from_settings(settings, tool_set or config["tools"], live=live)
    return Agent(
        get_model(
            model or generation["model"],
            base_url=generation["base_url"],
            thinking=generation["thinking"],
        ),
        toolbox,
        max_calls=max_calls or config["max_calls"],
        max_turns=config["max_turns"],
        max_tokens=generation["max_tokens"],
        result_chars=config["result_chars"],
        max_context=config["max_context"],
    )
