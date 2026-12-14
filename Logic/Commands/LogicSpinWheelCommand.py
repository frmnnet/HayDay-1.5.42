from Logic import Wheel
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicSpinWheelCommand(LogicCommand):
    """Store the client's wheel result until ``SpinWheelEnded``."""

    NAME = "LogicSpinWheelCommand"
    TYPE = 79
    FIELDS = ['int', 'int', 'int', 'int', 'int', 'tick']

    def execute(self, state):
        level = state.account.exp_level
        entry = Wheel.ensure(state.home.data, level)
        prize_type = self.arg(1, 0)
        data_id = self.arg(2, 0)
        count = self.arg(3, 0)
        if entry is not None:
            Wheel.ensure_day(entry, level, self.now)
        if entry is None or not Wheel.prepare_spin(
                entry, self.arg(0, 0), prize_type, data_id, count,
                self.arg(4, 0)):
            logger.info(
                f"[CMD] wheel spin rejected: type={prize_type} "
                f"data={data_id} count={count}")
            state.save()
            return False
        logger.info(
            f"[CMD] wheel pending: type={prize_type} data={data_id} "
            f"count={count}")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
