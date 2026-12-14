from Packets.MessageIds import message_id
from Utils.Writer import Writer


class TargetHomeListMessage(Writer):
    """Homes the client may jump to (id 24105).

    ``TargetHomeListMessage::decode`` reads ``int32`` count then ``count``
    ``LogicLong`` home ids.
    """

    def __init__(self, device, homes=None):
        super().__init__(device)
        self.device = device
        self.id = message_id("TargetHomeListMessage")
        self.homes = list(homes or [])

    def encode(self):
        self.writeInt(len(self.homes))
        for high, low in self.homes:
            self.writeLong(int(high), int(low))
