"""In-game friends, followers and target homes.

The client's friend bar is fed by the "ingame friends" messages, not by
Facebook/GameCenter (``FriendListMessage`` list types 0/1/2/3 are the social
network lists and are ignored for 0/3).  ``GetFollowingListMessage`` and
``GetFollowerListMessage`` return ``FriendEntry`` records, ``FriendMetaMessage``
refreshes their flags and ``AvatarInfoListResponseMessage`` supplies the farm
names.  On this server every other account in SQLite is a mutual friend; a
player can unfollow one, which is persisted in the home blob's internal
``_Unfollowed`` list so it survives reloads (internal keys are stripped before
the home JSON is sent, see ``Logic.Home._stringify_keys``).

Wire format of one ``FriendEntry`` (``FriendEntry::decode``)::

    long   home id (high, low)
    string name
    string facebook id
    string gamecenter id
    int    exp level
    int    flags
"""
from Utils.Database import Database

UNFOLLOWED_KEY = "_Unfollowed"


def _rows():
    return Database.instance().list_accounts()


def _unfollowed(data):
    values = data.setdefault(UNFOLLOWED_KEY, [])
    if not isinstance(values, list):
        values = []
        data[UNFOLLOWED_KEY] = values
    return values


def _key(high, low):
    return [int(high), int(low)]


def _is_unfollowed(data, high, low):
    return _key(high, low) in _unfollowed(data)


def _entry(row):
    return {
        "High": int(row.get("high_id") or 0),
        "Low": int(row.get("low_id") or 0),
        "Name": str(row.get("name") or "Farmer"),
        "ExpLevel": max(1, int(row.get("exp_level") or 1)),
        "FacebookId": "",
        "GamecenterId": "",
        "Flags": 0,
    }


def entries(state):
    """Every other account as a mutual friend, minus explicit unfollows."""
    me = state.key
    data = state.home.data
    result = []
    for row in _rows():
        high, low = int(row.get("high_id") or 0), int(row.get("low_id") or 0)
        if (high, low) == me or _is_unfollowed(data, high, low):
            continue
        result.append(_entry(row))
    return result


def followers(state):
    """Followers are mutual friends on this server; keep the tab populated."""
    return entries(state)


def follow(state, high, low):
    """Stop ignoring a farm so it shows up in the friend bar again."""
    wanted = _key(high, low)
    values = _unfollowed(state.home.data)
    while wanted in values:
        values.remove(wanted)
    return True


def unfollow(state, high, low):
    wanted = _key(high, low)
    values = _unfollowed(state.home.data)
    if wanted not in values:
        values.append(wanted)
    return True


def entry_for(state, high, low):
    """``FriendEntry`` for one account, or ``None`` when it is not known."""
    if (int(high), int(low)) == state.key:
        return None
    for row in _rows():
        if (int(row.get("high_id") or 0), int(row.get("low_id") or 0)) \
                == (int(high), int(low)):
            return _entry(row)
    return None


def follower_count_for(high, low):
    """Number of accounts following the farm, or zero when it is unknown."""
    exists = Database.instance().get_account(int(high), int(low))
    if not exists:
        return 0
    from Logic.GameState import GameState
    other = GameState.for_account(int(high), int(low))
    return len(followers(other))


def target_homes(state):
    """Home ids offered to ``TargetHomeListMessage`` (friends and Greg)."""
    return [(entry["High"], entry["Low"]) for entry in entries(state)]


def avatar_info(state, high, low):
    """``AvatarInfo*`` payload row for one avatar (name and empty social ids)."""
    for entry in entries(state):
        if (entry["High"], entry["Low"]) == (int(high), int(low)):
            return entry
    return None


def write_entry(writer, entry):
    writer.writeLong(int(entry["High"]), int(entry["Low"]))
    writer.writeString(str(entry.get("Name") or ""))
    writer.writeString(str(entry.get("FacebookId") or ""))
    writer.writeString(str(entry.get("GamecenterId") or ""))
    writer.writeInt(int(entry.get("ExpLevel") or 1))
    writer.writeInt(int(entry.get("Flags") or 0))


def write_meta(writer, entry):
    writer.writeLong(int(entry["High"]), int(entry["Low"]))
    writer.writeInt(int(entry.get("Flags") or 0))


def write_avatar_info(writer, entry):
    writer.writeLong(int(entry["High"]), int(entry["Low"]))
    writer.writeString(str(entry.get("Name") or ""))
    writer.writeString(str(entry.get("FacebookId") or ""))
    writer.writeString(str(entry.get("GamecenterId") or ""))


def _pair(raw):
    high, low = raw >> 32, raw & 0xFFFFFFFF
    return (high if high < 0x80000000 else high - 0x100000000,
            low if low < 0x80000000 else low - 0x100000000)


def read_long(reader):
    """Read one ``LogicLong`` home id that is not preceded by a count."""
    return _pair(reader.readLong())


def read_ids(reader, limit=1000):
    """Read a ``LogicLong`` list (count int, then the ids)."""
    count = max(0, min(int(reader.readInt() or 0), int(limit)))
    return [_pair(reader.readLong()) for _ in range(count)]

