from Logic import People
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicDiscardPeopleOrderCommand(LogicCommand):
    """Send a visitor away without completing the order (f0 = object id)."""

    NAME = "LogicDiscardPeopleOrderCommand"
    TYPE = 43
    FIELDS = ['int', 'tick']

    def execute(self, state):
        object_id = self.arg(0, 0)
        person = People.person_by_id(state.home.data, object_id)
        if person is None:
            logger.info(f"[CMD] discard people order {object_id}: no visitor")
            state.save()
            return False
        People.remove(state.home.data, person)
        logger.info(f"[CMD] discarded people order {object_id}")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
