from datetime import date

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


def test_immediate_separation_requires_adjacent_frames_and_no_repeated_opening_count():
    tracker = Contacts()
    tracker.observe(frame(1, say(1, "a")))
    tracker.observe(frame(2, moving=True))
    tracker.observe(frame(3, say(3, "a")))
    tracker.observe(frame(4, say(4, "a", "two")))
    tracker.observe(frame(5, say(5, "a", "three")))
    tracker.observe(frame(6, say(6, "b", "three")))
    tracker.observe(frame(7, rooms=("home/1", "home/2")))
    tracker.observe(frame(8, say(8, "b")))
    tracker.observe(frame(10, moving=True))
    tracker.observe(frame(11, say(11, "b")))
    tracker.observe(frame(12, day=2))
    assert tracker.interruptions() == dict(reopened=1, left_before_reply=1, left_before_third=1)


def test_continuity_needs_the_same_pair_day_room_and_specific_alternating_lines():
    from app.sim.shared_topics import ANSWERS, FOLLOW_UP, QUESTIONS

    tracker = Contacts()
    question = QUESTIONS["海边"]
    answer = ANSWERS[question]

    def talk(tick, actor, line, day=1, chat="one", **options):
        event = say(tick, actor, chat)
        event["payload"]["message"] = line
        tracker.observe(frame(tick, event, day=day, **options))

    def result():
        return tracker.continuity(date(2026, 1, 4), {"a", "b"})

    talk(1, "a", "去海边散步吗？")
    talk(2, "b", "好呀")
    talk(3, "a", "海边", chat="two")
    talk(4, "b", "行", chat="two")
    talk(10, "a", question, 2, "remote", moving=True)
    assert result()["topic_pairs"] == 1 and not result()["reunited"]
    talk(11, "a", QUESTIONS["咖啡"], 2, "wrong")
    assert result()["reunited"] == 1 and not result()["revisited"]
    talk(12, "b", question, 2, "today")
    talk(13, "a", answer, 2, "other")
    assert result()["revisited"] == 1 and not result()["topic_answers"]
    talk(14, "a", answer, 2, "today")
    talk(15, "b", FOLLOW_UP[answer], 2, "today")
    assert set(result().values()) == {1}
    assert not any(tracker.continuity(date(2026, 1, 2), {"a", "b"}).values())
    assert not tracker.continuity(date(2026, 1, 4), {"a"})["ordinary_pairs"]
    # A third participant disqualifies the thread even if two people spoke first.
    tracker.observe(frame(16, dict(say(16, "b", "today"), target_agent_id="c"), day=2))
    assert result()["revisited"] == 0
    talk(17, "b", "昨天说的咖啡是哪里买的？", 2, "unrelated")
    talk(18, "a", "早安！昨天约好一起散步，咱们出发吧。", 2, "appointment")
    assert result()["keyword_revisited"] == 0
    talk(19, "b", "昨天说的海边，今天还去吗？", 2, "free")
    talk(20, "a", "我想去。", 2, "elsewhere")
    assert result()["keyword_revisited"] == 1 and not result()["keyword_replies"]
    talk(21, "a", "好呀。", 2, "free")
    talk(22, "b", "下午见。", 2, "free")
    assert result()["keyword_third"] == 1 and not result()["revisited"]


def test_reopened_chat_does_not_turn_a_stale_reply_into_immediate_separation():
    tracker = Contacts()
    tracker.observe(frame(1, say(1, "a")))
    tracker.observe(frame(2, say(2, "b")))
    tracker.observe(frame(3, say(3, "b", "new")))
    tracker.observe(frame(4, moving=True))
    assert tracker.interruptions() == dict(reopened=1, left_before_reply=0, left_before_third=0)
