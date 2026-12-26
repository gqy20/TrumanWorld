import unittest

from live import story


def speech(conversation, tick, actor="a", target="b"):
    return dict(
        id=f"{conversation}-{tick}",
        tick_no=tick,
        event_type="speech",
        actor_agent_id=actor,
        target_agent_id=target,
        payload={"conversation_id": conversation, "message": f"turn {tick}"},
    )


class DirectorTest(unittest.TestCase):
    def setUp(self):
        self.data = dict(
            agents=[{"id": key} for key in "abcd"],
            locations=[],
            tick=2,
            recent_events=[speech("pair", 2), speech("pair", 1)],
        )
        self.previous = story(self.data)

    def test_follows_same_exchange_after_public_window_rolls_over(self):
        self.data.update(
            tick=3,
            recent_events=[
                speech("other", 3, "c", "d"),
                speech("other", 2, "d", "c"),
                speech("pair", 3, "b", "a"),
            ],
        )
        rows = story(self.data, self.previous)
        self.assertEqual([r["id"] for r in rows], ["pair-1", "pair-2", "pair-3"])
        self.assertEqual(story(self.data, rows), rows)
        self.data.update(tick=4)
        self.assertEqual(story(self.data, rows), [])

    def test_unrelated_or_expired_single_line_never_reuses_a_conversation(self):
        self.data.update(tick=3, recent_events=[speech("other", 3)])
        self.assertEqual(story(self.data, self.previous), [])
        self.data.update(tick=7, recent_events=[speech("pair", 7)])
        self.assertEqual(story(self.data, self.previous), [])

    def test_subject_beats_background_dialogue_at_journey_end(self):
        self.data.update(
            subject_agent_id="a",
            recent_events=[
                speech("other", 2, "c", "d"),
                speech("other", 1, "d", "c"),
                dict(id="depart", tick_no=1, event_type="move", actor_agent_id="a",
                     payload={"movement_id": "trip"}),
                dict(id="arrive", tick_no=2, event_type="move_arrived",
                     payload={"movement_id": "trip"}),
            ],
        )
        self.assertEqual([r["id"] for r in story(self.data)], ["depart", "arrive"])
