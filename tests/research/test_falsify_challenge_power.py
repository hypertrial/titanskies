import numpy as np
import pytest
from research.station.challenge_power import holm, run, score_bounds, simulate


def test_joint_scores_respect_ties_and_worst_case_missing():
    disagreement = np.array([[False, True], [True, False], [True, True], [False, False]])
    outcomes = np.array([1, 2, 0, 3])
    observed = np.array([True, True, False, False])
    np.testing.assert_array_equal(score_bounds(disagreement, outcomes, observed), [[0, 1], [1, 0], [-1, -1], [0, 0]])


def test_holm_step_down():
    assert holm(np.array([0.02, 0.04])).tolist() == [True, True]
    assert holm(np.array([0.03, 0.04])).tolist() == [False, False]
    assert holm(np.array([0.01, 0.06])).tolist() == [True, False]


def test_reproducibility_and_zero_disagreement_cannot_reject():
    a = simulate(1, 4, 8, (0, 0), 3, 3)
    assert a == simulate(1, 4, 8, (0, 0), 3, 3)
    assert a["rejections"] == [0, 0, 0]
    assert a["mean_realized_disagreement_ceiling"] == [0, 0]


def test_nonpositive_replicates_rejected(tmp_path):
    with pytest.raises(ValueError, match="positive"):
        run(tmp_path / "unused", 1, 0)


def test_replay_directory_still_requires_pinned_report(tmp_path):
    pilot = tmp_path / "fresh"
    (pilot / "pooled").mkdir(parents=True)
    (pilot / "audit.json").write_text("{}")
    (pilot / "pooled/report.json").write_text("{}")
    with pytest.raises(ValueError, match="five-capture"):
        run(tmp_path / "unused", 412, 1, pilot)
    assert not (tmp_path / "unused").exists()
