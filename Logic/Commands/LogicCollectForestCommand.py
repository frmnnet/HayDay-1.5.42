from Logic import Forests, HomeObjects
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicCollectForestCommand(LogicCommand):
    """Handler for LogicCollectForestCommand."""

    NAME = "LogicCollectForestCommand"
    TYPE = 20
    ACTION = "forest_collect"
    FIELDS = ['int', 'tick']

    def execute(self, state):
        data = state.home.data
        entry = Forests.entry_for(data, self.f0)
        if entry is None:
            state.save()
            return False
        records = data.get(Forests.KEY)
        records = records if isinstance(records, dict) else {}
        record = records.get(str(self.f0))
        record = record if isinstance(record, dict) else {}
        if int(record.get("Ready") or 0) > self.now:
            state.save()
            return False
        # The exp belongs to the cleared obstacle's data row, not to a record
        # whose runtime-id key may have moved to another tree after a reload.
        exp = 0
        if entry.get("DestructionStarted") or record:
            row = Forests.data_row(entry)
            exp = row.i("ExpClear", 0) if row is not None else 0
        HomeObjects.remove(data, self.f0)
        records.pop(str(self.f0), None)
        if exp:
            self.earn_exp(state, exp)
        logger.info(f"[CMD] collect forest {self.f0} (+{exp} exp)")
        state.save()
        return True
    def decode(self):
        """Parse the real binary payload layout (see command_formats.json)."""
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
