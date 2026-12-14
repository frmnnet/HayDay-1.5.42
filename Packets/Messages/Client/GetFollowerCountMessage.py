from Logic import Friends
from Logic.GameState import GameState
from Packets.Messages.Server.FollowerCountMessage import FollowerCountMessage
from Utils.Logging import logger
from Utils.Reader import Reader


class GetFollowerCountMessage(Reader):
    """Client asks for the follower count of an avatar (id 14120).

    Payload is a ``LogicLong`` serialized as two int32 values (high, low)
    -- see ``LogicLong::decode`` in the client binary.
    """

    ID = 14120

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device
        self.high = 0
        self.low = 0

    def decode(self):
        try:
            self.high = self.readInt()
            self.low = self.readInt()
        except (EOFError, ValueError, TypeError, IndexError) as exc:
            logger.info("[MSG] GetFollowerCount decode: {}".format(exc))

    def process(self):
        state = GameState.for_device(self.device)
        if (int(self.high), int(self.low)) == state.key:
            count = len(Friends.followers(state))
        else:
            count = Friends.follower_count_for(self.high, self.low)
        FollowerCountMessage(
            self.device, count, self.high, self.low).Send()
