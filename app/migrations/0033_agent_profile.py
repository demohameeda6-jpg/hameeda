from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def create_profiles(apps, schema_editor):
    from django.utils.text import slugify
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    Property = apps.get_model("app", "Property")
    AgentProfile = apps.get_model("app", "AgentProfile")
    owner_ids = set(Property.objects.exclude(owner=None).values_list("owner_id", flat=True))
    for user in User.objects.filter(pk__in=owner_ids):
        if AgentProfile.objects.filter(user=user).exists():
            continue
        name = ((user.first_name or "").strip() or user.username or "Agent")
        base = slugify(name)[:60] or "agent"
        slug, i = base, 2
        while AgentProfile.objects.filter(slug=slug).exists():
            slug = f"{base}-{i}"
            i += 1
        props = Property.objects.filter(owner=user)
        last = props.order_by("-created_at").first()
        cities = []
        for c in props.values_list("city", flat=True):
            if c and c not in cities:
                cities.append(c)
        AgentProfile.objects.create(
            user=user, slug=slug, display_name=name, agency=(user.last_name or "").strip(),
            city=last.city if last else "", state=last.state if last else "",
            areas=", ".join(cities[:6]),
        )


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("app", "0032_property_public_page"),
    ]

    operations = [
        migrations.CreateModel(
            name="AgentProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("slug", models.SlugField(max_length=80, unique=True)),
                ("display_name", models.CharField(blank=True, default="", max_length=100)),
                ("agency", models.CharField(blank=True, default="", max_length=120)),
                ("photo_url", models.URLField(blank=True, default="", max_length=500)),
                ("bio", models.TextField(blank=True, default="")),
                ("city", models.CharField(blank=True, default="", max_length=100)),
                ("state", models.CharField(blank=True, default="", max_length=100)),
                ("areas", models.CharField(blank=True, default="", max_length=300)),
                ("languages", models.CharField(blank=True, default="", max_length=200)),
                ("experience_years", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("phone", models.CharField(blank=True, default="", max_length=40)),
                ("is_public", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="agent_profile", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="AgentReview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("rating", models.PositiveSmallIntegerField(default=5)),
                ("text", models.TextField(blank=True, default="")),
                ("is_approved", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("agent", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reviews", to="app.agentprofile")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.RunPython(create_profiles, migrations.RunPython.noop),
    ]
