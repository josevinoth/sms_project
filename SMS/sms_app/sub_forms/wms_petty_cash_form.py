from django.db.models import Q
from django import forms
from ..models import WMSPettyCashInfo, WMSExpenseTypeInfo, MyUser

class WMSPettyCashForm(forms.ModelForm):
    class Meta:
        model = WMSPettyCashInfo
        fields = '__all__'
        exclude = ['wpc_created_on', 'wpc_created_by', 'wpc_updated_at', 'wpc_updated_by', 'wpc_number']
        widgets = {
            'wpc_date': forms.DateInput(attrs={'type': 'date'}),
            'wpc_transaction_date': forms.DateInput(attrs={'type': 'date'}),
            'wpc_remarks': forms.Textarea(attrs={'rows': 2}),
            'wpc_bill_attachment': forms.FileInput(attrs={'class': 'form-control form-control-modern', 'style': 'height: 34px; padding: 3px 6px; font-size: 0.85rem;'}),
        }

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop('request', None)
        super(WMSPettyCashForm, self).__init__(*args, **kwargs)
        for field in self.fields:
            self.fields[field].widget.attrs.update({'class': 'form-control form-control-sm'})
            
        if 'wpc_date' in self.fields:
            self.fields['wpc_date'].required = True
            self.fields['wpc_date'].label = "Voucher Date" 

        if 'wpc_business' in self.fields:
            self.fields['wpc_business'].queryset = self.fields['wpc_business'].queryset.filter(
                bvm_business__icontains='Storage'
            )

        if 'wpc_branch' in self.fields:
            self.fields['wpc_branch'].queryset = self.fields['wpc_branch'].queryset.filter(
                loc_name__in=['BVM BLR', 'BVM MAA']
            )

        if 'wpc_category' in self.fields:
            self.fields['wpc_category'].queryset = self.fields['wpc_category'].queryset.filter(
                Q(exp_category_name__icontains='Cash') | Q(exp_category_name__icontains='Bank')
            )

        if 'wpc_expense_type' in self.fields:
            self.fields['wpc_expense_type'].queryset = WMSExpenseTypeInfo.objects.filter(wms_exp_type_status=True)

        if 'wpc_credit_ledger' in self.fields:
            self.fields['wpc_credit_ledger'].queryset = self.fields['wpc_credit_ledger'].queryset.filter(
                Q(ledger_name__icontains='WH')
                | Q(ledger_name__iexact='Petty Cash Bank(Vivek)')
            )
            user = getattr(self.request, 'user', None)
            user_role = (self.request.session.get('ses_role') or '').lower() if self.request else ''
            if not ((user and user.is_authenticated and (user.is_superuser or user.is_staff)) or user_role in ('admin', 'superadmin', 'superuser')):
                self.fields['wpc_credit_ledger'].queryset = self.fields['wpc_credit_ledger'].queryset.exclude(
                    ledger_name__icontains='Admin'
                )

        if 'wpc_customer' in self.fields:
            self.fields['wpc_customer'].queryset = self.fields['wpc_customer'].queryset.filter(cu_name__icontains='(W)')

        # Add select2 class to dropdown fields
        select2_fields = [
            'wpc_business', 'wpc_branch', 'wpc_category', 'wpc_expense_type',
            'wpc_credit_ledger', 'wpc_to', 'wpc_customer', 'wpc_business_model',
            'wpc_unit'
        ]
        for field in select2_fields:
            if field in self.fields:
                self.fields[field].widget.attrs.update({'class': 'form-control form-control-sm select2'})
