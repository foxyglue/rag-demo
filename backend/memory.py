"""Bounded history and deterministic reference resolution for the mock runtime."""

import json
import re
from typing import Protocol

Turn = tuple[str, str]


def estimate(text: str) -> int:
    # Budget against bytes, including JSON escapes. A real provider needs its own tokenizer.
    return len(text.encode("utf-8"))


def history_window(newest_first: list[Turn], budget: int) -> list[dict[str, str]]:
    history: list[dict[str, str]] = []
    used = 2  # JSON array brackets
    for question, answer in newest_first:
        turn = {"user": question, "assistant": answer}
        used += estimate(json.dumps(turn, ensure_ascii=False)) + (2 if history else 0)
        if used > budget:
            break
        history.append(turn)
    return history[::-1]


# shortcut: supported elliptical forms and named places only, expand with labeled rewrite cases.
FOLLOW_UP = {
    "kapan tutupnya": "Kapan {topic} tutup?",
    "kapan bukanya": "Kapan {topic} buka?",
    "jam berapa tutupnya": "Jam berapa {topic} tutup?",
    "jam berapa bukanya": "Jam berapa {topic} buka?",
    "di mana lokasinya": "Di mana lokasi {topic}?",
    "berapa harga tiketnya": "Berapa harga tiket {topic}?",
    "when does it close": "When does {topic} close?",
    "when does it open": "When does {topic} open?",
    "where is it": "Where is {topic}?",
}
TOPIC = re.compile(
    r"\b(?:Museum|Galeri|Gallery|Taman) [A-Z][\w-]*"
    r"(?: (?!Museum\b|Galeri\b|Gallery\b|Taman\b)[A-Z][\w-]*)*\b"
)


def follow_up_form(question: str) -> str:
    return " ".join(question.casefold().split()).rstrip("? ")


def referent(history: list[dict[str, str]]) -> str | None:
    # Use names from user intent only. A prior answer may contain revoked or injected data.
    standalone = [turn["user"] for turn in history if follow_up_form(turn["user"]) not in FOLLOW_UP]
    if not standalone or re.search(r"[,/]|\b(?:dan|atau|and|or)\b", standalone[-1], re.IGNORECASE):
        return None
    names = {name for question in standalone for name in TOPIC.findall(question)}
    if len(names) == 1 and names == set(TOPIC.findall(standalone[-1])):
        topic = names.pop()
        return topic if estimate(topic) <= 96 else None
    return None


class Rewriter(Protocol):
    async def rewrite(self, query: str, topic: str) -> object: ...


class MockRewriter:
    async def rewrite(self, query: str, topic: str) -> str:
        return FOLLOW_UP[query].format(topic=topic)
