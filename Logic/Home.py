import copy
import json
from pathlib import Path

from Logic.GameData import TABLE_IDS
from Utils.Logging import logger

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_HOME = BASE_DIR / "JSON" / "home.json"

# roadside_shop.csv, table 35 instance 0.  Stand N is ROADSIDE_SHOP_ID + N.
ROADSIDE_SHOP_ID = TABLE_IDS["roadside_shop"] * 100000

# Object ids from older builds that must be upgraded, not dropped.
LEGACY_OBJECT_IDS = {350000: ROADSIDE_SHOP_ID}


def _legacy_id(entry):
    """Old object id to repair in place, or ``None``.

    ``LogicBuyMarketStandCommand`` used to write the roadside shop id without
    its trailing zero: ``350000`` decodes to class 3 / instance 50000 (there
    is no such row, so the client aborts with "Unable to load object 350000
    class:3 instance:50000"), while ``roadside_shop.csv`` row 0 really is
    ``35 * 100000 + 0 = 3500000``.  Saves made with the typo are upgraded
    instead of silently losing the stand the player paid for.
    """
    if not isinstance(entry, dict):
        return None
    raw_id = entry.get("ID")
    if raw_id is None:
        return None
    try:
        oid = int(raw_id)
    except (TypeError, ValueError):
        return None
    return LEGACY_OBJECT_IDS.get(oid)


def _valid_object(entry):
    """Objects must carry a global data id the client can instantiate.

    ``LogicGameObjectManager::loadObjectsFromJSON`` splits the id into
    ``class = id / 100000`` and ``instance = id % 100000`` and calls
    ``Debugger::error`` when that data row does not exist, which aborts the
    game while loading home.  That is how ``-1`` / ``4294967295`` ids
    ("Unable to load object -1 class:0 instance:-1") and the roadside shop
    id that was missing a zero ("Unable to load object 350000 class:3
    instance:50000") took the client down.

    The lookup is mirrored here so a stale or hand edited save can never
    crash the client.
    """
    if not isinstance(entry, dict):
        return False
    raw_id = entry.get("ID")
    if raw_id is None:
        return False
    try:
        oid = int(raw_id)
    except (TypeError, ValueError):
        return False
    if not 1 <= oid <= 10000000:
        return False
    from Logic.GameData import TABLES, GameData
    data = GameData.instance()
    tid, instance = divmod(oid, 100000)
    if tid not in TABLES:
        logger.warning("[HOME] dropping object {}: unknown data table {}".format(
            oid, tid))
        return False
    table = data.table(tid)
    # Fail open when a decoded table is unavailable: dropping every object
    # would wipe the farm, while the client runs this check itself anyway.
    if table is None:
        return True
    if instance >= len(table.rows):
        logger.warning("[HOME] dropping object {}: class {} instance {} "
                       "does not exist".format(oid, tid, instance))
        return False
    return True


def _stringify_keys(obj, include_internal=False):
    """Recursively convert dict keys to strings for unambiguous JSON.

    The client's LogicJSONObject::put() throws on duplicate keys.  Python
    emits the same JSON key twice when a dict holds both ``12`` and ``"12"``
    (which happened with inventory items loaded from JSON and then added by
    id), so normalize everything before serializing.
    """
    if isinstance(obj, dict):
        return {
            str(k): _stringify_keys(v, include_internal)
            for k, v in obj.items()
            if include_internal or not str(k).startswith("_")
        }
    if isinstance(obj, (list, tuple)):
        return [_stringify_keys(v, include_internal) for v in obj]
    return obj


def config_home_file():
    """The read-only farm template configured in config.json (HomeFile).

    This file seeds brand-new accounts and must never be written to: every
    player's progress lives in SQLite (``home_states``), not in a JSON file.
    """
    try:
        conf = json.loads((BASE_DIR / "config.json").read_text(encoding="utf-8"))
        value = conf.get("HomeFile")
    except Exception:
        value = None
    path = Path(value) if value else DEFAULT_HOME
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


class Home:
    """Mutable, in-memory representation of a player's farm.

    The instance is seeded from the read-only ``HomeFile`` template and then
    owned entirely by SQLite.  There is deliberately no file-backed ``path``
    or ``save()`` here: persisting user data must go through
    :meth:`Logic.GameState.GameState.flush`, so the template can never be
    overwritten with one player's progress.
    """

    # Default farm keys, matching the schema the game client parses
    # (see LogicGameMode::load in the game binary).
    DEFAULT_KEYS = {
        "TileMapWidth": 48,
        "TileMapHeight": 32,
        "Objects": [],
        "Fields": {},
        "Productions": {},
        "Inventory": {},
        "Avatar": {"name": "", "level": 1, "icon": 0},
        # No plot is open until the player buys it (see Logic.Expansions).
        "Expansion": 0,
        "Expansions": [],
        "Sounds": {},
        "SpecialObjects": [],
        "TimeLists": [],
        "CreatedAnimalProducts": [],
        "MineProducts": [],
        "SmelterProducts": [],
        "TutorialCompleted": False,
        "TutorialStarted": 0,
        "TutorialsCompleted": [],
    }

    def __init__(self):
        self.data = {}
        self.load()
        self.apply_defaults(reset_runtime=True)
        # OOP views over the persisted dicts (shared, so mutations are saved)
        from Logic.Fields import FieldManager
        from Logic.Inventory import Inventory
        from Logic.Productions import ProductionManager
        self.inventory = Inventory(self.data.setdefault("Inventory", {}))
        from Logic.HomeFields import sync_manager
        self.fields = sync_manager(
            self.data, FieldManager(self.data.setdefault("Fields", {})))
        self.productions = ProductionManager(
            self.data.setdefault("Productions", {}), home_data=self.data
        ).sync_from_objects()

    def apply_defaults(self, reset_runtime=False, level=None):
        """Fill in missing farm keys with the game's default schema.

        Defaults are deep-copied: sharing ``DEFAULT_KEYS``' list/dict objects
        between ``Home`` instances would let one player's farm mutate
        another's (all freshly created farms literally pointed at the same
        ``Avatar`` dict).

        ``reset_runtime`` is true only when loading a home for a new client
        session.  Persistence serialization must preserve ids allocated during
        the current session, including removals that create ordinal holes.
        """
        for k, v in self.DEFAULT_KEYS.items():
            if k not in self.data:
                self.data[k] = copy.deepcopy(v)
        # The client opens a plot only for a purchased expansion, so keep the
        # count in step with the purchased list on every load/save.
        from Logic.Expansions import sync as sync_expansions
        sync_expansions(self.data)
        from Logic.GameData import GameData
        data = GameData.instance()
        # Older builds mirrored transforms into keys the client never reads.
        # The normalized home_objects table and Objects array are authoritative.
        self.data.pop("ObjectPositions", None)
        self.data.pop("ObjectOrientations", None)
        from Logic.Tutorials import normalize_completed
        self.data["TutorialsCompleted"] = normalize_completed(self, data)
        # Repair ids written by older builds and drop whatever the client
        # still could not load (both crash LogicGameObjectManager::
        # loadObjectsFromJSON, see _valid_object).
        objects = self.data.get("Objects")
        if isinstance(objects, list):
            repaired = []
            for entry in objects:
                legacy = _legacy_id(entry)
                if legacy is not None:
                    entry["ID"] = legacy
                if _valid_object(entry):
                    repaired.append(entry)
            self.data["Objects"] = repaired
        if reset_runtime:
            from Logic import HomeObjects
            HomeObjects.reset_runtime_ids(self.data)
        from Logic import Forests, FruitTrees, Pets, Storage
        from Logic.HomeAnimals import sync_from_metadata, sync_habitats
        from Logic.HomeBuildings import normalize_upgrades
        from Logic.HomeBuildings import sync_timers as sync_building_timers
        from Logic.TruckOrders import normalize as normalize_truck_orders
        sync_building_timers(self.data)
        normalize_upgrades(self.data)
        Storage.sync_rank_resources(self.data)
        sync_habitats(self.data)
        sync_from_metadata(self.data)
        normalize_truck_orders(self.data, level)
        # Rebuild OOP views so they point at the (possibly new) dicts.
        from Logic.Fields import FieldManager
        from Logic.Inventory import Inventory
        from Logic.Productions import ProductionManager
        self.inventory = Inventory(self.data.setdefault("Inventory", {}))
        self.inventory.prune_unknown(data)
        from Logic.HomeFields import sync_manager
        self.fields = sync_manager(
            self.data, FieldManager(self.data.setdefault("Fields", {})))
        self.productions = ProductionManager(
            self.data.setdefault("Productions", {}), home_data=self.data
        ).sync_from_objects()
        Pets.sync(self.data)
        FruitTrees.sync(self.data)
        Forests.sync(self.data)

    def load(self):
        """Seed a fresh farm from the read-only ``HomeFile`` template.

        Every new account starts from exactly the same layout.  A returning
        account is then restored from its SQLite blob by
        :meth:`Logic.GameState.GameState._load`; no saved JSON file is read
        here, so one player's progress can never leak into another's farm.
        """
        self.data = {}
        template = config_home_file()
        try:
            if template.exists():
                self.data = json.loads(template.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        if not self.data:
            self.data = {"TileMapWidth": 48, "TileMapHeight": 32, "Objects": []}

    def to_json(self, include_internal=False, level=None):
        self.apply_defaults(level=level)
        return json.dumps(_stringify_keys(
            self.data, include_internal=include_internal))
