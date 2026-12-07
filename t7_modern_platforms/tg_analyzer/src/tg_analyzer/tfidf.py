from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Mapping
import math

def _compute_tf_and_df(docs: Sequence[Sequence[str]]):
    tfs: list[Counter[str]] = []
    df: Counter[str] = Counter()
    for doc in docs:
        tf = Counter(doc)
        tfs.append(tf)
        df.update(tf.keys())
    return tfs, df

def _compute_idf(df: Mapping[str, int], docs_count: int, min_df: int) -> dict[str, float]:
    return {
        word: math.log((docs_count + 1) / (doc_freq + 1)) + 1.0
        for word, doc_freq in df.items() if doc_freq >= min_df
    }


def compute_tfidf(docs: Sequence[Sequence[str]], min_df: int = 1) -> dict[str, float]:
    docs_count = len(docs)
    if not docs_count: return {}

    tfs, df = _compute_tf_and_df(docs)
    idf = _compute_idf(df, docs_count=docs_count, min_df=min_df)

    if not idf: return {}

    total_scores: defaultdict[str, float] = defaultdict(float)
    for tf in tfs:
        weights = [(word, count * idf[word]) for word, count in tf.items() if word in idf]
        if not weights: continue

        norm = math.sqrt(sum(w * w for _, w in weights))
        if norm == 0.0: continue

        inv_norm = 1.0 / norm
        for word, weight in weights:
            total_scores[word] += weight * inv_norm

    return {word: score / docs_count for word, score in total_scores.items()}