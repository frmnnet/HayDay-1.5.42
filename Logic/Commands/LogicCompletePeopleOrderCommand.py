from Logic import Achievements, People
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicCompletePeopleOrderCommand(LogicCommand):
    """Complete a visitor order (f0 = the visitor's game object id).

    The client spawns and walks visitors itself (``LogicPeopleSpawner``), so
    the server usually has no order for the id: it pays the level's
    ``GuestOrderValue``.  A visitor object authored by an older build still
    carries ``GoodGlobalId``/``GoodAmount`` and is paid with
    ``LogicPeople::calculateRewards`` after the crop is spent.
    """

    NAME = "LogicCompletePeopleOrderCommand"
    TYPE = 40
    FIELDS = ['int', 'tick']

    def execute(self, state):
        object_id = self.arg(0, 0)
        level = int(getattr(state.account, "exp_level", 1) or 1)
        if not People.unlocked(level):
            state.save()
            return False
        person = People.person_by_id(state.home.data, object_id)
        if person is None:
            cash, exp = People.guest_reward(level)
            self.earn_cash(state, cash)
            self.earn_exp(state, exp)
            Achievements.record(state, "PeopleOrders")
            logger.info(
                f"[CMD] people order {object_id} -> guest reward "
                f"cash {cash}, exp {exp}")
            state.save()
            return True
        good, amount = People.order_of(person)
        if good <= 0 or amount <= 0:
            logger.info(f"[CMD] people order {object_id}: visitor has no order")
            state.save()
            return False
        inventory = state.home.inventory
        if not inventory.has(good, amount):
            logger.info(
                f"[CMD] people order {object_id} rejected: have "
                f"{inventory.amount(good)}/{amount} of {good}")
            state.save()
            return False
        cash, exp = People.reward_of(good, amount)
        inventory.take(good, amount)
        if cash:
            self.earn_cash(state, cash)
        if exp:
            self.earn_exp(state, exp)
        People.remove(state.home.data, person)
        Achievements.record(state, "PeopleOrders")
        logger.info(
            f"[CMD] people order {object_id} -> {good}x{amount} -> "
            f"cash {cash}, exp {exp}")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
