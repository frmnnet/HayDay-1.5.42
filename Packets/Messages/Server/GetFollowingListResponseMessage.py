from Logic import Friends
from Packets.MessageIds import message_id
from Utils.Writer import Writer


class GetFollowingListResponseMessage(Writer):
    """The ingame friend bar's following list (id 20109).

    Wire layout (``GetFollowingListResponseMessage::decode``)::

        int32   status (unused by the client handler)
        int32   entry count
        count * FriendEntry
    """

    def __init__(self, device, entries=None, status=0):
        super().__init__(device)
        self.device = device
        self.id = message_id("GetFollowingListResponseMessage")
        self.entries = list(entries or [])
        self.status = int(status)

    def encode(self):
        self.writeInt(self.status)
        self.writeInt(len(self.entries))
        for entry in self.entries:
            Friends.write_entry(self, entry)
