from Logic import Achievements, Boat
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicCompleteBoatCrateCommand(LogicCommand):
    """Fill one boat crate (f0 = crate index).

    ``LogicCompleteBoatCrateCommand::execute`` validates the crate, calls
    ``LogicBoat::completeOrder(index)``, spends the requested good and adds
    the crate prize (``amount * OrderPrice`` cash, ``amount * OrderExp`` exp).
    """

    NAME = "LogicCompleteBoatCrateCommand"
    TYPE = 56
    FIELDS = ['byte', 'bool', 'tick']

    def execute(self, state):
        index = self.arg(0, 0)
        entry = Boat.boat(state.home.data)
        if entry is None or not Boat.at_dock(entry):
            logger.info(f"[CMD] boat crate {index}: no boat at the dock")
            state.save()
            return False
        array = Boat.crates(entry)
        if not 0 <= index < len(array):
            logger.info(f"[CMD] boat crate {index}: out of range")
            state.save()
            return False
        crate = array[index]
        if crate.get("completed"):
            logger.info(f"[CMD] boat crate {index}: already completed")
            state.save()
            return False
        try:
            good = int(crate.get("data_global_id") or 0)
            amount = int(crate.get("amount") or 0)
        except (TypeError, ValueError):
            state.save()
            return False
        inventory = state.home.inventory
        if amount <= 0 or not inventory.has(good, amount):
            logger.info(
                f"[CMD] boat crate {index} rejected: have "
                f"{inventory.amount(good)}/{amount} of {good}")
            state.save()
            return False
        cash, exp = Boat.crate_reward(crate)
        inventory.take(good, amount)
        if cash:
            self.earn_cash(state, cash)
        if exp:
            self.earn_exp(state, exp)
        Boat.complete_crate(state.home.data, index)
        Achievements.record(state, "BoatCrates")
        if cash:
            Achievements.record(state, "EarnCoinsFromBoat", cash)
        logger.info(
            f"[CMD] boat crate {index} -> {good}x{amount} -> cash {cash}, exp {exp}")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
