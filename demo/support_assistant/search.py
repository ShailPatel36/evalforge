"""Searches the help articles. This is real code even in the offline demo, so its misses are real."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

_STOPWORDS = set(  # noqa: SIM905
    """a an and any are as at be been by can could did do does for from get has have how i if in is it its
    me my not of on or our please so that the their then there they this to us was we what when where which
    who why will with would you your""".split()
)


@dataclass(frozen=True)
class Article:
    doc_id: str
    title: str
    sentences: tuple[str, ...]

    @property
    def text(self) -> str:
        return " ".join(self.sentences)


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+(?:\.\d+)?", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in found if w not in _STOPWORDS]


@lru_cache
def load_articles() -> tuple[Article, ...]:
    articles = []
    for path in sorted(Path(__file__).with_name("articles").glob("*.md")):
        title, *lines = path.read_text(encoding="utf-8").strip().splitlines()
        articles.append(Article(path.stem, title.lstrip("# "), tuple(line for line in lines if line)))
    return tuple(articles)


@lru_cache
def rarity() -> dict[str, float]:
    """How much a word tells us: high for words found in few articles."""
    articles = load_articles()
    counts = Counter(w for a in articles for w in set(words(f"{a.title} {a.text}")))
    return {w: math.log(1 + (len(articles) - n + 0.5) / (n + 0.5)) for w, n in counts.items()}


def _bm25(query: list[str], article: Article, average: float, k1: float = 1.4, b: float = 0.75) -> float:
    body = Counter(words(f"{article.title} {article.text}"))
    norm = k1 * (1 - b + b * sum(body.values()) / average)
    return sum(rarity().get(w, 0.0) * body[w] * (k1 + 1) / (body[w] + norm) for w in set(query))


def search(query: str, k: int, mode: Literal["bm25", "weak"]) -> list[dict[str, Any]]:
    """Best articles first. The weak mode looks at titles only, a common and costly shortcut."""
    asked, articles = words(query), load_articles()
    if mode == "bm25":
        average = sum(len(words(f"{a.title} {a.text}")) for a in articles) / len(articles)
        scored = [(_bm25(asked, a, average), a) for a in articles]
    else:
        scored = [(float(len(set(asked) & set(words(a.title)))), a) for a in articles]
    best = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1].doc_id))[:k]
    return [
        {"doc_id": a.doc_id, "text": a.text, "score": round(score, 4), "rank": rank}
        for rank, (score, a) in enumerate(best, 1)
    ]
