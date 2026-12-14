from Logic import Friends
from Packets.MessageIds import message_id
from Utils.Writer import Writer


class FollowerListMessage(Writer):
    """Follower tab payload (id 24113).

    ``FollowerListMessage::decode`` reads ``int32`` count then that many
    ``FriendEntry`` records.
    """

    def __init__(self, device, entries=None):
        super().__init__(device)
        self.device = device
        self.id = message_id("FollowerListMessage")
        self.entries = list(entries or [])

    def encode(self):
        self.writeInt(len(self.entries))
        for entry in self.entries:
            Friends.write_entry(self, entry)
