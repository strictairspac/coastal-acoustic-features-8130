from .feature_vector import Acoustic


def apply(command, payload, records, policy, context):
    index = {row["id"]: row for row in records}
    asset = payload.get("recording")
    if not isinstance(asset, str) or asset not in index:
        raise ValueError("不存在的潮声片段")
    row = index[asset]
    revision = payload.get("revision")
    if type(revision) is not int or revision != row["revision"]:
        raise ValueError("录音特征已换版")
    if command == "publish_feature":
        features = payload.get("features")
        if not isinstance(features, dict) or features.get("schema") != 2:
            raise ValueError("新测量需使用第二版格式")
        source = payload.get("measurement_ref")
        if not isinstance(source, str) or len(source.strip()) < 3:
            raise ValueError("须附校准测量记录号")
        updated = {**row, "features": features, "revision": revision + 1, "measurement_ref": source}
        decoded = Acoustic.decode(updated, policy)
        return {"changes": [updated], "response": {"recording": asset, "revision": revision + 1,
                "level_db_re_1uPa": round(decoded.level_db(), 3), "coverage": decoded.coverage}}
    if command == "hold_recording":
        reason = payload.get("reason")
        if row["state"] != "available" or not isinstance(reason, str) or len(reason.strip()) < 3:
            raise ValueError("须为可用片段提供复测原因")
        return {"changes": [{**row, "state": "held", "revision": revision + 1, "hold_reason": reason}],
                "response": {"recording": asset, "state": "held"}}
    raise ValueError("未知潮声操作")
