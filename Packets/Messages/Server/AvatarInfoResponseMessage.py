from Packets.MessageIds import message_id
from Utils.Writer import Writer


class AvatarInfoResponseMessage(Writer):
    """Farm name of one friend avatar (id 20102).

    Wire layout (``AvatarInfoResponseMessage::decode``)::

        long   home id
        string farm name
        string facebook id
        string gamecenter id
    """

    def __init__(self, device, entry=None):
        super().__init__(device)
        self.device = device
        self.id = message_id("AvatarInfoResponseMessage")
        self.entry = dict(entry or {})

    def encode(self):
        entry = self.entry
        self.writeLong(int(entry.get("High") or 0), int(entry.get("Low") or 0))
        self.writeString(str(entry.get("Name") or ""))
        self.writeString(str(entry.get("FacebookId") or ""))
        self.writeString(str(entry.get("GamecenterId") or ""))
