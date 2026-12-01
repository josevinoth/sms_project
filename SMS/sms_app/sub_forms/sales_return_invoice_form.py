from django import forms
from ..sub_models.sales_return_invoice_mod import SalesReturnInvoiceInfo
from ..sub_models.trans_invoice_mod import TransInvoiceInfo


class SalesReturnInvoiceForm(forms.ModelForm):
    class Meta:
        model = SalesReturnInvoiceInfo
        exclude = (
            'sri_branch',
            'sri_total',
            'sri_ref_invoice',
            'sri_ref_inv_no',
            'sri_created_at',
            'sri_created_by',
            'sri_updated_at',
            'sri_updated_by',
        )
        widgets = {
            "sri_inv_date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "sri_ref_invoices": forms.SelectMultiple(attrs={"class": "form-control", "multiple": "multiple"}),
            "sri_type_of_rate": forms.Select(attrs={"class": "form-control"}),
            "sri_sow": forms.Select(attrs={"class": "form-control"}),
            "sri_aai_sno": forms.TextInput(attrs={"class": "form-control"}),
            "sri_transportation_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_toll_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_parking_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_loading_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_unloading_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_halting_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_weighment_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_handling_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
            "sri_cancellation_charges": forms.NumberInput(attrs={"class": "form-control", "readonly": "readonly"}),
        }

    def __init__(self, *args, **kwargs):
        super(SalesReturnInvoiceForm, self).__init__(*args, **kwargs)
        if 'sri_customer' in self.fields:
            self.fields['sri_customer'].queryset = self.fields['sri_customer'].queryset.filter(
                cu_name__icontains='(T)'
            )
            self.fields['sri_customer'].empty_label = "--Select--"

        if 'sri_ref_invoices' in self.fields:
            self.fields['sri_ref_invoices'].required = False
            cust_id = None
            if self.data and self.data.get('sri_customer'):
                cust_id = self.data.get('sri_customer')
            elif self.instance and self.instance.pk and self.instance.sri_customer_id:
                cust_id = self.instance.sri_customer_id

            if cust_id:
                self.fields['sri_ref_invoices'].queryset = TransInvoiceInfo.objects.filter(
                    ti_customer_id=cust_id, is_woh=False
                ).order_by('-id')
            else:
                self.fields['sri_ref_invoices'].queryset = TransInvoiceInfo.objects.none()

    def clean_sri_inv_no(self):
        inv_no = (self.cleaned_data.get("sri_inv_no") or "").strip()
        if not inv_no:
            return inv_no

        qs = SalesReturnInvoiceInfo.objects.filter(sri_inv_no__iexact=inv_no)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError("Sales Return number already exists")
        return inv_no
