from datetime import date, time

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from store.models import Booking, Service, ServiceReview
from userauth.models import Notification, profile as ProfileModel
from vendor.models import Dispute, Payout, vendor as VendorModel


class VendorBookingCompletionNotificationTests(TestCase):
    def test_marking_booking_completed_notifies_customer(self):
        user_model = get_user_model()
        vendor_user = user_model.objects.create_user(
            username="vendor",
            email="vendor@example.com",
            password="test-password",
        )
        customer = user_model.objects.create_user(
            username="customer",
            email="customer@example.com",
            password="test-password",
        )
        vendor = VendorModel.objects.create(
            user=vendor_user,
            store_name="Glow Studio",
            is_verified=True,
            verification_status="Verified",
        )
        service = Service.objects.create(
            vendor=vendor,
            title="Hair Styling",
            slug="hair-styling",
        )
        booking = Booking.objects.create(
            customer=customer,
            service=service,
            scheduled_date=date(2026, 10, 21),
            scheduled_time=time(10, 0),
            booking_status="Confirmed",
        )
        client = APIClient()
        client.force_authenticate(user=vendor_user)

        response = client.post(
            f"/api/vendor/bookings/{booking.bid}/complete/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.booking_status, "Completed")
        notification = Notification.objects.get(user=customer, booking=booking)
        self.assertEqual(notification.notification_type, "Booking")
        self.assertIn("marked the service", notification.message)
        self.assertIn("as completed", notification.message)
        self.assertIn("If the service was not completed", notification.message)


class JazzminAdminThemeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.admin_user = user_model.objects.create_superuser(
            username="admin", email="admin@example.com", password="test-password"
        )
        cls.customer = user_model.objects.create_user(
            username="customer", email="customer@example.com", password="test-password"
        )
        cls.new_profile_user = user_model.objects.create_user(
            username="profile-user",
            email="profile-user@example.com",
            password="test-password",
        )
        cls.vendor_user = user_model.objects.create_user(
            username="vendor", email="vendor@example.com", password="test-password"
        )
        cls.profile = ProfileModel.objects.create(
            user=cls.customer,
            full_name="GlowNext Customer",
            user_type="Customer",
        )
        cls.vendor = VendorModel.objects.create(
            user=cls.vendor_user,
            store_name="Glow Studio",
            is_verified=True,
            verification_status="Verified",
        )
        cls.service = Service.objects.create(
            vendor=cls.vendor,
            title="Hair Styling",
            slug="hair-styling-admin-test",
        )
        cls.booking = Booking.objects.create(
            customer=cls.customer,
            service=cls.service,
            scheduled_date=date(2026, 10, 21),
            scheduled_time=time(10, 0),
        )
        cls.review = ServiceReview.objects.create(
            service=cls.service,
            booking=cls.booking,
            user=cls.customer,
            rating=5,
        )
        cls.payout = Payout.objects.create(vendor=cls.vendor, amount="100.00")
        cls.dispute = Dispute.objects.create(
            vendor=cls.vendor,
            booking=cls.booking,
            customer=cls.customer,
            reason="Other",
        )

    def test_admin_pages_load_with_custom_theme_stylesheet(self):
        self.client.force_login(self.admin_user)
        model_admin_pages = (
            "userauth_user",
            "userauth_profile",
            "vendor_vendor",
            "vendor_payout",
            "vendor_dispute",
            "store_service",
            "store_booking",
            "store_servicereview",
        )

        for model_name in model_admin_pages:
            with self.subTest(model=model_name):
                response = self.client.get(
                    reverse(f"admin:{model_name}_changelist")
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "/static/css/admin.css")
                self.assertContains(response, "/static/images/glownext-logo.svg")
                self.assertTrue(admin.site.is_registered(
                    response.context["cl"].model
                ))

    def test_registered_add_and_edit_forms_keep_only_the_normal_save_button(self):
        self.client.force_login(self.admin_user)
        registered_forms = (
            ("userauth_user", self.customer),
            ("userauth_profile", self.profile),
            ("vendor_vendor", self.vendor),
            ("vendor_payout", self.payout),
            ("vendor_dispute", self.dispute),
            ("store_service", self.service),
            ("store_booking", self.booking),
            ("store_servicereview", self.review),
        )

        for model_name, instance in registered_forms:
            app_label, model = model_name.split("_", 1)
            with self.subTest(model=model_name, form="add"):
                response = self.client.get(
                    reverse(f"admin:{app_label}_{model}_add")
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'name="_save"')
                self.assertNotContains(response, 'name="_addanother"')
                self.assertNotContains(response, 'name="_continue"')

            with self.subTest(model=model_name, form="change"):
                response = self.client.get(
                    reverse(
                        f"admin:{app_label}_{model}_change",
                        args=(instance.pk,),
                    )
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'name="_save"')
                self.assertNotContains(response, 'name="_addanother"')
                self.assertNotContains(response, 'name="_continue"')
                if admin.site._registry[type(instance)].has_delete_permission(
                    response.wsgi_request, instance
                ):
                    self.assertContains(response, "Delete")
                else:
                    self.assertNotContains(response, ">Delete</a>")

    def test_profile_add_and_edit_still_save(self):
        self.client.force_login(self.admin_user)
        add_url = reverse("admin:userauth_profile_add")
        response = self.client.post(
            add_url,
            {
                "user": self.new_profile_user.pk,
                "full_name": "New Customer Profile",
                "address": "Glow Street",
                "mobile": "9800000000",
                "user_type": "Customer",
                "_save": "Save",
            },
        )
        self.assertRedirects(response, reverse("admin:userauth_profile_changelist"))
        profile = ProfileModel.objects.get(user=self.new_profile_user)

        change_url = reverse(
            "admin:userauth_profile_change",
            args=(profile.pk,),
        )
        response = self.client.post(
            change_url,
            {
                "user": self.new_profile_user.pk,
                "full_name": "Updated Customer Profile",
                "address": "Glow Street",
                "mobile": "9800000000",
                "user_type": "Customer",
                "_save": "Save",
            },
        )
        self.assertRedirects(response, reverse("admin:userauth_profile_changelist"))
        profile.refresh_from_db()
        self.assertEqual(profile.full_name, "Updated Customer Profile")
