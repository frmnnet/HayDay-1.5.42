"""Boat orders (``boats.csv`` / ``docks.csv``) in the client's own save format.

``LogicBoat::save`` / ``load`` keys are ``State``, ``StateTimer``, ``StayTime``,
``Eta``, ``SpeededUp``, ``create_order_next_tick``, ``VoucherRewardGlobalID``
and the nested ``boat_order``.  ``LogicBoatOrder::save`` writes ``crate_array``
and ``total_value``; each ``LogicBoatCrate`` stores ``data_global_id``,
``amount`` and ``completed``.

The client's boat is a state machine (``LogicBoat::subTick``): state 7 is the
uninitialised boat, 3 sails in (400 ticks), 4 is at the dock for ``StayTime``,
2 is the leave transition, 5 sails out (400 ticks) and 1 waits ``Eta`` for the
next boat.  ``isReadyToTakeOrders`` is state 4.  Boat timers are counted in
30 Hz ticks, not the ``LogicTimer`` 15 Hz units: a minute is 1800 ticks and
``getWaitTimeLeftSeconds`` divides by 30.

``LogicBoatOrder::createOrder`` is reproduced here because the completion
command only carries the crate index: the server must remember which good each
crate asks for.  The client only rebuilds an order itself in state 2/7, so the
server always hands the boat a complete order and, after a delivery/discard,
sends the boat out in state 5 instead of 2 to stop the client overwriting it.

Friend help (``LogicAskHelpForBoatOrderCommand`` /
``HelpWithBoatOrderMessage``) adds rows to the *owner avatar's* shared-crate
list: crate index, order expiry, and the helper's ``LogicLong`` once a visitor
fills it.  That list is not in the home JSON (``LogicClientAvatar::saveOffline``
only saves inventory and the roadside shop), so it is persisted here under an
internal ``_SharedBoatCrates`` key and emitted by ``Logic/ClientAvatar.py``.
It is cleared when the boat leaves.
"""
import contextlib
import random
import time

from Logic.GameData import TABLE_IDS, GameData

BOAT_TABLE = TABLE_IDS["boats"]
DOCK_TABLE = TABLE_IDS["docks"]
BOAT_ID = BOAT_TABLE * 100000
DOCK_ID = DOCK_TABLE * 100000

DOCK_POSITION = (-4, 13)
STATE_AT_DOCK = 4
STATE_LEAVING = 5
STATE_WAITING = 1
STATE_INIT = 7

# Boat timers are 30 Hz (LogicBoat::getWaitTimeLeftSeconds divides by 30).
TICKS_PER_SECOND = 30
ANIMATION_TICKS = 400
STAY_TICKS_PER_MINUTE = 1800
# LogicBoat::getBonusRewardXp divides StayTime by this constant (60 minutes).
BONUS_XP_STAY_TICKS = 108000

# Server bookkeeping (``Home.to_json`` drops keys starting with ``_``): the
# absolute Unix second at which the current client-visible state's timer ends.
PHASE_END_KEY = "_BoatPhaseEnd"
# Shared (friend-helped) crates live on the owner avatar, which the client
# re-loads from every avatar payload rather than from the home JSON.
SHARED_CRATES_KEY = "_SharedBoatCrates"
# Legacy deadline written by the previous build; only read for migration.
LEGACY_NEXT_AT_KEY = "_BoatNextAt"

# ``LogicBoatOrder::init``: the tables ``createOrder`` draws orderable goods
# from, in table-id order.
ORDER_TABLES = (
    TABLE_IDS["fields"],
    TABLE_IDS["animal_goods"],
    TABLE_IDS["dairy_goods"],
    TABLE_IDS["bakery_goods"],
    TABLE_IDS["cake_oven_goods"],
    TABLE_IDS["pie_oven_goods"],
    TABLE_IDS["sugar_mill_goods"],
    TABLE_IDS["loom_goods"],
    TABLE_IDS["popcorn_pot_goods"],
    TABLE_IDS["barbecue_grill_goods"],
    TABLE_IDS["juice_press_goods"],
    TABLE_IDS["fruits"],
    TABLE_IDS["jam_maker_goods"],
    TABLE_IDS["ice_cream_maker_goods"],
    TABLE_IDS["cafe_goods"],
)

# The template home (JSON/home.json) ships the repaired dock object at
# DOCK_POSITION, but the client only exposes the dock/boat once the ``Boat``
# feature unlocks (``features.csv`` -> UnlockLevel 19 in 1.5.42).
# ``LogicExpLevel::isBoatAvailable`` also requires ``MinBoatOrderValue >= 1``
# (level 4+).  Below that the dock and boat are removed; at/above the unlock
# they are created/maintained.


def level_row(level):
    return GameData.instance().level_row(int(level or 1))


def unlocked(level):
    level = int(level or 1)
    feature = GameData.instance().feature("Boat")
    if feature is None or not feature.b("Enabled", False):
        return False
    if level < feature.i("UnlockLevel", 0):
        return False
    row = level_row(level)
    return bool(row is not None and row.i("MinBoatOrderValue", 0) >= 1)


def dock_built(data):
    """True only when the player's own dock building exists on the farm."""
    return _object(data, DOCK_ID) is not None


def _object(data, data_id):
    for entry in data.setdefault("Objects", []):
        if not isinstance(entry, dict):
            continue
        raw = entry.get("ID")
        if raw is None:
            continue
        try:
            if int(raw) == int(data_id):
                return entry
        except (TypeError, ValueError):
            continue
    return None


def dock(data):
    entry = _object(data, DOCK_ID)
    if entry is None:
        x, y = DOCK_POSITION
        entry = {"ID": DOCK_ID, "X": x, "Y": y}
        data["Objects"].append(entry)
    return entry


def boat(data):
    return _object(data, BOAT_ID)


def crates(boat_entry):
    order = boat_entry.get("boat_order") if isinstance(boat_entry, dict) else None
    array = order.get("crate_array") if isinstance(order, dict) else None
    return array if isinstance(array, list) else []


def at_dock(boat_entry):
    if not isinstance(boat_entry, dict):
        return False
    try:
        return int(boat_entry.get("State", 0) or 0) == STATE_AT_DOCK
    except (TypeError, ValueError):
        return False


def crate_reward(crate):
    """``(cash, exp)`` for one crate, as ``LogicBoatOrder`` computes them."""
    game_data = GameData.instance()
    try:
        good_id = int(crate.get("data_global_id") or 0)
        amount = int(crate.get("amount") or 0)
    except (TypeError, ValueError):
        return 0, 0
    row = game_data.row_for(good_id) if good_id else None
    if row is None or amount <= 0:
        return 0, 0
    return max(0, row.i("OrderPrice", 0) * amount), \
        max(0, row.i("OrderExp", 0) * amount)


def _candidate_tables(level):
    """Unlocked, orderable rows of every ``LogicBoatOrder::init`` table."""
    game_data = GameData.instance()
    level = max(1, int(level or 1))
    tables = []
    for tid in ORDER_TABLES:
        rows = [row for row in game_data.rows(tid)
                if row.i("UnlockLevel", 0) <= level
                and row.i("OrderValue", 0) > 0]
        tables.append(rows)
    return tables


def _pick_good(tables, rng):
    """``createOrder``'s random walk: random table, then a random valid row."""
    if not tables:
        return None
    start = rng.randrange(len(tables))
    for offset in range(len(tables)):
        rows = tables[(start + offset) % len(tables)]
        if rows:
            return rows[rng.randrange(len(rows))]
    return None


def _random_voucher(level, rng):
    """Global id of a weighted voucher reward, or 0 when unavailable."""
    from Logic import TruckOrders
    return TruckOrders.voucher_item(TruckOrders._random_voucher(level, rng))


def _stay_ticks(level, rng=random):
    row = level_row(level)
    low = row.i("MinBoatStayTimeMinutes", 0) if row else 0
    high = max(low, row.i("MaxBoatStayTimeMinutes", low) if row else low)
    minutes = rng.randint(low, high) if high > low else max(1, low)
    return max(1, minutes) * STAY_TICKS_PER_MINUTE


def _eta_ticks(level):
    row = level_row(level)
    minutes = row.i("BoatETAMinutes", 0) if row else 0
    return max(0, minutes) * STAY_TICKS_PER_MINUTE


def _seconds(ticks):
    """Ticks -> whole seconds, rounded up so a timer never ends early."""
    return max(0, -(-int(ticks) // TICKS_PER_SECOND))


def generate_order(boat_entry, level, rng=random):
    """Author ``boat_order`` exactly like ``LogicBoatOrder::createOrder``.

    ``MinCrateAmountInBoatOrder``..``MaxCrateAmountInBoatOrder`` crates are
    rounded to a multiple of ``MinGoodTypesInBoatOrder``..
    ``MaxGoodTypesInBoatOrder``; the first good gets the remainder, every crate
    of one good asks ``totalValue / crateCount / OrderValue + 1`` units, and
    the rolled order value is kept as ``total_value`` for the bonus reward.
    """
    row = level_row(level)
    tables = _candidate_tables(level)
    boat_entry.pop("boat_order", None)
    boat_entry["VoucherRewardGlobalID"] = 0
    if not any(tables) or row is None:
        boat_entry["boat_order"] = {"crate_array": []}
        return boat_entry
    min_crate = max(1, row.i("MinCrateAmountInBoatOrder", 1))
    max_crate = max(min_crate, row.i("MaxCrateAmountInBoatOrder", min_crate))
    min_types = max(1, row.i("MinGoodTypesInBoatOrder", 1))
    max_types = max(min_types, row.i("MaxGoodTypesInBoatOrder", min_types))
    rolled = rng.randint(min_crate, max_crate)
    types = rng.randint(min_types, max_types)
    crate_count = (rolled // types + 1) * types
    if crate_count > max_crate:
        below = crate_count - types
        crate_count = below if below >= min_crate else rolled
    per_type, remainder = divmod(crate_count, types)
    value_low = max(1, row.i("MinBoatOrderValue", 1))
    value_high = max(value_low, row.i("MaxBoatOrderValue", value_low))
    total_value = rng.randint(value_low, value_high)
    value_per_crate = total_value // crate_count
    crate_array = []
    for index in range(types):
        good = _pick_good(tables, rng)
        if good is None:
            break
        share = per_type + (remainder if index == 0 else 0)
        amount = value_per_crate // max(1, good.i("OrderValue", 1)) + 1
        for _ in range(share):
            crate_array.append({
                "data_global_id": int(good.global_id),
                "amount": int(amount),
                "completed": False,
            })
    boat_entry["boat_order"] = {
        "crate_array": crate_array,
        "total_value": int(total_value),
        "_rewarded": False,
    }
    boat_entry["VoucherRewardGlobalID"] = _random_voucher(level, rng)
    return boat_entry


def bonus_reward_xp(boat_entry, level):
    """``LogicBoat::getBonusRewardXp`` for the order currently loaded."""
    order = boat_entry.get("boat_order") if isinstance(boat_entry, dict) else None
    if not isinstance(order, dict):
        return 0
    row = level_row(level)
    multiplier = row.i("BoatRewardMultiplier", 0) if row else 0
    stay = max(0, int(boat_entry.get("StayTime") or 0))
    total = max(0, int(order.get("total_value") or 0))
    if multiplier <= 0 or total <= 0:
        return 0
    divisor = 100 * max(1, stay // BONUS_XP_STAY_TICKS)
    return total * multiplier // divisor


def _clear_shared_crates(data):
    data.pop(SHARED_CRATES_KEY, None)


def shared_crates(data):
    """Owner-avatar shared crate rows (crate index, helper id, expiry)."""
    values = data.get(SHARED_CRATES_KEY)
    return values if isinstance(values, list) else []


def shared_crate(data, index):
    try:
        index = int(index)
    except (TypeError, ValueError):
        return None
    for entry in shared_crates(data):
        if not isinstance(entry, dict):
            continue
        try:
            if int(entry.get("CrateIndex", -1)) == index:
                return entry
        except (TypeError, ValueError):
            continue
    return None


def order_expire_at(data, now=None):
    """``LogicBoat::getOrderExpireTimeEpochSeconds`` while docked."""
    entry = boat(data)
    if entry is None or not at_dock(entry):
        return 0
    return int(data.get(PHASE_END_KEY) or 0)


def prune_shared_crates(data, now=None):
    now = int(time.time()) if now is None else int(now)
    values = shared_crates(data)
    if not values:
        return values
    kept = []
    for entry in values:
        if not isinstance(entry, dict):
            continue
        try:
            expire_at = int(entry.get("ExpireAt") or 0)
        except (TypeError, ValueError):
            expire_at = 0
        if expire_at and expire_at <= now:
            continue
        kept.append(entry)
    data[SHARED_CRATES_KEY] = kept
    return kept


def ask_help(state, index, now=None):
    """``LogicAskHelpForBoatOrderCommand``: share one docked crate."""
    now = int(time.time()) if now is None else int(now)
    data = state.home.data
    entry = boat(data)
    if entry is None or not at_dock(entry):
        return None
    try:
        index = int(index)
    except (TypeError, ValueError):
        return None
    array = crates(entry)
    if not 0 <= index < len(array) or array[index].get("completed"):
        return None
    existing = shared_crate(data, index)
    if existing is not None:
        return existing
    record = {
        "CrateIndex": index,
        "CompletedBy": None,
        "ExpireAt": order_expire_at(data, now),
    }
    values = data.get(SHARED_CRATES_KEY)
    if not isinstance(values, list):
        values = []
        data[SHARED_CRATES_KEY] = values
    values.append(record)
    return record


def help_diamond_price(level, cash):
    """Diamonds for filling a crate without the goods (server-side price)."""
    row = level_row(level)
    rate = max(1, row.i("DiamondsToCoinsRate", 1) if row else 1)
    return max(1, -(-max(0, int(cash)) // rate))


def help_crate(owner_state, helper_state, index, data_id, amount, diamonds,
               now=None):
    """A visiting friend fills one shared crate of the owner's boat.

    ``LogicBoatOrder::completedHelpWithBoatOrder`` spends the helper's goods
    (or diamonds), pays the helper the crate cash/exp and completes the
    owner's crate.  Returns a status dict: ``Status`` 0 ok, 1 rejected, 3
    already completed.
    """
    now = int(time.time()) if now is None else int(now)
    data = owner_state.home.data
    entry = boat(data)
    if entry is None or not at_dock(entry):
        return {"Status": 1}
    try:
        index = int(index)
        data_id = int(data_id)
        amount = int(amount)
    except (TypeError, ValueError):
        return {"Status": 1}
    array = crates(entry)
    if not 0 <= index < len(array):
        return {"Status": 1}
    crate = array[index]
    if crate.get("completed"):
        return {"Status": 3}
    record = shared_crate(data, index)
    if record is None or record.get("CompletedBy"):
        return {"Status": 1}
    try:
        good = int(crate.get("data_global_id") or 0)
        needed = int(crate.get("amount") or 0)
    except (TypeError, ValueError):
        return {"Status": 1}
    if good != data_id or needed != amount or needed <= 0:
        return {"Status": 1}

    cash, exp = crate_reward(crate)
    level = int(getattr(helper_state.account, "exp_level", 1) or 1)
    price = help_diamond_price(level, cash) if diamonds else -1
    from Logic.Commands.LogicCommand import LogicCommand
    command = LogicCommand()
    if diamonds:
        if not command.spend_diamonds(helper_state, price):
            return {"Status": 1}
    else:
        inventory = helper_state.home.inventory
        if not inventory.has(good, needed):
            return {"Status": 1}
        inventory.take(good, needed)
    if cash:
        command.earn_cash(helper_state, cash)
    if exp:
        command.earn_exp(helper_state, exp)
    crate["completed"] = True
    record["CompletedBy"] = [int(helper_state.account.high_id),
                            int(helper_state.account.low_id)]
    if not record.get("ExpireAt"):
        record["ExpireAt"] = order_expire_at(data, now)
    owner_state.save()
    return {
        "Status": 0,
        "Cash": cash,
        "Exp": exp,
        "DiamondPrice": price,
        "Data": good,
        "Amount": needed,
    }


def _set_phase(data, boat_entry, state, end_at, total_ticks, now):
    """Write one client state with a ``StateTimer`` matching ``end_at``."""
    boat_entry["State"] = int(state)
    remaining_ticks = max(0, int(end_at) - int(now)) * TICKS_PER_SECOND
    boat_entry["StateTimer"] = max(
        0, min(int(total_ticks), int(total_ticks) - remaining_ticks))
    data[PHASE_END_KEY] = int(end_at)
    return boat_entry


def _arrive(data, boat_entry, level, now, at=None):
    """Dock the boat at ``at`` (default now) with a fresh stay window."""
    if not crates(boat_entry):
        generate_order(boat_entry, level)
    at = int(now) if at is None else int(at)
    boat_entry["State"] = STATE_AT_DOCK
    boat_entry["StayTime"] = _stay_ticks(level)
    boat_entry["Eta"] = _eta_ticks(level)
    boat_entry["SpeededUp"] = False
    boat_entry["create_order_next_tick"] = False
    end = at + _seconds(boat_entry["StayTime"])
    _set_phase(data, boat_entry, STATE_AT_DOCK, end,
               boat_entry["StayTime"], now)
    return boat_entry


def _depart(data, boat_entry, level, now, at=None):
    """Leave the dock at ``at``; the next boat's order is authored up front."""
    at = int(now) if at is None else int(at)
    _clear_shared_crates(data)
    generate_order(boat_entry, level)
    boat_entry["Eta"] = _eta_ticks(level)
    boat_entry["SpeededUp"] = False
    boat_entry["create_order_next_tick"] = False
    end = at + _seconds(ANIMATION_TICKS)
    _set_phase(data, boat_entry, STATE_LEAVING, end, ANIMATION_TICKS, now)
    return boat_entry


def _wait(data, boat_entry, level, now, at=None):
    """Wait ``Eta`` from ``at`` for the server-authored next boat."""
    at = int(now) if at is None else int(at)
    boat_entry["Eta"] = _eta_ticks(level)
    end = at + _seconds(boat_entry["Eta"])
    _set_phase(data, boat_entry, STATE_WAITING, end, boat_entry["Eta"], now)
    return boat_entry


def pay_whole_order(state, boat_entry, level, now=None):
    """Grant ``giveWholeOrderReward`` once: bonus exp plus one voucher."""
    order = boat_entry.get("boat_order") if isinstance(boat_entry, dict) else None
    if not isinstance(order, dict) or order.get("_rewarded"):
        return 0, 0
    xp = bonus_reward_xp(boat_entry, level)
    voucher = int(boat_entry.get("VoucherRewardGlobalID") or 0)
    order["_rewarded"] = True
    boat_entry["VoucherRewardGlobalID"] = 0
    from Logic import Achievements
    from Logic.Commands.LogicCommand import LogicCommand
    command = LogicCommand()
    if xp:
        command.earn_exp(state, xp)
    if voucher:
        command.give(state, voucher, 1)
    Achievements.record(state, "BoatOrders", now=now)
    Achievements.record(state, "CompleteConsecutiveBoatOrders", now=now)
    state.account_stat("boat_orders_completed", 1)
    return xp, voucher


def _finish_stay(state, boat_entry, level, now):
    """``LogicBoat::timeAtDockFinished``: reward a fully loaded boat."""
    if all_completed_locked(boat_entry):
        pay_whole_order(state, boat_entry, level, now)


def all_completed_locked(boat_entry):
    array = crates(boat_entry)
    return bool(array) and all(bool(crate.get("completed")) for crate in array)


def _migrate(data, boat_entry, level, now):
    """Give a save written before this state machine a usable deadline."""
    data.pop(LEGACY_NEXT_AT_KEY, None)
    state = int(boat_entry.get("State") or 0)
    row = level_row(level)
    min_stay = (row.i("MinBoatStayTimeMinutes", 1) if row else 1) \
        * STAY_TICKS_PER_MINUTE
    stay = int(boat_entry.get("StayTime") or 0)
    if int(data.get(PHASE_END_KEY) or 0) > 0 and stay >= min_stay:
        return False
    if state == STATE_AT_DOCK and crates(boat_entry):
        # Keep the cargo the player was already filling, restart its window;
        # a pre-rework order has no ``total_value`` and is re-authored.
        order = boat_entry.get("boat_order") or {}
        if not order.get("total_value"):
            generate_order(boat_entry, level)
        _arrive(data, boat_entry, level, now, now)
    elif state in (STATE_LEAVING, STATE_WAITING):
        _wait(data, boat_entry, level, now, now)
    else:
        _arrive(data, boat_entry, level, now, now)
    return True


def sync(state, now=None):
    """Advance the boat to the state the clock says and author its cargo.

    Called from ``Logic.HomeTimers.sync`` on every home load / timer update, so
    an offline farm catches up through all of its may-have-left-and-returned
    cycles without the client inventing the order itself.
    """
    now = int(time.time()) if now is None else int(now)
    data = state.home.data
    level = int(getattr(state.account, "exp_level", 1) or 1)
    dock_entry = _object(data, DOCK_ID)
    if dock_entry is None:
        x, y = DOCK_POSITION
        dock_entry = {"ID": DOCK_ID, "X": x, "Y": y}
        data.setdefault("Objects", []).append(dock_entry)
    if not unlocked(level):
        # The dock stays, but the boat only exists once the Boat feature
        # unlocks (level 19 in 1.5.42).
        remove_boat(data)
        return None

    boat_entry = boat(data)
    if boat_entry is None:
        x = dock_entry.get("X", DOCK_POSITION[0])
        y = dock_entry.get("Y", DOCK_POSITION[1])
        boat_entry = {"ID": BOAT_ID, "X": x, "Y": y}
        data["Objects"].append(boat_entry)
        generate_order(boat_entry, level)
        _arrive(data, boat_entry, level, now, now)
        return boat_entry
    if not isinstance(boat_entry.get("boat_order"), dict):
        boat_entry["boat_order"] = {"crate_array": []}
    if _migrate(data, boat_entry, level, now):
        return boat_entry
    if not crates(boat_entry):
        generate_order(boat_entry, level)
    prune_shared_crates(data, now)

    # One iteration per elapsed phase.  A long offline gap can cross several
    # boats; four are enough to settle on a docked boat, then just dock now.
    for _ in range(4):
        current = int(boat_entry.get("State") or STATE_INIT)
        end = int(data.get(PHASE_END_KEY) or 0)
        if current == STATE_AT_DOCK:
            if now < end:
                _set_phase(data, boat_entry, STATE_AT_DOCK, end,
                           boat_entry.get("StayTime", 0), now)
                return boat_entry
            _finish_stay(state, boat_entry, level, now)
            _depart(data, boat_entry, level, now, end)
        elif current == STATE_LEAVING:
            if now < end:
                _set_phase(data, boat_entry, STATE_LEAVING, end,
                           ANIMATION_TICKS, now)
                return boat_entry
            _wait(data, boat_entry, level, now, end)
        elif current == STATE_WAITING:
            if now < end:
                _set_phase(data, boat_entry, STATE_WAITING, end,
                           boat_entry.get("Eta", 0), now)
                return boat_entry
            _arrive(data, boat_entry, level, now, end)
        else:
            # 2/3/6/7 are animations, a client-built order, or an empty save.
            _arrive(data, boat_entry, level, now, now)
            return boat_entry
    _arrive(data, boat_entry, level, now, now)
    return boat_entry


def complete_crate(data, index):
    """Mark one crate complete; the command has already spent the goods."""
    entry = boat(data)
    if entry is None or not at_dock(entry):
        return None
    try:
        index = int(index)
    except (TypeError, ValueError):
        return None
    array = crates(entry)
    if not 0 <= index < len(array):
        return None
    crate = array[index]
    if crate.get("completed"):
        return None
    crate["completed"] = True
    return crate


def complete_order(state, now=None):
    """Finish a fully loaded boat: pay the bonus, then send it away."""
    now = int(time.time()) if now is None else int(now)
    level = int(getattr(state.account, "exp_level", 1) or 1)
    data = state.home.data
    entry = boat(data)
    if entry is None or not at_dock(entry) or not all_completed_locked(entry):
        return None
    reward = pay_whole_order(state, entry, level, now)
    _depart(data, entry, level, now, now)
    return reward


def discard(state, now=None):
    """Send the boat away without finishing the order."""
    now = int(time.time()) if now is None else int(now)
    level = int(getattr(state.account, "exp_level", 1) or 1)
    data = state.home.data
    entry = boat(data)
    if entry is None or not at_dock(entry) or all_completed_locked(entry):
        return None
    _depart(data, entry, level, now, now)
    return entry


def speed_up_price(level):
    """``LogicBoat::getSpeedUpPrice``: the level's flat ``OrderSpeedUpPrice``."""
    row = level_row(level)
    return max(1, row.i("OrderSpeedUpPrice", 1) if row else 1)


def speed_up(state, now=None):
    """``LogicBoat::speedUp``: skip the ETA and dock the next boat now.

    The client only allows this when the boat is not at the dock and has not
    already been speeded up; the caller checks that before charging.
    """
    now = int(time.time()) if now is None else int(now)
    level = int(getattr(state.account, "exp_level", 1) or 1)
    data = state.home.data
    entry = boat(data)
    if entry is None or at_dock(entry) or not unlocked(level):
        return None
    return _arrive(data, entry, level, now, now)


def remove_boat(data):
    entry = boat(data)
    if entry is None:
        return None
    with contextlib.suppress(ValueError):
        data["Objects"].remove(entry)
    data.pop(PHASE_END_KEY, None)
    _clear_shared_crates(data)
    data.pop(LEGACY_NEXT_AT_KEY, None)
    return entry
