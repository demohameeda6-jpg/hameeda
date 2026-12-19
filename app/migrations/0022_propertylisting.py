from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0021_agentsettings_calendar_url'),
    ]

    operations = [
        migrations.CreateModel(
            name='PropertyListing',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('property_type', models.CharField(choices=[('flat', 'Flat'), ('kothi', 'Kothi'), ('plot', 'Plot')], max_length=10)),
                ('size', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Size (sqyd)')),
                ('dimension_l', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Dimension Length (ft)')),
                ('dimension_w', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Dimension Width (ft)')),
                ('location', models.CharField(blank=True, max_length=500, verbose_name='Location (Google Maps URL or description)')),
                ('address', models.TextField(blank=True, verbose_name='Address')),
                ('reference', models.CharField(blank=True, max_length=255, verbose_name='Reference')),
                ('expected_rate', models.DecimalField(blank=True, decimal_places=2, max_digits=15, null=True, verbose_name='Expected Rate (₹)')),
                ('listing_date', models.DateField(blank=True, null=True, verbose_name='Listing Date')),
                ('area_built_up', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Area Built Up (sqft)')),
                ('super_area', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Super Area (sqft)')),
                ('carpet_area', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Carpet Area (sqft)')),
                ('bhk_type', models.CharField(blank=True, choices=[('1BHK', '1 BHK'), ('2BHK', '2 BHK'), ('3BHK', '3 BHK'), ('4BHK', '4 BHK')], max_length=10, verbose_name='BHK Configuration')),
                ('builder', models.CharField(blank=True, max_length=255, verbose_name='Builder Name')),
                ('rate_per_sqft', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Rate per Sq.ft (₹)')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
    ]
