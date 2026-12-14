"""Natural obstacles backed by ``forests.csv``."""

from Logic import HomeObjects
from Logic.GameData import GameData, TABLE_IDS
from Logic.GameTime import now_seconds, remaining_seconds, sync_timer

FOREST_TYPE = TABLE_IDS["forests"]
KEY = "Forests"


def entry_for(data, runtime_id):
    _index, entry = HomeObjects.find_by_runtime_id(data, runtime_id)
    if entry is None or HomeObjects.object_type(entry) != FOREST_TYPE:
        return None
    return entry


def data_row(entry):
    return GameData.instance().row_for(
        entry.get("ID")) if entry is not None else None


def record(data, runtime_id):
    records = data.setdefault(KEY, {})
    if not isinstance(records, dict):
        records = {}
        data[KEY] = records
    value = records.setdefault(str(runtime_id), {})
    if not isinstance(value, dict):
        value = {}
        records[str(runtime_id)] = value
    return value


def begin(data, runtime_id, row, instant=False, now=None):
    now = now_seconds() if now is None else int(now)
    value = record(data, runtime_id)
    duration = max(0, row.seconds())
    ready_at = now if instant else now + duration
    value.update({
        "DataId": row.global_id,
        "StartedAt": now,
        "Ready": ready_at,
        "TotalSeconds": duration,
        "Exp": row.i("ExpClear", 0),
    })
    entry = entry_for(data, runtime_id)
    if entry is not None:
        entry["DestructionStarted"] = True
        entry["_ReadyAt"] = ready_at
        entry["_TotalSeconds"] = duration
        entry.pop("_DestroyCompletedAt", None)
        sync_timer(entry, "DestructionTimer", duration, ready_at, now)
        if ready_at <= now:
            entry["_DestroyCompletedAt"] = ready_at
    return value


def sync(data, now=None):
    """Restore destruction timers from their absolute persisted deadlines.

    Records are keyed by runtime id, but ids are regenerated from object order
    on every home load, so a saved key can point at a *different* obstacle
    once an earlier removal shifted its ordinal.  The authoritative deadline
    therefore lives on the object itself (``_ReadyAt``) and the record dict is
    rebuilt from the objects on every sync instead of being trusted.
    """
    now = now_seconds() if now is None else int(now)
    objects = data.get("Objects", [])
    records = {}

    for entry in objects:
        if HomeObjects.object_type(entry) != FOREST_TYPE:
            continue
        runtime_id = str(HomeObjects.runtime_id_for(entry, objects))
        ready_at = entry.get("_ReadyAt")
        total = max(0, int(entry.get("_TotalSeconds", 0) or 0))
        if ready_at is None:
            # Legacy saves may only have the client timer; infer an absolute
            # deadline so it keeps counting across reconnects.
            timer = entry.get("DestructionTimer")
            left = remaining_seconds(timer)
            if left <= 0:
                continue
            total = max(
                left, int(timer.get("StartSeconds", left) or left)
                if isinstance(timer, dict) else left)
            ready_at = now + left
            entry["_ReadyAt"] = ready_at
            entry["_TotalSeconds"] = total
        try:
            ready_at = int(ready_at)
        except (TypeError, ValueError):
            continue
        entry["DestructionStarted"] = True
        sync_timer(entry, "DestructionTimer", total, ready_at, now)
        records[runtime_id] = {
            "DataId": int(entry.get("ID") or 0),
            "StartedAt": min(now, ready_at - total),
            "Ready": ready_at,
            "TotalSeconds": total,
        }
        if ready_at <= now:
            entry.pop("_ReadyAt", None)
            entry.pop("_TotalSeconds", None)
            entry["_DestroyCompletedAt"] = ready_at

    data[KEY] = records
