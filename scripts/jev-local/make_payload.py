"""Generate a realistic TrumanWorld reactor request for the local Jev endpoint.

Emits the request shape from docs/product/FEATURE_JEV_COGNITION.md §4.2:
English resident state plus five typed questions (choice x3, score, noul).
Used with scripts/jev-local/bench_http.py to reproduce the numbers in
docs/operations/JEV_LOCAL_DEPLOYMENT.md.
"""
from __future__ import annotations

import argparse
import json

BASE_STATE = """You are Alice, 34, a barista at Seaside Cafe in the town of Port Meridian.
Current time: 2026-09-26 09:40 (morning), tick 214.
Location: Seaside Cafe (open, 4 occupants: Alice, Bob, Clara, Truman).
Role: supporting cast member. Truman is the subject; you do not know the world is staged.
Mood: slightly tired (worked since 07:00). Energy: medium. Cash: $128. Employment: employed.
Today's plan: morning shift at cafe until 12:00, buy groceries at market, evening walk on pier.
Working memory (most recent first):
- (tick 211) Director broadcast: harbor road closed today for maintenance.
- (tick 209) Bob asked about the ferry schedule; you told him it runs every hour.
- (tick 205) Truman mentioned he wants to visit the travel agency again; you changed the subject as usual.
- (tick 198) Ran out of oat milk; asked Clara to restock from the market.
Relationships: Bob (colleague, friendly, trust 0.7), Clara (close friend, trust 0.85),
Truman (neighbor, polite, trust 0.5, directive: keep his attention on local life).
Recent world events: power flicker at the theater (tick 190), new weather report: rain in the afternoon,
market restock arrived (tick 185), street musician playing near the plaza since tick 200.
Active directive from director: steer conversations toward the town festival preparations.
Conversation state: idle. Last conversation ended 12 ticks ago with Bob.
Available actions: move, talk, work, rest.
Open locations: Seaside Cafe, Market, Plaza, Pier, Theater, Travel Agency, Library, Park.
Present agents available for talk: Bob (colleague), Clara (friend), Truman (neighbor)."""

QUESTIONS = {
    "next_action": {
        "type": "choice",
        "instructions": "Pick the resident's next action for this tick, given plan, mood and context.",
        "criteria": {
            "work": "on-shift duty at current workplace fits the plan",
            "talk": "social interaction with a present agent is more pressing",
            "move": "relocating serves the plan better than staying",
            "rest": "fatigue or low energy dominates",
        },
    },
    "destination": {
        "type": "choice",
        "instructions": "If the resident moves, which open location best fits the plan?",
        "criteria": {
            loc: f"{loc} matches plan or social pull"
            for loc in ["Market", "Plaza", "Pier", "Theater", "Travel Agency", "Library", "Park"]
        },
    },
    "talk_target": {
        "type": "choice",
        "instructions": "If the resident talks, who is the most natural partner right now?",
        "criteria": {
            "Bob": "colleague, friendly, shared tasks",
            "Clara": "close friend, high trust",
            "Truman": "neighbor, director directive applies",
        },
    },
    "mood_level": {
        "type": "score",
        "instructions": "Rate the resident's current mood.",
        "criteria": [
            "Very low energy, needs rest",
            "Slightly tired but functional",
            "Neutral and steady",
            "Cheerful and engaged",
            "Energized and upbeat",
        ],
    },
    "continue_last_topic": {
        "type": "noul",
        "instructions": "The resident would naturally resume the ferry schedule topic from 3 ticks ago.",
    },
}


def resident_state(approx_tokens: int) -> str:
    """Pad the base state to an approximate token count (1 token ~ 4 chars)."""
    if approx_tokens * 4 <= len(BASE_STATE):
        return BASE_STATE[: approx_tokens * 4]
    filler = "\n".join(
        f"- (tick {200 - i}) Routine detail {i}: resident activity log line with "
        f"observation about weather, staffing, inventory and customer mood sample {i}."
        for i in range(200)
    )
    padded = BASE_STATE + "\nExtended activity log:\n" + filler
    target = approx_tokens * 4
    return padded[:target] if len(padded) >= target else padded + filler[: target - len(padded)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-tokens", type=int, default=2048)
    parser.add_argument("--out", default="payload.json")
    args = parser.parse_args()
    request = {"model": "jev-latest", "state": resident_state(args.state_tokens), "questions": QUESTIONS}
    with open(args.out, "w") as f:
        json.dump(request, f, indent=2)
    n_criteria = sum(
        len(q["criteria"]) if isinstance(q.get("criteria"), (dict, list)) else 0 for q in QUESTIONS.values()
    )
    print(f"wrote {args.out}: state ~{args.state_tokens} tokens, {len(QUESTIONS)} questions, {n_criteria} criteria")


if __name__ == "__main__":
    main()
