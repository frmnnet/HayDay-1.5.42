from Logic import Achievements, Boat
from Logic.Commands.LogicCommand import LogicCommand
from Logic.Device import Device
from Packets.Messages.Server.NotifyVisitorsOnWholeBoatOrderCompleteMessage import (
    NotifyVisitorsOnWholeBoatOrderCompleteMessage,
)
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicDiscardBoatOrderCommand(LogicCommand):
    """Send the boat away without finishing the order (no payload fields)."""

    NAME = "LogicDiscardBoatOrderCommand"
    TYPE = 57
    FIELDS = ['tick']

    def execute(self, state):
        if Boat.discard(state, self.now) is None:
            logger.info("[CMD] discard boat order: no boat at the dock")
            state.save()
            return False
        Achievements.set_progress(state, "CompleteConsecutiveBoatOrders", 0)
        owner = (int(state.account.high_id), int(state.account.low_id))
        for device in Device.online_visitors_of(*owner):
            NotifyVisitorsOnWholeBoatOrderCompleteMessage(device).Send()
        state.request_home_sync()
        logger.info("[CMD] discard boat order -> boat leaving")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
