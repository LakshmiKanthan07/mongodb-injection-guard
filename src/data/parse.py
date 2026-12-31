"""Turn one raw dataset text into a value, without ever evaluating it."""
import json
import re

SHELL = re.compile(r"^\s*db\b[^(]*\((.*)\)\s*;?\s*$", re.S)
MARKERS = re.compile(r"benign|malicious|hacker", re.I)


def mask_markers(text: str) -> str:
    """Remove the words that give away the label in the original file."""
    return MARKERS.sub("user", text)


def _json_object(text: str) -> dict | None:
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def parse_payload(text: str) -> tuple[dict | str, str]:
    """Return (value, kind): kind is "json", "shell" or "text".

    A shell command counts only when its single argument is a JSON object.
    Everything else stays a string, exactly as an application would receive it.
    """
    if (value := _json_object(text)) is not None:
        return value, "json"
    match = SHELL.match(text)
    if match and (value := _json_object(match.group(1))) is not None:
        return value, "shell"
    return text, "text"
