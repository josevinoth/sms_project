from django.db import models
from ..models import (MyUser, Location_info, Enquiry_source, CustomerInfo, Whrequirementinfo,
                     Packreuqirementinfo, Toursrequirementinfo, Express_info, Trans_info, 
                     Support_info, Shipment_type, Delivery_type, Travel_type, OwnershipInfo, YesNoInfo)
from .tour_type_mod import Tour_type
from .transport_mode_mod import Transport_mode

import os

def sale_enquiry_path(instance, filename):
    # This will upload to MEDIA_ROOT/SaleEnquiryAttachments/<enquiry_id>/<filename>
    return os.path.join('SaleEnquiryAttachments', str(instance.enquiry_id), filename)

class SaleEnquiry(models.Model):
    enquiry_id = models.CharField(max_length=100, default='', blank=True, null=True)
    enquiry_date_time = models.DateTimeField(null=True, blank=True)
    enquiry_source = models.ForeignKey(Enquiry_source, on_delete=models.CASCADE, null=True, blank=True)
    branch = models.ForeignKey(Location_info, on_delete=models.CASCADE, null=True, blank=True)
    customer_name = models.ForeignKey(CustomerInfo, on_delete=models.CASCADE, null=True, blank=True)
    new_customer_name = models.CharField(max_length=200, default='', blank=True, null=True)
    customer_code = models.CharField(max_length=100, default='', blank=True, null=True)
    contact_person_name = models.CharField(max_length=100, default='', blank=True, null=True)
    contact_no = models.CharField(max_length=20, default='', blank=True, null=True)
    mail = models.EmailField(max_length=100, default='', blank=True, null=True)
    assigned_to = models.CharField(max_length=150, default='', blank=True, null=True)
    address = models.TextField(default='', blank=True, null=True)
    remarks = models.TextField(default='', blank=True, null=True)
    service_type = models.CharField(max_length=100, default='', blank=True, null=True)
    sales_number = models.CharField(max_length=100, default='', blank=True, null=True)
    rfq_closed_date = models.DateField(blank=True, null=True)

    # Warehouse Fields
    wh_customer_type = models.ForeignKey(Whrequirementinfo, on_delete=models.CASCADE, null=True, blank=True)
    wh_sqft_req = models.IntegerField(blank=True, null=True)
    wh_scope_of_lul = models.CharField(max_length=100, default='', blank=True, null=True)
    wh_tonnage = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    wh_no_of_months_req = models.IntegerField(blank=True, null=True)
    wh_rfq_closed_date = models.DateField(blank=True, null=True)
    wh_remarks = models.TextField(default='', blank=True, null=True)

    # Transport Fields
    tr_customer_type = models.ForeignKey(Trans_info, on_delete=models.CASCADE, null=True, blank=True)
    tr_no_of_vehicles_req = models.IntegerField(blank=True, null=True)
    tr_veh_type_req = models.CharField(max_length=100, default='', blank=True, null=True)
    tr_veh_category = models.CharField(max_length=100, default='', blank=True, null=True)
    tr_from = models.CharField(max_length=100, default='', blank=True, null=True)
    tr_to = models.CharField(max_length=100, default='', blank=True, null=True)
    tr_rfq_closed_date = models.DateField(blank=True, null=True)
    tr_remarks = models.TextField(default='', blank=True, null=True)
    tr_no_of_avg_trips_per_month = models.IntegerField(blank=True, null=True)
    tr_tonnage = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)

    # Packing Fields
    SURVEY_CHOICES = [
        ('Required', 'Required'),
        ('Not Required', 'Not Required'),
    ]
    pa_customer_type = models.ForeignKey(Packreuqirementinfo, on_delete=models.CASCADE, null=True, blank=True)
    pa_inhouse_onsite = models.CharField(max_length=100, default='', blank=True, null=True)
    pa_lul_scope = models.CharField(max_length=100, default='', blank=True, null=True)
    pa_transport_scope = models.CharField(max_length=100, default='', blank=True, null=True)
    pa_no_of_boxes_per_month = models.IntegerField(blank=True, null=True)
    pa_survey = models.CharField(max_length=20, choices=SURVEY_CHOICES, default='', blank=True, null=True)
    pa_rfq_closed_date = models.DateField(blank=True, null=True)
    pa_remarks = models.TextField(default='', blank=True, null=True)

    # Express Fields
    ex_customer_type = models.ForeignKey(Express_info, on_delete=models.CASCADE, null=True, blank=True)
    ex_veh_type = models.CharField(max_length=100, default='', blank=True, null=True)
    ex_no_of_vehicles = models.IntegerField(blank=True, null=True)
    ex_pickup = models.CharField(max_length=100, default='', blank=True, null=True)
    ex_delivery = models.CharField(max_length=100, default='', blank=True, null=True)
    ex_shipment_type = models.ForeignKey(Shipment_type, on_delete=models.CASCADE, null=True, blank=True)
    ex_no_of_shipments = models.IntegerField(blank=True, null=True)
    ex_avg_weight_per_shipment = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    ex_delivery_type = models.ForeignKey(Delivery_type, on_delete=models.CASCADE, null=True, blank=True)
    ex_rfq_closed_date = models.DateField(blank=True, null=True)
    ex_remarks = models.TextField(default='', blank=True, null=True)

    # Support Fields
    su_customer_type = models.ForeignKey(Support_info, on_delete=models.CASCADE, null=True, blank=True)
    su_no_of_manpowers = models.IntegerField(blank=True, null=True)
    su_shift_type = models.CharField(max_length=100, default='', blank=True, null=True)
    su_working_days = models.CharField(max_length=100, default='', blank=True, null=True)
    su_supervisors = models.IntegerField(blank=True, null=True)
    su_loaders = models.IntegerField(blank=True, null=True)
    su_rfq_closed_date = models.DateField(blank=True, null=True)
    su_remarks = models.TextField(default='', blank=True, null=True)

    # MC Fields
    mc_customer_type = models.ForeignKey(Toursrequirementinfo, on_delete=models.CASCADE, null=True, blank=True)
    mc_tour_type = models.ForeignKey(Tour_type, on_delete=models.CASCADE, null=True, blank=True)
    mc_travel_type = models.ForeignKey(Travel_type, on_delete=models.CASCADE, null=True, blank=True)
    mc_mode_of_transport = models.ForeignKey(Transport_mode, on_delete=models.CASCADE, null=True, blank=True)
    mc_from = models.CharField(max_length=100, default='', blank=True, null=True)
    mc_to = models.CharField(max_length=100, default='', blank=True, null=True)
    mc_no_of_passengers = models.IntegerField(blank=True, null=True)
    mc_travel_date = models.DateField(blank=True, null=True)
    mc_return_date = models.DateField(blank=True, null=True)
    mc_vehicle_source = models.ForeignKey(OwnershipInfo, on_delete=models.CASCADE, null=True, blank=True)
    mc_vehicle_type = models.CharField(max_length=100, default='', blank=True, null=True)
    mc_package_req = models.CharField(max_length=100, default='', blank=True, null=True)
    mc_hotel_req = models.ForeignKey(YesNoInfo, on_delete=models.CASCADE, null=True, blank=True)
    mc_rfq_closed_date = models.DateField(blank=True, null=True)
    mc_remarks = models.TextField(default='', blank=True, null=True)

    wh_attachment = models.FileField(upload_to=sale_enquiry_path, null=True, blank=True)
    tr_attachment = models.FileField(upload_to=sale_enquiry_path, null=True, blank=True)
    pa_attachment = models.FileField(upload_to=sale_enquiry_path, null=True, blank=True)
    ex_attachment = models.FileField(upload_to=sale_enquiry_path, null=True, blank=True)
    su_attachment = models.FileField(upload_to=sale_enquiry_path, null=True, blank=True)
    mc_attachment = models.FileField(upload_to=sale_enquiry_path, null=True, blank=True)

    created_by = models.ForeignKey(MyUser, on_delete=models.CASCADE, null=True, related_name='saleenquiry_created_by')
    updated_by = models.ForeignKey(MyUser, on_delete=models.CASCADE, null=True, related_name='saleenquiry_updated_by')
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def effective_customer_name(self):
        if self.customer_name:
            return self.customer_name.cu_name
        return self.new_customer_name or "-"

    @property
    def get_product_names(self):
        products = []
        if self.wh_customer_type_id:
            products.append("Warehouse")
        if self.tr_customer_type_id or self.tr_veh_type_req or self.tr_from or self.tr_to:
            products.append("Transport")
        if self.pa_customer_type_id:
            products.append("Packing")
        if self.ex_customer_type_id:
            products.append("Express")
        if self.su_customer_type_id:
            products.append("Support")
        if self.mc_customer_type_id:
            products.append("MC Tours&Travels")
        return ", ".join(products)

    def __str__(self):
        return self.enquiry_id or str(self.id)


class SaleEnquiryTransportLane(models.Model):
    enquiry = models.ForeignKey(SaleEnquiry, on_delete=models.CASCADE, related_name='transport_lanes')
    sr_no = models.PositiveIntegerField(default=1)
    customer_type = models.ForeignKey(Trans_info, on_delete=models.SET_NULL, null=True, blank=True)
    veh_type = models.CharField(max_length=100, default='', blank=True, null=True)
    veh_category = models.CharField(max_length=100, default='', blank=True, null=True)
    from_location = models.CharField(max_length=150, default='', blank=True, null=True)
    to_location = models.CharField(max_length=150, default='', blank=True, null=True)
    no_of_vehicles = models.IntegerField(blank=True, null=True)
    avg_trips_per_month = models.IntegerField(blank=True, null=True)
    tonnage = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    rfq_closed_date = models.DateField(blank=True, null=True)
    remarks = models.TextField(default='', blank=True, null=True)

    class Meta:
        ordering = ['sr_no', 'id']

    def __str__(self):
        return f"{self.enquiry_id} - {self.veh_type}: {self.from_location} -> {self.to_location}"
