from django.db import models
from ..models import CustomerInfo, TripdetailInfo
from ..sub_models.my_user_mod import MyUser
from .dbs_rate_mod import Dbs_rate
from .sow_choice_mod import Sow_choice
from .trans_invoice_mod import TransInvoiceInfo


class SalesReturnInvoiceInfo(models.Model):
    sri_inv_date = models.DateField()
    sri_inv_no = models.CharField(max_length=50)
    sri_customer = models.ForeignKey(CustomerInfo, on_delete=models.CASCADE)
    sri_ref_invoice = models.ForeignKey(TransInvoiceInfo,on_delete=models.SET_NULL,null=True,blank=True,related_name='sales_return_invoices',)
    sri_ref_invoices = models.ManyToManyField(TransInvoiceInfo, blank=True, related_name='sales_return_multi_invoices')
    sri_ref_inv_no = models.CharField(max_length=500, null=True, blank=True)
    sri_gst_in = models.CharField(max_length=50, null=True, blank=True)
    sri_customer_short_name = models.CharField(max_length=100, null=True, blank=True)
    sri_state = models.CharField(max_length=50, null=True, blank=True)
    sri_pincode = models.CharField(max_length=10, null=True, blank=True)
    sri_branch = models.CharField(max_length=50, null=True, blank=True)

    sri_transportation_charges = models.FloatField(default=0, null=True, blank=True)
    sri_toll_charges = models.FloatField(default=0, null=True, blank=True)
    sri_parking_charges = models.FloatField(default=0, null=True, blank=True)
    sri_loading_charges = models.FloatField(default=0, null=True, blank=True)
    sri_unloading_charges = models.FloatField(default=0, null=True, blank=True)
    sri_halting_charges = models.FloatField(default=0, null=True, blank=True)
    sri_weighment_charges = models.FloatField(default=0, null=True, blank=True)
    sri_handling_charges = models.FloatField(default=0, null=True, blank=True)
    sri_cancellation_charges = models.FloatField(default=0, null=True, blank=True)
    sri_total = models.FloatField(default=0)

    # Conditional fields (Manual Entry Only)
    sri_aai_sno = models.CharField(max_length=100, null=True, blank=True)
    sri_type_of_rate = models.ForeignKey(Dbs_rate, on_delete=models.SET_NULL, null=True, blank=True)
    sri_sow = models.ForeignKey(Sow_choice, on_delete=models.SET_NULL, null=True, blank=True)

    # Audit fields
    sri_created_at = models.DateTimeField(auto_now_add=True, null=True)
    sri_created_by = models.ForeignKey(MyUser, on_delete=models.SET_NULL, null=True, blank=True,related_name='sri_created_by', db_column='sri_created_by')
    sri_updated_at = models.DateTimeField(null=True, blank=True)
    sri_updated_by = models.ForeignKey(MyUser, on_delete=models.SET_NULL, null=True, blank=True,related_name='sri_updated_by', db_column='sri_updated_by')

    def __str__(self):
        return self.sri_inv_no


class SalesReturnInvoiceItem(models.Model):
    sri_master = models.ForeignKey(SalesReturnInvoiceInfo,on_delete=models.CASCADE,related_name='items',)
    sri_source_item = models.ForeignKey(TransInvoiceInfo,on_delete=models.SET_NULL,null=True,blank=True,)
    sri_trip = models.ForeignKey(TripdetailInfo,on_delete=models.SET_NULL,null=True,blank=True,)
    sri_transportation_charges = models.FloatField(default=0, null=True, blank=True)
    sri_toll_charges = models.FloatField(default=0, null=True, blank=True)
    sri_parking_charges = models.FloatField(default=0, null=True, blank=True)
    sri_loading_charges = models.FloatField(default=0, null=True, blank=True)
    sri_unloading_charges = models.FloatField(default=0, null=True, blank=True)
    sri_halting_charges = models.FloatField(default=0, null=True, blank=True)
    sri_weighment_charges = models.FloatField(default=0, null=True, blank=True)
    sri_handling_charges = models.FloatField(default=0, null=True, blank=True)
    sri_cancellation_charges = models.FloatField(default=0, null=True, blank=True)
    sri_total = models.FloatField(default=0)

    def __str__(self):
        return f"{self.sri_master.sri_inv_no} - Item {self.id}"
