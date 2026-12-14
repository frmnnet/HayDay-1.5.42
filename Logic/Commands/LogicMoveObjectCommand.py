from Logic import HomeAnimals, HomeObjects
from Logic.Commands.LogicCommand import LogicCommand
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicMoveObjectCommand(LogicCommand):
    """Move an object (f0=object id, f1/f2=delta in 1/512 tile units, tick).

    ``LogicMoveObjectCommand::execute`` calls
    ``moveTo(accurateX + f1, accurateY + f2)`` and the game then divides by
    512 to get a tile.  Storing the raw values produced bogus positions like
    ``[3, 4227858452]`` in the saved farm.
    """

    NAME = "LogicMoveObjectCommand"
    TYPE = 3
    FIELDS = ['int', 'int', 'int', 'tick']

    def execute(self, state):
        obj = self.arg(0, 0)
        entry = HomeObjects.move(state.home.data, obj, self.arg(1, 0),
                                 self.arg(2, 0))
        if entry is None:
            logger.info(f"[CMD] move object {obj}: no such runtime object")
            return False
        if HomeObjects.object_type(entry) == HomeAnimals.HABITAT_TYPE:
            # A fenced pasture keeps its animals on the farm grid.
            HomeAnimals.move_with_habitat(
                state.home.data, entry, self.arg(1, 0), self.arg(2, 0))
        logger.info(
            f"[CMD] move object runtime={obj} "
            f"delta=({self.arg(1, 0)},{self.arg(2, 0)}) "
            f"accurate=({entry.get('_AccurateX')},{entry.get('_AccurateY')}) "
            f"tile=({entry.get('X')},{entry.get('Y')})")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
