import threading
from dataclasses import replace
from pathlib import Path

from era_agent.agent.loop import Agent
from era_agent.agent.tools import Toolbox
from era_agent.asof import AsOf
from era_agent.models import THINKING_SAMPLING, get_model
from era_agent.prompts import DEFAULT_SET
from era_agent.research.book import Book
from era_agent.research.forecast import knobs
from era_agent.retrieval.search import SubQuestionRetriever
from era_agent.store import Store

RESEARCH = {"thinking": True, "max_tokens": 16000, "max_context": 128000, **THINKING_SAMPLING,
            "thinking_budget": 8000}


def agent_factory(db: Path, retrieval: dict, generation: dict, agent_config: dict,
                  settings: dict | None = None, pinned: dict | None = None):
    base = SubQuestionRetriever.from_settings(Store(db), retrieval)
    model = get_model(generation["model"], base_url=generation["base_url"],
                      thinking=generation.get("thinking", False))
    research = RESEARCH | (agent_config.get("research") or {})
    research_model = get_model(generation["model"], base_url=generation["base_url"],
                               thinking=research["thinking"], temperature=research["temperature"],
                               top_p=research["top_p"], top_k=research["top_k"],
                               thinking_budget=research["thinking_budget"])
    lock, search_lock = threading.Lock(), threading.Lock()
    books: dict[str, Book] = {}

    def agent(as_of: str, tool_set: str = "research", session: Book | None = None) -> Agent:
        store = Store(db, AsOf.of(as_of))
        with lock:
            book = books.setdefault(as_of, Book(store, settings or knobs(), pinned=pinned or {}))
        session = session or Book(store, book.settings, book.forecasts, {}, {}, book.earlier,
                                  book.pinned)
        search = replace(base, decomposer=replace(base.decomposer, store=store),
                         hybrid=replace(base.hybrid, store=store))
        toolbox = Toolbox(store, search, None, tool_set, session)
        call = toolbox.call

        def locked(name, arguments):
            if name == "search_filings":
                with search_lock:
                    return call(name, arguments)
            with lock:
                return call(name, arguments)

        toolbox.call = locked
        deep = tool_set == "research"
        return Agent(research_model if deep else model, toolbox,
                     max_calls=agent_config["max_calls"], max_turns=agent_config["max_turns"],
                     max_tokens=research["max_tokens"] if deep else generation["max_tokens"],
                     result_chars=agent_config["result_chars"],
                     max_context=research["max_context"] if deep else agent_config["max_context"],
                     compact=deep,
                     prompt_set=agent_config.get("prompt_set", DEFAULT_SET))

    return agent
