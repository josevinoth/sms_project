from django import forms
from ..models import PrimeVehicleAllotmentInfo, OwnershipInfo

class PrimeVehicleAllotmentForm(forms.ModelForm):
    pva_vehicletype_selection_requested = forms.BooleanField(initial=True, required=False)
    pva_vehicletype_selection_placed = forms.BooleanField(required=False)

    class Meta:
        model = PrimeVehicleAllotmentInfo
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super(PrimeVehicleAllotmentForm, self).__init__(*args, **kwargs)
        self.fields['pva_vehiclesource'].queryset = OwnershipInfo.objects.exclude(id=3).order_by('id')
        self.fields['pva_vehiclesource'].empty_label = "--Select--"
        self.fields['pva_vehicletype_placed'].empty_label = "--Select--"
        self.fields['pva_vehicletype_placed'].required = False
        self.fields['pva_vehicletype'].empty_label = "--Select--"
        self.fields['pva_vehiclenumber'].empty_label = "--Select--"
        self.fields['pva_vendor'].empty_label = "--Select--"
        self.fields['pva_status'].empty_label = "--Select--"
        self.fields['pva_enquirynumber'].required = False
        self.fields['pva_prime_enquiry_vehicle'].required = False
        self.fields['pva_customer_master'].required = False
        self.fields['pva_vendor_master'].required = False
        self.fields['pva_customer_master'].empty_label = "--Select Customer Contract--"
        self.fields['pva_vendor_master'].empty_label = "--Select Vendor Contract--"

    #  BUSINESS RULE VALIDATION
    def clean(self):
        cleaned_data = super().clean()

        vehicle_source = cleaned_data.get("pva_vehiclesource")
        driver_name = cleaned_data.get("pva_drivername")

        # OWN (1) or ATTACHED (2)
        if vehicle_source and vehicle_source.id in [1, 2]:
            if not driver_name:
                self.add_error('pva_drivername', "Driver Name is required for OWN and ATTACHED vehicles.")
            if not cleaned_data.get("pva_vehiclenumber"):
                self.add_error('pva_vehiclenumber', "Vehicle Number is required for OWN and ATTACHED vehicles.")

        # ATTACHED (2) - require Vendor Master (or legacy Vendor)
        if vehicle_source and vehicle_source.id == 2:
            if not cleaned_data.get("pva_vendor_master") and not cleaned_data.get("pva_vendor"):
                self.add_error('pva_vendor_master', "Vendor Master is required for ATTACHED vehicles.")

        return cleaned_data
