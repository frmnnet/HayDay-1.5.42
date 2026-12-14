from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.FollowerListMessage import FollowerListMessage
from Utils.Reader import Reader


class GetFollowerListMessage(Reader):
    """Client asks for the follower tab (id 14113, int page)."""

    ID = 14113

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device
        self.page = 0

    def decode(self):
        try:
            self.page = self.readInt()
        except (EOFError, ValueError, TypeError, IndexError):
            self.page = 0

    def process(self):
        state = GameState.for_device(self.device)
        FollowerListMessage(self.device, Friends.followers(state)).Send()
