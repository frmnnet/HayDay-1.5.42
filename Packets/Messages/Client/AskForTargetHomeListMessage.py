from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.TargetHomeListMessage import TargetHomeListMessage
from Utils.Reader import Reader


class AskForTargetHomeListMessage(Reader):
    """Client asks which homes it may jump to (id 14104, no payload)."""

    ID = 14104

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device

    def decode(self):
        pass

    def process(self):
        state = GameState.for_device(self.device)
        TargetHomeListMessage(self.device, Friends.target_homes(state)).Send()
