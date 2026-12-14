import time

from Logic import Achievements, TruckOrders
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicCompleteOrderCommand(LogicCommand):
    """Complete the truck order in one board slot (f0 = slot, f1 = day).
    ``LogicCompleteOrderCommand::createAndDecode`` reads a byte (the index
    returned by ``LogicOrder::getIndex``) and then an int
    (``LogicGameMode::getCurrentDayIndex``); ``execute`` looks the order up
    with the byte.  Reading the int as the slot made every delivery target
    slot 0, so the request/payout came from a different order than the one
    the client showed.

    The order itself (requested goods, cash, exp) lives in the order board
    that ``LogicOrderTable::load`` reads from the home JSON, so the server is
    the authority: the command only carries the slot.  The payout is the
    stored ``Cash``/``Exp`` -- ``LogicOrder::countCashAndExp`` over the stored
    goods -- and never a value guessed from the level window.

    The client deducts the goods from its own inventory before sending, pays
    out only when the truck comes back (``LogicCollectCarCommand``), and
    auto-collects an unclaimed previous reward first; all three are mirrored
    here.
    """

    NAME = "LogicCompleteOrderCommand"
    TYPE = 28
    FIELDS = ['byte', 'int', 'tick']

    def execute(self, state):
        slot = self.arg(0, 0)
        level = int(getattr(state.account, "exp_level", 1) or 1)
        if not TruckOrders.unlocked(level):
            state.save()
            return False
        order = TruckOrders.order_at(state.home.data, slot, level)
        # ``LogicOrderTable::innerUpdate`` authors the replacement order on the
        # client when a discarded slot's timer ends, so the player can deliver
        # an order this server has not seen yet.  Adopt it instead of rejecting
        # goods the client has already handed over (and deduct nothing: the
        # server does not know what that order asked for).
        if order is None:
            order = TruckOrders.generate_order(
                state.home.data, slot, level, now=self.now)
            if order is None or not TruckOrders.goods_of(order):
                logger.info(
                    f"[CMD] complete order {slot}: no truck order in that slot")
                state.save()
                return False
        # No cooldown gate here: the client only checks ``couldComplete`` (the
        # barn) on a slot that holds an order, so a server-only timer rejected
        # deliveries the player could see and had paid for.
        goods = TruckOrders.goods_of(order)
        inventory = state.home.inventory
        # Only an order the client was shown (``mark_synced``) is the one it
        # pays goods for; every other slot order is either client-authored or
        # generated after the last home packet.
        deduct = bool(order.get("_Synced"))
        if deduct:
            missing = [
                (good, need, inventory.amount(good))
                for good, need in goods
                if inventory.amount(good) < need
            ]
            if missing:
                # The barn cannot back this order, so it is not the one the
                # client showed (it checks its own barn before sending).
                logger.info(
                    f"[CMD] complete order {slot}: barn lacks {missing}, "
                    "treating it as the client-authored order")
                deduct = False

        # The client collects the previous truck reward before the new order
        # leaves (`LogicCompleteOrderCommand::execute` -> giveAvatarReward).
        previous = TruckOrders.take_pending_reward(state.home.data)
        if previous is not None:
            TruckOrders.grant_reward(self, state, previous)
            logger.info(
                "[CMD] auto-collected previous car reward for order {}".format(
                    previous.get("order")))

        if deduct:
            for good, need in goods:
                inventory.take(good, need)
        cash, exp = TruckOrders.reward_of(order)
        TruckOrders.complete(
            state.home.data, slot, cash, exp,
            voucher=int(order.get("Voucher") or 0),
            now=self.now, level=level)
        Achievements.record(state, "CarOrders", now=self.now)
        Achievements.record(state, "TurboCarOrders", now=self.now)
        state.account_stat("truck_orders_completed", 1)
        day = time.strftime("%Y%m%d")
        state.account_stat("truck_orders_" + day, 1)
        goods_text = " ".join(f"{g}x{n}" for g, n in goods)
        logger.info(
            f"[CMD] complete order {slot} -> {goods_text} -> "
            f"pending cash {cash}, exp {exp}")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
