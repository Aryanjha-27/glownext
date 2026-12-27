from django.db.models import Count, Q, Sum

def get_jazzmin_dashboard_context(admin_user=None):
    """Return the simple analytics shown on the admin homepage."""
    from store.models import Booking
    from vendor.models import vendor as VendorModel
    from userauth.models import Notification, user as UserModel

    total_customers = UserModel.objects.filter(profile__user_type="Customer").count()
    total_vendors = VendorModel.objects.count()
    total_platform_commission = (
        Booking.objects.filter(payment_status="Paid")
        .aggregate(total=Sum("commission_amount"))["total"]
        or 0
    )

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
