from django.db import models
from ..models import MyUser,YesNoInfo,SalesInfo,SaleEnquiry,Quote_status

def sales_multiple_path(instance, filename):
    # file will be uploaded to MEDIA_ROOT/user_<id>/<filename>
    return 'sales_multiple_files/{0}/{1}'.format(instance.sm_sales_num, filename)
class SalesmultipleitemInfo(models.Model):
    sm_sales_num = models.ForeignKey(SalesInfo, on_delete=models.CASCADE, blank=True,null=True)
    sm_enquiry_num = models.ForeignKey(SaleEnquiry, on_delete=models.CASCADE, blank=True,null=True)
    sm_Date_of_Quote = models.DateField()
    sm_Quote_Ref = models.CharField(max_length=100)
    sm_Rate_Approval = models.ForeignKey(YesNoInfo, on_delete=models.CASCADE, blank=True, null=True)
    sm_reason = models.TextField(blank=True, null=True)
    sm_quote_status = models.ForeignKey(Quote_status, on_delete=models.CASCADE, blank=True, null=True)
    sm_lastmodifiedby = models.ForeignKey(MyUser, on_delete=models.CASCADE, null=True)
    sm_updated_at = models.DateTimeField(null=True, auto_now=True)
    sm_attachment = models.FileField(upload_to=sales_multiple_path, null=True, blank=True)

    class Meta:
        ordering = ["sm_sales_num"]

    def __str__(self):
        return str(self.sm_sales_num)


class QuoteMetadata(models.Model):
    quote = models.OneToOneField(SalesmultipleitemInfo, on_delete=models.CASCADE, related_name='meta')
    company = models.CharField(max_length=50, blank=True, null=True)
    customer_department = models.ForeignKey('sms_app.CustomerdepartmentInfo', on_delete=models.SET_NULL, null=True, blank=True)
    agreement_type = models.ForeignKey('sms_app.AgreementType', on_delete=models.SET_NULL, null=True, blank=True)
    validity_from = models.DateField(null=True, blank=True)
    validity_to = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"Quote {self.quote_id} ({self.company or '-'})"


class TmsQuoteItem(models.Model):
    quote = models.ForeignKey(SalesmultipleitemInfo, on_delete=models.CASCADE, related_name='tms_items')
    sr_no = models.PositiveIntegerField(default=1)
    veh_type = models.CharField(max_length=100, blank=True, null=True)
    veh_category = models.CharField(max_length=100, blank=True, null=True)
    from_location = models.CharField(max_length=150, blank=True, null=True)
    to_location = models.CharField(max_length=150, blank=True, null=True)
    touch_points = models.CharField(max_length=255, blank=True, null=True)
    rate = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    buy_rate = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    generated_route_rate = models.ForeignKey(
        'sms_app.RtratemasterInfo',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='source_quote_items',
    )

    class Meta:
        ordering = ["sr_no", "id"]

    def __str__(self):
        return f"{self.quote_id} - {self.sr_no} ({self.veh_type})"


class TmsHaltingTariff(models.Model):
    quote = models.ForeignKey(SalesmultipleitemInfo, on_delete=models.CASCADE, related_name='halting_tariffs')
    sr_no = models.PositiveIntegerField(default=1)
    veh_type = models.CharField(max_length=100, blank=True, null=True)
    free_hours = models.CharField(max_length=50, blank=True, null=True)
    halting_charge = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    remarks = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        ordering = ["sr_no", "id"]

    def __str__(self):
        return f"{self.quote_id} - Halting {self.sr_no} ({self.veh_type})"