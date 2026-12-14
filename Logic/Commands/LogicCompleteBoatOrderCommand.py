from Logic import Boat
from Logic.Commands.LogicCommand import LogicCommand
from Logic.Device import Device
from Packets.Messages.Server.NotifyVisitorsOnWholeBoatOrderCompleteMessage import (
    NotifyVisitorsOnWholeBoatOrderCompleteMessage,
)
from Utils.Logging import logger
from Utils.Reader import Reader


class LogicCompleteBoatOrderCommand(LogicCommand):
    """Finish a fully loaded boat (no payload fields).

    ``LogicBoat::completeWholeOrder`` switches the boat to "leaving" and pays
    the whole-order reward: ``LogicBoat::getBonusRewardXp`` bonus exp plus the
    order's voucher.  The per-crate prizes were paid when each crate was
    filled, so only the bonus is granted here.
    """

    NAME = "LogicCompleteBoatOrderCommand"
    TYPE = 55
    FIELDS = ['tick']

    def execute(self, state):
        result = Boat.complete_order(state, self.now)
        if result is None:
            logger.info("[CMD] complete boat order: no finished boat at the dock")
            state.save()
            return False
        xp, voucher = result
        owner = (int(state.account.high_id), int(state.account.low_id))
        for device in Device.online_visitors_of(*owner):
            NotifyVisitorsOnWholeBoatOrderCompleteMessage(device).Send()
        state.request_home_sync()
        logger.info(
            f"[CMD] complete boat order -> bonus exp {xp}, voucher {voucher}")
        state.save()
        return True

    def decode(self):
        if self.payload:
            self.decode_fields(Reader(self.payload), self.FIELDS)
