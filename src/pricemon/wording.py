"""The owner's wording rule for every public text (README, dataset card, dashboard
copy, visuals, alt text, workflow step names).

Public pages show real data only, so their words never suggest otherwise: none of
the words in ``BANNED`` may appear, in any letter case. "free sample" (the offer) is
the one allowed use of "sample". Prose says "such as", not the banned phrase.
Store text (product and option names) is the store's own words and is not checked:
the renderers mask it before they look (``pricemon.readme.check_rendered``).
"""

from __future__ import annotations

import re

BANNED = re.compile(
    r"\b(?:exampl\w*|sampl\w*|illustrative|synthetic|invented|dumm(?:y|ies)|"
    r"placeholders?|mock\s+data|demo\s+data|fakes?|lorem)\b",
    re.IGNORECASE,
)
ALLOWED = re.compile(r"\bfree\s+samples?\b", re.IGNORECASE)


def banned_words(text: str) -> list[str]:
    """The banned words in ``text``, in order, as written ("free sample" allowed)."""
    return BANNED.findall(ALLOWED.sub(" ", text))


def check(text: str, where: str) -> None:
    """Raise ``ValueError`` naming ``where`` when ``text`` has a banned word."""
    found = banned_words(text)
    if found:
        raise ValueError(f"{where}: banned word(s) in public text: {', '.join(found)}")
