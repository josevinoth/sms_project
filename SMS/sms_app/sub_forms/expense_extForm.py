from django import forms
from ..models import ExpenseExtinfo

class ExpenseextaddForm(forms.ModelForm):
    class Meta:
        model = ExpenseExtinfo
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super(ExpenseextaddForm, self).__init__(*args, **kwargs)
        self.fields['exp_ext_expense_number'].empty_label = "--Select--"
        self.fields['exp_ext_branch'].empty_label = "--Select--"
        self.fields['exp_ext_unit'].empty_label = "--Select--"
        self.fields['exp_ext_unit'].required = False
        self.fields['exp_ext_customer_name'].empty_label = "--Select--"
        self.fields['exp_ext_businessmodel'].empty_label = "--Select--"
        self.fields['exp_ext_vehicle_source'].empty_label = "--Select--"
        self.fields['exp_ext_vehicle_number'].empty_label = "--Select--"
        self.fields['exp_ext_department'].widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()
        branch = cleaned_data.get('exp_ext_branch')
        unit = cleaned_data.get('exp_ext_unit')
        department = cleaned_data.get('exp_ext_department')

        if branch and not department and not unit:
            self.add_error('exp_ext_unit', 'Unit is required when Branch is selected without Department.')

        return cleaned_data