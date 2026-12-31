"""Rule detector with the demo schemas; the rules themselves live in mongoguard.inspect."""
from mongoguard.inspect import check as _check
from src.features.schemas import ENDPOINTS


def check(record: dict, context: bool) -> list[tuple[str, str]]:
    return _check(record, ENDPOINTS if context else None)
