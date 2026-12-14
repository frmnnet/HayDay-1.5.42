"""Truck order lifecycle and event journal."""
import contextlib
import random
import time

from Logic.GameData import TABLE_IDS
from Logic.GameTime import seconds_to_ticks

MAX_EVENTS = 100
ORDER_TABLE_ID = TABLE_IDS["order_tables"] * 100000
CAR_ID = TABLE_IDS["cars"] * 100000
ORDER_SLOTS = 9
ORDER_TABLE_POSITION = (14, 19)
CAR_POSITION = (17, 21)

# The truck and its order board arrive with the level-4 tutorials
# (tutorials.csv "Step32: Car Arrives", MinExpLevel10 = 40).  Younger farms
# must not get the objects at all: the client would show a truck with no
# tutorial and hand out orders the player cannot fulfil yet.
TRUCK_UNLOCK_LEVEL = 4


def unlocked(level):
    return int(level or 1) >= TRUCK_UNLOCK_LEVEL


def _orders(data):
    orders = data.setdefault("Orders", {})
    if not isinstance(orders, dict):
        orders = {}
        data["Orders"] = orders
    return orders


def _events(data):
    events = data.setdefault("TruckEvents", [])
    if not isinstance(events, list):
        events = []
        data["TruckEvents"] = events
    return events


def _find_object(data, data_id):
    for entry in data.setdefault("Objects", []):
        if not isinstance(entry, dict):
            continue
        try:
            object_id = entry.get("ID")
            if object_id is not None and int(object_id) == int(data_id):
                return entry
        except (TypeError, ValueError):
            continue
    return None


def ensure_client_objects(data, level=None):
    """Ensure the order board and truck exist in the serialized home.

    Both are level ``SpecialObjects``.  A home received without their dynamic
    state makes the client rebuild them from defaults, which is why completed
    orders and the returning truck disappeared after Visit Other Home.

    Pass the account level on every path that can create them.  Below level
    ``TRUCK_UNLOCK_LEVEL`` the objects are removed instead, so an existing
    low-level farm that already has a truck does not keep it.
    """
    objects = data.setdefault("Objects", [])
    table = _find_object(data, ORDER_TABLE_ID)
    car = _find_object(data, CAR_ID)
    if level is not None and not unlocked(level):
        for entry in (table, car):
            if entry is not None:
                with contextlib.suppress(ValueError):
                    objects.remove(entry)
        return None, None

    if table is None:
        x, y = ORDER_TABLE_POSITION
        table = {"ID": ORDER_TABLE_ID, "X": x, "Y": y, "Orders": []}
        objects.append(table)
    elif not isinstance(table.get("Orders"), list):
        table["Orders"] = []

    if car is None:
        x, y = CAR_POSITION
        car = {"ID": CAR_ID, "X": x, "Y": y, "State": 1}
        objects.append(car)
    return table, car


def _level_row(level):
    from Logic.GameData import GameData
    return GameData.instance().level_row(int(level or 1))


def max_order_count(level):
    """Open order slots (``exp_levels.csv`` ``MaxOrderCount``)."""
    row = _level_row(level)
    return max(1, min(ORDER_SLOTS, row.i("MaxOrderCount", 1) if row else 1))


def cooldown_seconds(level):
    row = _level_row(level)
    return max(1, (row.i("OrderCancelTimeMin", 2) if row else 2) * 60)


def speed_up_price(level, seconds_left):
    """Diamonds to skip the order slot's cooldown.

    ``LogicOrder::getSpeedUpPrice`` is
    ``LogicGameConfig::getInstantCompletePrice(OrderSpeedUpPrice,
    secondsLeft, OrderCancelSeconds)``: the level price scaled down by the
    share of the cooldown that has already run out, rounded up, minimum 1.
    """
    seconds_left = int(seconds_left or 0)
    if seconds_left <= 0:
        return 0
    row = _level_row(level)
    base = max(1, row.i("OrderSpeedUpPrice", 1) if row else 1)
    return max(1, -(-seconds_left * base // cooldown_seconds(level)))


_candidate_cache = {}


def order_candidates(level):
    """Goods a truck order may request at this level.

    ``LogicOrderTable::generateOrder`` walks the orderable goods tables and
    keeps rows whose ``UnlockLevel`` the player reached; the row's
    ``OrderValue``/``OrderPrice``/``OrderExp`` price the request.  Crops
    (``fields.csv``) are ordered as often as barn goods, so they are included
    even though the silo is not a warehouse table.
    """
    from Logic import Storage
    from Logic.GameData import GameData
    level = max(1, int(level or 1))
    cached = _candidate_cache.get(level)
    if cached is not None:
        return cached
    game_data = GameData.instance()
    rows = []
    tables = Storage.WAREHOUSE_RESOURCE_TABLES | {TABLE_IDS["fields"]}
    for tid in sorted(tables):
        for row in game_data.rows(tid):
            if row.i("UnlockLevel", 0) > level:
                continue
            if row.i("OrderValue", 0) <= 0:
                continue
            rows.append(row)
    _candidate_cache[level] = rows
    return rows


def _receiver_ids():
    from Logic.GameData import GameData
    return [row.global_id
            for row in GameData.instance().rows(TABLE_IDS["orders"])]


def _receiver(name):
    """``OrderReceiver`` CSV name -> order-receiver data global id."""
    if not name:
        return 0
    from Logic.GameData import GameData
    row = GameData.instance().find(TABLE_IDS["orders"], name)
    return int(row.global_id) if row is not None else 0


def _pick_randrange(rng, low, high):
    """``LogicGameObject::getRandomInt(high - low)``: ``low`` when empty."""
    return rng.randrange(low, high) if high > low else low


def _grouped_rows(tid):
    """CSV rows grouped under their ``Name`` cell (continuation rows).

    ``predefined_orders.csv`` and ``special_orders.csv`` write one requirement
    per line and leave ``Name`` empty on the follow-up lines; the client's
    ``createReferences`` merges those into a single order.  ``Row.subs`` holds
    the continuation lines as their column -> typed value dicts.
    """
    from Logic.GameData import GameData
    return [(row, [values for values in (row.values, *row.subs)
                  if values.get("Goods")])
            for row in GameData.instance().rows(tid) if row.name]


def _multiplier(level_row, rng):
    """``LogicOrderTable::generateOrder``'s ``CashExpMultiplier`` roll."""
    spread = level_row.i("CashExpMultiplier", 0) if level_row else 0
    return _pick_randrange(rng, -spread, spread) if spread >= 1 else 0


def _random_voucher(level, rng):
    """``LogicGameMode::getRandomVoucher``: weighted, unlocked, feature gated."""
    from Logic.GameData import GameData
    game_data = GameData.instance()
    feature = game_data.feature("Vouchers")
    if (feature is None or not game_data.feature_enabled("Vouchers")
            or feature.i("UnlockLevel", 0) > level):
        return 0
    rows = [row for row in game_data.rows(TABLE_IDS["vouchers"])
            if row.i("UnlockLevel", 0) <= level and row.i("Probability", 0) > 0]
    total = sum(row.i("Probability", 0) for row in rows)
    if total < 1:
        return 0
    roll = rng.randrange(total)
    for row in rows:
        roll -= row.i("Probability", 0)
        if roll < 0:
            return row.i("VoucherType", 0)
    return 0


def voucher_item(voucher_type):
    """Inventory item given for a voucher reward type (``getVoucherByType``)."""
    if not voucher_type:
        return 0
    from Logic.GameData import GameData
    for row in GameData.instance().rows(TABLE_IDS["vouchers"]):
        if row.i("VoucherType", 0) == int(voucher_type):
            return int(row.global_id)
    return 0


def _build_order(level, goods, amounts, multiplier, receiver, voucher=0):
    """Assemble one ``LogicOrder::save`` object and apply ``createdNew``."""
    datas, units = [], []
    cash = exp = 0
    for row, raw_amount in zip(goods, amounts, strict=False):
        amount = max(1, int(raw_amount))
        datas.append(int(row.global_id))
        units.append(amount)
        cash += row.i("OrderPrice", 0) * amount
        exp += row.i("OrderExp", 0) * amount
    if datas:
        # LogicOrder::createdNew: cash +mult%, exp -mult%, both at least 1.
        cash = max(1, cash * (100 + multiplier) // 100)
        exp = max(1, exp * (100 - multiplier) // 100)
    return {
        "Datas": datas,
        "Amounts": units,
        "Lvl": level,
        "New": True,
        "Receiver": int(receiver or 0),
        "Cash": cash,
        "Exp": exp,
        "BonusCash": 0,
        "BonusExp": 0,
        "Voucher": int(voucher or 0),
        "CashExpMultiplier": multiplier,
        # Server bookkeeping, never serialized (``Home.to_json`` drops the
        # keys starting with ``_``): True once this exact order has been
        # included in a home packet, i.e. the client has seen it and can pay
        # its goods.  A client-authored replacement is not synced.
        "_Synced": False,
    }


def _predefined_order(data, rng):
    """First not-yet-delivered row of ``predefined_orders.csv``.

    ``LogicOrderTable::generateOrder`` walks table 33 in order and uses every
    row once (its inventory bit list records the used ones), so a new farm gets
    the small scripted orders the tutorials walk the player through.
    """
    used = data.setdefault("PredefinedOrders", [])
    if not isinstance(used, list):
        used = data["PredefinedOrders"] = []
    from Logic.GameData import GameData
    items = GameData.instance()
    for index, (_head, entries) in enumerate(
            _grouped_rows(TABLE_IDS["predefined_orders"])):
        if index in used:
            continue
        goods, amounts = [], []
        for values in entries:
            good = items.item(values.get("Goods"))
            if good is None:
                continue
            goods.append(good)
            amounts.append(int(values.get("GoodAmounts") or 1))
        if not goods:
            continue
        used.append(index)
        receiver = next((values.get("OrderReceiver") for values in entries
                         if values.get("OrderReceiver")), "")
        return goods, amounts, _receiver(receiver)
    return None


def _special_order(level, level_row, orders, slot, rng):
    """``LogicOrderTable::generateOrder``'s special (voucher) order branch."""
    if level_row is None:
        return None
    max_special = level_row.i("SpecialOrderMaxCount", 0)
    if max_special <= 0:
        return None
    used = sum(1 for index, order in enumerate(orders)
               if index != int(slot) and isinstance(order, dict)
               and int(order.get("Voucher") or 0))
    if used >= max_special:
        return None
    if rng.randrange(100) > level_row.i("SpecialOrderProbablity", 0):
        return None
    groups = [(head, entries)
              for head, entries in _grouped_rows(TABLE_IDS["special_orders"])
              if head.i("UnlockLevel", 0) <= level
              and head.i("Probability", 0) > 0]
    total = sum(head.i("Probability", 0) for head, _entries in groups)
    if total < 1:
        return None
    roll = rng.randrange(total)
    chosen = None
    for head, entries in groups:
        roll -= head.i("Probability", 0)
        if roll < 0:
            chosen = (head, entries)
            break
    if chosen is None or not chosen[1]:
        return None
    head, entries = chosen
    from Logic.GameData import GameData
    items = GameData.instance()
    # Target value is a share of the level's OrderMaxValue; requirements are
    # drawn one at a time (repeats raise that good's amount) until it is met.
    target = (level_row.i("OrderMaxValue", 1)
              * head.i("OrderValueMultiplier", 100) // 100)
    goods, amounts, value = [], [], 0
    while entries and value < target:
        values = entries[rng.randrange(len(entries))]
        good = items.item(values.get("Goods"))
        if good is None:
            break
        if good in goods:
            amounts[goods.index(good)] += 1
        else:
            goods.append(good)
            amounts.append(1)
        value += max(1, good.i("OrderValue", 1))
    if not goods:
        return None
    receiver = next((values.get("OrderReceiver") for values in entries
                     if values.get("OrderReceiver")), "")
    return goods, amounts, _receiver(receiver), _random_voucher(level, rng)


def _normal_order(level, level_row, rng):
    """Scripted-order-free generation (the ``LABEL_26`` branch)."""
    rows = order_candidates(level)
    if not rows or level_row is None:
        return [], []
    kinds_low = max(1, level_row.i("MinGoodsInOrderDelivery", 1))
    kinds_high = max(
        kinds_low, level_row.i("MaxGoodsInOrderDelivery", kinds_low))
    target_low = max(1, level_row.i("OrderMinValue", 1))
    target_high = max(target_low, level_row.i("OrderMaxValue", target_low))
    target = _pick_randrange(rng, target_low, target_high)
    kinds = min(len(rows), _pick_randrange(rng, kinds_low, kinds_high))
    chosen = rng.sample(rows, kinds)
    # Every good gains one unit per pass, and the pass that reaches the value
    # target ends the loop (LogicOrder::generateOrder).
    per_pass = sum(max(1, row.i("OrderValue", 1)) for row in chosen)
    return chosen, [max(1, -(-target // per_pass))] * len(chosen)


def generate_order(data, slot, level, now=None, rng=random):
    """Fill one board slot with a complete order in ``LogicOrder::save`` form.

    Mirrors ``LogicOrderTable::generateOrder``: the predefined tutorial orders
    first, then the special (voucher) orders, then ``MinGoodsInOrderDelivery``
    ..``MaxGoodsInOrderDelivery`` distinct goods whose amounts grow one unit per
    pass until the ``OrderMinValue``..``OrderMaxValue`` order value is reached.
    ``Cash``/``Exp`` are ``LogicOrder::countCashAndExp`` with the level's
    ``CashExpMultiplier`` spread applied (``LogicOrder::createdNew``).  The
    client trusts these values on load, so the server owns both the request
    and the payout.
    """
    table, _car = ensure_client_objects(data, level)
    if table is None:
        return None
    level = max(1, int(level or 1))
    level_row = _level_row(level)
    orders = table["Orders"]
    while len(orders) <= int(slot):
        orders.append({})
    multiplier = _multiplier(level_row, rng)
    voucher = 0
    receivers = _receiver_ids()
    # ``generateOrder`` sets a random receiver before any scripted branch
    # overwrites it with the receiver named in the CSV row.
    receiver = rng.choice(receivers) if receivers else 0
    predefined = _predefined_order(data, rng)
    if predefined is not None:
        goods, amounts, named = predefined
        receiver = named or receiver
    else:
        special = _special_order(level, level_row, orders, slot, rng)
        if special is not None:
            goods, amounts, named, voucher = special
            receiver = named or receiver
        else:
            goods, amounts = _normal_order(level, level_row, rng)
    order = _build_order(
        level, goods, amounts, multiplier, receiver, voucher)
    orders[int(slot)] = order
    entry = record(data, slot)
    entry["Ready"] = int(time.time() if now is None else now)
    entry["New"] = True
    return order


def order_at(data, slot, level=None):
    """Client-visible order of one slot, or None when it has no goods."""
    table, _car = ensure_client_objects(data, level)
    if table is None:
        return None
    orders = table["Orders"]
    slot = int(slot)
    if not 0 <= slot < len(orders):
        return None
    order = orders[slot]
    if not isinstance(order, dict) or not order.get("Datas"):
        return None
    return order


def goods_of(order):
    """``[(good global id, amount), ...]`` requested by an order."""
    datas = order.get("Datas") or []
    amounts = order.get("Amounts") or []
    goods = []
    for raw_id, raw_amount in zip(datas, amounts, strict=False):
        try:
            gid, amount = int(raw_id), int(raw_amount)
        except (TypeError, ValueError):
            continue
        if gid > 0 and amount > 0:
            goods.append((gid, amount))
    return goods


def reward_of(order):
    return int(order.get("Cash") or 0), int(order.get("Exp") or 0)


def refresh(data, level, now=None):
    """Keep every open slot stocked with a server-generated order."""
    table, _car = ensure_client_objects(data, level)
    if table is None or not unlocked(level):
        return
    now = int(time.time()) if now is None else int(now)
    count = max_order_count(level)
    orders = table["Orders"]
    del orders[count:]
    while len(orders) < count:
        orders.append({})
    for slot in range(count):
        if order_at(data, slot, level) is not None:
            # A full order has no countdown (``LogicOrder::updateTimer`` only
            # ticks state 0); a stale Timer from an older build would make the
            # client treat the slot as waiting and author its own order.
            orders[slot].pop("Timer", None)
            continue
        ready = int(record(data, slot).get("Ready") or 0)
        if ready <= now:
            generate_order(data, slot, level, now=now)
        else:
            # A discarded slot waits for OrderCancelTimeMin.  Keep its timer
            # in step with the saved deadline so the client unlocks on time.
            orders[slot] = {
                "Timer": {
                    "StartSeconds": cooldown_seconds(level),
                    "TicksLeft": seconds_to_ticks(ready - now),
                },
            }


def mark_synced(data):
    """Flag the board orders the client is about to be shown.

    Only a slot the client has loaded (and whose goods it therefore pays when
    the player delivers) may be charged against the barn
    (``LogicOrderCommand`` deducts goods for ``_Synced`` orders only).
    """
    table, _car = ensure_client_objects(data)
    if table is None:
        return
    for order in table["Orders"]:
        if isinstance(order, dict) and order.get("Datas"):
            order["_Synced"] = True


def _set_car_reward(data, cash=0, exp=0, bonus_cash=0, bonus_exp=0,
                    item_global_id=0, level=1):
    """Write the fields consumed by ``LogicCar::load``.

    ``LogicCar::save`` persists in-memory state 2 as JSON state 3.  State 3
    is therefore the returning/reward-collectable state after a home reload.
    """
    _table, car = ensure_client_objects(data, level)
    if car is None:
        return None
    x, y = CAR_POSITION
    for key in ("Cash", "Exp", "BonusCash", "BonusExp", "ItemGlobalID"):
        car.pop(key, None)
    if int(cash):
        car["Cash"] = int(cash)
    if int(exp):
        car["Exp"] = int(exp)
    if int(bonus_cash):
        car["BonusCash"] = int(bonus_cash)
    if int(bonus_exp):
        car["BonusExp"] = int(bonus_exp)
    if int(item_global_id):
        car["ItemGlobalID"] = int(item_global_id)
    car["X"] = x
    car["Y"] = y
    car["State"] = 3
    return car


def _reset_car(data, level=1):
    _table, car = ensure_client_objects(data, level)
    if car is None:
        return None
    for key in ("Cash", "Exp", "BonusCash", "BonusExp", "ItemGlobalID"):
        car.pop(key, None)
    x, y = CAR_POSITION
    car["X"] = x
    car["Y"] = y
    car["State"] = 1
    return car


def record(data, slot):
    return _orders(data).setdefault(str(int(slot)), {})


def add_event(data, name, slot, **fields):
    events = _events(data)
    event = {
        "Event": name,
        "Order": int(slot),
        "Time": int(time.time()),
    }
    event.update(fields)
    events.append(event)
    if len(events) > MAX_EVENTS:
        del events[:-MAX_EVENTS]
    return event


def pending_reward(data):
    reward = data.get("CarReward")
    return reward if isinstance(reward, dict) else None


def take_pending_reward(data):
    reward = pending_reward(data)
    data.pop("CarReward", None)
    return reward


def grant_reward(command, state, reward):
    """Apply one collected car reward through LogicCommand helpers."""
    if not isinstance(reward, dict):
        return
    cash = int(reward.get("cash") or 0)
    exp = int(reward.get("exp") or 0)
    voucher = int(reward.get("voucher") or 0)
    if cash:
        command.earn_cash(state, cash)
    if exp:
        command.earn_exp(state, exp)
    if voucher:
        # ``LogicCar::giveAvatarReward`` grants the voucher row itself, once.
        item = voucher_item(voucher)
        if item:
            command.give(state, item, 1)


def complete(data, slot, cash, exp, voucher=0, now=None, level=1):
    now = int(time.time()) if now is None else int(now)
    slot = int(slot)
    entry = record(data, slot)
    entry.update({
        "State": "returning",
        "Completed": True,
        "Collected": False,
        "Cash": int(cash),
        "Exp": int(exp),
        "Voucher": int(voucher),
        "CompletedAt": now,
        "Ready": now,
    })
    reward = {
        "order": slot,
        "cash": int(cash),
        "exp": int(exp),
        "voucher": int(voucher),
        "ready": now,
    }
    data["CarReward"] = reward
    # ``LogicOrder::setOrderCollected`` clears the slot and lets
    # ``LogicOrderTable::innerUpdate`` author the replacement *on the client*.
    # Do not push a home snapshot to overwrite it: the client answers an
    # unsolicited ``OwnHomeDataMessage`` through ``ModeManager::setMode(home)``
    # (a ``GoHomeMessage`` round trip), which reloads the farm.  Keep the slot
    # empty here; the client authors it and the completion adopts it.
    table, _car = ensure_client_objects(data, level)
    if table is not None:
        orders = table["Orders"]
        while len(orders) <= slot:
            orders.append({})
        orders[slot] = {}
    _set_car_reward(
        data, cash=int(cash), exp=int(exp), item_global_id=int(voucher),
        level=level)
    add_event(
        data, "OrderCompleted", slot, Cash=int(cash), Exp=int(exp))
    return reward


def collect(data, slot=None, now=None, level=1):
    reward = take_pending_reward(data)
    if reward is None:
        return None
    if slot is not None and int(reward.get("order", -1)) != int(slot):
        data["CarReward"] = reward
        return None
    slot = int(reward.get("order", 0))
    entry = record(data, slot)
    entry.update({
        "State": "collected",
        "Completed": True,
        "Collected": True,
        "CollectedAt": int(time.time()) if now is None else int(now),
    })
    _reset_car(data, level)
    add_event(
        data, "CarRewarded", slot,
        Cash=int(reward.get("cash") or 0),
        Exp=int(reward.get("exp") or 0),
        Voucher=int(reward.get("voucher") or 0),
    )
    return reward


def discard(data, slot, cooldown_seconds=0, now=None, level=1):
    now = int(time.time()) if now is None else int(now)
    slot = int(slot)
    seconds = max(1, int(cooldown_seconds or 0))
    entry = record(data, slot)
    entry.update({
        "State": "discarded",
        "Discarded": True,
        "DiscardedAt": now,
        "Ready": now + seconds,
    })
    table, _car = ensure_client_objects(data, level)
    if table is not None:
        orders = table["Orders"]
        while len(orders) <= slot:
            orders.append({})
        # ``LogicOrder::setOrderCancelled`` empties the slot and starts
        # ``OrderCancelSeconds``; the client rebuilds a new order itself when
        # that timer we send here runs out, so the slot must stay empty.
        orders[slot] = {
            "Timer": {
                "StartSeconds": seconds,
                "TicksLeft": seconds_to_ticks(seconds),
            },
        }
    reward = pending_reward(data)
    if reward is not None and int(reward.get("order", -1)) == slot:
        data.pop("CarReward", None)
    add_event(data, "OrderDiscarded", slot)
    return entry


def speed_up(data, slot, now=None, level=1):
    """Finish a waiting slot's cooldown now (``LogicOrderTable::speedUp``).

    The client only sends this for a slot that holds no order: it sets the
    timer finished, then ``innerUpdate`` authors the order on the client.  So
    the slot is left empty here and the delivery is adopted later; generating
    one anyway would diverge from the client's board.
    """
    now = int(time.time()) if now is None else int(now)
    slot = int(slot)
    entry = record(data, slot)
    entry["Ready"] = now
    entry["SpeededUp"] = True
    table, _car = ensure_client_objects(data, level)
    if table is not None:
        orders = table["Orders"]
        while len(orders) <= slot:
            orders.append({})
        orders[slot] = {}
    reward = pending_reward(data)
    if reward is not None and int(reward.get("order", -1)) == slot:
        reward["ready"] = now
    add_event(data, "OrderSpeedUp", slot)
    return entry


def clear_new_flags(data, level=1):
    for entry in _orders(data).values():
        if isinstance(entry, dict):
            entry["New"] = False
    table, _car = ensure_client_objects(data, level)
    if table is None:
        return
    for entry in table.get("Orders", []):
        if isinstance(entry, dict):
            entry.pop("New", None)
    add_event(data, "OrdersViewed", -1)


def normalize(data, level=None):
    """Repair legacy reward rows and mirror them into client object state."""
    ensure_client_objects(data, level)
    if level is not None and not unlocked(level):
        # Below level 4 the truck is removed by ensure_client_objects(); do
        # not mirror an old reward back into objects that must not exist.
        return
    if (level is not None and "PredefinedOrders" not in data
            and any(order_at(data, slot, level)
                    for slot in range(max_order_count(level)))):
        # Saves written before the tutorial orders were journalled already
        # delivered theirs (the client's table-33 bit list says so); only a
        # farm that does not have a board yet still gets the scripted rows.
        data["PredefinedOrders"] = list(range(len(
            _grouped_rows(TABLE_IDS["predefined_orders"]))))
    if level is not None:
        # Every order slot must be stocked by the server: an empty slot with
        # a finished timer makes the client generate its own order, whose
        # goods the completion command cannot carry back to us.
        refresh(data, int(level or 1))
    reward = pending_reward(data)
    if reward is None:
        car = _find_object(data, CAR_ID)
        if car is not None and int(car.get("State", 1) or 1) == 3:
            _reset_car(data, level or 1)
        return
    slot = reward.get("order", 0)
    entry = _orders(data).get(str(slot))
    if isinstance(entry, dict) and entry.get("Collected"):
        data.pop("CarReward", None)
        _reset_car(data, level or 1)
        return
    _set_car_reward(
        data,
        cash=int(reward.get("cash") or 0),
        exp=int(reward.get("exp") or 0),
        item_global_id=int(reward.get("voucher") or 0),
        level=level or 1,
    )
