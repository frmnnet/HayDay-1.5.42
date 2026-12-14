from Packets.MessageIds import message_id
from Utils.Writer import Writer


class HelpWithBoatOrderResponseMessage(Writer):
    """Reply to a friend helping with a boat crate (id 24106).

    Wire layout (``HelpWithBoatOrderResponseMessage::decode``)::

        int32   response code (0 ok, 1 failure, 2 server error, 3 completed)
        bool    has helper, long helper id
        bool    has owner, long owner id
        int32   item data id
        int32   item amount
        int32   crate index
        int32   prize cash
        int32   prize exp
        int32   diamond price (-1 when goods were used)
    """

    def __init__(self, device, code=1, helper=None, owner=None, data_id=0,
                 amount=0, crate_index=-1, cash=0, exp=0, diamond_price=-1):
        super().__init__(device)
        self.device = device
        self.id = message_id("HelpWithBoatOrderResponseMessage")
        self.code = int(code)
        self.helper = helper
        self.owner = owner
        self.data_id = int(data_id)
        self.amount = int(amount)
        self.crate_index = int(crate_index)
        self.cash = int(cash)
        self.exp = int(exp)
        self.diamond_price = int(diamond_price)

    def encode(self):
        self.writeInt(self.code)
        if self.helper:
            self.writeBoolean(True)
            self.writeLong(int(self.helper[0]), int(self.helper[1]))
        else:
            self.writeBoolean(False)
        if self.owner:
            self.writeBoolean(True)
            self.writeLong(int(self.owner[0]), int(self.owner[1]))
        else:
            self.writeBoolean(False)
        self.writeInt(self.data_id)
        self.writeInt(self.amount)
        self.writeInt(self.crate_index)
        self.writeInt(self.cash)
        self.writeInt(self.exp)
        self.writeInt(self.diamond_price)
