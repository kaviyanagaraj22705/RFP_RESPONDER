from config import settings


def load(name: str) -> str:
    return (settings.PROMPT_DIR / f"{name}.txt").read_text(encoding="utf-8")


def render(name: str, **kw) -> str:
    text = load(name)
    for k, v in kw.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text
