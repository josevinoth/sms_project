from django import forms
from ..models import Dispatch_info, VehicletypeInfo

class DispatchaddForm(forms.ModelForm):
    dispatch_HAWB = forms.CharField(required=False)
    dispatch_MAWB = forms.CharField(required=False)
    class Meta:
        model = Dispatch_info
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super(DispatchaddForm, self).__init__(*args, **kwargs)
        self.fields['dispatch_status'].empty_label = "--Select--"
        self.fields['dispatch_truck_type'].empty_label = "--Select--"
        self.fields['dispatch_truck_type'].required = False
        self.fields['dispatch_truck_type_billing'].empty_label = "--Select--"
        self.fields['dispatch_sticker_pasted_bvm'].empty_label = "--Select--"
        self.fields['dispatch_cargo_picked'].empty_label = "--Select--"
        self.fields['dispatch_customer'].empty_label = "--Select--"
        self.fields['dispatch_billing_truck_type'].empty_label = "--Select--"
        self.fields['dispatch_billing_truck_type'].required = False
        self.fields['dispatch_transit'].empty_label = "--Select--"

        vt_names = list(VehicletypeInfo.objects.order_by('vt_vehicletype').values_list('vt_vehicletype', flat=True))
        choices = [('', '--Select--')] + [(v, v) for v in vt_names]
        current_placed = getattr(self.instance, 'dispatch_truck_type_placed', None) if self.instance and self.instance.pk else None
        if current_placed and current_placed not in vt_names:
            choices.append((current_placed, current_placed))
        self.fields['dispatch_truck_type_placed'] = forms.ChoiceField(
            choices=choices,
            required=False,
        )
