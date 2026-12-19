from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as tr

from .models import Property
from .uploads import save_property_images


class PropertyForm(forms.ModelForm):
    class Meta:
        model = Property
        fields = [
            "title", "description", "listing_type", "property_type", "status", "price", "area_sqft",
            "bedrooms", "bathrooms", "parking_spaces", "floor", "frontage_ft",
            "address", "city", "state", "country", "pincode",
            "amenities", "contact_phone", "image_url", "is_featured",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "address": forms.Textarea(attrs={"rows": 2}),
            "amenities": forms.Textarea(attrs={"rows": 2, "placeholder": "Lift, CCTV, Power Backup, Parking"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                continue
            field.widget.attrs["class"] = "f"
        self.fields["listing_type"].choices = Property.LISTING_TYPE_CHOICES
        self.fields["property_type"].choices = Property.PROPERTY_TYPE_CHOICES
        self.fields["status"].choices = Property.STATUS_CHOICES
        for name in ("description", "address", "pincode", "area_sqft", "parking_spaces"):
            self.fields[name].required = False
        self.fields["image_url"].label = tr("Photo link (optional)")
        self.fields["price"].min_value = 0

    def clean_area_sqft(self):
        return self.cleaned_data.get("area_sqft") or 0

    def clean_parking_spaces(self):
        return self.cleaned_data.get("parking_spaces") or 0

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price is None or price < 0 or price >= Decimal(10) ** 13:
            raise forms.ValidationError(tr("Enter a valid price."))
        return price


def _form_page(request, form, prop=None):
    limit = getattr(settings, "MAX_PROPERTY_IMAGES", 10)
    existing = list(prop.images.all()) if prop else []
    return render(request, "dashboard/property_form.html", {
        "form": form,
        "prop": prop,
        "existing": existing,
        "max_images": limit,
        "max_mb": getattr(settings, "MAX_IMAGE_MB", 5),
        "slots_left": max(0, limit - len(existing)),
    })


@login_required
def property_form(request, uuid=None):
    prop = get_object_or_404(Property, uuid=uuid, owner=request.user) if uuid else None

    if request.method != "POST":
        return _form_page(request, PropertyForm(instance=prop, initial={} if prop else {"country": "India"}), prop)

    form = PropertyForm(request.POST, instance=prop)
    if not form.is_valid():
        return _form_page(request, form, prop)

    obj = form.save(commit=False)
    obj.owner = request.user
    if not obj.price_per_sqft and obj.area_sqft:
        obj.price_per_sqft = (obj.price / obj.area_sqft).quantize(Decimal("0.01"))
    obj.save()

    drop = [int(i) for i in request.POST.getlist("remove_images") if i.isdigit()]
    if drop:
        for img in obj.images.filter(id__in=drop):
            img.delete()

    saved, errors = save_property_images(obj, request.FILES.getlist("images"))
    for e in errors:
        messages.error(request, e)
    messages.success(request, tr("Property saved.") + (f" {saved} " + tr("photo(s) added.") if saved else ""))
    return redirect("property_edit", uuid=obj.uuid)
