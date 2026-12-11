from .feature_vector import Acoustic, finite


def evaluate(query, records, policy, context):
    tide = query.get("tide")
    if tide not in {"ebb", "flood", "slack"}:
        raise ValueError("须提供潮位阶段")
    band = query.get("band_hz")
    if not isinstance(band, list) or len(band) != 2 or any(type(x) is not int for x in band) or not 0 < band[0] < band[1]:
        raise ValueError("策展频带范围无效")
    target = finite(query.get("target_db"), "目标声压级", 0, 200)
    min_coverage = finite(policy["minimum_coverage"], "有效覆盖阈值", 0, 1)
    candidates, review = [], []
    for row in records:
        if row.get("state") != "available" or row.get("tide") != tide:
            continue
        features = row.get("features")
        if not isinstance(features, dict):
            review.append({"id": row["id"], "reason": "特征缺失或格式无效"})
            continue
        # 先按策展频带筛选：频带不符的母带不属于本题，即便其测量本身不可判读，
        # 也不能占用本题的待复测名额。
        if features.get("schema") == 2:
            row_band = features.get("band_hz")
            if not isinstance(row_band, list) or tuple(row_band) != tuple(band):
                continue
        elif features.get("schema") == 1:
            row_band = (features.get("band_low_hz"), features.get("band_high_hz"))
            if row_band != tuple(band):
                continue
        try:
            vector = Acoustic.decode(row, policy)
            if vector.band != tuple(band):
                raise ValueError("测量频带与策展频带不一致")
            if vector.coverage < min_coverage:
                raise ValueError("有效声段覆盖不足")
            level = vector.level_db()
            candidates.append((abs(level - target), -vector.coverage, {"id": row["id"], "source_schema": vector.feature_source,
                               "level_db_re_1uPa": round(level, 3), "coverage": vector.coverage,
                               "band_hz": list(vector.band), "weighting": vector.weighting,
                               "calibrated_days_ago": vector.age_days, "feature_revision": row["revision"]}))
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            review.append({"id": row["id"], "reason": str(exc)})
    candidates.sort(key=lambda item: (item[0], item[1], item[2]["id"]))
    return {"items": [item for _, _, item in candidates], "needs_review": sorted(review, key=lambda row: row["id"]),
            "status": "curated" if candidates else "await_measurement"}
