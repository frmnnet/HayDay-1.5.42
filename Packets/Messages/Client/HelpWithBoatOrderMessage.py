from Logic import Boat
from Logic.Device import Device
from Logic.GameState import GameState
from Logic.GameTime import now_seconds
from Packets.Messages.Server.HelpWithBoatOrderResponseMessage import (
    HelpWithBoatOrderResponseMessage,
)
from Packets.Messages.Server.NotifyOnBoatHelpReceivedMessage import (
    NotifyOnBoatHelpReceivedMessage,
)
from Packets.Messages.Server.NotifyVisitorsOnBoatHelpReceivedMessage import (
    NotifyVisitorsOnBoatHelpReceivedMessage,
)
from Utils.Database import Database
from Utils.Logging import logger
from Utils.Reader import Reader


class HelpWithBoatOrderMessage(Reader):
    """A visiting friend fills one shared crate (id 14121).

    ``BoatCrateItem::finishState`` sends the crate index, the crate's data id
    and amount as verification, plus whether the helper pays diamonds instead
    of goods.  The reply is ``HelpWithBoatOrderResponseMessage`` (24106); the
    owner's online devices also get ``NotifyOnBoatHelpReceivedMessage``.
    """

    ID = 14121

    def __init__(self, data, device):
        super().__init__(data)
        self.device = device
        self.crate_index = -1
        self.verify_data_id = 0
        self.verify_amount = 0
        self.helping_with_diamonds = False

    def decode(self):
        try:
            self.crate_index = self.readInt()
            self.verify_data_id = self.readInt()
            self.verify_amount = self.readInt()
            self.helping_with_diamonds = self.readBool()
        except (EOFError, ValueError, TypeError, IndexError) as exc:
            logger.info(f"[MSG] HelpWithBoatOrder decode: {exc}")

    def _reply(self, owner, helper, code, data_id=0, amount=0, cash=0, exp=0,
               price=-1):
        HelpWithBoatOrderResponseMessage(
            self.device, code=code, helper=helper, owner=owner,
            data_id=data_id, amount=amount, crate_index=self.crate_index,
            cash=cash, exp=exp, diamond_price=price).Send()

    def process(self):
        helper = GameState.for_device(self.device)
        helper_key = (helper.account.high_id, helper.account.low_id)
        target = getattr(self.device, "visiting_seller", None)
        if target is None:
            self._reply(None, helper_key, 1)
            return
        owner_high, owner_low = int(target[0]), int(target[1])
        if not Database.instance().get_account(owner_high, owner_low):
            self._reply((owner_high, owner_low), helper_key, 1)
            return
        owner = GameState.for_account(owner_high, owner_low)
        with owner.lock:
            from Logic import HomeTimers
            HomeTimers.sync(owner)
            result = Boat.help_crate(
                owner, helper, self.crate_index, self.verify_data_id,
                self.verify_amount, self.helping_with_diamonds,
                now_seconds())
        code = int(result.get("Status", 1))
        self._reply(
            (owner_high, owner_low), helper_key, code,
            data_id=result.get("Data", self.verify_data_id),
            amount=result.get("Amount", self.verify_amount),
            cash=result.get("Cash", 0), exp=result.get("Exp", 0),
            price=result.get("DiamondPrice", -1))
        helper.save()
        owner.save()
        if code != 0:
            logger.info(
                f"[HELP] crate {self.crate_index} on {owner_high}:{owner_low} "
                f"rejected with status {code}")
            return
        owner_key = (owner_high, owner_low)
        for device in Device.online_for_account(owner_high, owner_low):
            NotifyOnBoatHelpReceivedMessage(
                device, helper_key, self.crate_index).Send()
        for device in Device.online_visitors_of(owner_high, owner_low):
            if device is self.device:
                continue
            NotifyVisitorsOnBoatHelpReceivedMessage(
                device, owner_key, helper_key, self.crate_index).Send()
        logger.info(
            f"[HELP] {helper_key[0]}:{helper_key[1]} filled crate "
            f"{self.crate_index} on {owner_high}:{owner_low}")
