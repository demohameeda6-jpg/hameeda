from django.db import migrations


def assign(apps, schema_editor):
    User = apps.get_model("auth", "User")
    PropertyListing = apps.get_model("app", "PropertyListing")
    users = list(User.objects.filter(is_active=True).values_list("id", flat=True)[:2])
    if len(users) == 1:
        PropertyListing.objects.filter(owner__isnull=True).update(owner_id=users[0])


class Migration(migrations.Migration):
    dependencies = [("app", "0041_listing_owner")]
    operations = [migrations.RunPython(assign, migrations.RunPython.noop)]
