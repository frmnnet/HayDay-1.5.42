from Packets.MessageIds import message_id
from Utils.Writer import Writer


class NotifyOnBoatHelpRequestedMessage(Writer):
    """A friend shared a boat crate and wants help (id 20111).

    Wire layout (``NotifyOnBoatHelpRequestedMessage::decode``)::

        long    owner home id
        int32   crate index
        int32   item data id
        int32   item amount
    """

    def __init__(self, device, owner=None, crate_index=0, data_id=0, amount=0):
        super().__init__(device)
        self.device = device
        self.id = message_id("NotifyOnBoatHelpRequestedMessage")
        self.owner = owner
        self.crate_index = int(crate_index)
        self.data_id = int(data_id)
        self.amount = int(amount)

    def encode(self):
        if self.owner:
            self.writeLong(int(self.owner[0]), int(self.owner[1]))
        else:
            self.writeLong(0, 0)
        self.writeInt(self.crate_index)
        self.writeInt(self.data_id)
        self.writeInt(self.amount)
