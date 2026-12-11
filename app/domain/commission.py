"""复测委托意见。

馆方这笔钱只够签一家测量站，两个目标同等重要，由签发员权衡：

1. 涨潮场开门时能否定下片目（开门节点可判明的涨潮题数）；
2. 午后换目录时全册还悬着几道题（午后仍待复测的题数，越少越好）。

委托只是安排复测，不改动已有读数：受委托题目在实测回来之前仍按待复测处理，
不预给通过。
"""

from app.errors import BusinessError
from app.jsoncodec import dump


def _pending_cases(cases):
    pending = [case for case in cases if case["expected"] is None]
    by_tide = {}
    for case in pending:
        tide = case["query"]["tide"]
        by_tide.setdefault(tide, []).append(case["question"])
    return pending, by_tide


def _bid(bid):
    if not isinstance(bid, dict):
        raise BusinessError("measurement bid must be an object")
    station = bid.get("station")
    if not isinstance(station, str) or not station.strip():
        raise BusinessError("measurement bid needs a station name")
    resolved = bid.get("resolves", {})
    if not isinstance(resolved, dict):
        raise BusinessError("resolves must map milestones to tide lists")
    timeline = {}
    if not isinstance(resolved, dict) or set(resolved) != {"door", "midday"}:
        raise BusinessError("resolves must provide exactly door and midday milestones")
    for milestone in ("door", "midday"):
        tides = resolved[milestone]
        if not isinstance(tides, list) or any(not isinstance(tide, str) for tide in tides):
            raise BusinessError(f"resolves.{milestone} must be a list of tides")
        unknown = set(tides) - {"flood", "ebb", "slack"}
        if unknown:
            raise BusinessError(f"resolves.{milestone} contains unknown tides")
        timeline[milestone] = frozenset(tides)
    cost = bid.get("cost")
    if type(cost) not in (int, float) or cost < 0:
        raise BusinessError("measurement bid needs a non-negative cost")
    note = bid.get("note", "")
    if not isinstance(note, str):
        raise BusinessError("bid note must be a string")
    return {"station": station, "timeline": timeline, "cost": cost, "note": note}


def plan(cases, bids):
    """比较两份测量报价，给出签单建议和两个节点的判明清单。"""
    if not isinstance(bids, list) or len(bids) != 2:
        raise BusinessError("Supply exactly two valid measurement bids")
    pending, by_tide = _pending_cases(cases)
    flood_ids = list(by_tide.get("flood", []))
    ebb_ids = list(by_tide.get("ebb", []))
    other_pending = {tide: ids for tide, ids in by_tide.items() if tide not in ("flood", "ebb")}
    if other_pending:
        raise BusinessError("Commission planner only handles flood and ebb remeasurement")

    options = [_bid(bid) for bid in bids]
    total_pending = len(pending)
    scored = []
    for option in options:
        door_tides, midday_tides = option["timeline"]["door"], option["timeline"]["midday"]
        door_flood = sorted(flood_ids) if "flood" in door_tides else []
        door_ebb = sorted(ebb_ids) if "ebb" in door_tides else []
        midday_flood = sorted(flood_ids) if "flood" in midday_tides else []
        midday_ebb = sorted(ebb_ids) if "ebb" in midday_tides else []
        door_resolved = len(door_flood) + len(door_ebb)
        midday_resolved = len(midday_flood) + len(midday_ebb)
        scored.append({
            "station": option["station"], "cost": option["cost"], "note": option["note"],
            "door_resolved": {"flood": door_flood, "ebb": door_ebb, "count": door_resolved},
            "midday_resolved": {"flood": midday_flood, "ebb": midday_ebb, "count": midday_resolved},
            # 目标一：开门时涨潮片目是否定案（布尔，定案=1）。
            "door_goal": 1 if len(door_flood) == len(flood_ids) and flood_ids else 0,
            # 目标二：午后换目录仍悬着的题数（越少越好）。
            "hanging_at_midday": total_pending - midday_resolved,
        })

    # 两个目标等权：先比开门涨潮定案，再比午后悬题数；再相同则低价优先，最后按站名稳定决胜。
    def ranking(option):
        return (-option["door_goal"], option["hanging_at_midday"], option["cost"], option["station"])

    scored.sort(key=ranking)
    chosen, runner_up = scored[0], scored[1]
    # 两项目标完全打平时才需要用报价（或站名）决胜。
    tie_broken_by_cost = ((chosen["door_goal"], chosen["hanging_at_midday"]) ==
                          (runner_up["door_goal"], runner_up["hanging_at_midday"]))

    rationale = (
        f"两项目标等权：开门涨潮定案优先，其次最小化午后悬题数。"
        f"签给 {chosen['station']}：开门判明 {chosen['door_resolved']['count']} 道"
        f"（涨潮 {len(chosen['door_resolved']['flood'])} 道、退潮 {len(chosen['door_resolved']['ebb'])} 道），"
        f"午后仍悬 {chosen['hanging_at_midday']} 道；"
        f"另一家 {runner_up['station']} 开门判明 {runner_up['door_resolved']['count']} 道、"
        f"午后仍悬 {runner_up['hanging_at_midday']} 道。"
    )
    return {
        "booklet_size": len(cases),
        "pending_total": total_pending,
        "pending_flood": flood_ids,
        "pending_ebb": ebb_ids,
        "award": chosen["station"],
        "goals_tied": tie_broken_by_cost,
        "options": scored,
        "door": chosen["door_resolved"],
        "midday": {"resolved": chosen["midday_resolved"],
                   "hanging": chosen["hanging_at_midday"]},
        "rationale": rationale,
        "scoring_note": "发出委托后仍按已有读数给分，待实测回来才更新这些题的判定。",
        "fingerprint": dump({"award": chosen["station"], "bids": bids, "pending": pending}),
    }
