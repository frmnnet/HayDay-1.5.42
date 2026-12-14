from Logic import Friends
from Packets.MessageIds import message_id
from Utils.Writer import Writer


class FollowFarmResponseMessage(Writer):
    """Result of a follow/unfollow request (id 24114).

    Wire layout (``FollowFarmResponseMessage::decode``)::

        int32   type   (1 = follow, 2 = stop following)
        int32   status (1 = success)
        bool    has entry
        FriendEntry entry  (only when the bool is true)
    """

    TYPE_FOLLOW = 1
    TYPE_UNFOLLOW = 2

    def __init__(self, device, kind=TYPE_FOLLOW, status=1, entry=None):
        super().__init__(device)
        self.device = device
        self.id = message_id("FollowFarmResponseMessage")
        self.kind = int(kind)
        self.status = int(status)
        self.entry = dict(entry or {})

    def encode(self):
        self.writeInt(self.kind)
        self.writeInt(self.status)
        if self.entry:
            self.writeBoolean(True)
            Friends.write_entry(self, self.entry)
        else:
            self.writeBoolean(False)
