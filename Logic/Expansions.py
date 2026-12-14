"""Farm expansion state shared by home JSON and the avatar bit list.

The 1.5.42 client treats the avatar's table-80 bit list as "expansion
purchased": ``LogicBuyExpansionCommand::execute`` calls
``LogicInventory::setBit`` for the plot it just bought, while ``canExecute``
refuses a plot whose bit is already set.  The server mirrors that in the farm
blob as ``Expansions`` (a list of global ids, ``8000000 + csv row``) and in the
``Expansion`` count.

A fresh farm has no purchased expansions, so every bit stays clear until the
player actually buys a plot.  Deriving the bits from ``UnlockLevel`` was
wrong: ``expansions.csv`` has no such column, so all 17 bits were set from
level 1 and the client opened every expansion immediately.
"""
from Logic.GameData import TABLE_IDS

EXPANSION_TABLE = TABLE_IDS["expansions"]  # 80
BASE_ID = EXPANSION_TABLE * 100000         # 8000000
PURCHASED_KEY = "Expansions"
COUNT_KEY = "Expansion"


def _ids(data):
    """Normalized, de-duplicated global ids of purchased expansions."""
    if not isinstance(data, dict):
        return []
    raw = data.get(PURCHASED_KEY)
    if not isinstance(raw, (list, tuple, set)):
        return []
    ids = []
    for value in raw:
        try:
            gid = int(value)
        except (TypeError, ValueError):
            continue
        tid, index = divmod(gid, 100000)
        if tid != EXPANSION_TABLE or index < 0:
            continue
        if gid not in ids:
            ids.append(gid)
    return ids


def is_purchased(data, global_id):
    """True when the client should already consider this plot open."""
    try:
        return int(global_id) in _ids(data)
    except (TypeError, ValueError):
        return False


def mark_purchased(data, global_id):
    """Record a purchase.  Returns False for bad or already owned ids."""
    try:
        gid = int(global_id)
    except (TypeError, ValueError):
        return False
    tid, index = divmod(gid, 100000)
    if tid != EXPANSION_TABLE or index < 0:
        return False
    ids = _ids(data)
    if gid in ids:
        return False
    ids.append(gid)
    data[PURCHASED_KEY] = ids
    sync(data)
    return True


def sync(data):
    """Keep the singular ``Expansion`` count equal to the purchased list."""
    if not isinstance(data, dict):
        return
    ids = _ids(data)
    data[PURCHASED_KEY] = ids
    data[COUNT_KEY] = len(ids)


def bit_words(data, count):
    """Avatar bit-list words for table 80: only bought plots are set."""
    words = [0] * ((max(0, int(count or 0)) + 31) // 32)
    for gid in _ids(data):
        _tid, index = divmod(gid, 100000)
        if 0 <= index < len(words) * 32:
            words[index >> 5] |= 1 << (index & 31)
    return words
