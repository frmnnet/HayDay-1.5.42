from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.AvatarInfoResponseMessage import (
    AvatarInfoResponseMessage,
)
from Utils.Reader import Reader


class AvatarInfoRequestMessage(Reader):
    """Client asks for one avatar's farm name (id 10102, one home id)."""

    ID = 10102

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device
        self.ids = []

    def decode(self):
        try:
            self.ids = [Friends.read_long(self)]
        except (EOFError, ValueError, TypeError, IndexError):
            self.ids = []

    def process(self):
        state = GameState.for_device(self.device)
        entry = None
        if self.ids:
            entry = Friends.entry_for(state, *self.ids[0])
        AvatarInfoResponseMessage(self.device, entry or {}).Send()
