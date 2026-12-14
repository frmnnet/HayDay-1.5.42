from Logic import TruckOrders
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicSpeedUpOrderCommand(LogicCommand):
    """Skip the waiting time of one empty order slot (f0 = slot).

    ``LogicOrderTable::speedUp`` only accepts a slot that holds no order: it
    finishes the slot's ``OrderCancelSeconds`` timer and lets ``innerUpdate``
    author the replacement.  ``LogicOrder::getSpeedUpPrice`` charges the level
    price scaled by the cooldown still left, so the diamond cost shrinks as
    the timer runs out.
    """

    NAME = "LogicSpeedUpOrderCommand"
    TYPE = 29
    FIELDS = ['int', 'tick']

    def execute(self, state):
        slot = self.arg(0, 0)
        level = int(getattr(state.account, "exp_level", 1) or 1)
        if not TruckOrders.unlocked(level):
            state.save()
            return False
        data = state.home.data
        if TruckOrders.order_at(data, slot, level) is not None:
            logger.info(
                f"[CMD] speed up order {slot}: slot already holds an order")
            state.save()
            return False
        ready = int(TruckOrders.record(data, slot).get("Ready") or 0)
        cost = TruckOrders.speed_up_price(level, ready - self.now)
        if cost <= 0:
            logger.info(f"[CMD] speed up order {slot}: nothing to wait for")
            state.save()
            return False
        if not self.spend_diamonds(state, cost):
            state.save()
            return False
        TruckOrders.speed_up(data, slot, self.now, level=level)
        logger.info(f"[CMD] speed up order {slot} for {cost} diamonds")
        state.save()
        return True
    def decode(self):
        """Parse the real binary payload layout (see command_formats.json)."""
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
