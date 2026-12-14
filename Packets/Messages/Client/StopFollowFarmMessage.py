from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.FollowFarmResponseMessage import (
    FollowFarmResponseMessage,
)
from Utils.Reader import Reader


class StopFollowFarmMessage(Reader):
    """Visit sign "stop following" button (id 14115, one home id)."""

    ID = 14115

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
        if not self.ids:
            FollowFarmResponseMessage(
                self.device, FollowFarmResponseMessage.TYPE_UNFOLLOW, 0).Send()
            return
        high, low = self.ids[0]
        Friends.unfollow(state, high, low)
        entry = Friends.entry_for(state, high, low) or {
            "High": int(high), "Low": int(low)}
        state.save()
        FollowFarmResponseMessage(
            self.device, FollowFarmResponseMessage.TYPE_UNFOLLOW, 1,
            entry).Send()
