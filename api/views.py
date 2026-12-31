
import json
import math
import uuid
from datetime import time, timedelta
from decimal import Decimal
from urllib import request as urllib_request
from urllib.error import URLError
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import authenticate, login as django_login
from django.core.files.storage import default_storage
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils.dateparse import parse_time
from django.utils import timezone
from django.utils.text import slugify
from PIL import Image, UnidentifiedImageError
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError as APIValidationError
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, BasePermission, IsAdminUser, IsAuthenticated
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from store.models import (
    Category,
    Service,
    ServiceImage,
    ServiceReview,
    Booking,
)
from vendor.models import (
    Dispute, Payout, vendor as VendorModel, DISPUTE_REASON, DISPUTE_STATUS,
)
from userauth.models import profile as ProfileModel, user as UserModel, Notification
from glownext.commission import (
    build_internal_commission_settlement_message,
    get_internal_commission_received,
    parse_internal_commission_settlement_message,
)
from .serializers import (
    DisputeSerializer,
    BookingSerializer,
    ServiceReviewSerializer,
    ServiceSerializer,
    UserSerializer,
    PublicVendorSerializer,
    PublicVendorDetailSerializer,
    VendorSerializer,
    PayoutSerializer,
)

# Biggest allowed size for images and documents.
MAX_IMAGE_UPLOAD_SIZE = 10 * 1024 * 1024
MAX_DOCUMENT_UPLOAD_SIZE = 10 * 1024 * 1024


# Only approved admins can change category images.
class IsCategoryImageAdmin(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.is_staff or user.is_superuser)
            and (
                user.is_superuser
                or user.has_perm("store.change_category")
            )
        )


VENDOR_OPERATING_DAYS = (
    "Sunday",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
)


# Reads a time or gives no value if it is empty or wrong.
def parse_optional_time(value):
    if value is None or value == "":
        return None
    if isinstance(value, time):
        return value
    if not isinstance(value, str):
        return None
    return parse_time(value)


# Reads the vendor's working days and puts them in the right order.
def parse_operating_days(value):
    if isinstance(value, str):
        try:
            value = json.loads(value or "[]")
        except json.JSONDecodeError:
            return None
    if not isinstance(value, list):
        return None
    if any(not isinstance(day, str) or day not in VENDOR_OPERATING_DAYS for day in value):
        return None
    if len(set(value)) != len(value):
        return None
    return [day for day in VENDOR_OPERATING_DAYS if day in value]


# Checks that the image is not too big and has the right file type.
def validate_image_upload(upload, field_name):
    if upload is None:
        return
    if upload.size > MAX_IMAGE_UPLOAD_SIZE:
        raise APIValidationError({field_name: ["Image must be 10 MB or smaller."]})

    try:
        upload.seek(0)
        with Image.open(upload) as image:
            image.verify()
            extension = "." + upload.name.rsplit(".", 1)[-1].lower()
            if Image.registered_extensions().get(extension) != image.format:
                raise APIValidationError({
                    field_name: ["Use a supported image file with a matching file extension."]
                })
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise APIValidationError({field_name: ["Upload a valid image file."]}) from exc
    finally:
        upload.seek(0)


# Checks that the vendor document is a PDF or an allowed image.
def validate_vendor_document_upload(upload):
    if upload is None:
        return
    if upload.size > MAX_DOCUMENT_UPLOAD_SIZE:
        raise APIValidationError({"document": ["Document must be 10 MB or smaller."]})

    if upload.name.lower().endswith(".pdf"):
        upload.seek(0)
        header = upload.read(1024)
        upload.seek(0)
        if b"%PDF-" not in header:
            raise APIValidationError({"document": ["Upload a valid PDF or image file."]})
        return

    validate_image_upload(upload, "document")


# Makes the data sent back for the user and profile.
def user_payload(user):
    ProfileModel.objects.get_or_create(user=user)
    return UserSerializer(user).data


# Creates login tokens and adds the user details.
def jwt_payload(user):
    refresh = RefreshToken.for_user(user)
    invalidated_at = getattr(user, "jwt_invalidated_at", None)
    logout_at = str(invalidated_at.timestamp()) if invalidated_at else "0"
    refresh["logout_at"] = logout_at
    access = refresh.access_token
    access["logout_at"] = logout_at
    access_token = str(access)
    refresh_token = str(refresh)
    return {
        "access": access_token,
        "refresh": refresh_token,
        "token": access_token,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": user_payload(user),
    }


# Registration: creates a customer or vendor account.
class RegisterAPI(APIView):
    permission_classes = [AllowAny]

    # Creates the account and starts the user's profile.
    def post(self, request):
        data = request.data
        email = (data.get("email") or "").strip().lower()
        username = (data.get("username") or "").strip()
        if not username and email:
            username = email.partition("@")[0]
        password = data.get("password") or ""
        password2 = data.get("password2") or ""
        full_name = (data.get("full_name") or "").strip()
        user_type = data.get("user_type") or "Customer"
        errors = {}
        if not email:
            errors["email"] = ["Email is required."]
        if password != password2:
            errors["password2"] = ["Passwords do not match."]
        if password:
            try:
                validate_password(password)
            except DjangoValidationError as exc:
                errors["password"] = list(exc.messages)
        if user_type not in {"Customer", "Vendor"}:
            errors["user_type"] = ["User type must be Customer or Vendor."]
        if UserModel.objects.filter(email__iexact=email).exists():
            errors["email"] = ["An account with this email already exists."]
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            user = UserModel.objects.create_user(
                email=email,
                username=username,
                password=password,
            )
            ProfileModel.objects.create(
                user=user,
                full_name=full_name or username,
                mobile=data.get("mobile") or "",
                user_type=user_type,
            )
            if user_type == "Vendor":
                VendorModel.objects.create(
                    user=user,
                    store_name=full_name or username,
                    email=email,
                )
        return Response(jwt_payload(user), status=status.HTTP_201_CREATED)


# Login: checks the user's details and gives login tokens.
class LoginAPI(APIView):
    permission_classes = [AllowAny]
    # Checks the email and password, then logs the user in.
    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()
        password = request.data.get("password") or ""
        user = authenticate(request, email=email, password=password)
        if user is None:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        django_login(request, user)
        return Response(jwt_payload(user))


# Shows the user who is currently logged in.
class CurrentUserAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Gets the profile of the logged-in user.
    def get(self, request):
        return Response(user_payload(request.user))


# Profile: changes the user's personal details and picture.
class ProfileAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Changes only the profile fields that were sent.
    def patch(self, request):
        image = request.FILES.get("image")
        validate_image_upload(image, "image")
        profile, _ = ProfileModel.objects.get_or_create(user=request.user)
        for field in ("full_name", "mobile", "address"):
            if field in request.data:
                setattr(profile, field, request.data[field])
        if image:
            profile.image = image
        profile.save(update_fields=["full_name", "mobile", "address", "image"])
        return Response(user_payload(request.user))


# Logout: stops old login tokens from working.
class LogoutAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Marks the user as logged out and stops the refresh token.
    def post(self, request):
        request.user.jwt_invalidated_at = timezone.now()
        request.user.save(update_fields=["jwt_invalidated_at"])
        refresh_token = request.data.get("refresh")
        if refresh_token:
            try:
                RefreshToken(refresh_token).blacklist()
            except Exception:
                pass
        return Response(status=status.HTTP_204_NO_CONTENT)


# Category: shows categories and lets vendors add them.
class CategoriesAPI(APIView):
    # Shows all category names and their pictures.
    def get(self, request):
        category_records = Category.objects.all().order_by("title")
        category_images = {}
        for category in category_records:
            if category.image:
                category_images[category.title] = category.image.url

        category_names = list(category_records.values_list("title", flat=True))
        known_category_slugs = {slugify(title) for title in category_names}
        service_category_names = (
            Service.objects.exclude(category="")
            .values_list("category", flat=True)
            .distinct()
            .order_by("category")
        )
        for title in service_category_names:
            category_slug = slugify(title)
            if title.strip() and category_slug not in known_category_slugs:
                category_names.append(title)
                known_category_slugs.add(category_slug)
        category_names.sort(key=str.casefold)

        return Response([
            {
                "id": slugify(title),
                "title": title,
                "slug": slugify(title),
                "image": category_images.get(title),
            }
            for title in category_names
        ])

    # Adds a category after checking that it is allowed.
    def post(self, request):
        if not request.user.is_authenticated:
            return Response({"detail": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        if not VendorModel.objects.filter(user=request.user).exists():
            return Response({"detail": "Only vendors can create categories."}, status=status.HTTP_403_FORBIDDEN)
        title = (request.data.get("title") or "").strip()
        if not title:
            return Response({"title": ["Category title is required."]}, status=status.HTTP_400_BAD_REQUEST)
        if not title.isascii() or not title.replace(" ", "").isalpha():
            return Response(
                {"title": ["Use English letters and spaces only."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if Category.objects.filter(
            Q(title__iexact=title) | Q(slug=slugify(title)),
        ).exists():
            return Response({"title": ["A category with this name already exists."]}, status=status.HTTP_400_BAD_REQUEST)
        image = request.FILES.get("image")
        validate_image_upload(image, "image")
        try:
            with transaction.atomic():
                category = Category.objects.create(title=title, image=image)
        except IntegrityError:
            return Response(
                {"title": ["A category with this name already exists."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({
            "id": category.slug,
            "title": category.title,
            "slug": category.slug,
            "image": category.image.url if category.image else None,
        }, status=status.HTTP_201_CREATED)


# Checks admin access and handles category image errors.
class CategoryImageAdminAPIView(APIView):
    permission_classes = [IsCategoryImageAdmin]

    # Shows a clear message when an admin is not allowed.
    def permission_denied(self, request, message=None, code=None):
        raise PermissionDenied(
            detail=message or "Administrator access is required.",
            code=code,
        )


# Admin: adds or changes a category picture.
class AdminCategoryImageAPI(CategoryImageAdminAPIView):
    # Replaces the whole category picture.
    def put(self, request, pk):
        return self.update_image(request, pk)

    # Changes part of the category picture request.
    def patch(self, request, pk):
        return self.update_image(request, pk)

    # Checks and saves the new category picture.
    def update_image(self, request, pk):
        category = get_object_or_404(Category, pk=pk)
        image = request.FILES.get("image")
        if image is None:
            return Response(
                {"image": ["An image file is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        validate_image_upload(image, "image")
        category.image = image
        category.save(update_fields=["image"])
        return Response({
            "id": category.pk,
            "title": category.title,
            "slug": category.slug,
            "image": category.image.url if category.image else None,
        })


# Admin: brings back the first category picture.
class AdminCategoryImageRestoreAPI(CategoryImageAdminAPIView):
    # Changes the picture back to the original one.
    def post(self, request, pk):
        category = get_object_or_404(Category, pk=pk)
        try:
            category.restore_original_image()
        except DjangoValidationError as exc:
            return Response(
                {"detail": exc.messages},
                status=status.HTTP_409_CONFLICT,
            )
        return Response({
            "id": category.pk,
            "title": category.title,
            "slug": category.slug,
            "image": category.image.url,
        })


# Shows only services from the selected category.
def category_filter_queryset(queryset, request):
    category_value = request.query_params.get("category")
    if not category_value:
        return queryset
    return queryset.filter(category__iexact=category_value.replace("-", " "))


# Uses an existing category or adds a new category name.
def persist_service_category(category):
    if not isinstance(category, str):
        return ""
    title = category.strip()
    if not title:
        return ""

    category_slug = slugify(title)
    existing = Category.objects.filter(
        Q(title__iexact=title) | Q(slug=category_slug)
    ).first()
    if existing:
        return existing.title

    category_record = Category.objects.create(title=title)
    return category_record.title


# Public services: shows and filters the service list.
class ServicesAPI(APIView):
    # Shows published services from approved vendors.
    def get(self, request):
        services = Service.objects.filter(
            status="Published",
            vendor__verification_status="Verified",
        ).select_related("vendor").prefetch_related("images")
        services = category_filter_queryset(services, request)
        search = request.query_params.get("search")
        if search:
            services = services.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(vendor__store_name__icontains=search)
            )

        location = request.query_params.get("location")
        if location:
            services = services.filter(
                Q(vendor__city__icontains=location)
                | Q(vendor__country__icontains=location)
            )

        service_type = request.query_params.get("service_type")
        if service_type in {"Home", "Store"}:
            services = services.filter(Q(service_type=service_type) | Q(service_type="Both"))

        min_price = request.query_params.get("min_price")
        max_price = request.query_params.get("max_price")
        if min_price:
            services = services.filter(price__gte=min_price)
        if max_price:
            services = services.filter(price__lte=max_price)

        min_rating = request.query_params.get("min_rating")
        if min_rating:
            services = services.annotate(avg_rating=Avg("reviews__rating", filter=Q(reviews__active=True))).filter(
                avg_rating__gte=min_rating
            )

        ordering = request.query_params.get("ordering")
        if ordering in {"price", "-price", "date", "-date", "title", "-title"}:
            services = services.order_by(ordering)
        serializer = ServiceSerializer(services, many=True)
        return Response(serializer.data)


# Finds the vendor account for the logged-in user.
def current_vendor(request):
    if not request.user.is_authenticated:
        return None
    return get_object_or_404(VendorModel, user=request.user)


# Gives the vendor account or a not-found message.
def require_vendor(request):
    vendor = current_vendor(request)
    if vendor is None:
        return None, Response({"detail": "Vendor profile not found."}, status=status.HTTP_404_NOT_FOUND)
    return vendor, None


# Gives the customer account or a not-allowed message.
def require_customer(request):
    if not request.user.is_authenticated:
        return None, Response({"detail": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
    if getattr(getattr(request.user, "profile", None), "user_type", "Customer") != "Customer":
        return None, Response({"detail": "Only customer accounts can access customer bookings."}, status=status.HTTP_403_FORBIDDEN)
    return request.user, None


# Shows bookings paid online or by cash on service.
def visible_bookings(queryset):
    return queryset.filter(Q(payment_method="COD") | Q(payment_status="Paid"))


# Adds, changes, removes, and arranges service photos.
def save_service_photos(service, request):
    files = request.FILES.getlist("photos")
    manifest_value = request.data.get("photo_manifest")
    legacy_photo = request.FILES.get("thumbnail")
    for photo in files:
        validate_image_upload(photo, "photos")
    validate_image_upload(legacy_photo, "thumbnail")
    existing_images = list(service.images.all())
    old_file_names = set()

    # Removes old files after the database changes are saved.
    def schedule_file_cleanup(file_names):
        names = tuple(name for name in file_names if name)
        if not names:
            return

        def delete_unused_files():
            for name in names:
                if not ServiceImage.objects.filter(image=name).exists() and not Service.objects.filter(thumbnail=name).exists():
                    default_storage.delete(name)

        transaction.on_commit(delete_unused_files)

    if manifest_value is None:
        if not files and not legacy_photo:
            return

        next_position = len(existing_images)
        has_primary = any(image.is_primary for image in existing_images)
        for index, photo_file in enumerate(files):
            image = ServiceImage(
                service=service,
                image=photo_file,
                position=next_position + index,
                is_primary=not has_primary and index == 0,
            )
            try:
                image.full_clean()
            except DjangoValidationError as exc:
                raise APIValidationError({"photos": exc.messages}) from exc
            image.save()
            has_primary = True

        if legacy_photo:
            primary = (
                ServiceImage.objects.filter(service=service, is_primary=True).first()
                or (existing_images[0] if existing_images else None)
            )
            if primary:
                old_file_names.add(primary.image.name)
                primary.image = legacy_photo
                primary.focal_x = 50
                primary.focal_y = 50
                primary.save(update_fields=["image", "focal_x", "focal_y"])
            else:
                primary = ServiceImage(
                    service=service,
                    image=legacy_photo,
                    position=0,
                    is_primary=True,
                )
                try:
                    primary.full_clean()
                except DjangoValidationError as exc:
                    raise APIValidationError({"thumbnail": exc.messages}) from exc
                primary.save()

        if service.thumbnail:
            old_file_names.add(service.thumbnail.name)
            service.thumbnail = None
            service.save(update_fields=["thumbnail"])
        schedule_file_cleanup(old_file_names)
        return

    try:
        manifest = json.loads(manifest_value) if isinstance(manifest_value, str) else manifest_value
    except (TypeError, ValueError) as exc:
        raise APIValidationError({"photo_manifest": "Photo information must be valid JSON."}) from exc
    if not isinstance(manifest, list):
        raise APIValidationError({"photo_manifest": "Photo information must be a list."})

    images_by_id = {image.pk: image for image in existing_images}
    used_ids = set()
    used_file_indexes = set()
    normalized_manifest = []

    for item in manifest:
        if not isinstance(item, dict):
            raise APIValidationError({"photo_manifest": "Each photo must be an object."})

        image_id = item.get("id")
        if image_id is not None:
            try:
                image_id = int(image_id)
            except (TypeError, ValueError) as exc:
                raise APIValidationError({"photo_manifest": "A photo id is invalid."}) from exc
            if image_id not in images_by_id or image_id in used_ids:
                raise APIValidationError({"photo_manifest": "A photo does not belong to this service."})
            used_ids.add(image_id)

        file_index = item.get("upload_index")
        if file_index is not None:
            if isinstance(file_index, bool) or not isinstance(file_index, int):
                raise APIValidationError({"photo_manifest": "An upload index is invalid."})
            if file_index < 0 or file_index >= len(files) or file_index in used_file_indexes:
                raise APIValidationError({"photo_manifest": "An uploaded photo is missing or duplicated."})
            used_file_indexes.add(file_index)

        if image_id is None and file_index is None:
            raise APIValidationError({"photo_manifest": "Each photo needs an existing id or an uploaded file."})

        is_primary = item.get("is_primary") is True
        if item.get("is_primary") not in (True, False):
            raise APIValidationError({"photo_manifest": "Choose whether each photo is the cover photo."})

        focal_point = {}
        for coordinate in ("focal_x", "focal_y"):
            value = item.get(coordinate, 50)
            if isinstance(value, bool):
                raise APIValidationError({"photo_manifest": "A photo focus point is invalid."})
            try:
                value = float(value)
            except (TypeError, ValueError) as exc:
                raise APIValidationError({"photo_manifest": "A photo focus point is invalid."}) from exc
            if not math.isfinite(value) or not 0 <= value <= 100:
                raise APIValidationError({"photo_manifest": "Photo focus points must be between 0 and 100."})
            focal_point[coordinate] = value

        if file_index is not None:
            image = ServiceImage(
                service=service,
                image=files[file_index],
                focal_x=focal_point["focal_x"],
                focal_y=focal_point["focal_y"],
            )
            try:
                image.full_clean(exclude=["service"])
            except DjangoValidationError as exc:
                raise APIValidationError({"photos": exc.messages}) from exc

        normalized_manifest.append({
            "id": image_id,
            "upload_index": file_index,
            "is_primary": is_primary,
            **focal_point,
        })

    if len(used_file_indexes) != len(files):
        raise APIValidationError({"photo_manifest": "Every uploaded photo must be included in the photo list."})
    if normalized_manifest and sum(item["is_primary"] for item in normalized_manifest) != 1:
        raise APIValidationError({"photo_manifest": "Choose exactly one cover photo."})

    retained_ids = set()
    for position, item in enumerate(normalized_manifest):
        image = images_by_id.get(item["id"]) if item["id"] is not None else ServiceImage(service=service)
        if item["upload_index"] is not None:
            if image.pk and image.image:
                old_file_names.add(image.image.name)
            image.image = files[item["upload_index"]]
        image.position = position
        image.is_primary = item["is_primary"]
        image.focal_x = item["focal_x"]
        image.focal_y = item["focal_y"]
        image.save()
        if item["id"] is not None:
            retained_ids.add(image.pk)

    for image in existing_images:
        if image.pk not in retained_ids:
            old_file_names.add(image.image.name)
            image.delete()

    if service.thumbnail:
        old_file_names.add(service.thumbnail.name)
        service.thumbnail = None
        service.save(update_fields=["thumbnail"])
    schedule_file_cleanup(old_file_names)


# Vendor services: adds and changes the vendor's services.
class VendorServicesAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows services that belong to the logged-in vendor.
    def get(self, request):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        services = Service.objects.filter(vendor=vendor).prefetch_related("images").order_by("-date")
        return Response(ServiceSerializer(services, many=True).data)

    # Adds a new service as a draft or as published.
    def post(self, request):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        requested_status = request.data.get("status", "Draft")
        if requested_status == "Published" and vendor.verification_status != "Verified":
            return Response(
                {"detail": "Your vendor account is not verified. Services can be listed after your account is verified."},
                status=status.HTTP_403_FORBIDDEN,
            )
        price = request.data.get("price")
        if price is None or not str(price).strip():
            return Response({"price": ["Price is required."]}, status=status.HTTP_400_BAD_REQUEST)
        category = request.data.get("category") or request.data.get("category_id") or ""
        if isinstance(category, str) and category:
            category = category.strip()
            category = persist_service_category(category)

        service = Service(
            vendor=vendor,
            category=category,
            title=request.data.get("title", "").strip(),
            description=request.data.get("description", ""),
            price=price,
            duration_minutes=request.data.get("duration_minutes", 60),
            service_type=request.data.get("service_type", "Store"),
            status=request.data.get("status", "Draft"),
        )
        if not service.title:
            return Response({"title": ["Title is required."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                service.full_clean(exclude=["slug"])
                service.save()
                save_service_photos(service, request)
        except DjangoValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ServiceSerializer(service).data, status=status.HTTP_201_CREATED)

    # Changes an existing service.
    def patch(self, request, sid):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        service = get_object_or_404(Service, sid=sid, vendor=vendor)
        requested_status = request.data.get("status", service.status)
        if requested_status == "Published" and vendor.verification_status != "Verified":
            return Response(
                {"detail": "Your vendor account is not verified. Services can be listed after your account is verified."},
                status=status.HTTP_403_FORBIDDEN,
            )
        for field in ("title", "description", "price", "duration_minutes", "service_type", "status"):
            if field in request.data:
                setattr(service, field, request.data[field])
        if "category" in request.data or "category_id" in request.data:
            category = request.data.get("category") or request.data.get("category_id") or ""
            if isinstance(category, str) and category:
                category = category.strip()
                category = persist_service_category(category)
            service.category = category
        try:
            with transaction.atomic():
                service.full_clean(exclude=["slug"])
                service.save()
                save_service_photos(service, request)
        except DjangoValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ServiceSerializer(service).data)

    # Removes a service owned by the vendor.
    def delete(self, request, sid):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        service = get_object_or_404(Service, sid=sid, vendor=vendor)
        service.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# Vendor bookings: shows bookings and handles vendor actions.
class VendorBookingsAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows bookings for the logged-in vendor.
    def get(self, request):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        bookings = visible_bookings(Booking.objects.filter(service__vendor=vendor)).select_related(
            "customer", "customer__profile", "service"
        ).prefetch_related("service__images").order_by("-date", "-scheduled_date", "-scheduled_time")
        booking_status = request.query_params.get("booking_status")
        if booking_status and booking_status != "All":
            bookings = bookings.filter(booking_status=booking_status)
        return Response(BookingSerializer(bookings, many=True).data)

    # Accepts, rejects, or finishes a vendor booking.
    def post(self, request, bid, action):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        booking = get_object_or_404(Booking, bid=bid, service__vendor=vendor)
        if booking.payment_method == "Khalti" and booking.payment_status != "Paid":
            return Response({"detail": "The booking is not available until its Khalti payment is complete."}, status=status.HTTP_404_NOT_FOUND)
        if action == "confirm" and booking.booking_status == "Pending":
            booking.booking_status = "Confirmed"
            create_booking_notification(
                booking.customer,
                booking,
                f"Your beautician has been assigned for {booking.service.title}. Your booking is confirmed.",
                vendor_type="Beautician Assigned",
            )
        elif action == "decline" and booking.booking_status in {"Pending", "Confirmed"}:
            booking.booking_status = "Declined"
            booking.decline_reason = request.data.get("decline_reason", "")
            if booking.payment_status == "Paid":
                refund_amount = Decimal(str(booking.total or 0))
                booking.payment_status = "Refunded"
                booking.commission_amount = Decimal("0.00")
                booking.vendor_amount = Decimal("0.00")
                create_user_notification(
                    booking.customer,
                    f"Your payment of Rs. {refund_amount:.2f} for {booking.service.title} was refunded because the vendor declined the booking{f'. Reason: {booking.decline_reason}' if booking.decline_reason else '.'}",
                    notification_type="Payment",
                    booking=booking,
                )
                vendor_user = booking.service.vendor.user if booking.service and booking.service.vendor else None
                create_user_notification(
                    vendor_user,
                    f"Booking {booking.bid} was declined after payment. Rs. {refund_amount:.2f} was refunded to the customer and removed from your payout balance.",
                    notification_type="Payment",
                    booking=booking,
                )
            else:
                create_user_notification(
                    booking.customer,
                    f"Your booking request for {booking.service.title} was declined by the vendor{f'. Reason: {booking.decline_reason}' if booking.decline_reason else '.'}",
                    notification_type="Booking",
                    booking=booking,
                )
        elif action == "complete" and booking.booking_status == "Confirmed":
            booking.booking_status = "Completed"
            message = (
                f"Your vendor marked the service for booking {booking.bid} as completed. "
                "If the service was not completed, please contact GlowNext support."
            )
            if booking.payment_method == "COD":
                message += " If it was completed, please confirm your cash payment."
            elif booking.payment_method == "Khalti" and booking.payment_status == "Paid":
                message += " Thank you for choosing GlowNext."
            with transaction.atomic():
                booking.save(
                    update_fields=[
                        "booking_status",
                        "decline_reason",
                        "payment_status",
                        "commission_amount",
                        "vendor_amount",
                        "updated",
                    ]
                )
                create_user_notification(
                    booking.customer,
                    message,
                    notification_type="Booking",
                    booking=booking,
                )
            return Response(BookingSerializer(booking).data)
        else:
            return Response({"detail": "This booking cannot be changed from its current status."}, status=status.HTTP_400_BAD_REQUEST)
        booking.save(update_fields=["booking_status", "decline_reason", "payment_status", "commission_amount", "vendor_amount", "updated"])
        return Response(BookingSerializer(booking).data)


# Cash payment: lets a customer confirm cash was paid.
class CashPaymentConfirmationAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Saves the cash payment and tells the customer and vendor.
    def post(self, request, bid):
        booking = get_object_or_404(
            Booking.objects.select_related("service__vendor"),
            bid=bid,
            customer=request.user,
        )
        if booking.payment_method != "COD":
            return Response({"detail": "Only cash/COD bookings can be confirmed here."}, status=status.HTTP_400_BAD_REQUEST)
        if booking.booking_status != "Completed":
            return Response({"detail": "The vendor must complete the service before payment confirmation."}, status=status.HTTP_400_BAD_REQUEST)
        if booking.payment_status == "Paid":
            return Response(BookingSerializer(booking).data)
        if booking.payment_status == "Failed":
            return Response({"detail": "This booking cannot be marked as paid."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            booking = Booking.objects.select_for_update().select_related("service__vendor").get(pk=booking.pk)
            if booking.payment_status != "Paid":
                booking.payment_status = "Paid"
                booking.save()
                create_user_notification(
                    booking.customer,
                    f"Your cash payment of Rs. {booking.total} for booking {booking.bid} was recorded successfully.",
                    notification_type="Payment",
                    booking=booking,
                )
                vendor_user = booking.service.vendor.user if booking.service and booking.service.vendor else None
                create_user_notification(
                    vendor_user,
                    f"Customer confirmed cash payment for booking {booking.bid}. Amount: Rs. {booking.total}. "
                    f"GlowNext commission: Rs. {booking.commission_amount}. Your earnings: Rs. {booking.vendor_amount}.",
                    notification_type="Payment",
                    booking=booking,
                )
                if booking.commission_amount > 0:
                    commission_message = (
                        f"Commission Payable: You owe Rs. {booking.commission_amount:.2f} "
                        f"in GlowNext commission for cash booking #{booking.bid}. "
                        "Payment settlement details are not available in the current system."
                    )
                    already_notified = Notification.objects.filter(
                        user=vendor_user,
                        booking=booking,
                        read=False,
                        message__startswith="Commission Payable:",
                    ).exists()
                    if not already_notified:
                        create_user_notification(
                            vendor_user,
                            commission_message,
                            notification_type="Payment",
                            booking=booking,
                        )
        return Response(BookingSerializer(booking).data)


# Vendor dashboard: shows services, bookings, money, and ratings.
class VendorDashboardAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Makes the dashboard numbers for the logged-in vendor.
    def get(self, request):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        services = Service.objects.filter(vendor=vendor)
        bookings = visible_bookings(Booking.objects.filter(service__vendor=vendor))
        status_data = list(bookings.values("booking_status").annotate(total=Count("id")).order_by("booking_status"))
        finance = get_vendor_finance_stats(vendor)
        rating = ServiceReview.objects.filter(service__vendor=vendor, active=True).aggregate(value=Avg("rating"))["value"] or 0
        return Response({
            "total_services": services.count(),
            "published_services": services.filter(status="Published").count(),
            "draft_services": services.filter(status="Draft").count(),
            "disabled_services": services.filter(status="Disabled").count(),
            "total_bookings": bookings.count(),
            "pending_bookings": bookings.filter(booking_status="Pending").count(),
            "confirmed_bookings": bookings.filter(booking_status="Confirmed").count(),
            "completed_bookings": bookings.filter(booking_status="Completed").count(),
            "cancelled_bookings": bookings.filter(booking_status="Cancelled").count(),
            "declined_bookings": bookings.filter(booking_status="Declined").count(),
            "revenue": float(finance["total_earnings"]),
            "total_earned": float(finance["total_earnings"]),
            "net_earnings": float(finance["net_earnings"]),
            "eligible_payout_amount": float(finance["eligible_payout_amount"]),
            "total_cash_collected": float(finance["total_cash_collected"]),
            "total_khalti_payments": float(finance["total_khalti_payments"]),
            "pending_earnings": float(finance["eligible_payout_amount"]),
            "available_payout": float(finance["eligible_payout_amount"]),
            "available_balance": float(finance["net_earnings"]),
            "total_paid_out": float(finance["completed_payouts"]),
            "commission_payable": float(finance["cash_commission_outstanding"]),
            "commission_received": float(finance["cash_commission_received"]),
            "commission_outstanding": float(finance["cash_commission_outstanding"]),
            "total_customers": bookings.values("customer").distinct().count(),
            "average_rating": round(float(rating), 1),
            "total_reviews": ServiceReview.objects.filter(service__vendor=vendor, active=True).count(),
            "verification_status": vendor.verification_status,
            "booking_status": [
                {"label": item["booking_status"], "value": item["total"]}
                for item in status_data
            ],
        })


# Finds the vendor's earnings, fees, payouts, and balance.
def get_vendor_finance_stats(vendor_obj):
    eligible_bookings = Booking.objects.filter(
        service__vendor=vendor_obj,
        payment_status="Paid",
        booking_status="Completed",
        payment_method__in=["COD", "Khalti"],
    )
    total_earnings = eligible_bookings.aggregate(gross=Sum("total"))["gross"] or Decimal("0.00")
    net_earnings = eligible_bookings.aggregate(net=Sum("vendor_amount"))["net"] or Decimal("0.00")

    khalti_earnings = eligible_bookings.filter(payment_method="Khalti").aggregate(
        net=Sum("vendor_amount"),
    )["net"] or Decimal("0.00")
    total_khalti_payments = Booking.objects.filter(
        service__vendor=vendor_obj,
        payment_method="Khalti",
        payment_status="Paid",
    ).exclude(
        booking_status__in=["Cancelled", "Declined"],
    ).aggregate(
        total=Sum("total"),
    )["total"] or Decimal("0.00")
    khalti_commission = eligible_bookings.filter(payment_method="Khalti").aggregate(
        commission=Sum("commission_amount"),
    )["commission"] or Decimal("0.00")

    cash_bookings = eligible_bookings.filter(payment_method="COD")
    total_cash_collected = cash_bookings.aggregate(gross=Sum("total"))["gross"] or Decimal("0.00")
    cash_commission_payable = cash_bookings.aggregate(
        commission=Sum("commission_amount"),
    )["commission"] or Decimal("0.00")
    cash_net_earnings = cash_bookings.aggregate(
        net=Sum("vendor_amount"),
    )["net"] or Decimal("0.00")

    cash_commission_received = get_internal_commission_received(vendor_obj)
    cash_commission_outstanding = cash_commission_payable - cash_commission_received
    if cash_commission_outstanding < Decimal("0.00"):
        cash_commission_outstanding = Decimal("0.00")

    payouts = Payout.objects.filter(vendor=vendor_obj)
    
    pending_payouts = payouts.filter(
        status__in=["Pending", "Approved", "Processing"]
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    completed_payouts = payouts.filter(
        status="Paid"
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    eligible_payout_amount = khalti_earnings - pending_payouts - completed_payouts
    if eligible_payout_amount < Decimal("0.00"):
        eligible_payout_amount = Decimal("0.00")

    return {
        "total_earnings": total_earnings,
        "net_earnings": net_earnings,
        "total_khalti_payments": total_khalti_payments,
        "total_cash_collected": total_cash_collected,
        "platform_commission": khalti_commission + cash_commission_payable,
        "khalti_earnings": khalti_earnings,
        "khalti_commission": khalti_commission,
        "cash_earnings": cash_net_earnings,
        "cash_commission_payable": cash_commission_payable,
        "cash_commission_received": cash_commission_received,
        "cash_commission_outstanding": cash_commission_outstanding,
        "pending_payouts": pending_payouts,
        "completed_payouts": completed_payouts,
        "eligible_payout_amount": eligible_payout_amount,
        "available_balance": net_earnings,
        "vendor_earnings": net_earnings,
    }

# Vendor payouts: shows and requests money payouts.
class VendorPayoutsAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows all payouts or one payout record.
    def get(self, request, pk=None):
        vendor, error = require_vendor(request)
        if error is not None:
            return error

        if pk is not None:
            payout = (
                Payout.objects.filter(vendor=vendor, id=pk if str(pk).isdigit() else -1).first()
                or Payout.objects.filter(vendor=vendor, pid=str(pk)).first()
            )
            if not payout:
                return Response({"detail": "Payout record not found."}, status=status.HTTP_404_NOT_FOUND)
            return Response(PayoutSerializer(payout).data)

        payouts = Payout.objects.filter(vendor=vendor).order_by("-requested_at", "-date")
        serializer = PayoutSerializer(payouts, many=True)
        return Response(serializer.data)

    # Checks the amount and asks for a vendor payout.
    def post(self, request, pk=None):
        vendor, error = require_vendor(request)
        if error is not None:
            return error
        if vendor.verification_status != "Verified":
            return Response({"detail": "Vendor verification is required before requesting a payout."}, status=status.HTTP_403_FORBIDDEN)
        
        try:
            req_amount = Decimal(str(request.data.get("amount", "0")))
        except (ArithmeticError, TypeError, ValueError):
            return Response({"detail": "Invalid amount provided."}, status=status.HTTP_400_BAD_REQUEST)

        if not req_amount.is_finite() or req_amount.as_tuple().exponent < -2:
            return Response({"detail": "Enter a valid amount with no more than two decimal places."}, status=status.HTTP_400_BAD_REQUEST)
        if req_amount <= Decimal("0.00"):
            return Response({"detail": "Payout amount must be greater than zero."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            VendorModel.objects.select_for_update().get(pk=vendor.pk)
            if Payout.objects.filter(
                vendor=vendor,
                status__in=["Pending", "Approved", "Processing"],
            ).exists():
                return Response(
                    {"detail": "You already have an active payout request. Wait until it is paid or rejected."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            stats = get_vendor_finance_stats(vendor)
            available = stats["eligible_payout_amount"]
            if req_amount > available:
                return Response(
                    {"detail": f"Payout amount (Rs. {req_amount:.2f}) exceeds your current available balance of Rs. {available:.2f}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            payout = Payout.objects.create(
                vendor=vendor,
                amount=req_amount,
                gross_amount=req_amount,
                net_amount=req_amount,
                commission_amount=Decimal("0.00"),
                status="Pending",
            )

        for admin_user in UserModel.objects.filter(is_staff=True):
            create_user_notification(
                admin_user,
                f"New payout request of Rs. {req_amount:.2f} from {vendor.store_name} (ID: {payout.pid}).",
                notification_type="General",
            )
        create_user_notification(
            vendor.user,
            f"Your payout request {payout.pid} for Rs. {req_amount:.2f} was submitted and is pending admin review.",
            notification_type="General",
        )

        return Response(PayoutSerializer(payout).data, status=status.HTTP_201_CREATED)


# Vendor earnings: shows income and old payouts.
class VendorEarningsAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Makes the vendor's earnings summary.
    def get(self, request):
        vendor, error = require_vendor(request)
        if error is not None:
            return error

        stats = get_vendor_finance_stats(vendor)
        payouts = Payout.objects.filter(vendor=vendor).order_by("-requested_at", "-date")
        
        return Response({
            "total_earned": stats["total_earnings"],
            "net_earnings": stats["net_earnings"],
            "platform_commission": stats["platform_commission"],
            "vendor_earnings": stats["khalti_earnings"] + stats["cash_earnings"],
            "pending_earnings": stats["eligible_payout_amount"],
            "total_paid_out": stats["completed_payouts"],
            "available_earnings": stats["net_earnings"],
            "eligible_payout_amount": stats["eligible_payout_amount"],
            "total_khalti_payments": stats["total_khalti_payments"],
            "total_cash_collected": stats["total_cash_collected"],
            "commission_payable": stats["cash_commission_outstanding"],
            "commission_received": stats["cash_commission_received"],
            "commission_outstanding": stats["cash_commission_outstanding"],
            "payouts": PayoutSerializer(payouts, many=True).data,
        })


# Commission: records cash fee payments inside the system.
class VendorCommissionPaymentAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Checks and saves the fee payment reference.
    def post(self, request):
        vendor, error = require_vendor(request)
        if error is not None:
            return error

        try:
            amount = Decimal(str(request.data.get("amount", "")))
        except (ArithmeticError, TypeError, ValueError):
            return Response(
                {"amount": ["Enter a valid payment amount."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not amount.is_finite() or amount.as_tuple().exponent < -2:
            return Response(
                {"amount": ["Enter an amount with no more than two decimal places."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if amount <= Decimal("0.00"):
            return Response(
                {"amount": ["Payment amount must be greater than zero."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            request_id = uuid.UUID(str(request.data.get("request_id", "")))
        except (AttributeError, TypeError, ValueError):
            return Response(
                {"request_id": ["A valid payment request reference is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reference = f"COM-{request_id.hex}"
        vendor_message = build_internal_commission_settlement_message(amount, reference)
        with transaction.atomic():
            locked_vendor = (
                VendorModel.objects.select_for_update()
                .select_related("user")
                .get(pk=vendor.pk)
            )
            previous = Notification.objects.filter(
                user=locked_vendor.user,
                notification_type="Payment",
                message__endswith=f"Ref: {reference}",
            ).first()
            if previous is not None:
                parsed_previous = parse_internal_commission_settlement_message(previous.message)
                if parsed_previous is None or parsed_previous[0] != amount:
                    return Response(
                        {"detail": "This payment reference was already used with a different amount."},
                        status=status.HTTP_409_CONFLICT,
                    )
                already_recorded = True
            else:
                finance = get_vendor_finance_stats(locked_vendor)
                outstanding = finance["cash_commission_outstanding"]
                if amount > outstanding:
                    return Response(
                        {
                            "amount": [
                                f"Payment amount cannot exceed the outstanding commission of Rs. {outstanding:.2f}."
                            ]
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                admins = list(UserModel.objects.filter(is_staff=True))
                if not admins:
                    return Response(
                        {"detail": "No admin account is available to receive the commission notification."},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )

                Notification.objects.create(
                    user=locked_vendor.user,
                    message=vendor_message,
                    notification_type="Payment",
                )
                for admin_user in admins:
                    Notification.objects.create(
                        user=admin_user,
                        message=(
                            f"Internal commission adjustment: {locked_vendor.store_name} "
                            f"(vendor ID {locked_vendor.pk}) recorded Rs. {amount:.2f}. "
                            f"Reference: {reference}. This is an internal ledger adjustment."
                        ),
                        notification_type="Payment",
                    )
                already_recorded = False

            updated_finance = get_vendor_finance_stats(locked_vendor)

        return Response(
            {
                "message": "Internal commission adjustment recorded.",
                "already_recorded": already_recorded,
                "reference": reference,
                "commission_received": updated_finance["cash_commission_received"],
                "commission_outstanding": updated_finance["cash_commission_outstanding"],
                "commission_payable": updated_finance["cash_commission_outstanding"],
            },
            status=status.HTTP_200_OK if already_recorded else status.HTTP_201_CREATED,
        )


# Vendor profile: shows and changes vendor details.
class VendorProfileAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Gets the profile of the logged-in vendor.
    def get(self, request):
        vendor = current_vendor(request)
        return Response(VendorSerializer(vendor).data)

    # Changes vendor details, working hours, and documents.
    def patch(self, request):
        vendor = current_vendor(request)
        was_verified = vendor.verification_status == "Verified"
        resubmitting = vendor.verification_status == "Rejected"
        store_name = (request.data.get("store_name") or vendor.store_name or "").strip()
        image = request.FILES.get("image")
        document = request.FILES.get("document")
        validate_image_upload(image, "image")
        validate_vendor_document_upload(document)
        if not store_name:
            return Response({"store_name": ["Store name is required."]}, status=status.HTTP_400_BAD_REQUEST)
        has_real_document = vendor.document and vendor.document.name != "default-document.jpg"
        if vendor.verification_status != "Verified" and not document and not has_real_document:
            return Response({"document": ["Verification certificate is required."]}, status=status.HTTP_400_BAD_REQUEST)
        schedule_fields = ("opening_time", "closing_time", "operating_days")
        schedule_updated = any(field in request.data for field in schedule_fields)
        if schedule_updated:
            opening_value = request.data.get("opening_time", vendor.opening_time)
            closing_value = request.data.get("closing_time", vendor.closing_time)
            opening_time = parse_optional_time(opening_value)
            closing_time = parse_optional_time(closing_value)
            if opening_value not in (None, "") and opening_time is None:
                return Response(
                    {"opening_time": ["Enter a valid opening time."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if closing_value not in (None, "") and closing_time is None:
                return Response(
                    {"closing_time": ["Enter a valid closing time."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            operating_days = parse_operating_days(
                request.data.get("operating_days", vendor.operating_days),
            )
            if operating_days is None:
                return Response(
                    {"operating_days": ["Choose valid days of the week."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if (opening_time is None) != (closing_time is None):
                message = "Set both opening and closing times."
                return Response(
                    {"opening_time": [message], "closing_time": [message]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if opening_time is None and operating_days:
                message = "Set opening and closing times for the selected days."
                return Response(
                    {"opening_time": [message], "closing_time": [message]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if opening_time is not None and not operating_days:
                return Response(
                    {"operating_days": ["Select at least one open day."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if was_verified:
            has_changes = image is not None or document is not None
            for field in ("store_name", "description", "email", "country", "city"):
                if field not in request.data:
                    continue
                value = store_name if field == "store_name" else request.data.get(field)
                if (value or "") != (getattr(vendor, field) or ""):
                    has_changes = True
                    break
            if not has_changes and "address" in request.data:
                profile = ProfileModel.objects.filter(user=request.user).only("address").first()
                has_changes = (request.data.get("address") or "") != (
                    (profile.address if profile else "") or ""
                )
            if not has_changes and schedule_updated:
                current_days = parse_operating_days(vendor.operating_days)
                has_changes = (
                    opening_time != vendor.opening_time
                    or closing_time != vendor.closing_time
                    or operating_days != current_days
                )
            if not has_changes:
                return Response(
                    {"detail": "There are no profile changes to submit."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        vendor.store_name = store_name
        for field in ("store_name", "description", "email", "country", "city"):
            if field in request.data:
                setattr(vendor, field, request.data[field])
        if schedule_updated:
            vendor.opening_time = opening_time
            vendor.closing_time = closing_time
            vendor.operating_days = operating_days
        if image:
            vendor.image = image
        if document:
            vendor.document = document
        if resubmitting:
            vendor.verification_status = "Pending"
            vendor.verified_at = None
        vendor.save()
        if "address" in request.data and request.user.is_authenticated:
            profile, _ = ProfileModel.objects.get_or_create(user=request.user)
            profile.address = request.data["address"]
            profile.save(update_fields=["address"])
        if not was_verified and document:
            notify_admins_vendor_profile_requires_verification(vendor)
        return Response(VendorSerializer(vendor).data)


# Public service details.
class ServiceDetailAPI(APIView):
    # Shows one published service from an approved vendor.
    def get(self, request, slug):
        service = get_object_or_404(
            Service.objects.prefetch_related("images"),
            slug=slug,
            status="Published",
            vendor__verification_status="Verified",
        )
        serializer = ServiceSerializer(service)
        return Response(serializer.data)


# Public vendor list.
class VendorsAPI(APIView):
    # Shows approved vendors.
    def get(self, request):
        vendors = VendorModel.objects.filter(verification_status="Verified").order_by("store_name")
        serializer = PublicVendorSerializer(vendors, many=True)
        return Response(serializer.data)


# Admin vendor review.
class PendingVendorsAPI(APIView):
    permission_classes = [IsAdminUser]

    # Shows vendors waiting for approval or rejected.
    def get(self, request):
        vendors = VendorModel.objects.exclude(verification_status="Verified").order_by("-date")
        serializer = VendorSerializer(vendors, many=True)
        return Response(serializer.data)


# Public vendor details.
class VendorDetailAPI(APIView):
    # Shows one approved vendor's profile.
    def get(self, request, slug):
        vendor = get_object_or_404(VendorModel, slug=slug, verification_status="Verified")
        serializer = PublicVendorDetailSerializer(vendor)
        return Response(serializer.data)


# Admin approval: approves or rejects vendor profiles.
class VendorVerificationAPI(APIView):
    permission_classes = [IsAdminUser]

    # Saves the vendor approval or rejection.
    def post(self, request, pk):
        vendor = get_object_or_404(VendorModel, id=pk)
        action = (request.data.get("action") or "verify").lower()

        if action in ["verify", "approved", "accept"]:
            vendor.verification_status = "Verified"
            vendor.verified_at = timezone.now()
            create_user_notification(
                vendor.user,
                "Your vendor profile has been approved. You can now publish services and receive bookings.",
                notification_type="General",
            )
        elif action in ["reject", "decline", "deny"]:
            vendor.verification_status = "Rejected"
            vendor.verified_at = None
            create_user_notification(
                vendor.user,
                "Your vendor verification was rejected. Please fill in the vendor profile form again, upload the corrected certificate, and submit it for review.",
                notification_type="General",
            )
        else:
            return Response({"error": "action must be verify or reject."}, status=status.HTTP_400_BAD_REQUEST)

        vendor.save(update_fields=["verification_status", "verified_at"])

        return Response({
            "id": vendor.id,
            "store_name": vendor.store_name,
            "verification_status": vendor.verification_status,
            "verified_at": vendor.verified_at,
        })


# Makes and checks the customer's booking details.
def create_customer_booking(customer, data):
    payload = data.copy()
    payload["customer_id"] = customer.pk
    if "service" in payload and "service_id" not in payload:
        payload["service_id"] = payload.pop("service")
    if "notes" in payload and "note" not in payload:
        payload["note"] = payload.pop("notes")

    serializer = BookingSerializer(data=payload)
    if not serializer.is_valid():
        return None, Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    service = serializer.validated_data["service"]
    selected_type = serializer.validated_data.get("service_type", "Store")
    available_types = {"Home", "Store"} if service.service_type == "Both" else {service.service_type}
    if selected_type not in available_types:
        return None, Response(
            {"service_type": [f"This service is only available for {service.service_type.lower()} visits."]},
            status=status.HTTP_400_BAD_REQUEST,
        )

    booking = serializer.save()
    booking.total = booking.service.effective_price
    booking.save(update_fields=["total", "commission_amount", "vendor_amount", "commission_rate"])
    return booking, None


# Removes an unpaid booking and its messages if payment fails.
def discard_unpaid_booking(booking):
    with transaction.atomic():
        booking = Booking.objects.select_for_update().filter(pk=booking.pk).exclude(payment_status="Paid").first()
        if booking:
            Notification.objects.filter(booking=booking).delete()
            booking.delete()


# Customer bookings: adds, shows, and cancels bookings.
class BookingsAPI(APIView):
    # Shows the customer's bookings or stops an invalid detail request.
    def get(self, request, bid=None):
        customer, error = require_customer(request)
        if error is not None:
            return error
        if bid is not None:
            return Response({"detail": "Use POST to cancel a booking."}, status=status.HTTP_405_METHOD_NOT_ALLOWED)
        bookings = visible_bookings(Booking.objects.filter(customer=customer)).select_related(
            "customer", "service", "service__vendor"
        ).prefetch_related("service__images").order_by("-date", "-scheduled_date", "-scheduled_time")
        booking_status = request.query_params.get("booking_status")
        if booking_status and booking_status != "All":
            bookings = bookings.filter(booking_status=booking_status)
        serializer = BookingSerializer(bookings, many=True)
        return Response(serializer.data)

    # Adds a cash booking or cancels an existing one.
    def post(self, request, bid=None):
        customer, error = require_customer(request)
        if error is not None:
            return error
        if bid is not None:
            booking = get_object_or_404(Booking, bid=bid, customer=customer)
            if booking.booking_status not in {"Pending", "Confirmed"}:
                return Response(
                    {"detail": "Only pending or confirmed bookings can be cancelled."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            with transaction.atomic():
                booking = Booking.objects.select_for_update().select_related("service__vendor").get(pk=booking.pk)
                booking.booking_status = "Cancelled"
                if booking.payment_status == "Paid":
                    booking.payment_status = "Refunded"
                    booking.commission_amount = Decimal("0.00")
                    booking.vendor_amount = Decimal("0.00")
                booking.save(update_fields=["booking_status", "payment_status", "commission_amount", "vendor_amount", "updated"])
                create_user_notification(
                    booking.service.vendor.user if booking.service and booking.service.vendor else None,
                    f"Booking {booking.bid} was cancelled by the customer.",
                    notification_type="Booking",
                    booking=booking,
                )
                if booking.payment_status == "Refunded":
                    create_user_notification(
                        booking.customer,
                        f"Your payment of Rs. {booking.total:.2f} for booking {booking.bid} was marked for refund.",
                        notification_type="Payment",
                        booking=booking,
                    )
            return Response(BookingSerializer(booking).data)
        if request.data.get("payment_method") != "COD":
            return Response(
                {"payment_method": ["Use Khalti checkout to create an online payment booking."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        booking, error = create_customer_booking(customer, request.data)
        if error is not None:
            return error
        vendor_user = booking.service.vendor.user if booking.service and booking.service.vendor else None
        create_booking_notification(
            vendor_user,
            booking,
            f"New booking received for {booking.service.title}. Please confirm the appointment.",
            vendor_type="New Order",
        )
        return Response(BookingSerializer(booking).data, status=status.HTTP_201_CREATED)


# Service reviews: shows and adds booking reviews.
class ReviewsAPI(APIView):
    # Shows active reviews for one service.
    def get(self, request, slug):
        service = get_object_or_404(Service.objects.filter(Q(slug=slug) | Q(sid=slug)).distinct())
        reviews = service.reviews.filter(active=True).select_related("user", "service").prefetch_related("service__images")
        serializer = ServiceReviewSerializer(reviews, many=True)
        return Response(serializer.data)

    # Adds a review only for a finished booking that has no review.
    def post(self, request, slug):
        if not request.user.is_authenticated:
            return Response({"detail": "Authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        service = get_object_or_404(Service.objects.filter(Q(slug=slug) | Q(sid=slug)).distinct())
        booking = get_object_or_404(
            Booking,
            bid=request.data.get("booking"),
            customer=request.user,
            service=service,
        )
        if booking.booking_status != "Completed":
            return Response({"detail": "Only completed bookings can be reviewed."}, status=status.HTTP_400_BAD_REQUEST)
        if ServiceReview.objects.filter(booking=booking).exists():
            return Response({"detail": "This booking has already been reviewed."}, status=status.HTTP_400_BAD_REQUEST)
        review = ServiceReview.objects.create(
            service=service,
            booking=booking,
            user=request.user,
            rating=request.data.get("rating"),
            review=request.data.get("review", ""),
            is_verified=True,
        )
        return Response(ServiceReviewSerializer(review).data, status=status.HTTP_201_CREATED)


# Customer review history.
class MyReviewsAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows reviews written by the logged-in customer.
    def get(self, request):
        reviews = ServiceReview.objects.filter(user=request.user).select_related("user", "service").order_by("-date")
        return Response(ServiceReviewSerializer(reviews, many=True).data)


# Makes a message for a valid user.
def create_user_notification(user, message, notification_type="General", booking=None):
    if user is None:
        return None
    if not getattr(user, "is_authenticated", False) and user.pk is None:
        return None
    return Notification.objects.create(
        user=user,
        message=message,
        notification_type=notification_type,
        booking=booking,
    )


# Tells admins once that a vendor needs approval.
def notify_admins_vendor_profile_requires_verification(vendor):
    message_prefix = f"Vendor verification required for vendor ID {vendor.pk}:"
    message = (
        f"{message_prefix} {vendor.store_name or 'This vendor'} submitted verification documents."
    )
    admins = UserModel.objects.filter(is_staff=True)
    for admin_user in admins:
        already_notified = Notification.objects.filter(
            user=admin_user,
            notification_type="General",
            read=False,
            message__startswith=message_prefix,
        ).exists()
        if not already_notified:
            create_user_notification(admin_user, message)


# Makes a booking message and may add a vendor message type.
def create_booking_notification(user, booking, message, *, notification_type="Booking", vendor_type=None):
    if booking is None:
        return None
    notification = create_user_notification(
        user,
        message,
        notification_type=notification_type,
        booking=booking,
    )
    if notification is not None and vendor_type:
        notification.message = f"{vendor_type}: {message}"
        notification.save(update_fields=["message"])
    return notification


# Notifications: shows messages and marks them as read.
class NotificationsAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows messages for the logged-in user.
    def get(self, request):
        notifications = Notification.objects.filter(user=request.user).order_by("-created_at")
        payload = [
            {
                "id": item.id,
                "message": item.message,
                "notification_type": item.notification_type,
                "read": item.read,
                "booking_id": item.booking_id if item.booking else None,
                "created_at": item.created_at.isoformat() if item.created_at else None,
            }
            for item in notifications
        ]
        return Response(payload)

    # Marks a message or a chosen message as read.
    def patch(self, request, pk=None):
        if pk is None:
            pk = request.data.get("id")
        notification = get_object_or_404(Notification, id=pk, user=request.user)
        notification.read = request.data.get("read", True)
        notification.save(update_fields=["read", "updated_at"])
        return Response({
            "id": notification.id,
            "message": notification.message,
            "notification_type": notification.notification_type,
            "read": notification.read,
            "booking_id": notification.booking_id if notification.booking else None,
            "created_at": notification.created_at.isoformat() if notification.created_at else None,
        })


# Customer address: shows and changes address details.
class CustomerAddressAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows the customer's saved address.
    def get(self, request):
        profile, _ = ProfileModel.objects.get_or_create(user=request.user)
        return Response([self.as_address(profile)])

    # Adds or changes the customer's address.
    def post(self, request):
        profile, _ = ProfileModel.objects.get_or_create(user=request.user)
        self.update_profile(profile, request.data)
        return Response(self.as_address(profile), status=status.HTTP_201_CREATED)

    # Changes the customer's address record.
    def patch(self, request, pk):
        profile = get_object_or_404(ProfileModel, pk=pk, user=request.user)
        self.update_profile(profile, request.data)
        return Response(self.as_address(profile))

    # Removes the customer's address.
    def delete(self, request, pk):
        profile = get_object_or_404(ProfileModel, pk=pk, user=request.user)
        profile.address = ""
        profile.save(update_fields=["address"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    # Changes the allowed address fields.
    @staticmethod
    def update_profile(profile, data):
        for field in ("full_name", "mobile", "address"):
            if field in data:
                setattr(profile, field, data[field])
        profile.save(update_fields=["full_name", "mobile", "address"])

    # Formats the address data for the response.
    @staticmethod
    def as_address(profile):
        return {
            "id": profile.id,
            "full_name": profile.full_name,
            "mobile": profile.mobile,
            "email": profile.user.email,
            "country": "",
            "city": "",
            "address": profile.address,
        }


# Admin dashboard: gives a quick view of the whole website.
class AdminDashboardAPI(APIView):
    permission_classes = [IsAdminUser]

    # Makes the website totals and chart data.
    def get(self, request):
        total_services = Service.objects.count()
        total_vendors = VendorModel.objects.count()
        verified_vendors = VendorModel.objects.filter(verification_status="Verified").count()
        pending_vendors = VendorModel.objects.exclude(verification_status="Verified").count()
        total_bookings = Booking.objects.count()
        total_revenue = Booking.objects.filter(payment_status="Paid").aggregate(total=Sum("total"))["total"] or 0
        total_platform_commission = Booking.objects.filter(payment_status="Paid").aggregate(total=Sum("commission_amount"))["total"] or 0
        total_vendor_payout = Booking.objects.filter(payment_status="Paid").aggregate(total=Sum("vendor_amount"))["total"] or 0
        open_disputes = Dispute.objects.filter(status="Open").count()

        booking_status_data = list(
            Booking.objects.values("booking_status").annotate(total=Count("id")).order_by("booking_status")
        )

        chart_data = []
        max_value = max((item["total"] for item in booking_status_data), default=1)
        for item in booking_status_data:
            chart_data.append({
                "label": item["booking_status"],
                "value": item["total"],
                "percent": 0 if max_value == 0 else round((item["total"] / max_value) * 100),
            })

        return Response({
            "total_services": total_services,
            "total_vendors": total_vendors,
            "verified_vendors": verified_vendors,
            "pending_vendors": pending_vendors,
            "total_bookings": total_bookings,
            "total_revenue": float(total_revenue),
            "total_platform_commission": float(total_platform_commission),
            "total_vendor_payout": float(total_vendor_payout),
            "open_disputes": open_disputes,
            "booking_status": chart_data,
            "pending_vendor_list": [
                {
                    "id": vendor.id,
                    "store_name": vendor.store_name,
                    "email": vendor.email,
                    "verification_status": vendor.verification_status,
                }
                for vendor in VendorModel.objects.exclude(verification_status="Verified").order_by("-date")[:5]
            ],
        })


# Starts a Khalti payment.
class KhaltiInitiateAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Makes a booking and opens Khalti payment.
    def post(self, request):
        customer, error = require_customer(request)
        if error is not None:
            return error

        booking_id = request.data.get("booking_id")
        booking = None
        if booking_id:
            booking = get_object_or_404(Booking, id=booking_id, customer=customer)
            if booking.payment_method != "Khalti":
                return Response(
                    {"error": "Only online payment bookings can use Khalti checkout."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        secret_key = str(getattr(settings, "KHALTI_SECRET_KEY", "") or "").strip()
        if not secret_key:
            if booking is not None:
                discard_unpaid_booking(booking)
            return Response(
                {
                    "error": "Khalti is unavailable. No booking was saved. Please use cash on service for now or try again later."
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if booking is None:
            booking_data = request.data.copy()
            booking_data["payment_method"] = "Khalti"
            booking, error = create_customer_booking(customer, booking_data)
            if error is not None:
                return error

        if booking.payment_status == "Paid":
            return Response({"error": "This booking is already paid."}, status=status.HTTP_400_BAD_REQUEST)
        if booking.booking_status in {"Cancelled", "Declined"}:
            return Response({"error": "Payment cannot be initiated for a cancelled or declined booking."}, status=status.HTTP_400_BAD_REQUEST)
        amount_value = booking.total
        if amount_value <= 0:
            discard_unpaid_booking(booking)
            return Response({"error": "The booking has no payable amount."}, status=status.HTTP_400_BAD_REQUEST)

        payload = {
            "return_url": getattr(settings, "KHALTI_RETURN_URL", "http://localhost:8000/api/payments/khalti/callback/"),
            "website_url": getattr(settings, "WEBSITE_URL", "http://localhost:8000"),
            "amount": int(amount_value * 100),
            "purchase_order_id": f"booking-{booking.id}",
            "purchase_order_name": booking.service.title if booking.service else "GlowNext Booking",
            "customer_info": {
                "name": booking.customer.username if booking.customer else "Customer",
                "email": booking.customer.email if booking.customer else "customer@example.com",
                "phone": "9800000000",
            },
        }

        url = getattr(settings, "KHALTI_BASE_URL", "https://dev.khalti.com/api/v2/") + "epayment/initiate/"

        req = urllib_request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Key {secret_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

        try:
            with urllib_request.urlopen(req, timeout=15) as res:
                response_data = json.loads(res.read().decode("utf-8"))
        except (URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError):
            discard_unpaid_booking(booking)
            return Response(
                {
                    "error": "Khalti could not start your payment. No booking was saved. Please use cash on service for now or try again later."
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        payment_url = response_data.get("payment_url") if isinstance(response_data, dict) else None
        pidx = response_data.get("pidx") if isinstance(response_data, dict) else None
        if not isinstance(payment_url, str) or not payment_url or not isinstance(pidx, str) or not pidx:
            discard_unpaid_booking(booking)
            return Response(
                {
                    "error": "Khalti could not start your payment. No booking was saved. Please use cash on service for now or try again later."
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        booking.payment_method = "Khalti"
        booking.payment_status = "Processing"
        booking.khalti_pidx = pidx
        booking.khalti_txn_id = response_data.get("purchase_order_id")
        booking.save(update_fields=["payment_method", "payment_status", "khalti_pidx", "khalti_txn_id", "commission_rate", "commission_amount", "vendor_amount", "updated"])

        return Response({
            "message": "Payment started.",
            "payment_url": payment_url,
            "pidx": pidx,
            "bid": booking.bid,
            "amount": amount_value,
        })


# Khalti return: checks payment status and changes the booking.
class KhaltiCallbackAPI(APIView):
    # Makes the website link for payment success or failure.
    @staticmethod
    def frontend_redirect(success, purchase_order_id=""):
        frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:5173").rstrip("/")
        route = "/payment/success" if success else "/payment/failure"
        query = urlencode({"purchase_order_id": purchase_order_id}) if purchase_order_id else ""
        target = f"{frontend_url}{route}"
        return redirect(f"{target}?{query}" if query else target)

    # Checks Khalti and handles paid, canceled, or refunded payments.
    def get(self, request):
        pidx = request.GET.get("pidx")
        purchase_order_id = request.GET.get("purchase_order_id", "")
        if not pidx:
            return self.frontend_redirect(False, purchase_order_id)

        secret_key = str(getattr(settings, "KHALTI_SECRET_KEY", "") or "").strip()
        if not secret_key:
            return self.frontend_redirect(False, purchase_order_id)
        url = getattr(settings, "KHALTI_BASE_URL", "https://dev.khalti.com/api/v2/") + "epayment/lookup/"

        payload = json.dumps({"pidx": pidx}).encode("utf-8")
        req = urllib_request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Key {secret_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

        try:
            with urllib_request.urlopen(req, timeout=15) as res:
                data = json.loads(res.read().decode("utf-8"))
        except Exception:
            return self.frontend_redirect(False, purchase_order_id)

        if not isinstance(data, dict) or data.get("pidx") != pidx:
            return self.frontend_redirect(False, purchase_order_id)

        status_name = data.get("status")
        if status_name == "Completed":
            with transaction.atomic():
                booking = (
                    Booking.objects.select_for_update()
                    .select_related("customer", "service", "service__vendor", "service__vendor__user")
                    .filter(khalti_pidx=pidx)
                    .first()
                )
                try:
                    paid_amount = int(data.get("total_amount"))
                except (TypeError, ValueError):
                    return self.frontend_redirect(False, purchase_order_id)
                expected_order_id = f"booking-{booking.id}" if booking else None
                if (
                    booking is None
                    or paid_amount != int(booking.total * 100)
                    or (purchase_order_id and purchase_order_id != expected_order_id)
                ):
                    return self.frontend_redirect(False, purchase_order_id)
                if booking.payment_status != "Paid":
                    booking.payment_status = "Paid"
                    transaction_data = data.get("transaction")
                    booking.khalti_txn_id = (
                        data.get("transaction_id")
                        or (
                            transaction_data.get("txnId")
                            if isinstance(transaction_data, dict)
                            else None
                        )
                        or booking.khalti_txn_id
                    )
                    booking.save(update_fields=["payment_status", "khalti_txn_id", "updated"])
                    create_booking_notification(
                        booking.service.vendor.user if booking.service and booking.service.vendor else None,
                        booking,
                        f"New booking received for {booking.service.title}. Please confirm the appointment.",
                        vendor_type="New Order",
                    )
                    create_user_notification(
                        booking.customer,
                        f"Your payment of Rs. {booking.total} for {booking.service.title if booking.service else 'your booking'} was successful. "
                        f"Booking ID: {booking.bid}.",
                        notification_type="Payment",
                        booking=booking,
                    )
                    create_user_notification(
                        booking.service.vendor.user if booking.service and booking.service.vendor else None,
                        f"Payment received for booking {booking.bid}. Your earnings are Rs. {booking.vendor_amount}.",
                        notification_type="Payment",
                        booking=booking,
                    )
            purchase_order_id = purchase_order_id or data.get("purchase_order_id", "")
            return self.frontend_redirect(True, purchase_order_id)

        if status_name in {"Expired", "User canceled"}:
            for booking in Booking.objects.filter(khalti_pidx=pidx, payment_status="Processing"):
                discard_unpaid_booking(booking)
        elif status_name == "Refunded":
            try:
                refunded_amount = int(data.get("total_amount"))
            except (TypeError, ValueError):
                return self.frontend_redirect(False, purchase_order_id)
            with transaction.atomic():
                booking = (
                    Booking.objects.select_for_update()
                    .select_related("customer", "service", "service__vendor", "service__vendor__user")
                    .filter(khalti_pidx=pidx)
                    .first()
                )
                if (
                    booking is None
                    or refunded_amount != int(booking.total * 100)
                    or booking.payment_status == "Refunded"
                ):
                    return self.frontend_redirect(False, purchase_order_id)
                booking.payment_status = "Refunded"
                booking.save(update_fields=["payment_status", "commission_amount", "vendor_amount", "updated"])
                create_user_notification(
                    booking.customer,
                    f"Your payment of Rs. {booking.total} for booking {booking.bid} was refunded.",
                    notification_type="Payment",
                    booking=booking,
                )
                create_user_notification(
                    booking.service.vendor.user if booking.service and booking.service.vendor else None,
                    f"Payment for booking {booking.bid} was refunded.",
                    notification_type="Payment",
                    booking=booking,
                )

        return self.frontend_redirect(False, purchase_order_id or data.get("purchase_order_id", ""))


# Customer disputes: shows and adds disputes.
class CustomerDisputeListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows the customer's disputes and can filter them by status.
    def get(self, request):
        disputes = (
            Dispute.objects.filter(customer=request.user)
            .select_related("vendor", "booking", "booking__service")
            .order_by("-date")
        )
        status_filter = request.query_params.get("status")
        if status_filter:
            valid_statuses = {value for value, _ in DISPUTE_STATUS}
            if status_filter not in valid_statuses:
                return Response({"status": ["Choose a valid dispute status."]}, status=status.HTTP_400_BAD_REQUEST)
            if status_filter == "Closed":
                disputes = disputes.filter(status__in=("Resolved", "Rejected", "Closed"))
            else:
                disputes = disputes.filter(status=status_filter)
        serializer = DisputeSerializer(disputes, many=True, context={"request": request})
        return Response(serializer.data)

    # Checks the details and adds a dispute for a customer booking.
    def post(self, request):
        booking_val = request.data.get("booking_id") or request.data.get("booking")
        if not booking_val:
            return Response({"detail": "booking or booking_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        booking = (
            Booking.objects.filter(bid=str(booking_val), customer=request.user).first()
            or Booking.objects.filter(id=booking_val if str(booking_val).isdigit() else -1, customer=request.user).first()
        )
        if not booking:
            return Response(
                {"detail": "Booking not found or does not belong to you."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if booking.booking_status not in ("Completed", "Confirmed", "Pending"):
            return Response(
                {"detail": "Disputes can only be raised for active or completed bookings."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            booking = Booking.objects.select_for_update().get(pk=booking.pk)
            if Dispute.objects.filter(booking=booking).exists():
                return Response(
                    {"detail": "A dispute has already been raised for this booking."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        vendor = booking.service.vendor if booking.service else None
        if vendor is None:
            return Response(
                {"detail": "Cannot raise a dispute — no vendor associated with this booking."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reason_aliases = {
            "Service Quality": "Service quality issue",
            "Vendor No Show": "Beautician did not arrive",
            "Billing Issue": "Payment issue",
            "Safety Issue": "Safety issue",
        }
        reason = reason_aliases.get(request.data.get("reason"), request.data.get("reason", "Other"))
        valid_reasons = {value for value, _ in DISPUTE_REASON}
        if reason not in valid_reasons:
            return Response({"reason": ["Choose a valid dispute reason."]}, status=status.HTTP_400_BAD_REQUEST)
        description = (request.data.get("description") or "").strip()
        if not description:
            return Response({"description": ["Please describe your issue."]}, status=status.HTTP_400_BAD_REQUEST)

        dispute = Dispute.objects.create(
            vendor=vendor,
            booking=booking,
            customer=request.user,
            reason=reason,
            subject=request.data.get("subject", ""),
            description=description,
            amount=booking.total,
            status="Open",
        )

      

        for admin_user in UserModel.objects.filter(is_staff=True):
            create_user_notification(
                admin_user,
                f"New dispute raised by {request.user.email} for booking {booking.bid}. Reason: {dispute.get_reason_display()}.",
                notification_type="General",
            )

        if vendor.user:
            create_user_notification(
                vendor.user,
                f"A customer has raised a dispute for booking {booking.bid} ({booking.service.title if booking.service else 'N/A'}). "
                f"Reason: {dispute.get_reason_display()}. Please check your dispute panel.",
                notification_type="General",
            )

        serializer = DisputeSerializer(dispute, context={"request": request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)


# Finds a dispute using its database number or public ID.
def get_dispute_by_lookup(lookup, **filters):
    if str(lookup).isdigit():
        d = Dispute.objects.filter(id=int(lookup), **filters).first()
        if d:
            return d
    d = Dispute.objects.filter(did=str(lookup), **filters).first()
    if d:
        return d
    return None


# Customer dispute details.
class CustomerDisputeDetailAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows one dispute that belongs to the customer.
    def get(self, request, pk):
        dispute = get_dispute_by_lookup(pk, customer=request.user)
        if not dispute:
            return Response({"detail": "Dispute not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = DisputeSerializer(dispute, context={"request": request})
        return Response(serializer.data)


# Vendor dispute list.
class VendorDisputeListAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows disputes assigned to the logged-in vendor.
    def get(self, request):
        vendor = current_vendor(request)
        if not vendor:
            return Response({"detail": "Vendor profile not found."}, status=status.HTTP_404_NOT_FOUND)
        disputes = (
            Dispute.objects.filter(vendor=vendor)
            .select_related("customer", "booking", "booking__service")
            .order_by("-date")
        )
        status_filter = request.query_params.get("status")
        if status_filter:
            valid_statuses = {value for value, _ in DISPUTE_STATUS}
            if status_filter not in valid_statuses:
                return Response({"status": ["Choose a valid dispute status."]}, status=status.HTTP_400_BAD_REQUEST)
            if status_filter == "Closed":
                disputes = disputes.filter(status__in=("Resolved", "Rejected", "Closed"))
            else:
                disputes = disputes.filter(status=status_filter)
        serializer = DisputeSerializer(disputes, many=True, context={"request": request})
        return Response(serializer.data)


# Vendor dispute details.
class VendorDisputeDetailAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Shows one dispute assigned to the vendor.
    def get(self, request, pk):
        vendor = current_vendor(request)
        if not vendor:
            return Response({"detail": "Vendor profile not found."}, status=status.HTTP_404_NOT_FOUND)
        dispute = get_dispute_by_lookup(pk, vendor=vendor)
        if not dispute:
            return Response({"detail": "Dispute not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = DisputeSerializer(dispute, context={"request": request})
        return Response(serializer.data)


# Vendor dispute response.
class VendorDisputeResponseAPI(APIView):
    permission_classes = [IsAuthenticated]

    # Sends the vendor's answer and marks the dispute for review.
    def post(self, request, pk):
        vendor = current_vendor(request)
        if not vendor:
            return Response({"detail": "Vendor profile not found."}, status=status.HTTP_404_NOT_FOUND)
        dispute = get_dispute_by_lookup(pk, vendor=vendor)
        if not dispute:
            return Response({"detail": "Dispute not found."}, status=status.HTTP_404_NOT_FOUND)

        if dispute.status in ("Resolved", "Rejected", "Closed"):
            return Response(
                {"detail": "This dispute is already closed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        vendor_response_text = (request.data.get("vendor_response") or "").strip()
        if not vendor_response_text:
            return Response(
                {"vendor_response": ["Vendor response cannot be empty."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        dispute.vendor_response = vendor_response_text
        dispute.vendor_responded_at = timezone.now()
        dispute.status = "Under Review"
        dispute.save(update_fields=["vendor_response", "vendor_responded_at", "status", "updated"])

        if dispute.customer:
            create_user_notification(
                dispute.customer,
                f"The vendor has responded to your dispute (ID: {dispute.did}). "
                "Admin is reviewing the case.",
                notification_type="General",
            )

        serializer = DisputeSerializer(dispute, context={"request": request})
        return Response(serializer.data)


# Admin reports: shows bookings, money, vendors, and disputes.
class AdminAnalyticsAPI(APIView):
    permission_classes = [IsAdminUser]

    # Makes the report for the last 30 days.
    def get(self, request):
        today = timezone.localdate()
        thirty_days_ago = today - timedelta(days=30)

        all_bookings = Booking.objects.all()
        paid_bookings = all_bookings.filter(payment_status="Paid")

        revenue = paid_bookings.aggregate(
            gross=Sum("total"),
            commission=Sum("commission_amount"),
            vendor_amount=Sum("vendor_amount"),
        )

        booking_by_status = list(
            all_bookings.values("booking_status")
            .annotate(count=Count("id"))
            .order_by("booking_status")
        )

        daily_trend = list(
            all_bookings.filter(date__date__gte=thirty_days_ago)
            .annotate(day=TruncDate("date"))
            .values("day")
            .annotate(count=Count("id"))
            .order_by("day")
        )

        all_disputes = Dispute.objects.all()

        return Response({
            "booking": {
                "total": all_bookings.count(),
                "pending": all_bookings.filter(booking_status="Pending").count(),
                "confirmed": all_bookings.filter(booking_status="Confirmed").count(),
                "completed": all_bookings.filter(booking_status="Completed").count(),
                "cancelled": all_bookings.filter(booking_status="Cancelled").count(),
                "home_service": all_bookings.filter(service_type="Home").count(),
                "store_service": all_bookings.filter(service_type="Store").count(),
                "by_status": booking_by_status,
                "daily_trend_30d": [
                    {"date": str(r["day"]), "count": r["count"]}
                    for r in daily_trend
                ],
            },
            "revenue": {
                "gross_total": float(revenue["gross"] or 0),
                "total_commission": float(revenue["commission"] or 0),
                "total_vendor_amount": float(revenue["vendor_amount"] or 0),
                "net_platform_revenue": float(revenue["commission"] or 0),
            },
            "vendor": {
                "total": VendorModel.objects.count(),
                "active": VendorModel.objects.filter(verification_status="Verified").count(),
                "pending": VendorModel.objects.filter(verification_status="Pending").count(),
                "rejected": VendorModel.objects.filter(verification_status="Rejected").count(),
            },
            "customer": {
                "total": UserModel.objects.filter(profile__user_type="Customer").count(),
                "new_30d": UserModel.objects.filter(
                    date_joined__date__gte=thirty_days_ago,
                    profile__user_type="Customer",
                ).count(),
            },
            "dispute": {
                "total": all_disputes.count(),
                "open": all_disputes.filter(status="Open").count(),
                "under_review": all_disputes.filter(status="Under Review").count(),
                "resolved": all_disputes.filter(status="Resolved").count(),
                "rejected": all_disputes.filter(status="Rejected").count(),
            },
        })


# Admin dispute list.
class AdminDisputeListAPI(APIView):
    permission_classes = [IsAdminUser]

    # Shows all disputes and can filter them by status or vendor.
    def get(self, request):
        disputes = (
            Dispute.objects.all()
            .select_related("vendor", "booking", "booking__service", "customer", "resolved_by")
            .order_by("-date")
        )

        status_filter = request.query_params.get("status")
        if status_filter:
            if status_filter == "Closed":
                disputes = disputes.filter(status__in=("Resolved", "Rejected", "Closed"))
            else:
                disputes = disputes.filter(status=status_filter)

        reason_filter = request.query_params.get("reason")
        if reason_filter:
            disputes = disputes.filter(reason=reason_filter)

        vendor_filter = request.query_params.get("vendor_id")
        if vendor_filter:
            disputes = disputes.filter(vendor_id=vendor_filter)

        search = request.query_params.get("search")
        if search:
            disputes = disputes.filter(
                Q(did__icontains=search)
                | Q(customer__email__icontains=search)
                | Q(vendor__store_name__icontains=search)
                | Q(booking__bid__icontains=search)
            )

        serializer = DisputeSerializer(disputes, many=True, context={"request": request})
        return Response(serializer.data)


# Admin dispute details and final decision.
class AdminDisputeDetailAPI(APIView):
    permission_classes = [IsAdminUser]

    # Shows a dispute and the records linked to it.
    def get(self, request, pk):
        dispute = get_object_or_404(
            Dispute.objects.select_related(
                "vendor", "booking", "booking__service", "customer", "resolved_by"
            ),
            pk=pk,
        )
        serializer = DisputeSerializer(dispute, context={"request": request})
        return Response(serializer.data)

    # Changes the dispute status and adds the admin's decision.
    def patch(self, request, pk):
        dispute = get_object_or_404(Dispute, pk=pk)
        old_status = dispute.status

        allowed_fields = ("status", "admin_response", "resolution")
        previous = {
            "admin_response": dispute.admin_response,
            "resolution": dispute.resolution,
        }
        changed = []
        for field in allowed_fields:
            if field in request.data:
                setattr(dispute, field, request.data[field])
                changed.append(field)

        if not changed:
            return Response({"detail": "No valid fields to update."}, status=status.HTTP_400_BAD_REQUEST)

        new_status = dispute.status
        valid_statuses = {value for value, _ in DISPUTE_STATUS}
        if "status" in request.data and new_status not in valid_statuses:
            return Response({"status": ["Choose a valid dispute status."]}, status=status.HTTP_400_BAD_REQUEST)

        if new_status in ("Resolved", "Rejected", "Closed") and old_status != new_status:
            dispute.resolved_by = request.user
            dispute.resolved_at = timezone.now()

        dispute.save()

        action_parts = []
        if "status" in request.data and old_status != new_status:
            action_parts.append(f"Status: {old_status} → {new_status}")
        if "admin_response" in request.data:
            action_parts.append("Admin response updated")
       

        details_changed = any(
            field in request.data and previous[field] != getattr(dispute, field)
            for field in previous
        )
        if dispute.customer and (
            old_status != new_status
            or (new_status == "Rejected" and details_changed)
        ):
            if new_status == "Rejected":
                message = (
                    f"Your dispute (ID: {dispute.did}) for booking "
                    f"{dispute.booking.bid if dispute.booking else 'N/A'} "
                    "has been rejected by an admin."
                )
            else:
                message = (
                    f"Your dispute (ID: {dispute.did}) status has been updated "
                    f"to '{new_status}'."
                )
            if dispute.admin_response:
                message += f" Admin response: {dispute.admin_response}"
            if dispute.resolution:
                message += f" Resolution details: {dispute.resolution}"
            create_user_notification(
                dispute.customer,
                message,
                notification_type="General",
                booking=dispute.booking,
            )

        if new_status in ("Resolved", "Rejected", "Closed") and dispute.vendor and dispute.vendor.user:
            create_user_notification(
                dispute.vendor.user,
                f"A dispute against your booking (ID: {dispute.booking.bid if dispute.booking else 'N/A'}) "
                f"has been {new_status.lower()} by the admin.",
                notification_type="General",
            )

        serializer = DisputeSerializer(dispute, context={"request": request})
        return Response(serializer.data)
