import django.core.validators
from django.db import migrations, models
import django.db.models.deletion


def copy_existing_thumbnails(apps, schema_editor):
    Service = apps.get_model("store", "Service")
    ServiceImage = apps.get_model("store", "ServiceImage")
    database = schema_editor.connection.alias

    services = (
        Service.objects.using(database)
        .exclude(thumbnail__isnull=True)
        .exclude(thumbnail="")
    )
    for service in services.iterator():
        ServiceImage.objects.using(database).create(
            service_id=service.pk,
            image=service.thumbnail,
            is_primary=True,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0013_category"),
    ]

    operations = [
        migrations.CreateModel(
            name="ServiceImage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("image", models.ImageField(upload_to="service/gallery")),
                ("position", models.PositiveIntegerField(default=0)),
                ("is_primary", models.BooleanField(default=False)),
                ("focal_x", models.FloatField(default=50, validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(100)])),
                ("focal_y", models.FloatField(default=50, validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(100)])),
                ("service", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="images", to="store.service")),
            ],
            options={
                "ordering": ["position", "id"],
            },
        ),
        migrations.RunPython(copy_existing_thumbnails, migrations.RunPython.noop),
    ]
