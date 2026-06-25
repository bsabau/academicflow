from __future__ import annotations


def normalize_keywords(keywords: list[str]) -> list[str]:

    seen: set[str] = set()
    out: list[str] = []
    for raw in keywords:
        phrase = " ".join(raw.replace("-", " ").lower().split())
        if not phrase or phrase in seen:
            continue
        seen.add(phrase)
        out.append(phrase)
    return out
