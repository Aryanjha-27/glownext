from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.utils.text import Truncator
from vendor import models as vendor_models
from userauth.models import Notification


def notify_payout_status(payout):
    if not payout.vendor or not payout.vendor.user:
        return
    status_message = {
        "Approved": "was approved and is awaiting processing.",
        "Processing": "is being processed.",
        "Paid": "has been paid.",
        "Rejected": "was rejected.",
    }.get(payout.status)
    if not status_message:
        return
    Notification.objects.create(
        user=payout.vendor.user,
        message=f"Your payout request {payout.pid} for Rs. {payout.amount:.2f} {status_message}",
        notification_type="Payment",
    )
from userauth.models import Notification


def notify_dispute_customer(dispute):
    if not dispute.customer:
        return
    booking_id = dispute.booking.bid if dispute.booking else "N/A"
    if dispute.status == "Rejected":
        message = (
            f"Your dispute (ID: {dispute.did}) for booking {booking_id} "
            "has been rejected by an admin."
        )
    else:
        message = (
            f"Your dispute (ID: {dispute.did}) for booking {booking_id} "
            f"has been updated to '{dispute.status}' by an admin."
        )
    if dispute.admin_response:
        message += f" Admin response: {dispute.admin_response}"
    if dispute.resolution:
        message += f" Resolution details: {dispute.resolution}"
    Notification.objects.create(
        user=dispute.customer,
        message=message,
        notification_type="General",
        booking=dispute.booking,
    )
class DisputeAdmin(admin.ModelAdmin):

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = {
            **(extra_context or {}),
            "show_save_and_add_another": False,
            "show_save_and_continue": False,
        }
        return super().changeform_view(request, object_id, form_url, extra_context)

    list_display = (
        "did",
        "customer",
        "vendor",
        "get_service",
        "reason",
        "status",
        "amount",
        "date",
        "updated",
        "resolved_by",
        "resolved_at",
    )
    list_filter = ("status", "reason", "date", "vendor")
    search_fields = (
        "did",
        "vendor__store_name",
        "customer__email",
        "booking__bid",
    )
    ordering = ("-date",)
    list_per_page = 25

    readonly_fields = tuple(
        field.name
        for field in vendor_models.Dispute._meta.fields
        if field.name not in {"status", "admin_response", "resolution"}
    )

    fieldsets = (
        ("Dispute Identification", {
            "fields": ("did", "status", "date", "updated"),
        }),
        ("Parties", {
            "fields": ("customer", "vendor", "booking"),
        }),
        ("Customer Complaint", {
            "fields": ("reason", "subject", "description", "amount"),
        }),
        ("Vendor Response", {
            "fields": ("vendor_response", "vendor_responded_at"),
            "classes": ("collapse",),
        }),
        ("Admin Resolution", {
            "fields": ("admin_response", "resolution", "resolved_by", "resolved_at"),
        }),
       
    )

    actions = ("mark_under_review", "mark_resolved", "mark_rejected", "mark_closed")

    def has_add_permission(self, request):
        return False

    def get_service(self, obj):
        if obj.booking and obj.booking.service:
            return obj.booking.service.title
        return "N/A"
    get_service.short_description = "Service"

    def _change_status(self, request, queryset, new_status):
        updated = 0
        for dispute in queryset:
            if dispute.status != new_status:
                dispute.status = new_status
                if new_status in ("Resolved", "Rejected", "Closed"):
                    dispute.resolved_by = request.user
                    dispute.resolved_at = timezone.now()
                dispute.save(update_fields=["status", "updated", "resolved_by", "resolved_at"])
                notify_dispute_customer(dispute)
                updated += 1
        self.message_user(request, f"{updated} dispute(s) updated to '{new_status}'.")

    def mark_under_review(self, request, queryset):
        self._change_status(request, queryset, "Under Review")
    mark_under_review.short_description = "Mark selected disputes as Under Review"

    def mark_resolved(self, request, queryset):
        self._change_status(request, queryset, "Resolved")
    mark_resolved.short_description = "Mark selected disputes as Resolved"

    def mark_rejected(self, request, queryset):
        self._change_status(request, queryset, "Rejected")
    mark_rejected.short_description = "Mark selected disputes as Rejected"

    def mark_closed(self, request, queryset):
        self._change_status(request, queryset, "Closed")
    mark_closed.short_description = "Mark selected disputes as Closed"

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        old_status = None
        if change:
            try:
                old = vendor_models.Dispute.objects.get(pk=obj.pk)
                old_status = old.status
            except vendor_models.Dispute.DoesNotExist:
                pass

            resolved_status = obj.status in ("Resolved", "Rejected", "Closed")
            status_changed_to_resolved = resolved_status and old_status != obj.status
            resolution_saved = any(
                field_name in form.changed_data
                for field_name in ("admin_response", "resolution")
            )
            missing_resolution_metadata = bool(
                resolved_status or obj.admin_response or obj.resolution
            ) and (not obj.resolved_by or not obj.resolved_at)
            if status_changed_to_resolved or resolution_saved or missing_resolution_metadata:
                obj.resolved_by = request.user
                obj.resolved_at = timezone.now()

        super().save_model(request, obj, form, change)
        if change and (
            old_status != obj.status
            or (
                obj.status == "Rejected"
                and any(
                    field_name in form.changed_data
                    for field_name in ("admin_response", "resolution")
                )
            )
        ):
            notify_dispute_customer(obj)


class VendorAdmin(admin.ModelAdmin):
    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = {
            **(extra_context or {}),
            "show_save_and_add_another": False,
            "show_save_and_continue": False,
        }
        return super().changeform_view(request, object_id, form_url, extra_context)

    list_display = (
        "store_name",
        "email",
        "country",
        "city",
        "document_display",
        "verification_status",
        "vendor_id",
        "date",
    )

    search_fields = (
        "store_name",
        "user__username",
        "user__email",
        "vendor_id",
        "verification_status",
    )

    prepopulated_fields = {
        "slug": ("store_name",)
    }

    list_filter = (
        "country",
        "city",
        "verification_status",
        "date",
    )

    ordering = (
        "-date",
    )

    readonly_fields = (
        "vendor_id",
        "date",
        "document",
    )

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj:
            fields.append("user")
        return fields

    @admin.display(description="Document", ordering="document")
    def document_display(self, obj):
        if not obj.document:
            return "No document"
        filename = obj.document.name.replace("\\", "/").rsplit("/", 1)[-1]
        return format_html(
            '<a href="{}" title="{}">{}</a>',
            obj.document.url,
            filename,
            Truncator(filename).chars(36),
        )

    actions = (
        "verify_selected_vendors",
        "reject_selected_vendors",
        "delete_selected",
    )

    def verify_selected_vendors(self, request, queryset):
        updated = 0
        for vendor in queryset:
            vendor.verification_status = "Verified"
            vendor.verified_at = timezone.now()
            vendor.save()
            updated += 1
        self.message_user(request, f"{updated} vendor(s) verified successfully.")

    verify_selected_vendors.short_description = "Verify selected vendors"

    def reject_selected_vendors(self, request, queryset):
        updated = 0
        for vendor in queryset:
            vendor.verification_status = "Rejected"
            vendor.verified_at = None
            vendor.save(update_fields=["verification_status", "verified_at"])
            updated += 1
        self.message_user(request, f"{updated} vendor(s) rejected successfully.")

    reject_selected_vendors.short_description = "Reject selected vendors"

    def save_model(self, request, obj, form, change):
        if obj.verification_status == "Verified":
            if obj.verified_at is None:
                obj.verified_at = timezone.now()
        else:
            obj.verified_at = None
        super().save_model(request, obj, form, change)


class PayoutAdmin(admin.ModelAdmin):

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = {
            **(extra_context or {}),
            "show_save_and_add_another": False,
            "show_save_and_continue": False,
        }
        return super().changeform_view(request, object_id, form_url, extra_context)

    list_display = (
        "pid",
        "vendor",
        "amount",
        "status",
        "payment_reference",
        "admin_note",
        "requested_at",
        "processed_at",
        "processed_by",
    )
    list_filter = (
        "status",
        "requested_at",
        "vendor",
    )
    search_fields = (
        "pid",
        "vendor__store_name",
        "vendor__user__email",
        "payment_reference",
    )
    readonly_fields = (
        "pid",
        "vendor",
        "requested_at",
        "processed_at",
        "processed_by",
    )
    fieldsets = (
        ("Payout Details", {
            "fields": ("pid", "vendor", "amount", "status", "payment_reference", "admin_note", "requested_at", "processed_at", "processed_by"),
        }),
    )
    exclude = ("gross_amount", "commission_amount", "net_amount")
    ordering = ("-requested_at",)

    actions = (
        "mark_approved",
        "mark_processing",
        "mark_paid",
        "mark_rejected",
    )

    def mark_approved(self, request, queryset):
        updated = 0
        for payout in queryset:
            if payout.status in {"Pending", "Processing"}:
                payout.status = "Approved"
                payout.save(update_fields=["status"])
                notify_payout_status(payout)
                updated += 1
        self.message_user(request, f"{updated} payout(s) marked as Approved.")
    mark_approved.short_description = "Approve selected payouts"

    def mark_processing(self, request, queryset):
        updated = 0
        for payout in queryset:
            if payout.status in {"Pending", "Approved"}:
                payout.status = "Processing"
                payout.save(update_fields=["status"])
                notify_payout_status(payout)
                updated += 1
        self.message_user(request, f"{updated} payout(s) marked as Processing.")
    mark_processing.short_description = "Mark selected payouts as Processing"

    def mark_paid(self, request, queryset):
        now = timezone.now()
        updated = 0
        for payout in queryset:
            payout.status = "Paid"
            payout.processed_at = now
            payout.processed_by = request.user
            payout.save(update_fields=["status", "processed_at", "processed_by"])
            notify_payout_status(payout)
            updated += 1
        self.message_user(request, f"{updated} payout(s) marked as Paid.")
    mark_paid.short_description = "Mark selected payouts as Paid"

    def mark_rejected(self, request, queryset):
        updated = 0
        for payout in queryset:
            if payout.status not in {"Paid", "Rejected", "Cancelled"}:
                payout.status = "Rejected"
                payout.processed_by = request.user
                payout.processed_at = timezone.now()
                payout.save(update_fields=["status", "processed_by", "processed_at"])
                notify_payout_status(payout)
                updated += 1
        self.message_user(request, f"{updated} payout(s) marked as Rejected.")
    mark_rejected.short_description = "Reject selected payouts"

    def save_model(self, request, obj, form, change):
        old_status = None
        if change:
            try:
                old_status = vendor_models.Payout.objects.get(pk=obj.pk).status
            except vendor_models.Payout.DoesNotExist:
                pass
        if obj.status == "Paid" and not obj.processed_by:
            obj.processed_by = request.user
            obj.processed_at = timezone.now()
        super().save_model(request, obj, form, change)
        if change and old_status != obj.status:
            notify_payout_status(obj)

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(vendor_models.vendor, VendorAdmin)
admin.site.register(vendor_models.Payout, PayoutAdmin)
admin.site.register(vendor_models.Dispute, DisputeAdmin)
