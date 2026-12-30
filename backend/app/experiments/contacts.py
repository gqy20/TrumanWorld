"""Count observable opportunities and directed turns in a stream of public frames."""

from collections import Counter, defaultdict
from itertools import combinations


class Contacts:
    """One opportunity per uninterrupted stationary pair at one site, unit and day."""

    def __init__(self):
        self.active = {}
        self.counts = Counter()
        self.previous = None
        self.run = None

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
        day = frame["world_time"][:10]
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
                active[key] = self.active.get(key, {})
        self.active = active

        # Public frames retain old events. Only the current tick establishes presence.
        by_pair = {key[-1]: (key[1], chats) for key, chats in active.items()}
        for event in frame["recent_events"]:
            if event["tick_no"] != tick or event["event_type"] != "speech":
                continue
            actor, target = event["actor_agent_id"], event["target_agent_id"]
            chat = event["payload"].get("conversation_id")
            if not actor or not target or not chat or event.get("visibility", "public") != "public":
                continue
            contact = by_pair.get(tuple(sorted((actor, target))))
            if not contact or contact[0] != event["location_id"]:
                continue
            chats = contact[1]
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
