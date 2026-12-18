from django import forms
from ..models import PrimeVendorMaster


class PrimeVendorMasterForm(forms.ModelForm):
    class Meta:
        model = PrimeVendorMaster
        fields = [
            'pvm_vendor',
            'pvm_vehicletype',
            'pvm_agreed_km',
            'pvm_agreed_rate',
            'pvm_extra_km_rate',
            'pvm_agreed_hrs',
            'pvm_extra_hrs_rate',
            'pvm_no_of_vehicles',
            'pvm_is_active',
            'pvm_valid_from',
            'pvm_valid_to',
        ]
        widgets = {
            'pvm_valid_from': forms.DateInput(attrs={'type': 'date'}),
            'pvm_valid_to': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['pvm_vendor'].empty_label = "--Select Vendor--"
        self.fields['pvm_vehicletype'].empty_label = "--Select Vehicle Type--"

    def clean(self):
        cleaned_data = super().clean()
        valid_from = cleaned_data.get('pvm_valid_from')
        valid_to = cleaned_data.get('pvm_valid_to')
        no_of_vehicles = cleaned_data.get('pvm_no_of_vehicles')

        if valid_from and valid_to and valid_to < valid_from:
            self.add_error('pvm_valid_to', "Validity end date must be on or after the start date.")

        if no_of_vehicles is not None and no_of_vehicles < 1:
            self.add_error('pvm_no_of_vehicles', "No. of vehicles must be at least 1.")

        for field_name in [
            'pvm_agreed_km', 'pvm_agreed_rate', 'pvm_extra_km_rate',
            'pvm_agreed_hrs', 'pvm_extra_hrs_rate'
        ]:
            val = cleaned_data.get(field_name)
            if val is not None and val < 0:
                self.add_error(field_name, "Value cannot be negative.")

        return cleaned_data
