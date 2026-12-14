from Logic import TruckOrders
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


def order_level(order, default):
    """The ``Lvl`` an order was generated with, or ``default`` when absent."""
    try:
        return max(1, int(order.get("Lvl") or default))
    except (TypeError, ValueError, AttributeError):
        return int(default or 1)


class LogicDiscardOrderCommand(LogicCommand):
    """Discard the order in one board slot (f0 = slot, no reward).

    ``LogicOrderTable::orderCancelled`` empties the slot and starts the
    ``OrderCancelSeconds`` cooldown, so only a slot that really holds an order
    can be discarded.
    """

    NAME = "LogicDiscardOrderCommand"
    TYPE = 27
    FIELDS = ['byte', 'tick']

    def execute(self, state):
        slot = self.arg(0, 0)
        level = int(getattr(state.account, "exp_level", 1) or 1)
        if not TruckOrders.unlocked(level):
            state.save()
            return False
        order = TruckOrders.order_at(state.home.data, slot, level)
        if order is None:
            logger.info(f"[CMD] discard order {slot}: slot is already empty")
            state.save()
            return False
        # ``LogicOrder::setOrderCancelled`` starts ``OrderCancelSeconds`` of the
        # order's own level (its persisted ``Lvl``), not the player's current
        # level, which matters for an order generated before a level up.
        TruckOrders.discard(
            state.home.data, slot,
            TruckOrders.cooldown_seconds(order_level(order, level)),
            self.now, level=level)
        logger.info(f"[CMD] discard order {slot}")
        state.save()
        return True
    def decode(self):
        """Parse the real binary payload layout (see command_formats.json)."""
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
