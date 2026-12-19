from django import forms

from .models import PropertyListing


class PropertyListingForm(forms.ModelForm):
    class Meta:
        model  = PropertyListing
        exclude = ['created_at', 'owner']
        widgets = {
            'listing_date': forms.DateInput(attrs={'type': 'date'}),
            'address':      forms.Textarea(attrs={'rows': 2}),
            'location':     forms.TextInput(attrs={'placeholder': 'Paste Google Maps link or area name'}),
        }

class SearchForm(forms.Form):
    property_type  = forms.ChoiceField(
        choices=[('', 'All Types'), ('flat', 'Flat'), ('kothi', 'Kothi'), ('plot', 'Plot')],
        required=False, label='Property Type'
    )
    cost_min = forms.DecimalField(required=False, label='Cost From (₹)', min_value=0)
    cost_max = forms.DecimalField(required=False, label='Cost To (₹)',   min_value=0)
    location = forms.CharField(required=False, label='Location',
                               widget=forms.TextInput(attrs={'placeholder': 'Area, city, landmark…'}))
