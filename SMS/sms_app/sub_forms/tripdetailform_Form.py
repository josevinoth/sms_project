from django import forms
from ..models import TripdetailInfo


class TripdetailaddForm(forms.ModelForm):
    tr_vehicletype_selection_requested = forms.BooleanField(initial=True, required=False)
    tr_vehicletype_selection_placed = forms.BooleanField(required=False)

    tc_rtocost = forms.FloatField(required=False)
    tc_betacost = forms.FloatField(required=False)
    tc_tripcost = forms.FloatField(required=False)
    tc_parkingcost = forms.FloatField(required=False)
    tc_tollcost = forms.FloatField(required=False)
    tc_loadingcost = forms.FloatField(required=False)
    tc_unloadingcost = forms.FloatField(required=False)
    tc_weighmentcost = forms.FloatField(required=False)
    tc_handlingcost = forms.FloatField(required=False)
    tc_pod = forms.CharField(required=False)
    tc_no_of_days_halting = forms.IntegerField(required=False)
    tc_no_of_pods = forms.IntegerField(required=False, min_value=0)

    class Meta:
        model = TripdetailInfo
        # fields = '__all__'
        fields = ['tr_enquirynumber', 'tr_consignmentnumber', 'tr_tripnumber', 'tr_vehiclesource', 'tr_vehicletype',
                  'tr_vehicletype_placed', 'tr_vehicletype_selection_requested', 'tr_vehicletype_selection_placed',
                  'tr_vehiclenumber', 'tr_drivername', 'tr_driver_lic', 'tr_drivernumber', 'tr_departedlocation',
                  'tr_departedkm', 'tr_departeddate', 'tr_reportedlocation', 'tr_reportedkm', 'tr_reporteddate',
                  'tc_financestatus', 'tr_updated_by', 'tr_category', 'tr_remarks', 'tr_loading_time',
                  'tr_unloading_time', 'tc_pod_attachment', 'tc_pod', 'tc_no_of_pods', 'tr_high_value', 'tr_track_link', 'td_pod', 'tr_gps_report', 'tr_departeddate_pickup','tr_dock_in_time','tr_dock_out_time','tr_reportedkm_pickup','tr_departeddate_delivery','tr_reporteddate_pickup','tr_reportedkm_delivery']

    def __init__(self, *args, **kwargs):
        super(TripdetailaddForm, self).__init__(*args, **kwargs)
        self.fields['tr_consignmentnumber'].required = False
        self.fields['tr_consignmentnumber'].empty_label = "--None (Created After Dock-Out)--"
        self.fields['tr_vehiclesource'].empty_label = "--Select--"
        self.fields['tr_vehicletype_placed'].empty_label = "--Select--"
        self.fields['tr_vehicletype'].empty_label = "--Select--"
        # self.fields['tr_vehiclenumber'].empty_label = "--Select--"
        self.fields['tr_departedlocation'].empty_label = "--Select--"
        self.fields['tr_reportedlocation'].empty_label = "--Select--"
        self.fields['tc_financestatus'].empty_label = "--Select--"
        self.fields['tr_category'].empty_label = "--Select--"
        self.fields['tr_high_value'].empty_label = "--Select--"
        self.fields['tr_high_value'].initial = 2
        self.fields['tr_high_value'].required = False

    def clean(self):
        cleaned_data = super().clean()

        # Check trip category (2: Empty, 3: Business Empty)
        category_obj = cleaned_data.get('tr_category')
        is_empty_trip = False
        if category_obj:
            cat_name = str(category_obj).strip().lower()
            if 'empty' in cat_name or category_obj.id in [2, 3]:
                is_empty_trip = True

        fields_in_order = [
            ('tr_departeddate_pickup', 'Loading Vehicle Reported Date & Time'),
            ('tr_loading_time', 'Loading Dock-In Time'),
            ('tr_dock_out_time', 'Loading Dock-Out Time'),
            ('tr_departeddate', 'Loading Vehicle Started Date & Time'),
            ('tr_reporteddate', 'Unloading Vehicle Reported Date & Time'),
            ('tr_departeddate_delivery', 'Unloading Dock-In Time'),
            ('tr_unloading_time', 'Unloading Dock-Out Time'),
            ('tr_reporteddate_pickup', 'Unloading Vehicle Started Date & Time')
        ]

        for i in range(1, len(fields_in_order)):
            curr_field, curr_name = fields_in_order[i]
            curr_val = cleaned_data.get(curr_field)
            if not curr_val:
                continue

            for j in range(i - 1, -1, -1):
                prev_field, prev_name = fields_in_order[j]
                
                # Skip checking against 'tr_departeddate_pickup' for Empty / Business Empty trips
                if is_empty_trip and prev_field == 'tr_departeddate_pickup':
                    continue

                prev_val = cleaned_data.get(prev_field)
                if prev_val and curr_val < prev_val:
                    self.add_error(curr_field, f'{curr_name} cannot be earlier than {prev_name}.')
                    break

        return cleaned_data
