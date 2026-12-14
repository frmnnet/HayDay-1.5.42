"""Visitors (``people.csv`` / ``people_spawners.csv``).

The client owns visitor spawning: ``LogicGameMode::spawnPeopleSpawner``
creates the spawner when the save has none, and ``LogicPeopleSpawner::
subTick`` walks each ``LogicPeople`` through states 0 (arrive) -> 1 (browse)
-> 2 (leave) using ``IdleTime`` countdowns that are *not* part of the saved
``State``/``NextPoint`` keys.  A server-authored visitor therefore never
reaches "leave" and wanders forever, so this module only drops the objects
older builds wrote and pays out completions the client reports.

``LogicCompletePeopleOrderCommand`` carries the visitor's game object id; for
a visitor the client spawned there is no order on the server, so the payout
falls back to the level's ``GuestOrderValue``.
"""
import contextlib

from Logic.GameData import TABLE_IDS, GameData

PEOPLE_TABLE = TABLE_IDS["people"]
SPAWNER_TABLE = TABLE_IDS["people_spawners"]


def level_row(level):
    return GameData.instance().level_row(int(level or 1))


def unlocked(level):
    row = GameData.instance().row(SPAWNER_TABLE, 0)
    if row is None:
        return False
    need = row.i("UnlockLevel", 0)
    forced = row.i("ForcedUnlockLevel", 0)
    level = int(level or 1)
    return bool(forced and level >= forced) or bool(need and level >= need)


def _object_type(entry):
    try:
        return int(entry.get("ID")) // 100000
    except (TypeError, ValueError):
        return None


def people(data):
    """Visitor objects left in the save by an older build."""
    return [entry for entry in data.get("Objects", [])
            if isinstance(entry, dict)
            and _object_type(entry) == PEOPLE_TABLE]


def spawners(data):
    return [entry for entry in data.get("Objects", [])
            if isinstance(entry, dict)
            and _object_type(entry) == SPAWNER_TABLE]


def person_by_id(data, object_id):
    try:
        object_id = int(object_id)
    except (TypeError, ValueError):
        return None
    for entry in people(data):
        raw_id = entry.get("ID")
        if raw_id is None:
            continue
        try:
            if int(raw_id) == object_id:
                return entry
        except (TypeError, ValueError):
            continue
    return None


def order_of(person):
    """``(good global id, amount)`` of a legacy visitor order."""
    try:
        good = int(person.get("GoodGlobalId") or 0)
        amount = int(person.get("GoodAmount") or 0)
    except (TypeError, ValueError):
        return 0, 0
    if good <= 0 or amount <= 0 or person.get("No good"):
        return 0, 0
    return good, amount


def reward_of(good_id, amount):
    """``LogicPeople::calculateRewards`` for a legacy visitor order."""
    game_data = GameData.instance()
    row = game_data.row(SPAWNER_TABLE, 0)
    good = game_data.row_for(good_id) if good_id else None
    if good is None or row is None:
        return 0, 0
    amount = max(0, int(amount or 0))
    unit = good.i("DiamondPrice", 0) if good.tid == TABLE_IDS["tools"] \
        else good.i("OrderPrice", 0)
    cash = amount * unit * row.i("GoldMultiplier", 0) // 100
    exp = (amount * good.i("OrderExp", 0)
           * row.i("ExpMultiplier", 0) // 100) + row.i("ConstantExp", 0)
    return max(0, cash), max(0, exp)


def guest_reward(level):
    """Payout for a visitor order the server did not author."""
    row = level_row(level)
    guest = row.i("GuestOrderValue", 10) if row is not None else 10
    return max(1, guest * 2), max(1, guest)


def ensure(data, level=None, now=None):
    """Drop server-authored visitors so the client spawns and removes them."""
    if not unlocked(level or 1):
        return
    for entry in people(data) + spawners(data):
        with contextlib.suppress(ValueError):
            data["Objects"].remove(entry)


def remove(data, person):
    with contextlib.suppress(ValueError):
        data["Objects"].remove(person)
    return person
