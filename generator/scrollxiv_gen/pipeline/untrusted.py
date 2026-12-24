"""Keep text from papers and models apart from our own instructions.

Three layers: invisible characters are removed, the text is fenced with a mark that its author
cannot guess, and (most important) no answer from a model is ever run as a command. Answers are
only parsed as JSON in a fixed shape. Scene code goes through `check_code` and the Docker sandbox.
"""

from __future__ import annotations

import hashlib
import re

# zero-width, direction-changing, soft hyphen, variation selectors and "tag" characters
_HIDDEN = re.compile(
    "[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0f\ufeff"
    "\U000e0000-\U000e007f\U000e0100-\U000e01ef]"
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def clean(text: str) -> str:
    return _CONTROL.sub(" ", _HIDDEN.sub("", text))


def fence(name: str, text: str) -> str:
    """Wrap data. The mark depends on the text itself, so the text cannot contain its own end mark."""
    text = clean(text)
    text = re.sub(r"<(/?)(data)\b", r"‹\1\2", text, flags=re.I)
    mark = hashlib.sha256(text.encode()).hexdigest()[:12]
    return f'<data name="{name}" mark="{mark}">\n{text}\n</data mark="{mark}">'
