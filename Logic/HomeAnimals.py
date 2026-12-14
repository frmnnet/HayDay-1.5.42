"""Animal state stored on placed home objects.

``LogicAnimal::save`` writes the normal object position/data id plus
``AnimalHabitatIndex`` (the parent's index in the habitat list), ``Timer``
and ``Fed``.  The old server kept animals in an unrelated dictionary, so
reconnect lost their positions and feed state.
"""
import contextlib

from Logic import HomeObjects
from Logic.GameData import TABLE_IDS, GameData
from Logic.GameTime import now_seconds, sync_timer
from Utils.Logging import logger

ANIMAL_TYPE = TABLE_IDS["animals"]
HABITAT_TYPE = TABLE_IDS["animal_habitats"]
# LogicAnimal::load reads this key; a save without it attaches no animal.
HABITAT_INDEX_KEY = "AnimalHabitatIndex"

def _animals(data):
    bucket = data.setdefault("Animals", {})
    if not isinstance(bucket, dict):
        bucket = {}
        data["Animals"] = bucket
    return bucket


def habitat_data_for(animal_data_id):
    """Map an ``animals.csv`` row to its ``animal_habitats.csv`` row."""
    game_data = GameData.instance()
    animal = game_data.row_for(animal_data_id)
    if animal is None or animal.tid != ANIMAL_TYPE:
        return None
    animal_name = animal.s("Name")
    for habitat in game_data.rows(HABITAT_TYPE):
        if habitat.s("Animal").strip().lower() == animal_name.strip().lower():
            return habitat.global_id
    return None


def entry_for(data, animal_id):
    _, entry = HomeObjects.find_by_runtime_id(data, animal_id)
    if entry is None or HomeObjects.object_type(entry) != ANIMAL_TYPE:
        return None
    return entry


def _habitat_row(entry):
    """``animal_habitats.csv`` row for a placed habitat, or ``None``."""
    try:
        row = GameData.instance().row_for(int(entry.get("ID") or 0))
    except (TypeError, ValueError):
        return None
    return row if row is not None and row.tid == HABITAT_TYPE else None


def habitat_capacity(entry):
    """Animal slots of a habitat (``Capacity`` in ``animal_habitats.csv``).

    ``LogicAnimalHabitat::canTakeAnimal`` refuses an animal once the habitat
    holds this many, so a habitat at capacity makes the client silently drop
    the animal (it is rendered unparented and not counted).
    """
    row = _habitat_row(entry)
    return max(0, int(row.i("Capacity", 0) or 0)) if row else 0


def _habitat_layout(entry):
    """``(tile_width, tile_height, blocked_tiles)`` of a placed habitat.

    ``LogicAnimalHabitat::addPiece`` marks the habitat's own tile map
    non-passable for every piece that is not a fence, and
    ``getRandomEmptyPosition`` only picks passable tiles.  A coop building
    and a trough block their tile; fence edges do not.  Using the same set on
    the server is what keeps animals off the trough and inside the fence.
    """
    row = _habitat_row(entry)
    if row is None:
        return 3, 3, set()
    width = max(1, int(row.i("TileWidth", 3) or 3))
    height = max(1, int(row.i("TileHeight", 3) or 3))
    blocked = set()
    for piece in [row.values] + list(row.subs or []):
        name = str(piece.get("Piece") or "").strip()
        if not name or name.lower().startswith("fence"):
            continue
        try:
            blocked.add((int(piece.get("PieceTileX") or 0),
                         int(piece.get("PieceTileY") or 0)))
        except (TypeError, ValueError):
            continue
    return width, height, blocked


def _placement_tiles(width, height, blocked=()):
    """Habitat tiles the client allows an animal on, centre-out."""
    blocked = set(blocked)
    tiles = [(x, y) for y in range(height) for x in range(width)
             if (x, y) not in blocked]
    tiles.sort(key=lambda tile: (
        abs(tile[0] - (width - 1) / 2.0)
        + abs(tile[1] - (height - 1) / 2.0),
        tile[1], tile[0],
    ))
    return tiles


def animal_tiles(habitat, accurate_x, accurate_y):
    """``(X, Y, AccurateX, AccurateY)`` the client stores for an animal.

    The buy command carries farm-grid accurate coordinates;
    ``LogicAnimal::save`` writes the animal's offset from its habitat, so the
    habitat origin is subtracted here for every species.
    """
    accurate_x, accurate_y = int(accurate_x), int(accurate_y)
    if habitat is None:
        return (0, 0, 0, 0)
    origin_x = int(habitat.get(
        "_AccurateX", int(habitat.get("X") or 0) * 512))
    origin_y = int(habitat.get(
        "_AccurateY", int(habitat.get("Y") or 0) * 512))
    local_x = accurate_x - origin_x
    local_y = accurate_y - origin_y
    return (local_x >> 9, local_y >> 9, local_x, local_y)


def _to_local(animal, origin_x, origin_y, width, height):
    """Best-effort conversion of a stored position to habitat-local tiles."""
    try:
        x = int(animal.get("X") or 0)
        y = int(animal.get("Y") or 0)
    except (TypeError, ValueError):
        return -1, -1
    if 0 <= x < width and 0 <= y < height:
        return x, y
    # A save written by the "absolute coords" build: lift it back.
    return x - origin_x, y - origin_y


def _store_local(animal, local_x, local_y):
    """Write the habitat-local tile the client expects.

    ``LogicGameObject::getAccurateX`` adds the parent habitat's position and
    ``getTileXForSaving`` saves only the animal's own offset, so every
    species is stored habitat-local.
    """
    animal["X"], animal["Y"] = local_x, local_y
    animal["_AccurateX"] = local_x * 512
    animal["_AccurateY"] = local_y * 512


def add(data, data_id, accurate_x, accurate_y, habitat_id=None,
        mirrored=False):
    """Place an animal in the coordinate space its habitat expects."""
    habitat = None
    if habitat_id is not None:
        _index, habitat = HomeObjects.find_by_runtime_id(data, habitat_id)
        if habitat is not None and HomeObjects.object_type(habitat) not in (
                HABITAT_TYPE, 79):
            habitat = None
    x, y, accurate_x, accurate_y = animal_tiles(
        habitat, accurate_x, accurate_y)
    entry = {
        "ID": int(data_id),
        "X": x,
        "Y": y,
        "_AccurateX": accurate_x,
        "_AccurateY": accurate_y,
        "Fed": False,
        "_PendingRuntime": True,
    }
    if habitat is None:
        # sync_habitats resolves this as soon as the matching coop exists.
        entry["_AbsoluteX"] = int(accurate_x)
        entry["_AbsoluteY"] = int(accurate_y)
        entry["_NeedsPlacement"] = True
        entry["X"] = 0
        entry["Y"] = 0
        entry["_AccurateX"] = 0
        entry["_AccurateY"] = 0
    if mirrored:
        entry["Mirrored"] = True
    if habitat_id is not None:
        with contextlib.suppress(TypeError, ValueError):
            entry[HABITAT_INDEX_KEY] = int(habitat_id) % 100000
    data.setdefault("Objects", []).append(entry)
    return entry


def feed(data, animal_id, total_seconds, ready_at, now=None):
    entry = entry_for(data, animal_id)
    if entry is None:
        return None
    now = now_seconds() if now is None else int(now)
    total_seconds = max(0, int(total_seconds or 0))
    ready_at = int(ready_at)
    sync_timer(entry, "Timer", total_seconds, ready_at, now)
    entry["Fed"] = True
    _animals(data)[str(animal_id)] = {
        "DataId": int(entry.get("ID") or 0),
        "FedAt": now,
        "Ready": ready_at,
        "TotalSeconds": total_seconds,
    }
    return entry


def instant(data, animal_id):
    entry = entry_for(data, animal_id)
    if entry is None:
        return None
    now = now_seconds()
    entry.pop("Timer", None)
    entry["Fed"] = True
    metadata = _animals(data).get(str(animal_id))
    if isinstance(metadata, dict):
        metadata["Ready"] = now
    return entry


def collect(data, animal_id, now=None):
    """Return the animal entry when its product is ready."""
    entry = entry_for(data, animal_id)
    if entry is None:
        return None
    now = now_seconds() if now is None else int(now)
    metadata = _animals(data).get(str(animal_id))
    if isinstance(metadata, dict):
        if int(metadata.get("Ready") or 0) > now:
            return None
    else:
        timer = entry.get("Timer")
        if isinstance(timer, dict) and int(timer.get("TicksLeft") or 0) > 0:
            return None
    entry.pop("Timer", None)
    entry["Fed"] = False
    _animals(data).pop(str(animal_id), None)
    return entry


def sync_from_metadata(data, now=None):
    """Keep client Timer ticks in sync with the database-ready timestamp."""
    now = now_seconds() if now is None else int(now)
    fed_legacy = data.get("FedAnimals", {})
    if not isinstance(fed_legacy, dict):
        fed_legacy = {}

    # Older builds stored feed-ready timestamps in ``FedAnimals``.  Convert
    # those records before pruning unrelated bare values from ``Animals``.
    for key, value in list(fed_legacy.items()):
        entry = entry_for(data, key)
        if entry is None:
            fed_legacy.pop(key, None)
            continue
        try:
            ready_at = int(value)
        except (TypeError, ValueError):
            continue
        instant_ready = _animals(data).get(key)
        if not isinstance(instant_ready, dict) and instant_ready is not None:
            # Older instant-complete handlers wrote the new ready time to
            # ``Animals`` while feed time stayed in ``FedAnimals``.
            with contextlib.suppress(TypeError, ValueError):
                ready_at = min(ready_at, int(instant_ready))
        _animals(data)[key] = {
            "DataId": int(entry.get("ID") or 0),
            "Ready": ready_at,
            "TotalSeconds": 0,
        }
        fed_legacy.pop(key, None)

    for key, metadata in list(_animals(data).items()):
        if not isinstance(metadata, dict):
            _animals(data).pop(key, None)
            continue
        entry = entry_for(data, key)
        if entry is None:
            _animals(data).pop(key, None)
            continue
        if metadata.get("Ready") is None:
            # Pre-normalization records used lowercase ``ready`` for unrelated
            # action bookkeeping.  They do not describe a current feed state.
            _animals(data).pop(key, None)
            continue
        ready_at = int(metadata.get("Ready") or 0)
        sync_timer(
            entry, "Timer",
            int(metadata.get("TotalSeconds") or 0),
            ready_at, now)
        entry["Fed"] = True


def move_with_habitat(data, habitat, dx, dy):
    """Animals are habitat-local, so the habitat moving carries them along."""
    return


def sync_habitats(data):
    """Ensure animals point at the habitat matching their species."""
    objects = data.setdefault("Objects", [])
    animals = [
        entry for entry in list(objects)
        if HomeObjects.object_type(entry) == ANIMAL_TYPE
    ]
    habitat_by_data = {}
    for entry in objects:
        if HomeObjects.object_type(entry) != HABITAT_TYPE:
            continue
        habitat_by_data.setdefault(int(entry.get("ID") or 0), []).append(entry)

    # Add one matching habitat for every species that has animals.  When the
    # buy command arrived before the coop existed, use the absolute client
    # coordinates so the coop is placed where the client showed it.
    for animal in animals:
        animal_data = int(animal.get("ID") or 0)
        habitat_data = habitat_data_for(animal_data)
        if habitat_data is None or habitat_by_data.get(habitat_data):
            continue
        same_species = [
            other for other in animals
            if int(other.get("ID") or 0) == animal_data
        ]
        absolute = [
            (int(other["_AbsoluteX"]), int(other["_AbsoluteY"]))
            for other in same_species
            if other.get("_AbsoluteX") is not None
            and other.get("_AbsoluteY") is not None
        ]
        if absolute:
            # Use the median spawn tile: one animal can be placed just
            # outside the fence, and a minimum would shift the whole coop
            # towards that outlier.
            tiles_x = sorted(p[0] >> 9 for p in absolute)
            tiles_y = sorted(p[1] >> 9 for p in absolute)
            origin_x = max(0, tiles_x[len(tiles_x) // 2] - 1)
            origin_y = max(0, tiles_y[len(tiles_y) // 2] - 1)
        else:
            origin_x = max(
                0, min(int(o.get("X") or 0) for o in same_species) - 1)
            origin_y = max(
                0, min(int(o.get("Y") or 0) for o in same_species) - 1)
        habitat = {
            "ID": habitat_data,
            "X": origin_x,
            "Y": origin_y,
            "_AccurateX": origin_x * 512,
            "_AccurateY": origin_y * 512,
        }
        objects.append(habitat)
        habitat_by_data[habitat_data] = [habitat]

    # ``AnimalHabitatIndex`` is not a global id: ``LogicAnimal::load`` reads
    # it as the index of the parent in the client's habitat list, which is
    # built in Objects order, and ``createReferences`` then attaches the
    # animal only if that habitat accepts its species and has a free slot.
    # A missing key makes every animal use index 0 (the first habitat), so
    # cows end up unparented - rendered at their local coords and missing
    # from the pasture count.  ``HID`` is the key older saves used.
    habitats = [
        entry for entry in objects
        if HomeObjects.object_type(entry) == HABITAT_TYPE
    ]
    habitat_index = {id(entry): index for index, entry in enumerate(habitats)}

    grouped = {}
    assigned = {}
    for animal in animals:
        habitat_data = habitat_data_for(int(animal.get("ID") or 0))
        try:
            hid = int(animal.get(
                HABITAT_INDEX_KEY, animal.get("HID", -1)))
        except (TypeError, ValueError):
            hid = -1
        candidates = habitat_by_data.get(habitat_data) or []
        habitat = habitats[hid] if 0 <= hid < len(habitats) else None
        if habitat is not None and int(habitat.get("ID") or 0) != habitat_data:
            # A shared save can carry another species' index; canTakeAnimal
            # would then drop the animal without the client showing an error.
            habitat = None
        choice = None
        for candidate in ([habitat] if habitat is not None else []) + candidates:
            capacity = habitat_capacity(candidate)
            if capacity <= 0 or assigned.get(id(candidate), 0) < capacity:
                choice = candidate
                break
        if choice is None and candidates:
            choice = candidates[0]
        if choice is None:
            continue
        habitat = choice
        assigned[id(habitat)] = assigned.get(id(habitat), 0) + 1
        new_hid = habitat_index[id(habitat)]
        animal[HABITAT_INDEX_KEY] = new_hid
        animal.pop("HID", None)
        grouped.setdefault(id(habitat), (habitat, []))[1].append(animal)

    for habitat, members in grouped.values():
        width, height, blocked = _habitat_layout(habitat)
        origin_x = int(habitat.get(
            "_AccurateX", int(habitat.get("X") or 0) * 512)) >> 9
        origin_y = int(habitat.get(
            "_AccurateY", int(habitat.get("Y") or 0) * 512)) >> 9
        mirrored = bool(habitat.get("Mirrored"))
        free = _placement_tiles(width, height, blocked)
        walkable = set(free)
        occupied = set()
        for animal in members:
            local_x, local_y = _to_local(
                animal, origin_x, origin_y, width, height)
            if (animal.get("_NeedsPlacement")
                    or (local_x, local_y) not in walkable
                    or (local_x, local_y) in occupied):
                animal["_NeedsPlacement"] = True
            else:
                occupied.add((local_x, local_y))
                _store_local(animal, local_x, local_y)
        for animal in members:
            if not animal.pop("_NeedsPlacement", False):
                continue
            tile = next((candidate for candidate in free
                         if candidate not in occupied), None)
            if tile is None:
                logger.warning(
                    "[ANIMAL] habitat {} at ({},{}): no free tile for "
                    "animal {}, left at ({},{})".format(
                        habitat.get("ID"), habitat.get("X"), habitat.get("Y"),
                        animal.get("ID"), animal.get("X"), animal.get("Y")))
                continue
            local_x = width - 1 - tile[0] if mirrored else tile[0]
            occupied.add((local_x, tile[1]))
            _store_local(animal, local_x, tile[1])
            animal.pop("_AbsoluteX", None)
            animal.pop("_AbsoluteY", None)

    # The tutorial chicken tent is replaced by the claimed chicken habitat.
    habitat_data = {
        int(entry.get("ID") or 0) for entry in objects
        if HomeObjects.object_type(entry) == HABITAT_TYPE
    }
    game_data = GameData.instance()
    chicken_tent = game_data.find(21, "ChickenTent")
    chicken_habitat = game_data.find(11, "ChickenHabitat")
    replacement_tents = {}
    if chicken_tent is not None and chicken_habitat is not None:
        replacement_tents[chicken_tent.global_id] = chicken_habitat.global_id
    data["Objects"] = [
        entry for entry in objects
        if not (
            HomeObjects.object_type(entry) == 21
            and replacement_tents.get(int(entry.get("ID") or 0)) in habitat_data
        )
    ]
