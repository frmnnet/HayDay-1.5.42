from Packets.MessageIds import message_id
from Utils.Writer import Writer


class NotifyVisitorsOnBoatHelpReceivedMessage(Writer):
    """Another visitor of the same farm helped a crate (id 20110).

    Wire layout (``NotifyVisitorsOnBoatHelpReceivedMessage::decode``)::

        long    owner home id
        long    helper home id
        int32   crate index
    """

    def __init__(self, device, owner=None, helper=None, crate_index=0):
        super().__init__(device)
        self.device = device
        self.id = message_id("NotifyVisitorsOnBoatHelpReceivedMessage")
        self.owner = owner
        self.helper = helper
        self.crate_index = int(crate_index)

    def encode(self):
        if self.owner:
            self.writeLong(int(self.owner[0]), int(self.owner[1]))
        else:
            self.writeLong(0, 0)
        if self.helper:
            self.writeLong(int(self.helper[0]), int(self.helper[1]))
        else:
            self.writeLong(0, 0)
        self.writeInt(self.crate_index)
