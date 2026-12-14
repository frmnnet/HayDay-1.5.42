from Utils.Reader import Reader
from Logic.Commands.LogicCommand import LogicCommand
from Logic import Achievements, HomeBuildings


class LogicCollectCompletedBuildingExpCommand(LogicCommand):
    """Handler for LogicCollectCompletedBuildingExpCommand."""

    NAME = "LogicCollectCompletedBuildingExpCommand"
    TYPE = 17
    FIELDS = ['int', 'tick']

    def execute(self, state):
        target = self.arg(0, 0)
        data = state.home.data

        # The client also sends this id right after LogicInstantCompleteBuildingCommand
        # has already converted the site, so look for a finished object first.
        completed = HomeBuildings.completed_from(data, target)
        if completed is not None:
            exp = int(completed.pop("_CollectExp", 0) or 0)
            if exp > 0:
                self.earn_exp(state, exp)
            Achievements.record(state, "BuildBuildings")
            state.save()
            return True

        target_data = HomeBuildings.complete(data, target, self.now)
        if target_data is not None:
            row = self.data_row(target_data)
            exp = row.i("ExpToBuild", 0) if row is not None else 0
            if exp > 0:
                self.earn_exp(state, exp)
            Achievements.record(state, "BuildBuildings")
            state.save()
            return True

        # Already handled earlier in this turn, or the object is gone.  Acknowledge
        # instead of falling through to LogicCommand's "not implemented" log.
        state.save()
        return True
    def decode(self):
        """Parse the real binary payload layout (see command_formats.json)."""
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
