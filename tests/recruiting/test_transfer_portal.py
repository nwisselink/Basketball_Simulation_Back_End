import pytest

from basketball_sim.simulation.recruiting import transfer_portal as tp


@pytest.fixture
def cfg(settings):
    return settings["transfer_portal"]


def player(level=60.0, cls="SO", pid="p1"):
    return {"id": pid, "first_name": "Test", "last_name": "Player", "class": cls,
            "ratings": {"a": level, "b": level}, "recruiting": {"hometown": None}}


def test_seniors_and_grads_never_enter(cfg):
    for cls in ("SR", "GR"):
        assert tp.entry_probability(player(cls=cls), 0, 60, 10, cfg) == (0.0, None)


def test_starter_at_good_program_uses_base_rate(cfg):
    prob, reason = tp.entry_probability(player(60), 30, 60, 90, cfg)
    assert prob == pytest.approx(cfg["base_rate"])
    assert reason == "fresh_start"


def test_low_minutes_raises_probability(cfg):
    prob, reason = tp.entry_probability(player(60), 3, 60, 90, cfg)
    assert prob == pytest.approx(cfg["base_rate"] + cfg["low_minutes_rate"])
    assert reason == "playing_time"


def test_move_up_needs_low_prestige_and_clear_margin(cfg):
    star = player(60 + cfg["move_up_margin"] + 1)
    prob_low, reason = tp.entry_probability(star, 30, 60, cfg["move_up_max_prestige"] - 1, cfg)
    prob_high, _ = tp.entry_probability(star, 30, 60, cfg["move_up_max_prestige"] + 10, cfg)
    assert reason == "move_up"
    assert prob_low == pytest.approx(cfg["base_rate"] + cfg["move_up_rate"])
    assert prob_high == pytest.approx(cfg["base_rate"])


def test_probability_capped(cfg):
    capped = dict(cfg, max_rate=0.1)
    prob, _ = tp.entry_probability(player(80), 0, 50, 10, capped)
    assert prob == pytest.approx(0.1)


def test_rotation_average():
    players = [player(level) for level in (70, 68, 66, 64, 62, 60, 58, 56, 40, 30)]
    assert tp.rotation_average(players) == pytest.approx(63.0)
    assert tp.rotation_average([]) == 0.0


def test_mark_entrant():
    p = tp.mark_entrant(player(), "durham", "NC", "playing_time")
    assert p["recruiting"]["transfer_from"] == "durham"
    assert p["recruiting"]["hometown"] == "NC"
    assert p["recruiting"]["transfers"] == ["durham"]
    assert p["portal"] == {"from": "durham", "reason": "playing_time"}
    tp.mark_entrant(p, "lawrence", "KS", "move_up")
    assert p["recruiting"]["transfers"] == ["durham", "lawrence"]
    assert p["recruiting"]["hometown"] == "NC"  # keeps the original hometown


def test_transfer_rankings():
    a = tp.mark_entrant(player(75, pid="a"), "x", "NC", "move_up")
    b = tp.mark_entrant(player(60, pid="b"), "y", "NC", "playing_time")
    c = tp.mark_entrant(player(70, pid="c"), "z", "NC", "playing_time")
    ranks = tp.transfer_rankings([a, b, c], {"a": "durham", "b": "durham", "c": None})
    assert len(ranks) == 1
    assert ranks[0]["team"] == "durham" and ranks[0]["transfers"] == 2
    assert ranks[0]["talent_added"] == pytest.approx(20 + 5)
