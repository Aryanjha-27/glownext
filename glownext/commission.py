import logging
import re
from decimal import Decimal

from userauth.models import Notification


INTERNAL_COMMISSION_SETTLEMENT_PREFIX = "Internal commission adjustment recorded:"
SETTLEMENT_MESSAGE_PATTERN = re.compile(
    r"^Internal commission adjustment recorded: Rs\. "
    r"(?P<amount>\d+\.\d{2}); Ref: (?P<reference>COM-[0-9a-f]{32})$"
)

logger = logging.getLogger(__name__)


def build_internal_commission_settlement_message(amount, reference):
    return f"{INTERNAL_COMMISSION_SETTLEMENT_PREFIX} Rs. {amount:.2f}; Ref: {reference}"


def parse_internal_commission_settlement_message(message):
    match = SETTLEMENT_MESSAGE_PATTERN.fullmatch(message)
    if match is None:
        return None
    return Decimal(match.group("amount")), match.group("reference")


def get_internal_commission_received(vendor_obj):
    settlements = Notification.objects.filter(
        user=vendor_obj.user,
        notification_type="Payment",
        message__startswith=INTERNAL_COMMISSION_SETTLEMENT_PREFIX,
    ).values_list("id", "message")
    total = Decimal("0.00")
    for notification_id, message in settlements:
        parsed = parse_internal_commission_settlement_message(message)
        if parsed is None:
            logger.error(
                "Malformed internal commission adjustment notification id=%s",
                notification_id,
            )
            continue
        amount, _reference = parsed
        total += amount
    return total
