import os

from django.core.files.base import ContentFile
from django.db import migrations
from django.utils.text import slugify


def persist_legacy_service_categories(apps, schema_editor):
    Category = apps.get_model("store", "Category")
    Service = apps.get_model("store", "Service")
    ServiceImage = apps.get_model("store", "ServiceImage")
    database = schema_editor.connection.alias
    category_storage = Category._meta.get_field("image").storage
    service_image_storage = ServiceImage._meta.get_field("image").storage
    categories = Category.objects.using(database)
    known_slugs = {
        slugify(title)
        for title in categories.values_list("title", flat=True)
    }

    service_categories = (
        Service.objects.using(database)
        .exclude(category="")
        .values_list("category", flat=True)
        .distinct()
        .order_by("category")
    )
    for title in service_categories:
        category_slug = slugify(title)
        if not title.strip() or not category_slug or category_slug in known_slugs:
            continue

        category = categories.create(title=title, slug=category_slug)
        known_slugs.add(category_slug)
        services = (
            Service.objects.using(database)
            .filter(category=title, status="Published")
            .order_by("-date")
        )
        for service in services.iterator():
            images = ServiceImage.objects.using(database).filter(
                service_id=service.pk,
            ).order_by("position", "pk")
            primary_image = images.filter(is_primary=True).first() or images.first()
            image_name = None
            if primary_image:
                image_name = primary_image.image.name
            elif service.thumbnail:
                image_name = service.thumbnail.name
            if not image_name:
                continue

            try:
                with service_image_storage.open(image_name, "rb") as source:
                    image_content = source.read()
            except FileNotFoundError:
                break

            filename = os.path.basename(image_name)
            category.image = category_storage.save(
                f"category/legacy-review/{category.pk}/{filename}",
                ContentFile(image_content, name=filename),
            )
            category.save(using=database, update_fields=["image"])
            break


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0015_category_original_image"),
    ]

    operations = [
        migrations.RunPython(
            persist_legacy_service_categories,
            migrations.RunPython.noop,
        ),
    ]
