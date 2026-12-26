"""Branch-local metrics. A missing rate means no opportunity, never zero quality."""

from datetime import date


def metrics(events, growth, subject):
    conversations = {}
    pairs = set()
    for e in sorted(events, key=lambda e: e.tick_no):
        if e.visibility != "public" or e.event_type not in {"conversation_started", "speech"}:
            continue
        a, b = e.actor_agent_id, e.target_agent_id
        payload = e.payload or {}
        if (
            not a
            or not b
            or a == b
            or subject in (a, b)
            or subject in payload.get("participant_ids", [])
        ):
            continue
        pairs.add(tuple(sorted((a, b))))
        if cid := payload.get("conversation_id"):
            conversations.setdefault(cid, a)
    result = dict(
        conversations=len(conversations),
        initiators=len(set(conversations.values())),
        partner_pairs=len(pairs),
        commitments=0,
        fulfilled=0,
        repeated_outings=0,
        obstacles=0,
        replanned=0,
        recovered=0,
        skill_trials=0,
        skill_activations=0,
    )
    versions = {r.id: r for r in growth}
    seen = set()
    dates = {}
    for r in sorted(versions.values(), key=lambda r: r.tick_no):
        old = versions.get(r.previous_id)
        previous = old.details if old else {}
        d = r.details
        state = d["state"]
        if r.kind == "skill":
            if state == "trial" and previous.get("state") != "trial":
                result["skill_trials"] += 1
            elif state == "enabled" and previous.get("state") == "trial":
                result["skill_activations"] += 1
            continue
        if r.kind not in ("outing", "commitment"):
            continue
        if r.kind == "outing":
            if r.source_event_id in seen:
                continue
            seen.add(r.source_event_id)
            if d.get("obstacle"):
                result["obstacles"] += 1
                if d.get("adjustment") in ("relocated", "postponed"):
                    result["replanned"] += 1
                continue
            if state == "fulfilled":
                if previous.get("adjustment") in ("relocated", "postponed"):
                    result["recovered"] += 1
                key = (frozenset((r.agent_id, d["related_agent_id"])), d["location_id"])
                day = date.fromisoformat(d["due"])
                if key in dates and (day - dates[key]).days == 1:
                    result["repeated_outings"] += 1
                dates[key] = day
        if state == "open" and (r.kind == "outing" or previous.get("state") != "open"):
            result["commitments"] += 1
        elif state == "fulfilled" and previous.get("state") == "open":
            result["fulfilled"] += 1
    for name, success, total in (
        ("fulfillment_rate", "fulfilled", "commitments"),
        ("recovery_rate", "recovered", "obstacles"),
        ("skill_activation_rate", "skill_activations", "skill_trials"),
    ):
        if result[total]:
            result[name] = result[success] / result[total]
    return result
