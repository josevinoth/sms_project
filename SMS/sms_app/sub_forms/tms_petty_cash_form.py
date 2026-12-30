from django.db.models import Q
from django import forms
from ..models import TMSPettyCashInfo, TMSExpenseTypeInfo, MyUser

class TMSPettyCashForm(forms.ModelForm):
    class Meta:
        model = TMSPettyCashInfo
        fields = '__all__'
        exclude = ['tpc_created_on', 'tpc_created_by', 'tpc_updated_at', 'tpc_updated_by', 'tpc_number']
        widgets = {
            'tpc_transaction_date': forms.DateInput(attrs={'type': 'date'}),
            'tpc_trip_date': forms.DateInput(attrs={'type': 'date'}),
            'tpc_bill_attachment': forms.FileInput(attrs={'class': 'form-control form-control-modern', 'style': 'height: 34px; padding: 3px 6px; font-size: 0.85rem;'}),
        }

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop('request', None)
        super(TMSPettyCashForm, self).__init__(*args, **kwargs)
        for field in self.fields:
            self.fields[field].widget.attrs.update({'class': 'form-control form-control-sm'})
            
        if 'tpc_transaction_date' in self.fields:
            self.fields['tpc_transaction_date'].required = True
            self.fields['tpc_transaction_date'].label = "Voucher Date" 
            
        if 'tpc_business' in self.fields:
            self.fields['tpc_business'].queryset = self.fields['tpc_business'].queryset.filter(bvm_business__icontains='Trans')
            
        if 'tpc_category' in self.fields:
            self.fields['tpc_category'].queryset = self.fields['tpc_category'].queryset.filter(
                Q(exp_category_name__icontains='Cash') | Q(exp_category_name__icontains='Bank')
            )

        if 'tpc_expense_type' in self.fields:
            self.fields['tpc_expense_type'].queryset = TMSExpenseTypeInfo.objects.filter(
                tms_exp_type_status=True
            ).exclude(
                Q(tms_exp_type_name__iexact='Parking Cost')
                | Q(tms_exp_type_name__iexact='Handling Cost')
                | Q(tms_exp_type_name__iexact='Batta Expense')
            )

        if 'tpc_to' in self.fields:
            self.fields['tpc_to'].queryset = self.fields['tpc_to'].queryset.filter(drivermasterinfo__isnull=False)
            
        if 'tpc_credit_ledger' in self.fields:
            self.fields['tpc_credit_ledger'].queryset = self.fields['tpc_credit_ledger'].queryset.filter(
                Q(ledger_name__icontains='Trans')
                | Q(ledger_name__iexact='Petty Cash Bank(Naresh)')
                | Q(ledger_name__iexact='Petty Cash Bank(Saravanan)')
                | Q(ledger_name__iexact='Petty Cash Bank(Rajkumar)')
            )
            user = getattr(self.request, 'user', None)
            user_role = (self.request.session.get('ses_role') or '').lower() if self.request else ''
            if not ((user and user.is_authenticated and (user.is_superuser or user.is_staff)) or user_role in ('admin', 'superadmin', 'superuser')):
                self.fields['tpc_credit_ledger'].queryset = self.fields['tpc_credit_ledger'].queryset.exclude(
                    ledger_name__icontains='Admin'
                )

        if 'tpc_customer' in self.fields:
            self.fields['tpc_customer'].queryset = self.fields['tpc_customer'].queryset.filter(cu_name__icontains='(T)')
        
        # Add select2 class to some fields
        select2_fields = [
            'tpc_business', 'tpc_branch', 'tpc_category', 'tpc_expense_type',
            'tpc_credit_ledger', 'tpc_to', 'tpc_customer', 'tpc_vehicle_source',
            'tpc_vehicle_number', 'tpc_driver_name', 'tpc_unit'
        ]
        for field in select2_fields:
            if field in self.fields:
                self.fields[field].widget.attrs.update({'class': 'form-control form-control-sm select2'})
