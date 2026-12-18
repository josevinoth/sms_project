from django.db import models
from ..models import SealedoropenedInfo,Gatein_info,StatusList,Currency_type,GstexcemptionInfo

def loadingbay_directory_path(instance, filename):
    return 'Loadingbayfiles/{0}/{1}'.format(instance.lbimg_job_no, filename)

class Loadingbay_Info(models.Model):
    lb_job_no = models.CharField(blank=False, null=False, max_length=50, default='', unique=True)
    lb_job_no_id= models.ForeignKey(Gatein_info, on_delete=models.CASCADE, related_name='lb_job_no_id', db_column='lb_job_no_id',null=True,blank=True)
    lb_invoice = models.CharField(blank=False, null=False,max_length=200,default='')
    lb_packing_list = models.ForeignKey(GstexcemptionInfo, on_delete=models.CASCADE, related_name='lb_packing_list', db_column='lb_packing_list',default=1)
    lb_eway_bill= models.CharField(blank=True, null=True, max_length=500,default='')
    lb_validity_date= models.DateTimeField(blank=True, null=True)
    lb_status = models.ForeignKey(StatusList, on_delete=models.CASCADE, default=6, null=True)
    lb_stock_unloading_start_time = models.DateTimeField(blank=True, null=True)
    lb_stock_unloading_end_time = models.DateTimeField(blank=True, null=True)
    lb_dock_out_time = models.DateTimeField(blank=True, null=True)
    lb_stock_invoice_value = models.FloatField(null=True,default=0.0)
    lb_stock_amount_in = models.FloatField(null=True,default=0.0)
    lb_stock_invoice_currency = models.ForeignKey(Currency_type, on_delete=models.CASCADE, blank=True, null=True)
    lb_stock_currency_con = models.FloatField(null=True,default=0.0)
    lb_po_num = models.CharField(blank=True, null=True, max_length=500)
    lb_shipper = models.CharField(blank=True, null=True, max_length=200)
    lb_consignee = models.CharField(blank=True, null=True, max_length=200)
    lb_no_of_pkg = models.IntegerField(blank=True, null=True)
    lb_weight = models.FloatField(blank=True, null=True)
    lb_destination = models.CharField(blank=True, null=True, max_length=100)
    lb_hawb = models.CharField(blank=True, null=True, max_length=100)
    lb_cha = models.CharField(blank=True, null=True, max_length=500)
    lb_customer_service_name = models.CharField(blank=True, null=True, max_length=500)
    lb_fumigation_done = models.CharField(max_length=10, choices=[('Yes', 'YES'), ('No', 'NO')], blank=True, null=True)
    lb_mh_manual = models.ForeignKey(GstexcemptionInfo, on_delete=models.CASCADE, null=True,
                                     related_name='lb_mh_manual', db_column='lb_mh_manual', default=1)
    lb_mh_forklift = models.ForeignKey(GstexcemptionInfo, on_delete=models.CASCADE, null=True,
                                       related_name='lb_mh_forklift', db_column='lb_mh_forklift', default=2)
    lb_mh_crane = models.ForeignKey(GstexcemptionInfo, on_delete=models.CASCADE, null=True, related_name='lb_mh_crane',
                                    db_column='lb_mh_crane', default=2)
    lb_mh_handtrolley = models.ForeignKey(GstexcemptionInfo, on_delete=models.CASCADE, null=True,
                                          related_name='lb_mh_handtrolley', db_column='lb_mh_handtrolley', default=1)
    lb_crane_time = models.FloatField(blank=False, null=False,default=0.0)
    lb_forklift_time = models.FloatField(blank=False, null=False,default=0.0)
    lb_forklift_charges_std_l2hr = models.FloatField(blank=False, null=False,default=0.0)
    lb_crane_charges_std_l2hr = models.FloatField(blank=False, null=False,default=0.0)
    lb_forklift_charges_mod_l2h = models.FloatField(blank=False, null=False, default=0.0)
    lb_crane_charges_mod_l2h = models.FloatField(blank=False, null=False, default=0.0)
    lb_forklift_charges_std_g2hr = models.FloatField(blank=False, null=False, default=0.0)
    lb_crane_charges_std_g2hr = models.FloatField(blank=False, null=False, default=0.0)
    lb_forklift_charges_mod_g2hr = models.FloatField(blank=False, null=False, default=0.0)
    lb_crane_charges_mod_g2hr = models.FloatField(blank=False, null=False, default=0.0)
    lb_no_of_crane= models.IntegerField(blank=False, null=False, default=0)
    lb_no_of_forklift= models.IntegerField(blank=False, null=False, default=0)
    lb_pouch_yes = models.ForeignKey(SealedoropenedInfo, null=True,on_delete=models.CASCADE, default=1)
    lb_eway = models.ForeignKey(GstexcemptionInfo, on_delete=models.CASCADE, null=True, related_name='lb_eway', db_column='lb_eway', default=2)
    lb_invoice_date = models.DateTimeField(blank=True, null=True)

class Loadingbayimages_Info(models.Model):
    lbimg_job_no = models.CharField(max_length=300, null=True, default='', unique=True)
    lbimg_inward_pod = models.FileField(upload_to=loadingbay_directory_path, null=True)
