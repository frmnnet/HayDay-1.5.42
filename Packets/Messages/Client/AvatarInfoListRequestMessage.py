from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.AvatarInfoListResponseMessage import (
    AvatarInfoListResponseMessage,
)
from Utils.Reader import Reader


class AvatarInfoListRequestMessage(Reader):
    """Client asks for farm names of several avatars (id 10103).

    Payload is a ``LogicLong`` list of home ids; the reply is
    ``AvatarInfoListResponseMessage`` (20116).
    """

    ID = 10103

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device
        self.ids = []

    def decode(self):
        self.ids = Friends.read_ids(self)

    def process(self):
        state = GameState.for_device(self.device)
        wanted = {tuple(pair) for pair in self.ids}
        entries = [entry for entry in Friends.entries(state)
                   if (entry["High"], entry["Low"]) in wanted]
        AvatarInfoListResponseMessage(self.device, entries).Send()
