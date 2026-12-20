from pathlib import Path

PROMPTS = Path(__file__).resolve().parent
DEFAULT_SET = "27b"


def agent_prompt(name: str, prompt_set: str = DEFAULT_SET) -> Path:
    path = PROMPTS / prompt_set / name
    if not path.is_file():
        raise FileNotFoundError(f"no {name} in prompt set {prompt_set!r} ({PROMPTS / prompt_set})")
    return path
