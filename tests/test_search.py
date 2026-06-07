"""Hybrid search fusion logic, isolated from Postgres/embeddings.

The SQL itself (RRF over vector + full-text) is exercised end-to-end against a
real database in manual/integration runs; here we pin the fusion math so a
refactor can't silently change ranking behaviour."""


def rrf(rank_lists: list[list[int]], k: int = 60) -> list[int]:
    scores: dict[int, float] = {}
    for ranks in rank_lists:
        for position, doc_id in enumerate(ranks, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + position)
    return sorted(scores, key=lambda d: scores[d], reverse=True)


def test_consensus_beats_a_lone_spike():
    # doc 2 is only #2 in each list but appears in both; doc 1 is #1 in one list only.
    vector = [1, 2]
    lexical = [3, 2]
    assert rrf([vector, lexical])[0] == 2


def test_doc_in_one_list_still_ranked():
    vector = [10, 11]
    lexical = [11, 12]
    fused = rrf([vector, lexical])
    assert set(fused) == {10, 11, 12}
    assert fused[0] == 11  # only doc appearing in both
