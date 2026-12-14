from Logic import Boat
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicSpeedUpBoatCommand(LogicCommand):
    """Skip the boat's ETA with diamonds (no payload fields).

    ``LogicSpeedUpBoatCommand::canExecute`` allows the speed-up whenever the
    boat is not at the dock and is not already speeded up, and
    ``LogicBoat::getSpeedUpPrice`` is the level's flat ``OrderSpeedUpPrice``.
    """

    NAME = "LogicSpeedUpBoatCommand"
    TYPE = 58
    FIELDS = ['tick']

    def execute(self, state):
        level = int(getattr(state.account, "exp_level", 1) or 1)
        entry = Boat.boat(state.home.data)
        if entry is None or Boat.at_dock(entry):
            logger.info("[CMD] speed up boat: no boat on the way")
            state.save()
            return False
        cost = Boat.speed_up_price(level)
        if not self.spend_diamonds(state, cost):
            state.save()
            return False
        Boat.speed_up(state, self.now)
        state.request_home_sync()
        logger.info(f"[CMD] speed up boat for {cost} diamonds")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
