from decimal import Decimal
from pathlib import Path

from django.db import models
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import MaxValueValidator, MinValueValidator
from django.conf import settings
from shortuuid.django_fields import ShortUUIDField
from django.utils import timezone
from django.utils.text import slugify
from django_ckeditor_5.fields import CKEditor5Field

from userauth import models as user_models
from vendor import models as vendor_models

import shortuuid


STATUS = (
    ("Published", "Published"),
    ("Draft", "Draft"),
    ("Disabled", "Disabled"),
)

PAYMENT_STATUS = (
    ("Paid", "Paid"),
    ("Processing", "Processing"),
    ("Failed", "Failed"),
    ("Refunded", "Refunded"),
)

PAYMENT_METHOD = (
    ("Khalti", "Khalti"),
    ("COD", "COD"),
)

ORDER_STATUS = (
    ("Pending", "Pending"),
    ("Confirmed", "Confirmed"),
    ("Completed", "Completed"),
    ("Cancelled", "Cancelled"),
    ("Declined", "Declined"),
)

RATING = (
    (1, "★☆☆☆☆"),
    (2, "★★☆☆☆"),
    (3, "★★★☆☆"),
    (4, "★★★★☆"),
    (5, "★★★★★"),
)

SERVICE_TYPE = (
    ("Home",  "Home Visit"),
    ("Store", "Store Visit"),
    ("Both",  "Home & Store"),
)

DAY_CHOICES = (
    ("Sunday",    "Sunday"),
    ("Monday",    "Monday"),
    ("Tuesday",   "Tuesday"),
    ("Wednesday", "Wednesday"),
    ("Thursday",  "Thursday"),
    ("Friday",    "Friday"),
    ("Saturday",  "Saturday"),
)


class Category(models.Model):
    title = models.CharField(max_length=255, unique=True)
    slug = models.SlugField(blank=True, unique=True)
    image = models.FileField(upload_to="category", null=True, blank=True)
    original_image = models.FileField(
        upload_to="category/original",
        null=True,
        blank=True,
        editable=False,
    )

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        if self._state.adding and self.image and not self.original_image:
            image_file = self.image
            image_file.open("rb")
            image_content = image_file.read()
            image_file.seek(0)
            self.original_image = ContentFile(
                image_content,
                name=Path(image_file.name).name,
            )
        elif self.pk:
            original_name = type(self).objects.values_list(
                "original_image",
                flat=True,
            ).get(pk=self.pk)
            self.original_image = original_name or None
        super().save(*args, **kwargs)

    def restore_original_image(self):
        if (
            not self.original_image
            or not self.original_image.storage.exists(self.original_image.name)
        ):
            raise ValidationError("The original category image is unavailable.")
        self.image = self.original_image.name
        self.save(update_fields=["image"])

    def __str__(self):
        return self.title

    class Meta:
        ordering = ["title"]
        verbose_name_plural = "Categories"


class Service(models.Model):

    sid = ShortUUIDField(
        unique=True,
        length=10,
        max_length=20,
        alphabet="1234567890",
    )

    
    vendor = models.ForeignKey(
        vendor_models.vendor,
        on_delete=models.CASCADE,
        related_name="services",
    )

    
    category = models.CharField(max_length=255, blank=True, default="")

  
    title       = models.CharField(max_length=255)
    
    description = CKEditor5Field(config_name="extends", null=True, blank=True)
    slug        = models.SlugField(unique=True)


    price          = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)

    duration_minutes = models.PositiveIntegerField(default=60, validators=[MinValueValidator(1)])

    service_type = models.CharField(
        max_length=10,
        choices=SERVICE_TYPE,
        default="Store",
    )

    thumbnail = models.FileField(upload_to="service/thumbnail", null=True, blank=True)


    status   = models.CharField(max_length=20, choices=STATUS, default="Published")

    date    = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title

    def clean(self):
        if self._state.adding and self.vendor_id and self.vendor.verification_status != "Verified" and self.status != "Draft":
            raise ValidationError("Your vendor account is not verified. Services can be listed after your account is verified.")

    class Meta:
        ordering = ["-date"]
        verbose_name_plural = "Services"

    def save(self, *args, **kwargs):
        if self._state.adding and self.vendor_id:
            vendor = self.vendor if hasattr(self, "vendor") else vendor_models.vendor.objects.get(pk=self.vendor_id)
            if vendor.verification_status != "Verified" and self.status != "Draft":
                raise ValidationError("Your vendor account is not verified. Services can be listed after your account is verified.")
        if not self.slug:
            self.slug = slugify(self.title) + "-" + shortuuid.uuid()[:4]
        super().save(*args, **kwargs)

    @property
    def effective_price(self):
        return self.price

    @property
    def primary_image(self):
        if not hasattr(self, "_primary_image_cache"):
            images = list(self.images.all())
            self._primary_image_cache = next(
                (image for image in images if image.is_primary),
                images[0] if images else None,
            )
        return self._primary_image_cache

    @property
    def average_rating(self):
        """
        Calculates the average star rating from all active verified reviews.
        Returns 0 if no reviews exist yet.
        """
        reviews = self.reviews.filter(active=True)
        if reviews.exists():
            return round(sum(r.rating for r in reviews) / reviews.count(), 1)
        return 0

    @property
    def review_count(self):
        """Total number of visible reviews for this service."""
        return self.reviews.filter(active=True).count()

    @property
    def offers_home(self):
        """True if vendor can travel to customer's home for this service."""
        return self.service_type in ("Home", "Both")

    @property
    def offers_store(self):
        """True if customer can visit vendor's store for this service."""
        return self.service_type in ("Store", "Both")


class ServiceImage(models.Model):
    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(upload_to="service/gallery")
    position = models.PositiveIntegerField(default=0)
    is_primary = models.BooleanField(default=False)
    focal_x = models.FloatField(
        default=50,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    focal_y = models.FloatField(
        default=50,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    class Meta:
        ordering = ["position", "id"]


class Booking(models.Model):

    bid = ShortUUIDField(
        unique=True,
        length=10,
        max_length=20,
        alphabet="1234567890",
    )

    customer = models.ForeignKey(
        user_models.user,
        on_delete=models.SET_NULL,
        null=True,
        related_name="bookings",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.SET_NULL,
        null=True,
        related_name="bookings",
    )

    service_type   = models.CharField(
        max_length=10,
        choices=(("Home", "Home Visit"), ("Store", "Store Visit")),
        default="Store",
    )
 
    address        = models.TextField(null=True, blank=True)
    scheduled_date = models.DateField()
    scheduled_time = models.TimeField()
    note           = models.TextField(null=True, blank=True)

    
    booking_status = models.CharField(max_length=20, choices=ORDER_STATUS, default="Pending")
    decline_reason = models.TextField(null=True, blank=True)

    
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, default="Khalti")
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="Processing")
    total          = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, default=10.00)
    commission_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    vendor_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)

  
    khalti_pidx  = models.CharField(max_length=200, null=True, blank=True)
    khalti_txn_id= models.CharField(max_length=200, null=True, blank=True)


    date    = models.DateTimeField(default=timezone.now)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Booking {self.bid} — {self.service.title if self.service else 'N/A'}"

    def save(self, *args, **kwargs):
        if self.payment_status == "Refunded" or self.booking_status in {"Cancelled", "Declined"}:
            self.commission_amount = Decimal("0.00")
            self.vendor_amount = Decimal("0.00")
        elif self.total is not None:
            commission_rate = Decimal(str(getattr(settings, "PLATFORM_COMMISSION_PERCENT", 10)))
            self.commission_rate = commission_rate
            commission_value = (Decimal(str(self.total)) * commission_rate / Decimal("100")).quantize(Decimal("0.01"))
            self.commission_amount = commission_value
            self.vendor_amount = (Decimal(str(self.total)) - commission_value).quantize(Decimal("0.01"))
        super().save(*args, **kwargs)

    class Meta:
        ordering = ["-date"]
        verbose_name_plural = "Bookings"


class ServiceReview(models.Model):

    rid = ShortUUIDField(
        unique=True,
        length=10,
        max_length=20,
        alphabet="1234567890",
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    
    booking = models.OneToOneField(
        Booking,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="review",
    )
    user = models.ForeignKey(
        user_models.user,
        on_delete=models.SET_NULL,
        null=True,
        related_name="reviews",
    )
    rating      = models.IntegerField(choices=RATING, default=None ,null=True,blank=True)
    review      = models.TextField(null=True, blank=True)
    
    is_verified = models.BooleanField(default=False)
    
    active      = models.BooleanField(default=True)
    date        = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.rating}★ — {self.service.title}"

    class Meta:
        ordering = ["-date"]
        verbose_name_plural = "Service Reviews"


