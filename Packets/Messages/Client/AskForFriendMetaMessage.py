from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.FriendMetaMessage import FriendMetaMessage
from Utils.Reader import Reader


class AskForFriendMetaMessage(Reader):
    """Client asks for friend activity flags (id 10504).

    Payload is a ``LogicLong`` list of home ids (``int32`` count, then the
    ids); the reply is ``FriendMetaMessage`` (20114).
    """

    ID = 10504

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device
        self.ids = []

    def decode(self):
        self.ids = Friends.read_ids(self)

    def process(self):
        state = GameState.for_device(self.device)
        wanted = {tuple(pair) for pair in self.ids}
        metas = [entry for entry in Friends.entries(state)
                 if (entry["High"], entry["Low"]) in wanted]
        FriendMetaMessage(self.device, metas).Send()
