from django.db.models import Count, Q, Sum
from decimal import Decimal
from glownext.commission import get_internal_commission_received

def get_jazzmin_dashboard_context(admin_user=None):
    """Return the simple analytics shown on the admin homepage."""
    from store.models import Booking
    from vendor.models import vendor as VendorModel
    from userauth.models import Notification, user as UserModel

    total_customers = UserModel.objects.filter(profile__user_type="Customer").count()
    total_vendors = VendorModel.objects.count()
    eligible_bookings = Booking.objects.filter(
        payment_status="Paid",
        booking_status="Completed",
        payment_method__in=["COD", "Khalti"],
    )
    total_platform_commission = (
        eligible_bookings.aggregate(total=Sum("commission_amount"))["total"]
        or Decimal("0.00")
    )
    vendor_commissions = []
    total_cash_commission_outstanding = Decimal("0.00")
    total_commission_received = Decimal("0.00")
    for vendor in VendorModel.objects.select_related("user").order_by("store_name"):
        payable = (
            eligible_bookings.filter(
                payment_method="COD",
                service__vendor=vendor,
            ).aggregate(total=Sum("commission_amount"))["total"]
            or Decimal("0.00")
        )
        received = get_internal_commission_received(vendor)
        outstanding = max(payable - received, Decimal("0.00"))
        total_commission_received += received
        total_cash_commission_outstanding += outstanding
        if payable > Decimal("0.00") or received > Decimal("0.00"):
            vendor_commissions.append({
                "vendor_name": vendor.store_name or vendor.vendor_id,
                "outstanding": outstanding,
                "received": received,
            })

    top_vendors = list(
        VendorModel.objects.annotate(
            paid_earnings=Sum(
                "services__bookings__vendor_amount",
                filter=Q(services__bookings__payment_status="Paid"),
            ),
            paid_orders=Count(
                "services__bookings",
                filter=Q(services__bookings__payment_status="Paid"),
                distinct=True,
            ),
        )
        .order_by("-paid_earnings", "store_name")[:5]
        .values("store_name", "paid_earnings", "paid_orders")
    )

    return {
        "analytics": {
            "total_customers": total_customers,
            "total_vendors": total_vendors,
            "total_platform_commission": total_platform_commission,
            "total_commission_received": total_commission_received,
            "total_commission_outstanding": total_cash_commission_outstanding,
            "vendor_commissions": vendor_commissions,
            "top_vendors": top_vendors,
            "admin_notifications": (
                list(
                    Notification.objects.filter(user=admin_user, read=False)
                    .order_by("-created_at")
                    .values("id", "message", "created_at")[:5]
                )
                if admin_user and admin_user.is_authenticated
                else []
            ),
        }
    }
