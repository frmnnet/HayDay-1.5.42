from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.GetFollowingListResponseMessage import (
    GetFollowingListResponseMessage,
)
from Utils.Reader import Reader


class GetFollowingListMessage(Reader):
    """Client asks for the ingame friend bar list (id 14118, no payload)."""

    ID = 14118

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device

    def decode(self):
        pass

    def process(self):
        state = GameState.for_device(self.device)
        GetFollowingListResponseMessage(
            self.device, Friends.entries(state)).Send()
