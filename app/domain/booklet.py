"""试题册与母带夹具。

题目用三潮位（flood 涨潮 / slack 平潮 / ebb 退潮）组织；每条题目的预期首段录音
为母带编号或 None。预期留空有两种语义：

- 馆里确认该条件下无片可放（库里没有同潮位、同频带母带）——答对，计通过；
- 库里有对应母带，但旧测量单位无法判读，等待复测——记 pending，不计通过。

每题与其同名母带用一对独立频带绑定，撤回任意一盘只影响它对应的那道题。
"""

from math import pow


def _rms_for_db(level_db):
    return round(pow(10, level_db / 20) * 1e-6, 10)


def _band(index):
    low = 50 + 4 * index
    return [low, low + 200]


def good_tape(tape_id, tide, index, level_db=100, coverage=0.95, days_ago=5):
    """一盘测量齐全、可直接判读的母带。"""
    band = _band(index)
    return {"id": tape_id, "state": "available", "tide": tide, "revision": 1,
            "features": {"schema": 2, "unit": "Pa_rms", "rms": _rms_for_db(level_db),
                         "coverage": coverage, "band_hz": band,
                         "weighting": "Z", "calibrated_days_ago": days_ago}}


def unreadable_tape(tape_id, tide, index, days_ago=10):
    """旧表声压读数缺失/无法确认的母带：单位格式认得但声压无有效测量，须复测后判分。

    用 None 占位让有限性校验失败，而不是伪装成不支持的单位——后者会让不同频带的
    母带也被错误归入同一题的待复测清单。
    """
    band = _band(index)
    return {"id": tape_id, "state": "available", "tide": tide, "revision": 1,
            "features": {"schema": 1, "unit": "uPa_rms", "rms": None,
                         "usable_seconds": 450, "seconds": 500,
                         "band_low_hz": band[0], "band_high_hz": band[1],
                         "weighting": "Z", "calibrated_days_ago": days_ago}}


def question(question_id, tide, expected, index, target_db):
    return {"question": question_id,
            "query": {"tide": tide, "band_hz": _band(index), "target_db": target_db},
            "expected": expected}


def _series(prefix, tide, count, base_level=80):
    """每题与其同名母带在同一分贝、同一独立频带上配对，首段唯一。"""
    cases, records = [], []
    for index in range(1, count + 1):
        level = base_level + index
        tape_id = f"{prefix}-T{index:02d}"
        cases.append(question(f"{prefix}-{index:02d}", tide, tape_id, index, level))
        records.append(good_tape(tape_id, tide, index, level))
    return cases, records


def _first_booklet():
    """64 题：32 涨潮（含 1 道首段选错）、16 平潮确认无片、16 退潮待复测。"""
    flood_cases, flood_records = _series("FLD", "flood", 32)
    # 末道涨潮题能判明答案，但预期首段写成另一盘，属于答错，不占复测名额。
    flood_cases[-1]["expected"] = "FLD-T01"
    slack = [question(f"SLK-{index:02d}", "slack", None, index, 90 + index)
             for index in range(1, 17)]
    ebb = [question(f"EBB-{index:02d}", "ebb", None, index, 90 + index)
           for index in range(1, 17)]
    cases = flood_cases + slack + ebb
    # 平潮不导入任何母带：确认无片。退潮只放单位不可读的旧母带：等待复测。
    records = flood_records + [unreadable_tape(f"EBB-T{index:02d}", "ebb", index)
                               for index in range(1, 17)]
    return cases, records


def _second_booklet():
    """64 题：48 道平潮已核实；12 退潮 + 4 涨潮各等一盘母带读数。"""
    slack_cases, slack_records = _series("SL2", "slack", 48)
    ebb = [question(f"EB2-{index:02d}", "ebb", None, index, 90 + index)
           for index in range(1, 13)]
    flood = [question(f"FL2-{index:02d}", "flood", None, index, 90 + index)
             for index in range(1, 5)]
    cases = slack_cases + ebb + flood
    records = slack_records
    records += [unreadable_tape(f"EB2-T{index:02d}", "ebb", index) for index in range(1, 13)]
    records += [unreadable_tape(f"FL2-T{index:02d}", "flood", index) for index in range(1, 5)]
    return cases, records


BOOKLETS = {"handover": _first_booklet, "opening": _second_booklet}


def load(name):
    if name not in BOOKLETS:
        raise KeyError(f"未知试题册: {name}")
    return BOOKLETS[name]()
