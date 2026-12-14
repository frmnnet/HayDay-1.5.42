from Packets.MessageIds import message_id
from Utils.Writer import Writer


class NotifyVisitorsOnWholeBoatOrderCompleteMessage(Writer):
    """The visited farm finished its whole boat order (id 20113, no fields)."""

    def __init__(self, device):
        super().__init__(device)
        self.device = device
        self.id = message_id("NotifyVisitorsOnWholeBoatOrderCompleteMessage")

    def encode(self):
        pass
