import pytest
from pydantic import ValidationError

from app.schemas import ClipCandidate


def test_candidate_bounds_scores():
    candidate = ClipCandidate(start_time=1, end_time=20, title="Useful moment", viral_potential=.8)
    assert candidate.context_score == .5


def test_candidate_rejects_negative_or_invalid_score():
    with pytest.raises(ValidationError):
        ClipCandidate(start_time=-1, end_time=20, title="bad", viral_potential=2)
