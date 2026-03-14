from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Song:
    title: str
    artist: str
    album: str
    duration: int  # seconds
    source: str  # "apple" | "youtube"
    platform_id: str

    @property
    def fingerprint(self) -> str:
        return _normalize(self.title) + "_" + _normalize(self.artist)


def _normalize(text: str) -> str:
    """Lowercase, strip feat/ft tags, remove punctuation, collapse whitespace."""
    t = text.lower()
    t = re.sub(r"\(?(feat\.?|ft\.?|featuring)\s+[^)]*\)?", "", t)
    t = re.sub(r"[^\w\s]", "", t)
    t = re.sub(r"\s+", "", t).strip()
    return t
