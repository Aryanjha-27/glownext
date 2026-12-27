import json
from io import BytesIO
from tempfile import TemporaryDirectory
from decimal import Decimal
from urllib.error import URLError
from unittest.mock import MagicMock, patch
from uuid import uuid4

from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.conf import settings as django_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.exceptions import ValidationError as APIValidationError
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate, APIRequestFactory, force_authenticate

from api.views import (
    CashPaymentConfirmationAPI,
    KhaltiCallbackAPI,
    MAX_IMAGE_UPLOAD_SIZE,
    VendorCommissionPaymentAPI,
    VendorEarningsAPI,
    VendorPayoutsAPI,
    validate_image_upload,
)
from store.models import Booking, Category, Service, ServiceImage
from userauth.models import Notification, profile, user
from vendor.admin import VendorAdmin
from vendor.models import Payout, vendor


class ApplicationAuditRegressionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.customer = user.objects.create_user(
            email="customer@example.test",
            username="customer",
            password="Strong-Password-123!",
        )
        profile.objects.create(
            user=self.customer,
            full_name="Test Customer",
            mobile="9800000001",
            user_type="Customer",
        )
        self.vendor_user = user.objects.create_user(
            email="vendor@example.test",
            username="vendor",
            password="Strong-Password-123!",
        )
        profile.objects.create(
            user=self.vendor_user,
            full_name="Test Vendor",
            mobile="9800000002",
            user_type="Vendor",
        )
        self.vendor = vendor.objects.create(
            user=self.vendor_user,
            store_name="Test Studio",
            email="vendor@example.test",
            verification_status="Verified",
        )
        self.service = Service.objects.create(
            vendor=self.vendor,
            title="Test Service",
            category="Test Category",
            slug="test-service",
            price=Decimal("100.00"),
            duration_minutes=60,
            status="Published",
            service_type="Both",
        )

    def authenticate(self, account):
        login = self.client.post(
            "/api/auth/login/",
            {"email": account.email, "password": "Strong-Password-123!"},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login.data['access']}",
        )

    def test_cash_commission_is_outstanding_and_not_payout_eligible(self):
        booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="COD",
            payment_status="Processing",
            total=Decimal("1000.00"),
        )
        confirmation_request = APIRequestFactory().post(
            f"/api/bookings/{booking.bid}/confirm-cash/",
        )
        force_authenticate(confirmation_request, user=self.customer)
        confirmation = CashPaymentConfirmationAPI.as_view()(
            confirmation_request,
            bid=booking.bid,
        )
        self.assertEqual(confirmation.status_code, 200)
        request = APIRequestFactory().get("/api/vendor/earnings/")
        force_authenticate(request, user=self.vendor_user)
        earnings = VendorEarningsAPI.as_view()(request).data

        self.assertEqual(earnings["eligible_payout_amount"], Decimal("0.00"))
        self.assertEqual(earnings["net_earnings"], Decimal("900.00"))
        self.assertEqual(earnings["available_earnings"], Decimal("900.00"))
        self.assertEqual(earnings["total_cash_collected"], Decimal("1000.00"))
        self.assertEqual(earnings["commission_payable"], Decimal("100.00"))
        self.assertEqual(earnings["commission_received"], Decimal("0.00"))
        self.assertEqual(earnings["commission_outstanding"], Decimal("100.00"))

        duplicate_request = APIRequestFactory().post(
            "/api/vendor/payouts/",
            {"amount": "1.00"},
            format="json",
        )
        force_authenticate(duplicate_request, user=self.vendor_user)
        payout_response = VendorPayoutsAPI.as_view()(duplicate_request)
        self.assertEqual(payout_response.status_code, 400, payout_response.data)
        self.assertFalse(Payout.objects.filter(vendor=self.vendor, amount=Decimal("1.00")).exists())
        self.assertTrue(
            Notification.objects.filter(
                user=self.vendor_user,
                booking=booking,
                message__startswith="Commission Payable:",
            ).exists()
        )

    def test_internal_commission_adjustment_updates_balance_and_is_idempotent(self):
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="COD",
            payment_status="Paid",
            total=Decimal("1000.00"),
        )
        admin_user = user.objects.create_user(
            email="finance-admin@example.test",
            username="finance-admin",
            password="Strong-Password-123!",
            is_staff=True,
        )
        request_id = str(uuid4())

        def submit(amount, payment_request_id):
            request = APIRequestFactory().post(
                "/api/vendor/commission-payments/",
                {"amount": amount, "request_id": payment_request_id},
                format="json",
            )
            force_authenticate(request, user=self.vendor_user)
            return VendorCommissionPaymentAPI.as_view()(request)

        first_response = submit("30.00", request_id)
        self.assertEqual(first_response.status_code, 201, first_response.data)
        self.assertEqual(first_response.data["commission_received"], Decimal("30.00"))
        self.assertEqual(first_response.data["commission_outstanding"], Decimal("70.00"))
        self.assertEqual(
            Notification.objects.filter(
                user=admin_user,
                message__contains="Test Studio",
            ).filter(message__contains="Rs. 30.00").count(),
            1,
        )

        retry_response = submit("30.00", request_id)
        self.assertEqual(retry_response.status_code, 200, retry_response.data)
        self.assertTrue(retry_response.data["already_recorded"])
        self.assertEqual(retry_response.data["commission_outstanding"], Decimal("70.00"))
        self.assertEqual(
            Notification.objects.filter(
                user=self.vendor_user,
                message__startswith="Internal commission adjustment recorded:",
            ).count(),
            1,
        )

        final_response = submit("70.00", str(uuid4()))
        self.assertEqual(final_response.status_code, 201, final_response.data)
        self.assertEqual(final_response.data["commission_outstanding"], Decimal("0.00"))
        self.assertEqual(final_response.data["commission_received"], Decimal("100.00"))
        self.assertEqual(
            Notification.objects.filter(
                user=admin_user,
                message__startswith="Internal commission adjustment:",
            ).count(),
            2,
        )
        from glownext.admin_analytics import get_jazzmin_dashboard_context

        analytics = get_jazzmin_dashboard_context(admin_user)["analytics"]
        self.assertEqual(analytics["total_commission_received"], Decimal("100.00"))
        self.assertEqual(analytics["total_commission_outstanding"], Decimal("0.00"))

    def test_internal_commission_adjustment_rejects_invalid_or_excessive_amounts(self):
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="COD",
            payment_status="Paid",
            total=Decimal("100.00"),
        )
        for amount in ("0", "-1.00", "11.00", "1.001"):
            with self.subTest(amount=amount):
                request = APIRequestFactory().post(
                    "/api/vendor/commission-payments/",
                    {"amount": amount, "request_id": str(uuid4())},
                    format="json",
                )
                force_authenticate(request, user=self.vendor_user)
                response = VendorCommissionPaymentAPI.as_view()(request)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Notification.objects.filter(
                user=self.vendor_user,
                message__startswith="Internal commission adjustment recorded:",
            ).exists()
        )

    def test_khalti_net_is_payout_only_and_failed_payment_is_excluded(self):
        paid = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="Khalti",
            payment_status="Paid",
            total=Decimal("1000.00"),
        )
        failed = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-26",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="Khalti",
            payment_status="Failed",
            total=Decimal("500.00"),
        )
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-29",
            scheduled_time="12:00",
            booking_status="Confirmed",
            payment_method="Khalti",
            payment_status="Paid",
            total=Decimal("250.00"),
        )
        Payout.objects.create(
            vendor=self.vendor,
            amount=Decimal("100.00"),
            status="Pending",
        )
        Payout.objects.create(
            vendor=self.vendor,
            amount=Decimal("50.00"),
            status="Paid",
        )
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-27",
            scheduled_time="12:00",
            booking_status="Cancelled",
            payment_method="COD",
            payment_status="Paid",
            total=Decimal("200.00"),
        )
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-28",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="Khalti",
            payment_status="Refunded",
            total=Decimal("300.00"),
        )

        request = APIRequestFactory().get("/api/vendor/earnings/")
        force_authenticate(request, user=self.vendor_user)
        earnings = VendorEarningsAPI.as_view()(request).data

        self.assertEqual(paid.vendor_amount, Decimal("900.00"))
        self.assertEqual(failed.vendor_amount, Decimal("450.00"))
        self.assertEqual(earnings["eligible_payout_amount"], Decimal("750.00"))
        self.assertEqual(earnings["commission_payable"], Decimal("0.00"))
        self.assertEqual(earnings["total_earned"], Decimal("1000.00"))
        self.assertEqual(earnings["net_earnings"], Decimal("900.00"))
        self.assertEqual(earnings["available_earnings"], Decimal("900.00"))
        self.assertEqual(earnings["total_khalti_payments"], Decimal("1250.00"))
        self.assertEqual(earnings["total_paid_out"], Decimal("50.00"))

    @override_settings(KHALTI_SECRET_KEY="test-secret")
    def test_verified_khalti_callback_is_idempotent(self):
        booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="Khalti",
            payment_status="Processing",
            khalti_pidx="test-pidx",
            total=Decimal("1000.00"),
        )
        provider_result = {
            "pidx": "test-pidx",
            "status": "Completed",
            "total_amount": 100000,
            "purchase_order_id": f"booking-{booking.id}",
            "transaction_id": "txn-test-123",
        }
        provider_response = MagicMock()
        provider_response.__enter__.return_value = provider_response
        provider_response.read.return_value = json.dumps(provider_result).encode("utf-8")
        request = APIRequestFactory().get(
            "/api/payments/khalti/callback/",
            {"pidx": "test-pidx", "purchase_order_id": f"booking-{booking.id}"},
        )

        with patch("api.views.urllib_request.urlopen", return_value=provider_response):
            first_response = KhaltiCallbackAPI.as_view()(request)
        self.assertEqual(first_response.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.payment_status, "Paid")
        self.assertEqual(booking.khalti_txn_id, "txn-test-123")
        self.assertEqual(
            Notification.objects.filter(
                user=self.customer,
                booking=booking,
                message__contains="payment of Rs.",
            ).count(),
            1,
        )

        with patch("api.views.urllib_request.urlopen", return_value=provider_response):
            second_response = KhaltiCallbackAPI.as_view()(request)
        self.assertEqual(second_response.status_code, 302)
        self.assertEqual(
            Notification.objects.filter(
                user=self.customer,
                booking=booking,
                message__contains="payment of Rs.",
            ).count(),
            1,
        )

    def test_duplicate_payout_request_is_blocked_and_rejected_request_releases_reserve(self):
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="Khalti",
            payment_status="Paid",
            total=Decimal("1000.00"),
        )
        first_request = APIRequestFactory().post(
            "/api/vendor/payouts/",
            {"amount": "300.00"},
            format="json",
        )
        force_authenticate(first_request, user=self.vendor_user)
        first_response = VendorPayoutsAPI.as_view()(first_request)
        self.assertEqual(first_response.status_code, 201, first_response.data)

        duplicate_request = APIRequestFactory().post(
            "/api/vendor/payouts/",
            {"amount": "100.00"},
            format="json",
        )
        force_authenticate(duplicate_request, user=self.vendor_user)
        duplicate_response = VendorPayoutsAPI.as_view()(duplicate_request)
        self.assertEqual(duplicate_response.status_code, 400)

        payout = Payout.objects.get(vendor=self.vendor)
        payout.status = "Rejected"
        payout.save(update_fields=["status"])

        earnings_request = APIRequestFactory().get("/api/vendor/earnings/")
        force_authenticate(earnings_request, user=self.vendor_user)
        earnings = VendorEarningsAPI.as_view()(earnings_request).data
        self.assertEqual(earnings["eligible_payout_amount"], Decimal("900.00"))

    def test_existing_vendor_user_is_read_only_in_admin(self):
        vendor_admin = VendorAdmin(vendor, AdminSite())
        request = RequestFactory().get("/admin/vendor/vendor/")
        for status in ("Pending", "Verified", "Rejected"):
            self.vendor.verification_status = status
            with self.subTest(status=status):
                self.assertIn("user", vendor_admin.get_readonly_fields(request, self.vendor))
        self.assertNotIn("user", vendor_admin.get_readonly_fields(request, None))

        admin_user = user.objects.create_user(
            email="admin@example.test",
            username="admin",
            password="Strong-Password-123!",
        )
        admin_user.is_staff = True
        admin_user.is_superuser = True
        admin_user.save(update_fields=["is_staff", "is_superuser"])
        self.client.force_login(admin_user)
        response = self.client.get(f"/admin/vendor/vendor/{self.vendor.pk}/change/")

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="user"')

    def test_admin_vendor_document_name_is_truncated(self):
        long_name = f"images/compliance_certificate_{'x' * 40}.pdf"
        self.vendor.document.name = long_name
        vendor_admin = VendorAdmin(vendor, AdminSite())

        rendered = str(vendor_admin.document_display(self.vendor))
        visible_name = rendered.split(">", 1)[1].split("<", 1)[0]

        self.assertLessEqual(len(visible_name), 36)
        self.assertIn(f'title="{long_name.split("/")[-1]}"', rendered)

    def test_admin_dashboard_shows_notifications_and_paid_platform_commission(self):
        admin_user = user.objects.create_user(
            email="dashboard-admin@example.test",
            username="dashboard-admin",
            password="Strong-Password-123!",
            is_staff=True,
            is_superuser=True,
        )
        Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_method="COD",
            payment_status="Paid",
            total=Decimal("125.00"),
            commission_amount=Decimal("12.50"),
            vendor_amount=Decimal("87.50"),
        )
        Notification.objects.create(
            user=admin_user,
            message="New payout request requires review.",
            notification_type="General",
        )
        self.client.force_login(admin_user)

        with override_settings(
            STORAGES={
                **django_settings.STORAGES,
                "staticfiles": {
                    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
                },
            }
        ):
            response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "GlowNext Commission Earned")
        self.assertContains(response, "Rs. 12.50")
        self.assertContains(response, "New payout request requires review.")

    def test_all_registered_admin_changelists_render_with_shared_css(self):
        admin_user = user.objects.create_user(
            email="changelist-admin@example.test",
            username="changelist-admin",
            password="Strong-Password-123!",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(admin_user)

        with override_settings(
            STORAGES={
                **django_settings.STORAGES,
                "staticfiles": {
                    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
                },
            }
        ):
            for model in admin.site._registry:
                changelist_url = reverse(
                    f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist"
                )
                with self.subTest(model=model._meta.label):
                    response = self.client.get(changelist_url)
                    self.assertEqual(response.status_code, 200)
                    self.assertContains(response, "css/admin.css")

    def test_verified_vendor_cannot_submit_an_unchanged_profile(self):
        self.authenticate(self.vendor_user)
        admin_user = user.objects.create_user(
            email="profile-admin@example.test",
            username="profile-admin",
            password="Strong-Password-123!",
            is_staff=True,
        )
        response = self.client.patch(
            "/api/vendor/profile/",
            {
                "store_name": "Test Studio",
                "email": "vendor@example.test",
                "country": "",
                "city": "",
                "address": "",
                "opening_time": "",
                "closing_time": "",
                "operating_days": "[]",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "There are no profile changes to submit.")
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.verification_status, "Verified")
        self.assertEqual(self.vendor.store_name, "Test Studio")

        changed_response = self.client.patch(
            "/api/vendor/profile/",
            {"store_name": "Updated Test Studio"},
            format="multipart",
        )
        self.assertEqual(changed_response.status_code, 200)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.verification_status, "Verified")
        self.assertEqual(Notification.objects.filter(user=admin_user).count(), 0)

    def test_pending_vendor_document_submission_notifies_admin_without_duplicates(self):
        self.vendor.verification_status = "Pending"
        self.vendor.document.name = "images/registration.pdf"
        self.vendor.save(update_fields=["verification_status", "document"])
        admin_user = user.objects.create_user(
            email="pending-admin@example.test",
            username="pending-admin",
            password="Strong-Password-123!",
            is_staff=True,
        )
        self.authenticate(self.vendor_user)

        first_response = self.client.patch(
            "/api/vendor/profile/",
            {"description": "First profile update"},
            format="multipart",
        )
        self.assertEqual(first_response.status_code, 200)
        self.assertFalse(Notification.objects.filter(user=admin_user).exists())

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                document_response = self.client.patch(
                    "/api/vendor/profile/",
                    {
                        "document": SimpleUploadedFile(
                            "registration.pdf",
                            b"%PDF-1.4\n% verification document",
                            content_type="application/pdf",
                        )
                    },
                    format="multipart",
                )
                repeated_document_response = self.client.patch(
                    "/api/vendor/profile/",
                    {
                        "document": SimpleUploadedFile(
                            "updated-registration.pdf",
                            b"%PDF-1.4\n% updated verification document",
                            content_type="application/pdf",
                        )
                    },
                    format="multipart",
                )

        self.assertEqual(document_response.status_code, 200)
        self.assertEqual(repeated_document_response.status_code, 200)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.verification_status, "Pending")
        notifications = Notification.objects.filter(user=admin_user, read=False)
        self.assertEqual(notifications.count(), 1)
        self.assertIn(str(self.vendor.pk), notifications.get().message)

    def test_public_service_excludes_private_vendor_data(self):
        response = self.client.get("/api/services/test-service/")
        self.assertEqual(response.status_code, 200)
        serialized = str(response.data)
        self.assertNotIn("vendor@example.test", serialized)
        self.assertNotIn("9800000002", serialized)
        self.assertNotIn("notifications", serialized)

    def test_public_service_includes_full_vendor_business_address(self):
        vendor_profile = self.vendor_user.profile
        vendor_profile.address = "12 Sample Road, Kathmandu"
        vendor_profile.save(update_fields=["address"])

        response = self.client.get("/api/services/test-service/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["vendor"]["address"], "12 Sample Road, Kathmandu")
        self.assertNotIn("phone", response.data["vendor"])

    def test_public_vendor_detail_includes_salon_address_and_phone(self):
        vendor_profile = self.vendor_user.profile
        vendor_profile.address = "12 Sample Road, Kathmandu"
        vendor_profile.mobile = "9800000002"
        vendor_profile.save(update_fields=["address", "mobile"])

        response = self.client.get("/api/vendors/test-studio/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["address"], "12 Sample Road, Kathmandu")
        self.assertEqual(response.data["phone"], "9800000002")

    def test_vendor_service_price_is_required_for_create(self):
        self.authenticate(self.vendor_user)
        payload = {
            "title": "Unpriced Service",
            "description": "A service missing its price.",
            "duration_minutes": 60,
            "service_type": "Store",
            "status": "Draft",
        }

        for service_data in (payload, {**payload, "price": ""}):
            with self.subTest(price=service_data.get("price", "<missing>")):
                response = self.client.post(
                    "/api/vendor/services/",
                    service_data,
                    format="multipart",
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["price"], ["Price is required."])

        self.assertFalse(Service.objects.filter(title="Unpriced Service").exists())

    def test_categories_endpoint_returns_service_fallback(self):
        response = self.client.get("/api/categories/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(item["title"] == "Test Category" for item in response.data))

    def test_categories_endpoint_keeps_service_categories_after_new_category_is_created(self):
        self.authenticate(self.vendor_user)
        create_response = self.client.post(
            "/api/categories/",
            {"title": "New Category"},
            format="multipart",
        )
        self.assertEqual(create_response.status_code, 201)

        response = self.client.get("/api/categories/")
        self.assertEqual(response.status_code, 200)
        titles = {item["title"] for item in response.data}

        self.assertIn("New Category", titles)
        self.assertIn("Test Category", titles)

    def test_deleting_service_keeps_its_category_permanent(self):
        self.authenticate(self.vendor_user)
        create_response = self.client.post(
            "/api/vendor/services/",
            {
                "title": "Permanent Category Service",
                "description": "Test service",
                "price": "100.00",
                "duration_minutes": 60,
                "service_type": "Store",
                "category_id": "Permanent Category",
                "status": "Draft",
            },
            format="multipart",
        )
        self.assertEqual(create_response.status_code, 201)
        self.assertTrue(Category.objects.filter(title="Permanent Category").exists())

        delete_response = self.client.delete(
            f"/api/vendor/services/{create_response.data['sid']}/"
        )
        self.assertEqual(delete_response.status_code, 204)
        self.assertTrue(Category.objects.filter(title="Permanent Category").exists())

        categories_response = self.client.get("/api/categories/")
        self.assertEqual(categories_response.status_code, 200)
        self.assertIn(
            "Permanent Category",
            {item["title"] for item in categories_response.data},
        )

    def test_first_vendor_category_photo_is_preserved_from_other_vendors(self):
        self.authenticate(self.vendor_user)
        second_vendor_user = user.objects.create_user(
            email="second-vendor@example.test",
            username="second-vendor",
            password="Strong-Password-123!",
        )
        profile.objects.create(
            user=second_vendor_user,
            full_name="Second Vendor",
            mobile="9800000013",
            user_type="Vendor",
        )
        vendor.objects.create(
            user=second_vendor_user,
            store_name="Second Studio",
            verification_status="Verified",
        )

        def category_photo(name, color):
            image_data = BytesIO()
            Image.new("RGB", (16, 16), color=color).save(image_data, format="JPEG")
            return SimpleUploadedFile(name, image_data.getvalue(), content_type="image/jpeg")

        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            first_photo = category_photo("first.jpg", "red")
            first_photo_content = first_photo.read()
            first_photo.seek(0)
            first_response = self.client.post(
                "/api/categories/",
                {
                    "title": "First Vendor Category",
                    "image": first_photo,
                },
                format="multipart",
            )
            category = Category.objects.get(title="First Vendor Category")
            original_image_name = category.image.name
            original_backup_name = category.original_image.name
            self.assertEqual(first_response.status_code, 201, first_response.data)
            self.assertNotEqual(original_image_name, original_backup_name)
            with category.original_image.open("rb") as original_file:
                self.assertEqual(original_file.read(), first_photo_content)

            self.authenticate(second_vendor_user)
            service_response = self.client.post(
                "/api/vendor/services/",
                {
                    "title": "Second Vendor Service",
                    "price": "100.00",
                    "duration_minutes": "60",
                    "service_type": "Store",
                    "category_id": "First Vendor Category",
                    "status": "Draft",
                    "thumbnail": category_photo("second-vendor.jpg", "blue"),
                },
                format="multipart",
            )
            duplicate_response = self.client.post(
                "/api/categories/",
                {
                    "title": " first vendor category ",
                    "image": category_photo("replacement.jpg", "blue"),
                },
                format="multipart",
            )
            put_response = self.client.put(
                "/api/categories/",
                {"title": "First Vendor Category", "image": "replacement"},
                format="multipart",
            )
            patch_response = self.client.patch(
                "/api/categories/",
                {"title": "First Vendor Category", "image": "replacement"},
                format="multipart",
            )
            delete_response = self.client.delete("/api/categories/")

            restore_url = f"/api/admin/categories/{category.pk}/restore-image/"
            image_admin_url = f"/api/admin/categories/{category.pk}/image/"
            vendor_restore_response = self.client.post(restore_url, {}, format="json")
            vendor_update_response = self.client.put(
                image_admin_url,
                {"image": category_photo("vendor-replacement.jpg", "green")},
                format="multipart",
            )
            staff_without_category_permission = user.objects.create_user(
                email="limited-staff@example.test",
                username="limited-staff",
                password="Strong-Password-123!",
                is_staff=True,
            )
            self.client.force_authenticate(user=staff_without_category_permission)
            limited_staff_response = self.client.post(restore_url, {}, format="json")

            self.client.force_authenticate(user=None)
            anonymous_restore_response = self.client.post(restore_url, {}, format="json")
            self.assertEqual(service_response.status_code, 201, service_response.data)
            self.assertEqual(duplicate_response.status_code, 400)
            self.assertEqual(put_response.status_code, 405)
            self.assertEqual(patch_response.status_code, 405)
            self.assertEqual(delete_response.status_code, 405)
            self.assertEqual(vendor_restore_response.status_code, 403)
            self.assertEqual(vendor_update_response.status_code, 403)
            self.assertEqual(limited_staff_response.status_code, 403)
            self.assertEqual(anonymous_restore_response.status_code, 403)

            category.refresh_from_db()
            self.assertEqual(category.image.name, original_image_name)
            self.assertEqual(category.original_image.name, original_backup_name)

            admin_user = user.objects.create_user(
                email="category-admin@example.test",
                username="category-admin",
                password="Strong-Password-123!",
                is_staff=True,
                is_superuser=True,
            )
            self.client.force_authenticate(user=admin_user)
            invalid_admin_update_response = self.client.put(
                image_admin_url,
                {
                    "image": SimpleUploadedFile(
                        "invalid.jpg",
                        b"not an image",
                        content_type="image/jpeg",
                    ),
                },
                format="multipart",
            )
            category.refresh_from_db()
            self.assertEqual(invalid_admin_update_response.status_code, 400)
            self.assertEqual(category.image.name, original_image_name)

            admin_update_response = self.client.put(
                image_admin_url,
                {"image": category_photo("admin-replacement.jpg", "green")},
                format="multipart",
            )
            category.refresh_from_db()
            self.assertEqual(admin_update_response.status_code, 200, admin_update_response.data)
            self.assertNotEqual(category.image.name, original_image_name)
            self.assertEqual(category.original_image.name, original_backup_name)

            admin_restore_response = self.client.post(restore_url, {}, format="json")
            category.refresh_from_db()
            self.assertEqual(admin_restore_response.status_code, 200, admin_restore_response.data)
            self.assertEqual(category.image.name, original_backup_name)
            with category.image.open("rb") as restored_file:
                self.assertEqual(restored_file.read(), first_photo_content)
            categories_response = self.client.get("/api/categories/")
            category_response = next(
                item for item in categories_response.data
                if item["title"] == "First Vendor Category"
            )
            self.assertEqual(category_response["image"], category.image.url)
            self.assertTrue(admin.site.is_registered(Category))

    def test_category_image_does_not_fall_back_to_service_photos(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            self.service.thumbnail = SimpleUploadedFile(
                "service-only.jpg",
                b"service image",
                content_type="image/jpeg",
            )
            self.service.save(update_fields=["thumbnail"])
            managed_category = Category.objects.create(
                title="Admin Managed Category",
                image=SimpleUploadedFile(
                    "admin-category.jpg",
                    b"admin category image",
                    content_type="image/jpeg",
                ),
            )

            response = self.client.get("/api/categories/")

            self.assertEqual(response.status_code, 200)
            categories = {item["title"]: item for item in response.data}
            self.assertIsNone(categories["Test Category"]["image"])
            self.assertEqual(
                categories["Admin Managed Category"]["image"],
                managed_category.image.url,
            )

    def test_legacy_category_without_recorded_original_is_not_restored_from_guess(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            category = Category.objects.create(
                title="Legacy Category",
                image=SimpleUploadedFile(
                    "legacy-current.jpg",
                    b"legacy current image",
                    content_type="image/jpeg",
                ),
            )
            original_current_image = category.image.name
            Category.objects.filter(pk=category.pk).update(original_image="")
            self.client.force_authenticate(user=user.objects.create_user(
                email="legacy-admin@example.test",
                username="legacy-admin",
                password="Strong-Password-123!",
                is_staff=True,
                is_superuser=True,
            ))

            response = self.client.post(
                f"/api/admin/categories/{category.pk}/restore-image/",
                {},
                format="json",
            )

            category.refresh_from_db()
            self.assertEqual(response.status_code, 409)
            self.assertEqual(category.image.name, original_current_image)
            self.assertFalse(category.original_image)

    @override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    })
    def test_category_admin_registers_review_and_restore_controls(self):
        Category.objects.create(title="Legacy Admin Category")
        admin_user = user.objects.create_user(
            email="category-review-admin@example.test",
            username="category-review-admin",
            password="Strong-Password-123!",
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(admin_user)

        response = self.client.get("/admin/store/category/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Original unknown - review required")
        self.assertContains(response, "Restore selected categories to their original images")

    def test_vendor_cannot_create_duplicate_category(self):
        self.authenticate(self.vendor_user)
        first_response = self.client.post(
            "/api/categories/",
            {"title": "Hair Care"},
            format="multipart",
        )
        duplicate_response = self.client.post(
            "/api/categories/",
            {"title": "  hair care  "},
            format="multipart",
        )
        duplicate_slug_response = self.client.post(
            "/api/categories/",
            {"title": "haIr-care"},
            format="multipart",
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(duplicate_response.status_code, 400)
        self.assertEqual(duplicate_slug_response.status_code, 400)
        self.assertIn("title", duplicate_response.data)
        self.assertEqual(Category.objects.filter(slug="hair-care").count(), 1)

    def test_vendor_category_rejects_invalid_original_image(self):
        self.authenticate(self.vendor_user)
        response = self.client.post(
            "/api/categories/",
            {
                "title": "Invalid Image Category",
                "image": SimpleUploadedFile(
                    "invalid.jpg",
                    b"not an image",
                    content_type="image/jpeg",
                ),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("image", response.data)
        self.assertFalse(Category.objects.filter(title="Invalid Image Category").exists())

    def test_vendor_category_name_allows_only_letters_and_spaces(self):
        self.authenticate(self.vendor_user)
        for title in ("Hair@Care", "Hair Care 2", "Hair-Care"):
            with self.subTest(title=title):
                response = self.client.post(
                    "/api/categories/",
                    {"title": title},
                    format="multipart",
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("title", response.data)

        self.assertFalse(Category.objects.exists())

    def test_profile_rejects_non_image_upload(self):
        self.authenticate(self.customer)
        image = SimpleUploadedFile("profile.png", b"not an image", content_type="image/png")
        response = self.client.patch(
            "/api/auth/profile/",
            {"image": image},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.customer.profile.image.name, "default-user.jpeg")

    def test_image_upload_size_limit_is_enforced(self):
        image = SimpleUploadedFile(
            "oversized.png",
            b"x" * (MAX_IMAGE_UPLOAD_SIZE + 1),
            content_type="image/png",
        )
        with self.assertRaises(APIValidationError):
            validate_image_upload(image, "image")

    def test_vendor_profile_rejects_invalid_document_without_partial_update(self):
        self.authenticate(self.vendor_user)
        document = SimpleUploadedFile("certificate.pdf", b"not a PDF", content_type="application/pdf")
        response = self.client.patch(
            "/api/vendor/profile/",
            {"store_name": "Changed Studio", "document": document},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.store_name, "Test Studio")

    def test_vendor_profile_accepts_pdf_document(self):
        admin_user = user.objects.create_user(
            email="document-admin@example.test",
            username="document-admin",
            password="Strong-Password-123!",
            is_staff=True,
        )
        self.authenticate(self.vendor_user)
        document = SimpleUploadedFile(
            "certificate.pdf",
            b"%PDF-1.4\n% vendor certificate test",
            content_type="application/pdf",
        )
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.patch(
                    "/api/vendor/profile/",
                    {"document": document},
                    format="multipart",
                )
        self.assertEqual(response.status_code, 200)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.document.name, "images/certificate.pdf")
        self.assertEqual(self.vendor.verification_status, "Verified")
        self.assertEqual(Notification.objects.filter(user=admin_user).count(), 0)

    def test_vendor_opening_hours_are_visible_on_public_profile(self):
        self.authenticate(self.vendor_user)
        operating_days = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        response = self.client.patch(
            "/api/vendor/profile/",
            {
                "opening_time": "08:00",
                "closing_time": "20:00",
                "operating_days": json.dumps(operating_days),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.vendor.refresh_from_db()
        self.assertEqual(self.vendor.opening_time.strftime("%H:%M"), "08:00")
        self.assertEqual(self.vendor.closing_time.strftime("%H:%M"), "20:00")
        self.assertEqual(self.vendor.operating_days, operating_days)

        public_response = self.client.get(f"/api/vendors/{self.vendor.slug}/")
        self.assertEqual(public_response.status_code, 200)
        self.assertTrue(public_response.data["opening_time"].startswith("08:00"))
        self.assertTrue(public_response.data["closing_time"].startswith("20:00"))
        self.assertEqual(public_response.data["operating_days"], operating_days)

        service_response = self.client.get("/api/services/test-service/")
        self.assertEqual(service_response.status_code, 200)
        self.assertTrue(service_response.data["vendor"]["opening_time"].startswith("08:00"))
        self.assertTrue(service_response.data["vendor"]["closing_time"].startswith("20:00"))
        self.assertEqual(service_response.data["vendor"]["operating_days"], operating_days)

    def test_vendor_opening_hours_reject_invalid_schedule(self):
        self.authenticate(self.vendor_user)
        response = self.client.patch(
            "/api/vendor/profile/",
            {
                "opening_time": "08:00",
                "closing_time": "20:00",
                "operating_days": json.dumps(["Sunday", "Funday"]),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("operating_days", response.data)
        self.vendor.refresh_from_db()
        self.assertIsNone(self.vendor.opening_time)
        self.assertIsNone(self.vendor.closing_time)
        self.assertEqual(self.vendor.operating_days, [])

    def test_vendor_opening_hours_require_a_complete_schedule(self):
        self.authenticate(self.vendor_user)
        missing_closing_time = self.client.patch(
            "/api/vendor/profile/",
            {
                "opening_time": "08:00",
                "operating_days": json.dumps(["Sunday"]),
            },
            format="multipart",
        )
        missing_open_days = self.client.patch(
            "/api/vendor/profile/",
            {
                "opening_time": "08:00",
                "closing_time": "20:00",
                "operating_days": "[]",
            },
            format="multipart",
        )

        self.assertEqual(missing_closing_time.status_code, 400)
        self.assertIn("closing_time", missing_closing_time.data)
        self.assertEqual(missing_open_days.status_code, 400)
        self.assertIn("operating_days", missing_open_days.data)

    def test_weak_registration_password_is_rejected(self):
        response = self.client.post(
            "/api/auth/register/",
            {
                "email": "weak@example.test",
                "username": "weak",
                "password": "123",
                "password2": "123",
                "full_name": "Weak Password",
                "mobile": "9800000003",
                "user_type": "Customer",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)

    def test_paid_customer_cancellation_refunds_financial_state(self):
        self.authenticate(self.customer)
        booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2026-12-25",
            scheduled_time="12:00",
            payment_method="Khalti",
            payment_status="Paid",
            total=Decimal("100.00"),
        )
        response = self.client.post(
            f"/api/bookings/{booking.bid}/cancel/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.booking_status, "Cancelled")
        self.assertEqual(booking.payment_status, "Refunded")
        self.assertEqual(booking.commission_amount, Decimal("0.00"))
        self.assertEqual(booking.vendor_amount, Decimal("0.00"))

    def test_khalti_booking_must_use_payment_checkout(self):
        self.authenticate(self.customer)
        response = self.client.post(
            "/api/bookings/",
            {
                "service_id": self.service.pk,
                "scheduled_date": "2030-12-25",
                "scheduled_time": "12:00",
                "service_type": "Home",
                "payment_method": "Khalti",
                "address": "Test address",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Booking.objects.filter(customer=self.customer).exists())

    def test_khalti_checkout_rejects_vendor_and_preserves_cash_booking(self):
        self.authenticate(self.vendor_user)
        forbidden = self.client.post(
            "/api/payments/khalti/initiate/",
            {
                "service_id": self.service.pk,
                "scheduled_date": "2030-12-25",
                "scheduled_time": "12:00",
                "service_type": "Home",
            },
            format="json",
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertFalse(Booking.objects.exists())

        self.authenticate(self.customer)
        cash_booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            payment_method="COD",
        )
        response = self.client.post(
            "/api/payments/khalti/initiate/",
            {"booking_id": cash_booking.id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Booking.objects.filter(pk=cash_booking.pk).exists())

    def test_cash_booking_notifies_vendor_immediately(self):
        self.authenticate(self.customer)
        response = self.client.post(
            "/api/bookings/",
            {
                "service_id": self.service.pk,
                "scheduled_date": "2030-12-25",
                "scheduled_time": "12:00",
                "service_type": "Home",
                "payment_method": "COD",
                "address": "Test address",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(
            Notification.objects.filter(
                user=self.vendor_user,
                notification_type="Booking",
                message__startswith="New Order:",
            ).exists()
        )

    def test_payout_and_dispute_requests_notify_admin(self):
        admin_user = user.objects.create_user(
            email="alerts-admin@example.test",
            username="alerts-admin",
            password="Strong-Password-123!",
            is_staff=True,
        )
        booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            booking_status="Completed",
            payment_status="Paid",
            total=Decimal("100.00"),
        )

        self.authenticate(self.vendor_user)
        payout_response = self.client.post(
            "/api/vendor/payouts/",
            {"amount": "25.00"},
            format="json",
        )
        self.assertEqual(payout_response.status_code, 201, payout_response.data)
        self.assertTrue(
            Notification.objects.filter(
                user=admin_user,
                message__startswith="New payout request",
            ).exists()
        )

        self.authenticate(self.customer)
        dispute_response = self.client.post(
            "/api/disputes/",
            {
                "booking": booking.bid,
                "reason": "Safety issue",
                "description": "Please review this completed service.",
            },
            format="json",
        )
        self.assertEqual(dispute_response.status_code, 201, dispute_response.data)
        self.assertTrue(
            Notification.objects.filter(
                user=admin_user,
                message__startswith="New dispute raised",
            ).exists()
        )

    def test_cancelled_booking_rejects_dispute(self):
        self.authenticate(self.customer)
        booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2026-12-25",
            scheduled_time="12:00",
            booking_status="Cancelled",
        )
        response = self.client.post(
            "/api/disputes/",
            {
                "booking": booking.bid,
                "reason": "Safety issue",
                "description": "Test description",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_confirmed_booking_cannot_be_reviewed(self):
        self.authenticate(self.customer)
        booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2026-12-25",
            scheduled_time="12:00",
            booking_status="Confirmed",
        )
        response = self.client.post(
            f"/api/services/{self.service.slug}/reviews/",
            {
                "booking": booking.bid,
                "rating": 5,
                "review": "Too early",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_logout_invalidates_existing_access_token(self):
        login = self.client.post(
            "/api/auth/login/",
            {"email": self.customer.email, "password": "Strong-Password-123!"},
            format="json",
        )
        access = login.data["access"]
        refresh = login.data["refresh"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        logout_response = self.client.post(
            "/api/auth/logout/",
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(logout_response.status_code, 204)
        current_response = self.client.get("/api/auth/user/")
        self.assertEqual(current_response.status_code, 401)

    def test_valid_registration_and_duplicate_email(self):
        registration = {
            "email": "new-customer@example.test",
            "username": "new-customer",
            "password": "Strong-Password-123!",
            "password2": "Strong-Password-123!",
            "full_name": "New Customer",
            "mobile": "9800000003",
            "user_type": "Customer",
        }
        response = self.client.post("/api/auth/register/", registration, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertIn("access", response.data)
        self.assertEqual(
            profile.objects.get(user__email=registration["email"]).user_type,
            "Customer",
        )

        duplicate = self.client.post("/api/auth/register/", registration, format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("email", duplicate.data)

    def test_jwt_refresh_returns_a_usable_access_token(self):
        login = self.client.post(
            "/api/auth/login/",
            {"email": self.customer.email, "password": "Strong-Password-123!"},
            format="json",
        )
        refresh = self.client.post(
            "/api/auth/token/refresh/",
            {"refresh": login.data["refresh"]},
            format="json",
        )
        self.assertEqual(refresh.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.data['access']}")
        self.assertEqual(self.client.get("/api/auth/user/").status_code, 200)

    def test_customer_and_vendor_api_permissions_are_enforced(self):
        self.client.credentials()
        self.assertEqual(self.client.get("/api/auth/user/").status_code, 401)

        self.authenticate(self.customer)
        self.assertEqual(self.client.get("/api/vendor/services/").status_code, 404)

        self.authenticate(self.vendor_user)
        response = self.client.post(
            "/api/bookings/",
            {
                "service_id": self.service.id,
                "scheduled_date": "2026-12-30",
                "scheduled_time": "12:00",
                "service_type": "Store",
                "payment_method": "COD",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_vendor_booking_list_hides_unpaid_khalti_and_allows_paid_decline(self):
        self.authenticate(self.vendor_user)
        self.customer.profile.address = "42 Sample Street"
        self.customer.profile.save(update_fields=["address"])
        unpaid_khalti = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="12:00",
            payment_method="Khalti",
            payment_status="Processing",
            total=Decimal("100.00"),
        )
        cash_booking = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="13:00",
            address="Customer requested address",
            note="Please call on arrival",
            payment_method="COD",
            payment_status="Processing",
            total=Decimal("100.00"),
        )
        paid_khalti = Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2030-12-25",
            scheduled_time="14:00",
            payment_method="Khalti",
            payment_status="Paid",
            total=Decimal("100.00"),
        )

        response = self.client.get("/api/vendor/bookings/")
        self.assertEqual(response.status_code, 200)
        visible_bids = {item["bid"] for item in response.data}
        self.assertNotIn(unpaid_khalti.bid, visible_bids)
        self.assertIn(cash_booking.bid, visible_bids)
        self.assertIn(paid_khalti.bid, visible_bids)
        cash_booking_data = next(
            item for item in response.data if item["bid"] == cash_booking.bid
        )
        self.assertEqual(cash_booking_data["customer"]["email"], self.customer.email)
        self.assertEqual(
            cash_booking_data["customer"]["profile"]["full_name"],
            "Test Customer",
        )
        self.assertEqual(
            cash_booking_data["customer"]["profile"]["mobile"],
            "9800000001",
        )
        self.assertEqual(
            cash_booking_data["customer"]["profile"]["address"],
            "42 Sample Street",
        )
        self.assertEqual(cash_booking_data["address"], "Customer requested address")
        self.assertEqual(cash_booking_data["note"], "Please call on arrival")

        decline_response = self.client.post(
            f"/api/vendor/bookings/{paid_khalti.bid}/decline/",
            {"decline_reason": "No staff available"},
            format="json",
        )
        self.assertEqual(decline_response.status_code, 200, decline_response.data)
        paid_khalti.refresh_from_db()
        self.assertEqual(paid_khalti.booking_status, "Declined")
        self.assertEqual(paid_khalti.payment_status, "Refunded")

    @staticmethod
    def set_khalti_response(mock_urlopen, payload):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        mock_urlopen.return_value = response

    def create_khalti_booking(self, pidx="sandbox-pidx", payment_status="Processing"):
        return Booking.objects.create(
            customer=self.customer,
            service=self.service,
            scheduled_date="2026-12-30",
            scheduled_time="12:00",
            payment_method="Khalti",
            payment_status=payment_status,
            total=Decimal("100.00"),
            khalti_pidx=pidx,
        )

    def test_khalti_payment_initiation_uses_configured_sandbox_response(self):
        self.authenticate(self.customer)
        booking = self.create_khalti_booking()
        payload = {
            "pidx": "sandbox-pidx",
            "payment_url": "https://sandbox.example/pay/sandbox-pidx",
            "purchase_order_id": f"booking-{booking.id}",
        }
        with override_settings(
            KHALTI_SECRET_KEY="sandbox-test-key",
            KHALTI_BASE_URL="https://sandbox.example/api/v2/",
        ), patch("api.views.urllib_request.urlopen") as mock_urlopen:
            self.set_khalti_response(mock_urlopen, payload)
            response = self.client.post(
                "/api/payments/khalti/initiate/",
                {"booking_id": booking.id},
                format="json",
            )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["payment_url"], payload["payment_url"])
        request_payload = json.loads(mock_urlopen.call_args.args[0].data.decode())
        self.assertEqual(request_payload["amount"], 10000)
        booking.refresh_from_db()
        self.assertEqual(booking.payment_status, "Processing")
        self.assertEqual(booking.khalti_pidx, "sandbox-pidx")

    def test_khalti_checkout_creates_booking_only_when_initiation_succeeds(self):
        self.authenticate(self.customer)
        booking_data = {
            "service_id": self.service.pk,
            "scheduled_date": "2030-12-25",
            "scheduled_time": "12:00",
            "service_type": "Home",
            "payment_method": "Khalti",
            "address": "Test address",
        }
        with override_settings(
            KHALTI_SECRET_KEY="sandbox-test-key",
            KHALTI_BASE_URL="https://sandbox.example/api/v2/",
        ), patch("api.views.urllib_request.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = URLError("Khalti is unavailable")
            failed = self.client.post(
                "/api/payments/khalti/initiate/",
                booking_data,
                format="json",
            )

        self.assertEqual(failed.status_code, 503)
        self.assertIn("use cash on service", failed.data["error"])
        self.assertFalse(Booking.objects.filter(customer=self.customer).exists())
        self.assertFalse(Notification.objects.filter(user=self.vendor_user).exists())

        payload = {
            "pidx": "sandbox-new-pidx",
            "payment_url": "https://sandbox.example/pay/sandbox-new-pidx",
            "purchase_order_id": "booking-new",
        }
        with override_settings(
            KHALTI_SECRET_KEY="sandbox-test-key",
            KHALTI_BASE_URL="https://sandbox.example/api/v2/",
        ), patch("api.views.urllib_request.urlopen") as mock_urlopen:
            self.set_khalti_response(mock_urlopen, payload)
            started = self.client.post(
                "/api/payments/khalti/initiate/",
                booking_data,
                format="json",
            )

        self.assertEqual(started.status_code, 200, started.data)
        self.assertTrue(Booking.objects.filter(customer=self.customer, khalti_pidx="sandbox-new-pidx").exists())
        self.assertFalse(Notification.objects.filter(user=self.vendor_user).exists())

    def test_khalti_callback_checks_payment_identity_amount_and_duplicates(self):
        self.authenticate(self.customer)
        booking = self.create_khalti_booking()
        callback_url = "/api/payments/khalti/callback/"
        expected_purchase_order = f"booking-{booking.id}"
        with override_settings(
            KHALTI_SECRET_KEY="sandbox-test-key",
            KHALTI_BASE_URL="https://sandbox.example/api/v2/",
            FRONTEND_URL="http://localhost:5173",
        ), patch("api.views.urllib_request.urlopen") as mock_urlopen:
            self.set_khalti_response(mock_urlopen, {
                "pidx": "sandbox-pidx",
                "total_amount": 9999,
                "status": "Completed",
                "transaction_id": "sandbox-transaction",
            })
            wrong_amount = self.client.get(
                callback_url,
                {"pidx": "sandbox-pidx", "purchase_order_id": expected_purchase_order},
            )
            self.assertIn("/payment/failure", wrong_amount["Location"])
            booking.refresh_from_db()
            self.assertEqual(booking.payment_status, "Processing")

            self.set_khalti_response(mock_urlopen, {
                "pidx": "another-pidx",
                "total_amount": 10000,
                "status": "Completed",
                "transaction_id": "sandbox-transaction",
            })
            wrong_pidx = self.client.get(
                callback_url,
                {"pidx": "sandbox-pidx", "purchase_order_id": expected_purchase_order},
            )
            self.assertIn("/payment/failure", wrong_pidx["Location"])
            booking.refresh_from_db()
            self.assertEqual(booking.payment_status, "Processing")

            completed_payload = {
                "pidx": "sandbox-pidx",
                "total_amount": 10000,
                "status": "Completed",
                "transaction_id": "sandbox-transaction",
            }
            self.set_khalti_response(mock_urlopen, completed_payload)
            success = self.client.get(
                callback_url,
                {"pidx": "sandbox-pidx", "purchase_order_id": expected_purchase_order},
            )
            self.assertIn("/payment/success", success["Location"])
            booking.refresh_from_db()
            self.assertEqual(booking.payment_status, "Paid")
            self.assertEqual(booking.khalti_txn_id, "sandbox-transaction")
            self.assertTrue(
                Notification.objects.filter(
                    user=self.vendor_user,
                    notification_type="Booking",
                    message__startswith="New Order:",
                ).exists()
            )

            notification_count = Notification.objects.count()
            self.set_khalti_response(mock_urlopen, completed_payload)
            duplicate = self.client.get(
                callback_url,
                {"pidx": "sandbox-pidx", "purchase_order_id": expected_purchase_order},
            )
            self.assertIn("/payment/success", duplicate["Location"])
            self.assertEqual(Notification.objects.count(), notification_count)

    def test_khalti_cancelled_callback_discards_unpaid_booking(self):
        self.authenticate(self.customer)
        booking = self.create_khalti_booking()
        with override_settings(
            KHALTI_SECRET_KEY="sandbox-test-key",
            KHALTI_BASE_URL="https://sandbox.example/api/v2/",
            FRONTEND_URL="http://localhost:5173",
        ), patch("api.views.urllib_request.urlopen") as mock_urlopen:
            self.set_khalti_response(mock_urlopen, {
                "pidx": "sandbox-pidx",
                "total_amount": 10000,
                "status": "User canceled",
                "transaction_id": None,
            })
            response = self.client.get(
                "/api/payments/khalti/callback/",
                {"pidx": "sandbox-pidx"},
            )

        self.assertIn("/payment/failure", response["Location"])
        self.assertFalse(Booking.objects.filter(pk=booking.pk).exists())
        self.assertFalse(Notification.objects.filter(user=self.vendor_user).exists())

    def test_khalti_refund_callback_reverses_vendor_finance_once(self):
        self.authenticate(self.customer)
        booking = self.create_khalti_booking(payment_status="Paid")
        self.assertGreater(booking.vendor_amount, Decimal("0.00"))
        payload = {
            "pidx": "sandbox-pidx",
            "total_amount": 10000,
            "status": "Refunded",
            "transaction_id": "sandbox-transaction",
        }
        with override_settings(
            KHALTI_SECRET_KEY="sandbox-test-key",
            KHALTI_BASE_URL="https://sandbox.example/api/v2/",
            FRONTEND_URL="http://localhost:5173",
        ), patch("api.views.urllib_request.urlopen") as mock_urlopen:
            self.set_khalti_response(mock_urlopen, payload)
            response = self.client.get(
                "/api/payments/khalti/callback/",
                {"pidx": "sandbox-pidx"},
            )
            self.assertIn("/payment/failure", response["Location"])
            booking.refresh_from_db()
            self.assertEqual(booking.payment_status, "Refunded")
            self.assertEqual(booking.vendor_amount, Decimal("0.00"))
            self.assertEqual(booking.commission_amount, Decimal("0.00"))
            notification_count = Notification.objects.count()

            self.set_khalti_response(mock_urlopen, payload)
            self.client.get("/api/payments/khalti/callback/", {"pidx": "sandbox-pidx"})
            self.assertEqual(Notification.objects.count(), notification_count)


class ServicePhotoAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.customer = user.objects.create_user(
            email="photo-customer@example.test",
            username="photo-customer",
            password="Strong-Password-123!",
        )
        profile.objects.create(
            user=self.customer,
            full_name="Photo Customer",
            mobile="9800000011",
            user_type="Customer",
        )
        self.vendor_user = user.objects.create_user(
            email="photo-vendor@example.test",
            username="photo-vendor",
            password="Strong-Password-123!",
        )
        profile.objects.create(
            user=self.vendor_user,
            full_name="Photo Vendor",
            mobile="9800000012",
            user_type="Vendor",
        )
        vendor.objects.create(
            user=self.vendor_user,
            store_name="Photo Studio",
            email="photo-vendor@example.test",
            verification_status="Verified",
        )
        media_directory = TemporaryDirectory()
        self.addCleanup(media_directory.cleanup)
        media_settings = override_settings(MEDIA_ROOT=media_directory.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

    def authenticate_vendor(self):
        response = self.client.post(
            "/api/auth/login/",
            {"email": self.vendor_user.email, "password": "Strong-Password-123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")

    def uploaded_image(self, name):
        image_file = BytesIO()
        Image.new("RGB", (48, 36), color="pink").save(image_file, format="JPEG")
        return SimpleUploadedFile(name, image_file.getvalue(), content_type="image/jpeg")

    def test_vendor_can_upload_replace_reorder_and_remove_service_photos(self):
        self.authenticate_vendor()
        manifest = [
            {"upload_index": 0, "focal_x": 45, "focal_y": 38, "is_primary": False},
            {"upload_index": 1, "focal_x": 61, "focal_y": 24, "is_primary": True},
        ]
        response = self.client.post(
            "/api/vendor/services/",
            {
                "title": "Bridal makeup",
                "description": "Makeup for special occasions.",
                "price": "100.00",
                "duration_minutes": "90",
                "service_type": "Store",
                "status": "Published",
                "photo_manifest": json.dumps(manifest),
                "photos": [self.uploaded_image("first.jpg"), self.uploaded_image("cover.jpg")],
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data["images"]), 2)
        cover = next(photo for photo in response.data["images"] if photo["is_primary"])
        self.assertEqual(response.data["thumbnail"], cover["image"])
        self.assertEqual(cover["focal_x"], 61)
        self.assertEqual(cover["focal_y"], 24)

        public_response = self.client.get(f"/api/services/{response.data['slug']}/")
        self.assertEqual(public_response.status_code, 200)
        self.assertEqual(len(public_response.data["images"]), 2)
        self.assertEqual(public_response.data["thumbnail"], cover["image"])

        other_photo = next(photo for photo in response.data["images"] if photo["id"] != cover["id"])
        service_url = f"/api/vendor/services/{response.data['sid']}/"
        reorder_response = self.client.patch(
            service_url,
            {
                "photo_manifest": json.dumps([
                    {**cover, "upload_index": None, "is_primary": True},
                    {**other_photo, "upload_index": None, "is_primary": False},
                ]),
            },
            format="multipart",
        )
        self.assertEqual(reorder_response.status_code, 200, reorder_response.data)
        self.assertEqual(
            [photo["id"] for photo in reorder_response.data["images"]],
            [cover["id"], other_photo["id"]],
        )

        replacement_manifest = [{
            "id": cover["id"],
            "upload_index": 0,
            "focal_x": 52,
            "focal_y": 31,
            "is_primary": True,
        }]
        update_response = self.client.patch(
            service_url,
            {
                "photo_manifest": json.dumps(replacement_manifest),
                "photos": self.uploaded_image("replacement.jpg"),
            },
            format="multipart",
        )
        self.assertEqual(update_response.status_code, 200, update_response.data)
        self.assertEqual(len(update_response.data["images"]), 1)
        self.assertEqual(update_response.data["images"][0]["focal_y"], 31)
        self.assertTrue(ServiceImage.objects.filter(service__sid=response.data["sid"]).exists())

        remove_response = self.client.patch(
            service_url,
            {"photo_manifest": "[]"},
            format="multipart",
        )
        self.assertEqual(remove_response.status_code, 200, remove_response.data)
        self.assertEqual(remove_response.data["images"], [])
        self.assertIsNone(remove_response.data["thumbnail"])

    def test_existing_single_thumbnail_upload_still_works(self):
        self.authenticate_vendor()
        response = self.client.post(
            "/api/vendor/services/",
            {
                "title": "Hair styling",
                "description": "A traditional single-image upload.",
                "price": "50.00",
                "duration_minutes": "60",
                "service_type": "Store",
                "status": "Draft",
                "thumbnail": self.uploaded_image("thumbnail.jpg"),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data["images"]), 1)
        self.assertTrue(response.data["images"][0]["is_primary"])
        self.assertEqual(response.data["thumbnail"], response.data["images"][0]["image"])
