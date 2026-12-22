from django import forms


from ..models import ConsignmentdetailInfo, ELock, StatusList

class ConsignmentdetailaddForm(forms.ModelForm):
    co_cusrefnum_check = forms.BooleanField(required=False)
    co_cusrefnum = forms.CharField(required=False)

    class Meta:
        model = ConsignmentdetailInfo
        exclude = ['co_createdby']

    def __init__(self, *args, **kwargs):
        super(ConsignmentdetailaddForm, self).__init__(*args, **kwargs)
        
        # Limit co_enquirynumber queryset to only the selected/active record to avoid querying and rendering 6,759 options
        enq_id = None
        if self.instance and self.instance.co_enquirynumber_id:
            enq_id = self.instance.co_enquirynumber_id
        elif 'initial' in kwargs and 'co_enquirynumber' in kwargs['initial']:
            enq_id = kwargs['initial']['co_enquirynumber']
        elif hasattr(self, 'data') and self.data and self.data.get('co_enquirynumber'):
            try:
                enq_id = int(self.data.get('co_enquirynumber'))
            except (ValueError, TypeError):
                pass
                
        if enq_id:
            self.fields['co_enquirynumber'].queryset = self.fields['co_enquirynumber'].queryset.filter(id=enq_id)
        else:
            self.fields['co_enquirynumber'].queryset = self.fields['co_enquirynumber'].queryset.none()
            
        # Limit co_customer queryset to only the selected/active record to avoid querying and rendering hundreds of options
        cust_id = None
        if self.instance and self.instance.co_customer_id:
            cust_id = self.instance.co_customer_id
        elif 'initial' in kwargs and 'co_customer' in kwargs['initial']:
            cust_id = kwargs['initial']['co_customer']
        elif hasattr(self, 'data') and self.data and self.data.get('co_customer'):
            try:
                cust_id = int(self.data.get('co_customer'))
            except (ValueError, TypeError):
                pass
                
        if cust_id:
            self.fields['co_customer'].queryset = self.fields['co_customer'].queryset.filter(id=cust_id)
        else:
            self.fields['co_customer'].empty_label = "--Select--"
            self.fields['co_customer'].queryset = self.fields['co_customer'].queryset.filter(cu_name__icontains='(T)')
            
        # Hide co_lastmodifiedby to avoid rendering options for all users
        self.fields['co_lastmodifiedby'].widget = forms.HiddenInput()
        
        # Empty out unused/unrendered foreign key querysets to save DB query and HTML rendering overhead
        self.fields['co_fromlocaion'].queryset = self.fields['co_fromlocaion'].queryset.none()
        self.fields['co_tolocation'].queryset = self.fields['co_tolocation'].queryset.none()
        
        self.fields['co_status'].empty_label = "--Select--"
        self.fields['co_status'].queryset = StatusList.all_objects.all()
        self.fields['co_cusrefnum'].empty_label = "--Select--"
        self.fields['co_gst_payable_by'].empty_label = "--Select--"

        elock_choices = [('', '-- Select E-Lock --')]
        elock_ids_seen = set()
        for lock in ELock.objects.order_by('elock_id'):
            elock_choices.append((lock.elock_id, f"{lock.elock_id} ({lock.status})"))
            elock_ids_seen.add(lock.elock_id)
        existing_lock = getattr(self.instance, 'co_smart_lock_number', None)
        if existing_lock and existing_lock not in elock_ids_seen:
            elock_choices.append((existing_lock, existing_lock))
        self.fields['co_smart_lock_number'] = forms.ChoiceField(
            required=False,
            choices=elock_choices,
            widget=forms.Select(attrs={'class': 'form-control form-control-modern'}),
        )


