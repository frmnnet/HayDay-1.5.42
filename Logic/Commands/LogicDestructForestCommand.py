from Logic import Forests
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicDestructForestCommand(LogicCommand):
    """Handler for LogicDestructForestCommand."""

    NAME = "LogicDestructForestCommand"
    TYPE = 18
    ACTION = "forest_destroy"
    FIELDS = ['int', 'tick']

    def execute(self, state):
        entry = Forests.entry_for(state.home.data, self.f0)
        row = Forests.data_row(entry)
        if entry is None or row is None or entry.get("DestructionStarted"):
            state.save()
            return False
        tool = self.item(row.s("Tool"))
        if tool is None or not self.take(state, tool.global_id, 1):
            state.save()
            return False
        # The client finishes its own destruction timer the moment the tool is
        # used (LogicForest::startDestruction + timer reset in
        # LogicDestructForestCommand::execute), so the obstacle is pending-click
        # immediately and the collect can arrive seconds later.  Persisting a
        # running timer made the server reject that legitimate collect and the
        # cleared obstacle came back on the next home load.
        Forests.begin(state.home.data, self.f0, row, instant=True, now=self.now)
        logger.info("[CMD] destruct forest {} with {}".format(
            self.f0, row.s("Tool")))
        state.save()
        return True
    def decode(self):
        """Parse the real binary payload layout (see command_formats.json)."""
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
