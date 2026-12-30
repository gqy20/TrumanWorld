import pytest

from app.experiments.contacts import Contacts
from scripts.town_study import paired


def frame(tick, *events, rooms=("home/1", "home/1"), moving=False, day=1):
    return dict(
        run={"id": "world"},
        tick=tick,
        world_time=f"2026-01-{day:02}T06:00:00",
        agents=[
            dict(id="a", current_location_id="home", room_id=rooms[0]),
            dict(id="b", current_location_id="home", room_id=rooms[1], movement=moving),
        ],
        recent_events=list(events),
    )


def say(tick, actor, chat="one"):
    return dict(
        tick_no=tick,
        event_type="speech",
        location_id="home",
        actor_agent_id=actor,
        target_agent_id="a" if actor == "b" else "b",
        payload={"conversation_id": chat},
    )


def test_contact_requires_stationary_pair_in_same_room_and_no_gap():
    tracker = Contacts()
    tracker.observe(frame(1, say(1, "a"), rooms=("home/1", "home/2")))
    tracker.observe(frame(2, say(2, "a"), moving=True))
    tracker.observe(frame(3, say(3, "a")))
    tracker.observe(frame(5, say(5, "b")))
    tracker.observe(frame(6, say(6, "a"), day=2))
    assert tracker.summary() == dict(contacts=3, opened=3, answered=0, third_turn=0)


def test_replies_must_alternate_in_one_thread_and_each_stage_counts_once():
    tracker = Contacts()
    tracker.observe(frame(1, say(1, "a"), say(1, "b")))
    tracker.observe(frame(2, say(1, "a"), say(2, "b", "two")))
    tracker.observe(frame(3, say(3, "a"), say(3, "b", None)))
    assert tracker.summary() == dict(contacts=1, opened=1, answered=0, third_turn=0)
    tracker.observe(frame(4, say(4, "b")))
    tracker.observe(frame(5, say(5, "b")))
    assert not tracker.summary()["third_turn"]
    tracker.observe(frame(6, say(6, "a")))
    tracker.observe(frame(7, say(7, "a", "two")))
    tracker.observe(frame(8, say(8, "b", "two")))
    assert tracker.summary() == dict(contacts=1, opened=1, answered=1, third_turn=1)


def test_no_false_opening_or_rate_from_private_stale_or_remote_turns():
    tracker = Contacts()
    tracker.observe(
        frame(
            3,
            say(2, "a"),
            dict(say(3, "a"), visibility="private"),
            dict(say(3, "b"), location_id="away"),
            dict(say(3, "a"), target_agent_id="c"),
        )
    )
    row = tracker.summary()
    assert row == dict(contacts=1, opened=0, answered=0, third_turn=0)
    assert paired([(11, row, row)], "answered", "opened") == {"n": 0, "omitted": [11]}
    with pytest.raises(ValueError):
        tracker.observe(frame(3))
    with pytest.raises(ValueError):
        tracker.observe(dict(frame(4), run={"id": "other"}))


def test_outside_contacts_do_not_count_apartments():
    tracker = Contacts()
    for tick, site in enumerate(("world-apartment", "world-bachelor-apt", "world-plaza"), 1):
        sample = frame(tick, dict(say(tick, "a"), location_id=site))
        for person in sample["agents"]:
            person["current_location_id"] = site
        tracker.observe(sample)
    assert tracker.summary()["opened"] == 3
    assert tracker.summary("outside_") == dict(
        outside_contacts=1, outside_opened=1, outside_answered=0, outside_third_turn=0
    )
