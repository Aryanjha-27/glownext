import os

from django.core.files.base import ContentFile
from django.db import migrations, models


def preserve_current_category_images(apps, schema_editor):
    Category = apps.get_model("store", "Category")
    Service = apps.get_model("store", "Service")
    ServiceImage = apps.get_model("store", "ServiceImage")
    database = schema_editor.connection.alias
    category_storage = Category._meta.get_field("image").storage
    service_image_storage = ServiceImage._meta.get_field("image").storage

    for category in Category.objects.using(database).all().iterator():
        if category.image:
            continue

        services = (
            Service.objects.using(database)
            .filter(category=category.title, status="Published")
            .exclude(category="")
            .order_by("-date")
        )
        for service in services.iterator():
            images = ServiceImage.objects.using(database).filter(
                service_id=service.pk,
            ).order_by("position", "pk")
            image = images.filter(is_primary=True).first() or images.first()
            image_name = None
            if image:
                image_name = image.image.name
            elif service.thumbnail:
                image_name = service.thumbnail.name
            if not image_name:
                continue

            try:
                with service_image_storage.open(image_name, "rb") as source:
                    image_content = source.read()
            except FileNotFoundError:
                continue

            filename = os.path.basename(image_name)
            category.image = category_storage.save(
                f"category/legacy-review/{category.pk}/{filename}",
                ContentFile(image_content, name=filename),
            )
            category.save(using=database, update_fields=["image"])
            break


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0014_serviceimage'),
    ]

    operations = [
        migrations.AddField(
            model_name='category',
            name='original_image',
            field=models.FileField(blank=True, editable=False, null=True, upload_to='category/original'),
        ),
        migrations.RunPython(
            preserve_current_category_images,
            migrations.RunPython.noop,
        ),
    ]
