"""Construction-site state for purchased processing buildings."""
from Logic import HomeObjects
from Logic.GameData import GameData, TABLE_IDS, TABLES
from Logic.GameTime import now_seconds, sync_timer

CONSTRUCTION_TYPE = TABLE_IDS["construction_buildings"]


def construction_id_for(data_id):
    """Pick the construction-site row matching the target tile dimensions."""
    game_data = GameData.instance()
    target = game_data.row_for(data_id)
    width = target.i("TileWidth", 3) if target is not None else 3
    height = target.i("TileHeight", 3) if target is not None else 3
    candidates = []
    for row in game_data.rows(TABLE_IDS["construction_buildings"]):
        if row.i("TileWidth", 0) != width or row.i("TileHeight", 0) != height:
            continue
        candidates.append(row)
    if candidates:
        generic = [row for row in candidates
                   if "construction" in row.name.lower()]
        return (generic or candidates)[0].global_id
    row = game_data.row(TABLE_IDS["construction_buildings"], 1)
    return row.global_id if row is not None else None


def place(data, data_id, accurate_x, accurate_y, total_seconds,
          mirrored=False, now=None):
    construction_id = construction_id_for(data_id)
    if construction_id is None:
        return None
    now = now_seconds() if now is None else int(now)
    entry = {
        "ID": construction_id,
        "X": int(accurate_x) >> 9,
        "Y": int(accurate_y) >> 9,
        "_AccurateX": int(accurate_x),
        "_AccurateY": int(accurate_y),
        "TargetData": int(data_id),
        "_ReadyAt": now + max(1, int(total_seconds or 0)),
        "_TotalSeconds": max(1, int(total_seconds or 0)),
        "_PendingRuntime": True,
    }
    if mirrored:
        entry["Mirrored"] = True
    _sync_entry(entry, now)
    data.setdefault("Objects", []).append(entry)
    return entry


def _sync_entry(entry, now):
    ready_at = int(entry.get("_ReadyAt") or 0)
    sync_timer(
        entry, "ConstructionTimer",
        int(entry.get("_TotalSeconds") or 0),
        ready_at, now)


def sync_timers(data, now=None):
    now = now_seconds() if now is None else int(now)
    for entry in data.get("Objects", []):
        if HomeObjects.object_type(entry) != CONSTRUCTION_TYPE:
            continue
        if entry.get("TargetData") is None:
            continue
        _sync_entry(entry, now)


def normalize_upgrades(data):
    """Repair ranks written by the old hardcoded upgrade implementation.

    That version stored ``Level: 1`` for the first successful upgrade but
    left the building at rank 1, so the client never saw a capacity increase.
    """
    records = data.get("BuildingUpgrades", {})
    if not isinstance(records, dict):
        return
    objects = data.get("Objects", [])
    stable_keys = {
        str(entry.get("ID"))
        for entry in objects
        if isinstance(entry, dict)
    }
    # Upgrade records used to be keyed by load-scoped runtime ids.  Move only
    # keys that are not already a stable object id: re-mapping stable ids on
    # every load shuffled records between machines.
    for old_key in list(records.keys()):
        if old_key in stable_keys:
            continue
        try:
            runtime_id = int(old_key)
        except (TypeError, ValueError):
            continue
        _index, entry = HomeObjects.find_by_runtime_id(data, runtime_id)
        if entry is None:
            continue
        stable_key = str(entry.get("ID"))
        if stable_key == old_key:
            continue
        record = records.pop(old_key)
        target = records.setdefault(stable_key, {})
        if isinstance(record, dict) and isinstance(target, dict):
            target.update(record)
    for entry in objects:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("ID", ""))
        record = records.get(key)
        if not isinstance(record, dict) or "Level" not in record:
            continue
        try:
            level = int(record.get("Level") or 0)
            rank = int(entry.get("Rank", 1) or 1)
        except (TypeError, ValueError):
            continue
        if level == 1 and rank <= 1:
            entry["Rank"] = 2
            record["Level"] = 2
        elif rank > 1:
            record["Level"] = rank


def target_data_for(entry):
    """Target building id of a construction site.

    Purchased processing buildings carry an explicit ``TargetData``.  The
    tutorial ChickenTent is seeded without one; its target is named in the
    ``OnlyForBuilding`` column of construction_buildings.csv.
    """
    try:
        return int(entry.get("TargetData"))
    except (TypeError, ValueError):
        pass
    try:
        row = GameData.instance().row_for(int(entry.get("ID") or 0))
    except (TypeError, ValueError):
        return None
    if row is None:
        return None
    name = (row.s("OnlyForBuilding") or "").strip()
    if not name:
        return None
    game_data = GameData.instance()
    for tid in sorted(TABLES):
        if tid == CONSTRUCTION_TYPE:
            continue
        candidate = game_data.find(tid, name)
        if candidate is not None:
            return candidate.global_id
    return None


def completed_from(data, construction_runtime_id):
    """Object whose construction was finished from this client runtime id."""
    try:
        wanted = int(construction_runtime_id)
    except (TypeError, ValueError):
        return None
    for entry in data.get("Objects", []):
        if not isinstance(entry, dict):
            continue
        value = entry.get("_CompletedFrom")
        if value is None:
            continue
        try:
            if int(value) == wanted:
                return entry
        except (TypeError, ValueError):
            continue
    return None


def complete(data, construction_runtime_id, now=None, force=False):
    """Convert a construction site into its target building."""
    _, entry = HomeObjects.find_by_runtime_id(data, construction_runtime_id)
    if entry is None or HomeObjects.object_type(entry) != CONSTRUCTION_TYPE:
        return None
    target_data = target_data_for(entry)
    if target_data is None:
        return None
    now = now_seconds() if now is None else int(now)
    if not force and int(entry.get("_ReadyAt") or 0) > now:
        _sync_entry(entry, now)
        return None
    row = GameData.instance().row_for(target_data)
    entry["ID"] = target_data
    entry.pop("TargetData", None)
    entry.pop("ConstructionTimer", None)
    entry.pop("_ReadyAt", None)
    entry.pop("_TotalSeconds", None)
    entry.pop("_PendingRuntime", None)
    entry.pop("_ClientRuntimeID", None)
    entry["_CompletedFrom"] = int(construction_runtime_id)
    # A timed completion is rewarded when the client collects the exp.  An
    # instant completion already paid out in LogicInstantCompleteBuildingCommand.
    if not force:
        entry["_CollectExp"] = int(row.i("ExpToBuild", 0)) if row else 0
    return target_data
