from django.db import migrations
from django.utils.text import slugify


def backfill(apps, schema_editor):
    User = apps.get_model("auth", "User")
    Organization = apps.get_model("hcore", "Organization")
    Membership = apps.get_model("hcore", "Membership")
    taken = set(Organization.objects.values_list("slug", flat=True))
    for user in User.objects.all().iterator():
        if Membership.objects.filter(user=user).exists():
            continue
        name = (user.first_name or user.username or "workspace").strip()
        root = slugify(name)[:60] or "org"
        slug, i = root, 2
        while slug in taken:
            slug = f"{root}-{i}"
            i += 1
        taken.add(slug)
        org = Organization.objects.create(name=f"{name}'s workspace", slug=slug, owner=user)
        Membership.objects.create(org=org, user=user, role="owner")


class Migration(migrations.Migration):
    dependencies = [("hcore", "0001_initial"), ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
