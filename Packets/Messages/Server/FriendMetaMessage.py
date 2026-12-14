from Logic import Friends
from Packets.MessageIds import message_id
from Utils.Writer import Writer


class FriendMetaMessage(Writer):
    """Friend activity flags (id 20114).

    ``FriendMetaMessage::decode`` reads ``int32`` count then ``count`` records
    of ``long home id, int flags``.  A flag value of zero means "no special
    activity", which is what this server reports.
    """

    def __init__(self, device, metas=None):
        super().__init__(device)
        self.device = device
        self.id = message_id("FriendMetaMessage")
        self.metas = list(metas or [])

    def encode(self):
        self.writeInt(len(self.metas))
        for entry in self.metas:
            Friends.write_meta(self, entry)
