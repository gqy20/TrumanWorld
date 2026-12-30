"""Optional proposals prepared outside the write transaction, scoped to this run and tick."""

from contextvars import ContextVar

pending = ContextVar("town_advice", default=None)

SITES = {
    "terrace": "咖啡馆雇员申请外摆",
    "yard": "住户布置自家花园",
    "square": "广场访客提议合资增设休息区",
}
PROPOSE = {"near": "优先原址，方便到访", "alternate": "改用邻近地块，减少通行干扰"}
REVIEW = {
    "keep": "继续观察使用率",
    "move": "调整位置，缓解通行冲突",
    "remove": "停止试用，恢复通道",
}
VOTES = {
    "support": "延长营业方便下班后到访",
    "oppose": "保留晚间休息时间",
    "abstain": "尚无明确夜间消费需求",
}
PETITION = {"shorten": "提议提前一小时打烊", "observe": "再观察一个完整晚班后提议"}
REVIEW_VOTES = {
    "support": "赞成提前打烊，减轻晚班负担",
    "oppose": "反对缩短，保留现有营业时间",
    "abstain": "暂不表态",
}


async def consult(frame, ask, seen, *, observation=None):
    """Only pass public aggregate facts and a role to the decision provider."""
    town = frame["town_society"]
    shop = town["businesses"][0]
    facts = {
        k: shop[k]
        for k in ("price", "stock", "sales", "wages", "balance", "arrears", "lost", "served")
    }
    tick = frame["tick"]
    advice = {"run": frame["run"]["id"], "tick": tick, "space": {}, "votes": {}}
    projects = {p["id"]: p for p in town.get("projects", [])}
    for key, role in SITES.items():
        p = projects.get(key)
        choices = PROPOSE
        details = {}
        tag = (key, "initial")
        if p:
            complaint = (key, "complaint", p["complaints"])
            if p["status"] != "active":
                continue
            if p["complaints"] and complaint not in seen:
                tag = complaint
            elif p["until"] and tick + 1 >= p["until"]:
                tag = (key, "trial", p["until"])
            else:
                continue
            choices = REVIEW
            details = {k: p[k] for k in ("site", "complaints", "visits", "moves", "paid")}
        elif key == "terrace" and not shop["visitors"]:
            continue
        if tag in seen:
            continue
        seen.add(tag)
        choice = await ask(tick, key, role, {**facts, **details}, choices)
        if choice in choices:
            site = (
                int(choice == "alternate")
                if not p
                else (1 - p["site"] if choice == "move" else p["site"])
            )
            advice["space"][key] = dict(
                site=site,
                action="propose" if not p else choice,
                decision=choices[choice],
                source="llm",
            )
    issues = town["issues"]
    if issues and observation:
        current = issues[-1]
        tag = ("petition", current["id"])
        if current["status"] == "passed" and tag not in seen and not shop["arrears"]:
            seen.add(tag)
            decision = await ask(
                tick,
                "petition",
                "咖啡馆在职店员决定何时发起缩短晚班的复议",
                {
                    **facts,
                    "打烊小时": shop["closing_hour"],
                    "完整晚班": 2,
                    "末小时消费人数": observation["buyers"],
                },
                PETITION,
            )
            if decision in PETITION:
                advice["petition"] = (current["id"], observation["day"], decision)
    if len(issues) > 1:
        current = issues[-1]
        if current["status"] == "open" and current["id"] not in seen:
            seen.add(current["id"])
            voters = (
                (current["proposer_id"], "提议缩短晚班的店员"),
                (issues[0]["proposer_id"], "最初提议延时的顾客"),
            )
            votes = {}
            for voter, role in voters:
                if voter in votes:
                    continue
                vote = await ask(
                    tick,
                    "review_vote",
                    role + "表决是否提前一小时打烊",
                    {
                        **facts,
                        "目前打烊小时": shop["closing_hour"],
                        "提案时赞成票": current["support"],
                        "提案时反对票": current["oppose"],
                        "前一位公开意见": list(votes.values()),
                    },
                    REVIEW_VOTES,
                )
                if vote in REVIEW_VOTES:
                    votes[voter] = vote
            if votes:
                advice["review"] = (current["id"], votes)
        return advice
    # The original extension prompt and its votes do not apply to a rollback.
    for issue in issues:
        if issue["status"] != "open" or issue["id"] in seen:
            continue
        seen.add(issue["id"])
        staff = next(
            (
                c["to_id"]
                for c in town["contracts"]
                if c["kind"] == "employment"
                and c["status"] == "active"
                and c["from_id"] == shop["id"]
            ),
            None,
        )
        if not staff:
            continue
        proposal = await ask(
            tick,
            "hours",
            "咖啡馆雇员回应延时两小时的提案",
            facts,
            {"short": "只延长一小时", "full": "接受两小时"},
        )
        if proposal not in ("short", "full"):
            continue
        advice["issue"] = issue["id"]
        advice["hours"] = 1 if proposal == "short" else 2
        for voter, role in ((issue["proposer_id"], "提议延时的顾客"), (staff, "咖啡馆雇员")):
            vote = await ask(
                tick,
                "ballot",
                role,
                {
                    **facts,
                    "延长小时": advice["hours"],
                    "前一位公开意见": list(advice["votes"].values()),
                },
                VOTES,
            )
            if vote in VOTES:
                advice["votes"][voter] = vote
    return advice


def apply(ctx, previous_tick):
    advice = pending.get()
    if not advice or advice["run"] != ctx.run.id or advice["tick"] != previous_tick:
        return
    if "projects" in ctx.state:
        ctx.state.setdefault("space_advice", {}).update(advice["space"])
    issues = ctx.state["issues"]
    if not issues:
        return
    current = issues[-1]
    if petition := advice.get("petition"):
        issue_id, day, decision = petition
        review = ctx.state.get("hours_review", {})
        if (
            current["status"] == "passed"
            and current["id"] == issue_id
            and review.get("day") == day
            and review.get("nights") == 2
            and not ctx.business["arrears"]
            and decision in PETITION
        ):
            review.setdefault("petition", decision)
    if len(issues) > 1:
        if (ballot := advice.get("review")) and current["status"] == "open":
            issue_id, votes = ballot
            if current["id"] == issue_id:
                voters = {current["proposer_id"], issues[0]["proposer_id"]}
                current["review_votes"] = {
                    k: v for k, v in votes.items() if k in voters and v in REVIEW_VOTES
                }
        return
    if current["status"] == "open" and current["id"] == advice.get("issue"):
        ctx.state["negotiation"] = {"hours": advice["hours"], "votes": advice["votes"]}
