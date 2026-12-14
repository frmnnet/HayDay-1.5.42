from Logic import Wheel
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Reader import Reader


class LogicSpinWheelOpenedCommand(LogicCommand):
    """The wheel panel opened: refresh the daily state and open it."""

    NAME = "LogicSpinWheelOpenedCommand"
    TYPE = 83
    FIELDS = ['int', 'tick']

    def execute(self, state):
        level = state.account.exp_level
        entry = Wheel.ensure(state.home.data, level)
        if entry is None:
            state.save()
            return False
        Wheel.ensure_day(entry, level, self.now)
        Wheel.open_wheel(entry)
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
