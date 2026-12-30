"""Count observable opportunities and directed turns in a stream of public frames."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations

from app.agent.replanning import CAFE_MEETING
from app.sim.shared_topics import ANSWERS, FOLLOW_UP, QUESTIONS
from app.sim.social import REUNION


class Contacts:
    """One opportunity per uninterrupted stationary pair at one site, unit and day."""

    def __init__(self):
        self.active = {}
        self.counts = Counter()
        self.previous = None
        self.run = None
        self.encounters = set()
        self.dialogues = defaultdict(list)

    def _count(self, step, site):
        self.counts[step] += 1
        if site.removeprefix(self.run + "-") not in ("apartment", "bachelor-apt"):
            self.counts["outside_" + step] += 1

    def observe(self, frame):
        tick = frame["tick"]
        run = frame["run"]["id"]
        if self.previous is not None:
            if run != self.run or tick <= self.previous:
                raise ValueError("Expected increasing ticks in a single world")
            if tick != self.previous + 1:
                self.active.clear()
        self.previous, self.run = tick, run
        rooms = defaultdict(list)
        day = date.fromisoformat(frame["world_time"][:10])
        for agent in frame["agents"]:
            site = agent["current_location_id"]
            if site and not agent.get("movement"):
                rooms[site, agent.get("room_id")].append(agent["id"])
        active = {}
        for (site, unit), occupants in rooms.items():
            for pair in combinations(sorted(occupants), 2):
                key = (day, site, unit, pair)
                if key not in self.active:
                    self._count("contacts", site)
                    self.encounters.add((day, pair))
                active[key] = self.active.get(key, {})
        for key, chats in self.active.items():
            if not chats or key[0] != day or key in active:
                continue
            # Only attribute a separation on the very next frame, never across sleep.
            stage = max(s for s, _, _ in chats.values())
            if stage < 3 and any(s == stage and at == tick - 1 for s, _, at in chats.values()):
                self._count("left_before_reply" if stage == 1 else "left_before_third", key[1])
        self.active = active

        # Public frames retain old events. Only the current tick establishes presence.
        by_pair = {key[-1]: (key[1], chats) for key, chats in active.items()}
        for event in frame["recent_events"]:
            if event["tick_no"] != tick or event["event_type"] != "speech":
                continue
            actor, target = event["actor_agent_id"], event["target_agent_id"]
            chat = event["payload"].get("conversation_id")
            if not actor or not chat or event.get("visibility", "public") != "public":
                continue
            contact = by_pair.get(tuple(sorted((actor, target)))) if target else None
            together = bool(contact and contact[0] == event["location_id"])
            message = event["payload"].get("message", "")
            self.dialogues[chat].append((day, tick, actor, target, message, together))
            if not together:
                continue
            chats = contact[1]
            if len(chats) == 1 and chat not in chats:
                self._count("reopened", contact[0])
            # Count each stage once per contact, even if the pair starts another thread.
            before = max((s for s, _, _ in chats.values()), default=0)
            stage, last, at = chats.get(chat, (0, None, -1))
            if stage < 3 and actor != last and tick > at:
                chats[chat] = stage + 1, actor, tick
                if stage == before:
                    self._count(("opened", "answered", "third_turn")[stage], contact[0])

    def summary(self, prefix=""):
        return {
            prefix + k: self.counts[prefix + k]
            for k in ("contacts", "opened", "answered", "third_turn")
        }

    def interruptions(self, prefix=""):
        return {
            prefix + k: self.counts[prefix + k]
            for k in ("reopened", "left_before_reply", "left_before_third")
        }

    def continuity(self, end_day, ordinary):
        """Count pair-days with a complete following day, without reading private memories."""
        sources = defaultdict(set)
        reviews = {}
        mentions = Counter()
        for turns in self.dialogues.values():
            members = {person for _, _, a, b, *_ in turns for person in (a, b)}
            if None in members or len(members) != 2 or any(a == b for _, _, a, b, *_ in turns):
                continue
            pair = tuple(sorted(members))
            speakers = defaultdict(set)
            for day, _, actor, _, _, together in turns:
                if together:
                    speakers[day].add(actor)
            for i, (day, tick, actor, peer, message, together) in enumerate(turns):
                if not together:
                    continue
                tomorrow = day + timedelta(days=1)
                if (
                    tomorrow < end_day
                    and speakers[day] == members
                    and "昨天" not in message
                    and message not in ANSWERS.values()
                    and message not in FOLLOW_UP
                    and message not in FOLLOW_UP.values()
                ):
                    sources[tomorrow, pair].update(word for word in QUESTIONS if word in message)
                if "昨天" not in message or message in (REUNION, CAFE_MEETING):
                    continue
                key = day, pair, message
                stage = 1
                exact = int(message in ANSWERS)
                answer = ANSWERS.get(message)
                for d, at, a, b, line, present in turns[i + 1 : i + 3]:
                    if d != day or not present or at <= tick or (a, b) != (peer, actor) or not line:
                        break
                    if exact == stage and line == (answer if stage == 1 else FOLLOW_UP[answer]):
                        exact += 1
                    stage += 1
                    tick = at
                    actor, peer = peer, actor
                if exact:
                    reviews[key] = max(reviews.get(key, 0), exact)
                for word in QUESTIONS:
                    if word in message:
                        mentions[day, pair, word] = max(mentions[day, pair, word], stage)
        counts = Counter()
        for (day, pair), words in sources.items():
            if not words:
                continue
            met = (day, pair) in self.encounters
            stage = max(reviews.get((day, pair, QUESTIONS[w]), 0) for w in words)
            counts["topic_pairs"] += 1
            counts["reunited"] += met
            counts["revisited"] += stage >= 1
            counts["topic_answers"] += stage >= 2
            counts["topic_completed"] += stage == 3
            # Alternating turns after a keyword hit do not establish semantic agreement.
            turns_seen = max(mentions[day, pair, w] for w in words)
            counts["keyword_revisited"] += turns_seen >= 1
            counts["keyword_replies"] += turns_seen >= 2
            counts["keyword_third"] += turns_seen == 3
            if ordinary.issuperset(pair):
                counts["ordinary_pairs"] += 1
                counts["ordinary_reunited"] += met
                counts["ordinary_revisited"] += stage >= 1
        return {
            k: counts[k]
            for k in (
                "topic_pairs",
                "reunited",
                "revisited",
                "topic_answers",
                "topic_completed",
                "keyword_revisited",
                "keyword_replies",
                "keyword_third",
                "ordinary_pairs",
                "ordinary_reunited",
                "ordinary_revisited",
            )
        }
