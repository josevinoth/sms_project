from django.db import models
from .stock_type_mod import Stock_type
from ..models import CustomerInfo, CustomerdepartmentInfo, VehicletypeInfo, MyUser


class Pregateout_info(models.Model):
    TRANSPORTER_CHOICES = [
        ('BVM', 'BVM'),
        ('Customer', 'Customer'),
    ]

    pregateout_id = models.CharField(max_length=100, unique=True, blank=True)
    pregateout_customer = models.ForeignKey(CustomerInfo, on_delete=models.CASCADE)
    pregateout_customer_model = models.CharField(max_length=200, blank=True, null=True)
    pregateout_customer_dept = models.ForeignKey(CustomerdepartmentInfo, on_delete=models.CASCADE, blank=True, null=True)
    pregateout_shipper = models.CharField(max_length=255, blank=True, null=True)
    pregateout_no_of_pcs = models.FloatField(default=0.0, blank=True, null=True)
    pregateout_weight = models.FloatField(default=0.0, blank=True, null=True)
    pregateout_commodity = models.ForeignKey(Stock_type, on_delete=models.CASCADE, blank=True, null=True)
    pregateout_transporter = models.CharField(max_length=50, choices=TRANSPORTER_CHOICES, default='BVM')
    pregateout_transporter_name = models.CharField(max_length=200, blank=True, null=True)
    pregateout_no_of_trucks = models.IntegerField(default=1)
    pregateout_dispatch_date = models.DateField(blank=True, null=True)
    pregateout_mail_recd_date = models.DateField(blank=True, null=True)
    pregateout_attachment = models.FileField(upload_to='pregateout_attachments/', blank=True, null=True)
    pregateout_status = models.CharField(max_length=50, default='Ready for Dispatch')
    pregateout_created_at = models.DateTimeField(auto_now_add=True)
    pregateout_updated_at = models.DateTimeField(auto_now=True)
    pregateout_updated_by = models.ForeignKey(MyUser, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return self.pregateout_id or f"PGO-{self.pk}"


class PregateoutTruck(models.Model):
    pregateout = models.ForeignKey(Pregateout_info, on_delete=models.CASCADE, related_name='trucks')
    truck_number = models.CharField(max_length=100)
    truck_type = models.ForeignKey(VehicletypeInfo, on_delete=models.SET_NULL, null=True, blank=True)
    is_dispatched = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.truck_number} ({self.pregateout.pregateout_id})"


class PregateoutStock(models.Model):
    pregateout = models.ForeignKey(Pregateout_info, on_delete=models.CASCADE, related_name='stocks')
    goods = models.ForeignKey('sms_app.Warehouse_goods_info', on_delete=models.CASCADE, related_name='pregateout_stocks', db_constraint=False)
    truck = models.ForeignKey(PregateoutTruck, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_stocks')
    status = models.CharField(max_length=50, default='Ready for Dispatch')
    dispatch_qty = models.FloatField(null=True, blank=True)
    dispatch_weight = models.FloatField(null=True, blank=True)

    def __str__(self):
        return f"{self.goods_id} - {self.status}"
