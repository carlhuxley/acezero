# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import pytest

from acezero.utils.similarity import cosine_similarity


def test_cosine_similarity_of_parallel_orthogonal_and_opposite_vectors():
    assert cosine_similarity([1.0, 2.0], [2.0, 4.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 3.0]) == 0.0
    assert cosine_similarity([1.0, 1.0], [-1.0, -1.0]) == pytest.approx(-1.0)


def test_an_empty_or_zero_vector_scores_zero():
    assert cosine_similarity([], [1.0]) == 0.0
    assert cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0


def test_vectors_of_different_lengths_are_refused():
    with pytest.raises(ValueError):
        cosine_similarity([1.0, 2.0], [1.0])


def test_every_copy_is_the_shared_function():
    from acezero.contracts import project_architect
    from acezero.playbook.deduplication import BulletDeduplicator
    from acezero.playbook.retrieval import BulletRetriever
    from acezero.utils.embedding import EmbeddingService

    assert project_architect.cosine_similarity is cosine_similarity
    assert BulletDeduplicator._cosine_similarity is cosine_similarity
    assert BulletRetriever._cosine_similarity is cosine_similarity
    assert EmbeddingService.cosine_similarity is cosine_similarity
