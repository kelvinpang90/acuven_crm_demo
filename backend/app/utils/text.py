import re
from typing import Optional

_WHITESPACE = re.compile(r"\s+")


def one_line(text: Optional[str], limit: Optional[int] = None) -> str:
    """Newlines and runs of whitespace become one space and the ends are
    trimmed; with a `limit`, the first `limit` characters are kept without a
    trailing space."""
    flat = _WHITESPACE.sub(" ", text or "").strip()
    if limit is None:
        return flat
    return flat[:limit].rstrip()
