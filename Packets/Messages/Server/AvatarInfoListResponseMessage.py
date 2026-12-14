from Logic import Friends
from Packets.MessageIds import message_id
from Utils.Writer import Writer


class AvatarInfoListResponseMessage(Writer):
    """Farm names for a list of friend avatars (id 20116).

    ``AvatarInfoListResponseMessage::decode`` reads ``int32`` count then, per
    entry, ``long home id, string farm name, string facebook id, string
    gamecenter id``.
    """

    def __init__(self, device, entries=None):
        super().__init__(device)
        self.device = device
        self.id = message_id("AvatarInfoListResponseMessage")
        self.entries = list(entries or [])

    def encode(self):
        self.writeInt(len(self.entries))
        for entry in self.entries:
            Friends.write_avatar_info(self, entry)
