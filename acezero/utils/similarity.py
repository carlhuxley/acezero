# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Vector similarity: pure, standard library only, so the playbook can rank
by meaning without importing the embedding model."""
import math


def cosine_similarity(left: list[float], right: list[float]) -> float:
    """The cosine similarity of two vectors of equal length; 0.0 when either
    is empty or all zeros."""
    if not left or not right:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norms = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norms if norms else 0.0
