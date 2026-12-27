from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from store import models as store_models
from vendor import models as vendor_models

_original_admin_index = admin.site.index

def jazzmin_analytics_index(request, extra_context=None):
    if extra_context is None:
        extra_context = {}
    try:
        from glownext.admin_analytics import get_jazzmin_dashboard_context
        analytics = get_jazzmin_dashboard_context(request.user)["analytics"]
        extra_context.update({
            "analytics": analytics,
        })
    except Exception:
        pass
    return _original_admin_index(request, extra_context=extra_context)

admin.site.index = jazzmin_analytics_index

class HideSaveButtonsMixin:
    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = {
            **(extra_context or {}),
            "show_save_and_add_another": False,
            "show_save_and_continue": False,
        }
        return super().changeform_view(request, object_id, form_url, extra_context)


class ServiceAdmin(HideSaveButtonsMixin, admin.ModelAdmin):
    list_display = (
        "title",
        "vendor",
        "category",
        "price",
        "service_type",
        "status",
        "date",
    )

    list_filter = (
        "status",
        "service_type",
        "category",
    )

    search_fields = ("title", "category")

    prepopulated_fields = {
        "slug": ("title",)
    }

    readonly_fields = (
        "sid",
        "date",
        "updated",
    )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "vendor":
            kwargs["queryset"] = vendor_models.vendor.objects.filter(
                verification_status="Verified"
            ).order_by("store_name")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class CategoryAdminForm(forms.ModelForm):
    image = forms.ImageField(required=False)

    class Meta:
        model = store_models.Category
        fields = "__all__"


class CategoryAdmin(HideSaveButtonsMixin, admin.ModelAdmin):
    form = CategoryAdminForm
    actions = ("restore_original_images",)
    list_display = ("title", "slug", "image", "original_image_status")
    readonly_fields = ("original_image", "original_image_status")
    search_fields = ("title",)

    @admin.display(description="Original image status")
    def original_image_status(self, obj):
        if obj.original_image:
            if obj.original_image.storage.exists(obj.original_image.name):
                return "Original saved"
            return "Original file missing - review required"
        return "Original unknown - review required"

    @admin.action(
        description="Restore selected categories to their original images",
        permissions=["change"],
    )
    def restore_original_images(self, request, queryset):
        restored = 0
        review_required = []
        for category in queryset:
            try:
                category.restore_original_image()
            except ValidationError:
                review_required.append(category.title)
            else:
                restored += 1

        if restored:
            self.message_user(
                request,
                f"Restored {restored} original category image(s).",
                level=messages.SUCCESS,
            )
        if review_required:
            self.message_user(
                request,
                "Original image unavailable; review required for: "
                + ", ".join(review_required),
                level=messages.WARNING,
            )


class BookingAdmin(HideSaveButtonsMixin, admin.ModelAdmin):
    list_display = (
        "bid",
        "customer",
        "service",
        "vendor",
        "service_type",
        "scheduled_date",
        "scheduled_time",
        "booking_status",
    )

    list_filter = (
        "booking_status",
        "payment_status",
        "payment_method",
        "service_type",
    )

    ordering = ("-scheduled_date", "-scheduled_time")

    search_fields = (
        "bid",
        "customer__email",
        "customer__username",
        "service__title",
        "service__vendor__store_name",
        "khalti_pidx",
        "khalti_txn_id",
    )

    readonly_fields = (
        "bid",
        "date",
        "updated",
    )

    date_hierarchy = "scheduled_date"

    list_per_page = 25

    def vendor(self, obj):
        if obj.service and obj.service.vendor:
            return obj.service.vendor.store_name

        return "N/A"

    vendor.short_description = "Vendor"
    vendor.admin_order_field = "service__vendor__store_name"


class ServiceReviewAdmin(HideSaveButtonsMixin, admin.ModelAdmin):
    list_display = (
        "service",
        "user",
        "rating",
        "is_verified",
        "active",
        "date",
    )

    list_filter = (
        "rating",
        "active",
        "is_verified",
    )


admin.site.register(store_models.Service, ServiceAdmin)
admin.site.register(store_models.Category, CategoryAdmin)
admin.site.register(store_models.Booking, BookingAdmin)
admin.site.register(store_models.ServiceReview, ServiceReviewAdmin)
