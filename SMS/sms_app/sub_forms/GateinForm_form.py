from django import forms
from django.db.models import Q
from django.utils.timezone import now
from datetime import timedelta

from ..models import Gatein_info,Gatein_pre_info,Pregateintruckinfo,VehicletypeInfo



class GateinaddForm(forms.ModelForm):
    class Meta:
        model = Gatein_info
        fields = '__all__'
        # fields = ['gatein_job_no','gatein_invoice','gatein_customer','gatein_customer_type','gatein_arrival_date','gatein_department','gatein_shipper','gatein_consignee','gatein_no_of_pkg','gatein_weight','gatein_driver','gatein_contact_number','gatein_DL_number','gatein_otl','gatein_transporter','gatein_truck_number','gatein_truck_type','gatein_status','gatein_pre_id','gatein_updated_by']

    def __init__(self, *args, **kwargs):
        super(GateinaddForm, self).__init__(*args, **kwargs)
        self.fields['gatein_driver'].empty_label = "--Select--"
        self.fields['gatein_status'].empty_label = "--Select--"
        self.fields['gateout_status'].empty_label = "--Select--"
        self.fields['gatein_customer'].empty_label = "--Select--"
        self.fields['gatein_department'].empty_label = "--Select--"
        self.fields['gatein_department'].required = False
        self.fields['gatein_customer_type'].empty_label = "--Select--"
        self.fields['gatein_customer_type'].required = False
        self.fields['gatein_invoice'].required = False
        self.fields['gatein_invoice_currency'].empty_label = "--Select--"
        self.fields['gatein_invoice_currency'].required = False
        self.fields['gatein_invoice_value'].required = False
        self.fields['gatein_currency_con'].required = False
        self.fields['gatein_amount_in'].required = False
        self.fields['gatein_pre_id'].empty_label = "--Select--"
        three_days_ago = now() - timedelta(days=3)
        # Note: The status update logic has been moved out of the form initialization 
        # to prevent slow page loads and database locking issues.
        current_pre_id = self.instance.gatein_pre_id_id if self.instance.pk else None
        self.fields['gatein_pre_id'].queryset = Gatein_pre_info.objects.filter(Q(gatein_pre_created_at__gte=three_days_ago) | Q(pk=current_pre_id))
        
        current_truck_id = self.instance.gatein_truck_number_n_id if self.instance.pk else None
        self.fields['gatein_truck_number_n'].queryset = Pregateintruckinfo.objects.filter(Q(pregatein_created_at__gte=three_days_ago) | Q(pk=current_truck_id))
        
        self.fields['gatein_updated_by'].empty_label = "--Select--"
        self.fields['gatein_updated_by'].required = False
        self.fields['gatein_job_status'].required = False
        self.fields['gatein_status'].required = False
        self.fields['gateout_status'].required = False
        self.fields['gatein_billing_type'].empty_label = "--Select--"
        self.fields['gatein_billing_type'].required = False
        self.fields['gatein_billing_type'].queryset = VehicletypeInfo.objects.filter(
            vt_vehicletype__in=[
                '20 FEET CLOSED',
                '14 FEET CLOSED',
                '407 CLOSED',
                'TATA ACE CLOSED',
                '17 FEET CLOSED',
            ]
        ).order_by('vt_vehicletype')
        self.fields['gatein_comodity'].empty_label = "--Select--"
        self.fields['gatein_comodity'].required = False
        self.fields['gatein_cargo'].empty_label = "--Select--"
        # self.fields['gatein_pre_id'].queryset = Gatein_pre_info.objects.order_by('-id')[:50]
        self.fields['gatein_pre_id'].widget.attrs.update({
            'class': 'form-control select2',  # Add Select2 class
            'data-placeholder': 'Search for Gatein Pre-Info...',
            'style': 'width: 100%',
        })
