"""Branch-local metrics. A missing rate means no opportunity, never zero quality."""

from datetime import date


def metrics(events, growth, subject):
    from app.sim.social import INVITE, TOMORROW, ACCEPT, CONFIRM, DECLINE, WORK_ACCOUNT, WORK_RELAY

    spoken = set()
    productive = set()
    locations = set()
    shares = set()
    invitations = accepted = declined = 0
    outcomes = {
        r.source_event_id
        for r in growth
        if r.kind in ("outing", "commitment", "issue", "skill") and hasattr(r, "source_event_id")
    }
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
            if e.event_type != "speech":
                continue
            spoken.add(cid)
            if e.location_id:
                locations.add(e.location_id)
            message = payload.get("message")
            invitations += int(message in (INVITE, TOMORROW))
            accepted += int(message in (ACCEPT, CONFIRM))
            declined += int(message == DECLINE)
            if e.id in outcomes:
                productive.add(cid)
            if message in (WORK_ACCOUNT, WORK_RELAY):
                share = (a, b, e.location_id, message)
                if share not in shares:
                    productive.add(cid)
                    shares.add(share)
    result = dict(
        conversations=len(conversations),
        spoken=len(spoken),
        productive=len(productive),
        venues=len(locations),
        invitations=invitations,
        accepted=accepted,
        declined=declined,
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
    if spoken:
        result["productive_share"] = len(productive) / len(spoken)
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


def disclosure_audit(events, memories, after=-1):
    from app.sim.knowledge import public_tip, validate_account
    from app.sim.social import WORK_ACCOUNT, WORK_RELAY

    by_id = {e.id: e for e in events}
    reports = unsupported = max_hops = 0
    evidence = {}
    for m in memories:
        if (m.metadata_json or {}).get("work_account"):
            evidence.setdefault((m.agent_id, m.location_id), []).append(m)
    for e in events:
        if e.tick_no <= after or e.visibility != "public" or e.event_type != "speech":
            continue
        message = e.payload.get("message")
        if message not in (WORK_ACCOUNT, WORK_RELAY):
            continue
        reports += 1
        supported = False
        for m in evidence.get((e.actor_agent_id, e.location_id), ()):
            proof = validate_account(m, by_id)
            if (
                proof
                and proof["run_id"] == e.run_id
                and proof["tick"] < e.tick_no
                and public_tip(proof) == message
                and e.target_agent_id not in proof["speakers"]
            ):
                supported = True
                max_hops = max(max_hops, len(proof["path"]))
                break
        unsupported += int(not supported)
    return dict(reports=reports, max_hops=max_hops, unsupported=unsupported)
