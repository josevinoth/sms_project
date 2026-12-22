from django import forms
from ..models import DriverLogSheet, DrivermasterInfo, VehicletypeInfo, VehiclemasterInfo


class DriverLogSheetForm(forms.ModelForm):
    class Meta:
        model = DriverLogSheet
        fields = [
            'dl_driver',
            'dl_date',
            'dl_driver_name',
            'dl_driver_code',
            'dl_attendance',
            'dl_veh_type',
            'dl_veh_assigned',
            'dl_remarks',
        ]
        widgets = {
            'dl_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control custom-input'}),
            'dl_driver_name': forms.TextInput(attrs={'class': 'form-control custom-input', 'readonly': 'readonly'}),
            'dl_driver_code': forms.TextInput(attrs={'class': 'form-control custom-input', 'readonly': 'readonly'}),
            'dl_attendance': forms.Select(attrs={'class': 'form-control custom-input'}),
            'dl_remarks': forms.Textarea(attrs={'class': 'form-control custom-input', 'rows': 2, 'placeholder': 'Optional remarks...'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['dl_driver'].queryset = DrivermasterInfo.objects.all().order_by('dm_name')
        self.fields['dl_driver'].empty_label = "-- Select Driver Name --"
        self.fields['dl_veh_type'].queryset = VehicletypeInfo.objects.all().order_by('vt_vehicletype')
        self.fields['dl_veh_type'].empty_label = "-- Select Veh Type --"
        self.fields['dl_veh_type'].required = False
        self.fields['dl_veh_assigned'].queryset = VehiclemasterInfo.objects.all().order_by('vm_registrationnumber')
        self.fields['dl_veh_assigned'].empty_label = "-- Select Veh Assigned --"
        self.fields['dl_veh_assigned'].required = False
        self.fields['dl_driver_name'].required = False
        self.fields['dl_driver_code'].required = False
        self.fields['dl_remarks'].required = False
