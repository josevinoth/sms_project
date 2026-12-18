from django.db import models
from ..models import Trip_approval_info,iou_info,EnquirynoteInfo,ConsignmentdetailInfo,MyUser,VehicletypeInfo,OwnershipInfo,Places,Tripstatusinfo,YesNoInfo

def trip_attach_path(instance, filename):
    return 'PODattachfiles/{0}/{1}'.format(instance.tr_tripnumber, filename)
def pod_digi_sign_path(instance, filename):
    # file will be uploaded to MEDIA_ROOT/user_<id>/<filename>
    return 'PODsignImages/{0}/{1}'.format(instance.tr_tripnumber, filename)

class Trip_category_info(models.Model):
    category = models.CharField(max_length=100, default='')

    class Meta:
        ordering = ["category"]

    def __str__(self):
        return self.category
class TripdetailInfo(models.Model):
    tr_enquirynumber = models.ForeignKey(EnquirynoteInfo, on_delete=models.PROTECT, default='')
    tr_consignmentnumber = models.ForeignKey(ConsignmentdetailInfo, on_delete=models.CASCADE, null=True,blank=True)
    tr_tripnumber = models.CharField(max_length=30,default = '',blank=True,null=True)
    tr_vehiclesource = models.ForeignKey(OwnershipInfo, on_delete=models.CASCADE, default='')
    tr_vehicletype = models.ForeignKey(VehicletypeInfo, on_delete=models.CASCADE, default='',related_name='tr_vehicletype', db_column='tr_vehicletype')
    tr_vehicletype_placed = models.ForeignKey(VehicletypeInfo, on_delete=models.CASCADE, default='',related_name='tr_vehicletype_placed', db_column='tr_vehicletype_placed')
    tr_vehicletype_selection_requested= models.BooleanField(blank=True,null=True)
    tr_vehicletype_selection_placed= models.BooleanField(blank=True,null=True)
    tr_vehiclenumber = models.CharField(max_length=11,blank=True,null=True)
    tr_drivername = models.CharField(max_length=100,null=True,blank=True)
    tr_driver_lic = models.CharField(max_length=100,null=True,blank=True)
    tr_drivernumber = models.CharField(max_length=30,null=True,blank=True)
    tr_departedlocation = models.ForeignKey(Places,on_delete=models.CASCADE,related_name='tr_departedlocation', db_column='tr_departedlocation',null=True, blank=True)
    tr_departedkm = models.IntegerField(null=True, blank=True)
    tr_departeddate = models.DateTimeField(null=True, blank=True)
    tr_reportedlocation = models.ForeignKey(Places,on_delete=models.CASCADE,related_name='tr_reportedlocation', db_column='tr_reportedlocation',null=True, blank=True)
    tr_reportedkm = models.IntegerField(null=True, blank=True)
    tr_reporteddate = models.DateTimeField(null=True, blank=True)
    # tr_status = models.ForeignKey(Tripstatusinfo,on_delete=models.CASCADE, related_name='tr_status', db_column='tr_status',default=1)
    tr_updated_at = models.DateTimeField(null=True, auto_now=True)
    tr_created_at = models.DateTimeField(null=True, auto_now_add=True)
    tr_updated_by = models.ForeignKey(MyUser, related_name='tr_updated_by', db_column='tr_updated_by',on_delete=models.CASCADE, null=True)
    tr_category = models.ForeignKey(Trip_category_info, related_name='tr_category', db_column='tr_category',on_delete=models.CASCADE, null=True)
    tr_remarks=models.TextField(max_length=250,blank=True, null=True)
    tr_loading_time = models.DateTimeField(null=True, blank=True)
    tr_unloading_time = models.DateTimeField(null=True, blank=True)
    tr_iou = models.ForeignKey(iou_info, related_name='tr_iou', db_column='tr_iou', on_delete=models.CASCADE, null=True,blank=True)
    tr_dock_in_time = models.DateTimeField(null=True, blank=True)
    tr_dock_out_time = models.DateTimeField(null=True, blank=True)
    tr_approval = models.ForeignKey(Trip_approval_info, on_delete=models.SET_NULL, null=True, blank=True)
    tr_departeddate_pickup = models.DateTimeField(null=True, blank=True)
    tr_departeddate_delivery = models.DateTimeField(null=True, blank=True)
    tr_reportedkm_pickup = models.IntegerField(null=True, blank=True)
    tr_reporteddate_pickup = models.DateTimeField(null=True, blank=True)
    tr_reportedkm_delivery = models.IntegerField(null=True, blank=True)
    tr_reporteddate_delivery = models.DateTimeField(null=True, blank=True)
    tr_driver_master_id = models.IntegerField(null=True, blank=True)

    tc_rtocost = models.FloatField(default=0.0)
    tc_betacost = models.FloatField(default=0.0)
    tc_tripcost = models.FloatField(default=0.0)
    tc_parkingcost = models.FloatField(default=0.0)
    tc_tollcost = models.FloatField(default=0.0)
    tc_loadingcost = models.FloatField(default=0.0)
    tc_unloadingcost = models.FloatField(default=0.0)
    tc_weighmentcost = models.FloatField(default=0.0)
    tc_handlingcost = models.FloatField(default=0.0)
    tc_handlingcost_reason = models.CharField(max_length=500, null=True, blank=True)
    tc_haltingcost = models.FloatField(default=0.0)
    tc_total_halting_cost = models.FloatField(default=0.0)
    tc_supervisorcost = models.FloatField(default=0.0)
    tc_cancellation = models.FloatField(default=0.0)

    # Bill to Customer Checkboxes (Specifically for Trans Invoice)
    tc_tripcost_check = models.BooleanField(default=True)
    tc_special_sell_check = models.BooleanField(default=False)
    tc_special_sell = models.FloatField(default=0.0, null=True, blank=True)
    tc_parkingcost_check = models.BooleanField(default=False)
    tc_tollcost_check = models.BooleanField(default=False)
    tc_loadingcost_check = models.BooleanField(default=False)
    tc_unloadingcost_check = models.BooleanField(default=False)
    tc_weighmentcost_check = models.BooleanField(default=False)
    tc_supervisorcost_check = models.BooleanField(default=False)
    tc_handlingcost_check = models.BooleanField(default=False)
    tc_haltingcost_check = models.BooleanField(default=False)
    tc_total_halting_cost_check = models.BooleanField(default=False)
    tc_rtocost_check = models.BooleanField(default=False)
    tc_betacost_check = models.BooleanField(default=False)
    tc_cancellation_check = models.BooleanField(default=False)
    tr_gps_report = models.FileField(upload_to='gps_reports/', null=True, blank=True)

    # Bill to Vendor Checkboxes (Specifically for Market / Vendor Bill)
    tc_tripcost_vendor_check = models.BooleanField(default=True)
    tc_parkingcost_vendor_check = models.BooleanField(default=False)
    tc_tollcost_vendor_check = models.BooleanField(default=False)
    tc_loadingcost_vendor_check = models.BooleanField(default=False)
    tc_unloadingcost_vendor_check = models.BooleanField(default=False)
    tc_weighmentcost_vendor_check = models.BooleanField(default=False)
    tc_supervisorcost_vendor_check = models.BooleanField(default=False)
    tc_handlingcost_vendor_check = models.BooleanField(default=False)
    tc_haltingcost_vendor_check = models.BooleanField(default=False)
    tc_total_halting_cost_vendor_check = models.BooleanField(default=False)
    tc_rtocost_vendor_check = models.BooleanField(default=False)
    tc_betacost_vendor_check = models.BooleanField(default=False)
    tc_cancellation_vendor_check = models.BooleanField(default=False)

    tc_no_of_days_halting = models.IntegerField(null=True, blank=True,default=0)
    tc_pod = models.CharField(default=" ")
    tc_no_of_pods = models.IntegerField(null=True, blank=True, default=0, verbose_name="No of POD's")
    tc_financestatus = models.ForeignKey(Tripstatusinfo, on_delete=models.CASCADE,blank=True,null=True)
    tr_operational_status = models.ForeignKey(Tripstatusinfo, on_delete=models.CASCADE, related_name='operational_status_trips', blank=True, null=True)
    tc_pod_attachment = models.FileField(upload_to=trip_attach_path, null=True,blank=True)
    tr_customerref = models.CharField(max_length=200,null=True,blank=True)
    tr_high_value = models.ForeignKey(YesNoInfo, on_delete=models.CASCADE, related_name='tr_high_value',db_column='tr_high_value', default=2)
    tr_track_link = models.URLField(max_length=500,null=True,blank=True,verbose_name="Tracking Link")
    td_pod = models.ImageField(upload_to=pod_digi_sign_path, null=True, blank=True)

    tr_loading_report_mail_sent = models.BooleanField(default=False)
    tr_trip_started_mail_sent = models.BooleanField(default=False)
    tr_unloading_report_mail_sent = models.BooleanField(default=False)
    tr_trip_closed_mail_sent = models.BooleanField(default=False)

    # Gate Coordination, Demurrage & Return Tracking
    tr_attended_by = models.CharField(max_length=150, null=True, blank=True)
    tr_demurrage_reason = models.CharField(max_length=250, null=True, blank=True)
    tr_demurrage_hours = models.DecimalField(max_digits=6, decimal_places=2, default=0.00, null=True, blank=True)
    tr_return_job = models.BooleanField(default=False)
    tr_seal_number = models.CharField(max_length=100, null=True, blank=True)
    tr_eseal_number = models.CharField(max_length=100, null=True, blank=True)
    tr_dan_aod_no = models.CharField(max_length=100, null=True, blank=True)
    tr_client_invoice_no = models.CharField(max_length=150, null=True, blank=True)
    tr_client_invoice_date = models.DateField(null=True, blank=True)
    @property
    def tc_no_of_pod(self):
        return self.tc_no_of_pods

    @tc_no_of_pod.setter
    def tc_no_of_pod(self, value):
        self.tc_no_of_pods = value

    class Meta:
        ordering = ["tr_tripnumber"]
    def __str__(self):
        return str(self.tr_tripnumber) if self.tr_tripnumber else "N/A"
def trip_closure_directory_path(instance, filename):

    return 'Tripclosurefiles/{0}/{1}'.format(instance.tcf_tripnumber, filename)
class Trip_closure_files_Info(models.Model):
    tcf_tripnumber = models.CharField(max_length=300, null=True,blank=True)
    tcf_trip_cost = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)
    tcf_parking_cost = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)
    tcf_toll_cost = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)
    tcf_loading_cost = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)
    tcf_unloading_cost = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)
    tcf_weighment_cost = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)
    tcf_handling_cost = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)
    tcf_pod = models.FileField(upload_to=trip_closure_directory_path, null=True,blank=True)


def trip_attachment_directory_path(instance, filename):
    return 'Tripattachments/{0}/{1}'.format(instance.ta_tripnumber, filename)


class TripAttachmentInfo(models.Model):
    ta_tripnumber = models.CharField(max_length=300, db_index=True)
    ta_file = models.FileField(upload_to=trip_attachment_directory_path)
    ta_filename = models.CharField(max_length=300, null=True, blank=True)
    ta_category = models.CharField(max_length=100, default='POD')
    ta_uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.ta_tripnumber} - {self.ta_filename or 'Attachment'}"

