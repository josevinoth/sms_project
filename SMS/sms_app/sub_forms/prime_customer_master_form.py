from django import forms
from ..models import PrimeCustomerMaster, CustomerInfo


class PrimeCustomerMasterForm(forms.ModelForm):
    class Meta:
        model = PrimeCustomerMaster
        fields = [
            'pcm_customer',
            'pcm_department',
            'pcm_vehicletype',
            'pcm_agreed_km',
            'pcm_agreed_rate',
            'pcm_extra_km_rate',
            'pcm_agreed_hrs',
            'pcm_extra_hrs_rate',
            'pcm_no_of_vehicles',
            'pcm_is_active',
            'pcm_valid_from',
            'pcm_valid_to',
        ]
        widgets = {
            'pcm_valid_from': forms.DateInput(attrs={'type': 'date'}),
            'pcm_valid_to': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['pcm_customer'].queryset = CustomerInfo.objects.filter(
            cu_business_sol__bvm_business__icontains='express'
        ).order_by('cu_name')
        self.fields['pcm_customer'].empty_label = "--Select Customer--"
        self.fields['pcm_department'].empty_label = "--Select Department--"
        self.fields['pcm_department'].required = False
        self.fields['pcm_vehicletype'].empty_label = "--Select Vehicle Type--"

    def clean(self):
        cleaned_data = super().clean()
        valid_from = cleaned_data.get('pcm_valid_from')
        valid_to = cleaned_data.get('pcm_valid_to')
        no_of_vehicles = cleaned_data.get('pcm_no_of_vehicles')

        if valid_from and valid_to and valid_to < valid_from:
            self.add_error('pcm_valid_to', "Validity end date must be on or after the start date.")

        if no_of_vehicles is not None and no_of_vehicles < 1:
            self.add_error('pcm_no_of_vehicles', "No. of vehicles must be at least 1.")

        for field_name in [
            'pcm_agreed_km', 'pcm_agreed_rate', 'pcm_extra_km_rate',
            'pcm_agreed_hrs', 'pcm_extra_hrs_rate'
        ]:
            val = cleaned_data.get(field_name)
            if val is not None and val < 0:
                self.add_error(field_name, "Value cannot be negative.")

        return cleaned_data
