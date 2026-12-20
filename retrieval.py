"""Small, dependency-free BM25 retriever for English policy text."""

from __future__ import annotations

import math
import re
from collections import Counter

from documents import Passage


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or",
    "the", "this", "to", "what", "when", "where", "which", "who", "will",
    "with", "would", "you", "your",
}


def tokenize(text: str) -> list[str]:
    return [
        token for token in re.findall(r"[\w]+", text.lower(), flags=re.UNICODE)
        if len(token) > 1 and token not in STOPWORDS
    ]


def retrieve(query: str, passages: list[Passage], limit: int = 6) -> list[Passage]:
    if not passages:
        return []
    # Small documents fit in context. Include them all so short exclusions are not missed.
    if len(passages) <= limit:
        return passages
    query_terms = set(tokenize(query))
    if not query_terms:
        return passages[:limit]
    tokens = [tokenize(p.text) for p in passages]
    lengths = [len(t) for t in tokens]
    average_length = max(1, sum(lengths) / len(lengths))
    document_frequency = Counter(term for t in tokens for term in set(t))
    scored: list[tuple[float, int]] = []
    for index, terms in enumerate(tokens):
        counts = Counter(terms)
        score = 0.0
        for term in query_terms:
            frequency = counts[term]
            if not frequency:
                continue
            df = document_frequency[term]
            idf = math.log(1 + (len(passages) - df + 0.5) / (df + 0.5))
            score += idf * (frequency * 2.2) / (
                frequency + 1.2 * (0.25 + 0.75 * lengths[index] / average_length)
            )
        if score > 0:
            scored.append((score, index))
    scored.sort(reverse=True)
    return [passages[index] for _, index in scored[:limit]]
