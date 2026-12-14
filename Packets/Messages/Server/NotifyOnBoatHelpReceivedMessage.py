from Packets.MessageIds import message_id
from Utils.Writer import Writer


class NotifyOnBoatHelpReceivedMessage(Writer):
    """The owner's boat crate was filled by a friend (id 20112).

    Wire layout (``NotifyOnBoatHelpReceivedMessage::decode``)::

        long    helper home id
        int32   crate index
    """

    def __init__(self, device, helper=None, crate_index=0):
        super().__init__(device)
        self.device = device
        self.id = message_id("NotifyOnBoatHelpReceivedMessage")
        self.helper = helper
        self.crate_index = int(crate_index)

    def encode(self):
        if self.helper:
            self.writeLong(int(self.helper[0]), int(self.helper[1]))
        else:
            self.writeLong(0, 0)
        self.writeInt(self.crate_index)
