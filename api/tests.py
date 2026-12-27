import json
from io import BytesIO
from tempfile import TemporaryDirectory
from decimal import Decimal
from urllib.error import URLError
from unittest.mock import MagicMock, patch

from django.contrib import admin
from django.contrib.admin.sites import AdminSite
from django.conf import settings as django_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.exceptions import ValidationError as APIValidationError
from rest_framework.test import APIClient

from api.views import MAX_IMAGE_UPLOAD_SIZE, validate_image_upload
from store.models import Booking, Category, Service, ServiceImage
from userauth.models import Notification, profile, user
from vendor.admin import VendorAdmin
from vendor.models import vendor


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

    def test_category_rejects_non_image_upload(self):
        self.authenticate(self.vendor_user)
        image = SimpleUploadedFile("category.png", b"not an image", content_type="image/png")
        response = self.client.post(
            "/api/categories/",
            {"title": "Invalid Image Category", "image": image},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Category.objects.filter(title="Invalid Image Category").exists())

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