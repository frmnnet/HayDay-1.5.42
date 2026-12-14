from Logic import Achievements, Boat
from Logic.Commands.LogicCommand import LogicCommand
from Logic.Device import Device
from Packets.Messages.Server.NotifyOnBoatHelpRequestedMessage import (
    NotifyOnBoatHelpRequestedMessage,
)
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicAskHelpForBoatOrderCommand(LogicCommand):
    """Share one docked crate with friends (f0 = crate index).

    ``LogicAskHelpForBoatOrderCommand::execute`` adds a shared-crate row to the
    owner avatar (``CompletedBy`` still null, expiry = the boat order's), so
    visitors see the help button.  Online visitors of this farm are notified
    immediately with ``NotifyOnBoatHelpRequestedMessage``; their avatar copy
    also carries the shared crate on the next home load.
    """

    NAME = "LogicAskHelpForBoatOrderCommand"
    TYPE = 91
    FIELDS = ['short', 'tick']

    def execute(self, state):
        index = self.arg(0, 0)
        record = Boat.ask_help(state, index, self.now)
        if record is None:
            logger.info(f"[CMD] boat help {index}: no shareable crate")
            state.save()
            return False
        entry = Boat.boat(state.home.data)
        crate = Boat.crates(entry)[int(index)] if entry is not None else {}
        try:
            data_id = int(crate.get("data_global_id") or 0)
            amount = int(crate.get("amount") or 0)
        except (TypeError, ValueError):
            data_id, amount = 0, 0
        Achievements.record(state, "SocialBoat")
        owner = (int(state.account.high_id), int(state.account.low_id))
        for device in Device.online_visitors_of(*owner):
            NotifyOnBoatHelpRequestedMessage(
                device, owner, index, data_id, amount).Send()
        logger.info(f"[CMD] boat help requested for crate {index}")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
