from django.db import models
from django.utils import timezone

from ..models import Vendor_info, VehicletypeInfo, MyUser


class PrimeVendorMaster(models.Model):
    """Contract master for Prime vendors defining agreed KM, hours, rates, vehicle limits, and validity."""
    pvm_vendor = models.ForeignKey(Vendor_info, on_delete=models.CASCADE, related_name='prime_vendor_masters')
    pvm_vehicletype = models.ForeignKey(VehicletypeInfo, on_delete=models.CASCADE, related_name='prime_vendor_masters')

    pvm_agreed_km = models.FloatField(default=0.0)
    pvm_agreed_rate = models.FloatField(default=0.0)
    pvm_extra_km_rate = models.FloatField(default=0.0)
    pvm_agreed_hrs = models.FloatField(default=0.0)
    pvm_extra_hrs_rate = models.FloatField(default=0.0)
    pvm_no_of_vehicles = models.IntegerField(default=1)

    pvm_is_active = models.BooleanField(default=True)
    pvm_valid_from = models.DateField()
    pvm_valid_to = models.DateField()

    pvm_created_at = models.DateTimeField(auto_now_add=True, null=True)
    pvm_updated_at = models.DateTimeField(auto_now=True, null=True)
    pvm_created_by = models.ForeignKey(MyUser, related_name='pvm_created_by', on_delete=models.SET_NULL, null=True, blank=True)
    pvm_updated_by = models.ForeignKey(MyUser, related_name='pvm_updated_by', on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        db_table = 'PrimeVendorMaster'
        ordering = ['-id']

    def is_currently_valid(self, on_date=None):
        """Return True if contract is active and within validity start/end dates."""
        if not self.pvm_is_active:
            return False
        check_date = on_date or timezone.localdate()
        return self.pvm_valid_from <= check_date <= self.pvm_valid_to

    @property
    def is_valid_today(self):
        return self.is_currently_valid()

    @property
    def allotted_count(self):
        return self.vendor_allotments.count()

    @property
    def remaining_vehicles(self):
        return max(0, (self.pvm_no_of_vehicles or 0) - self.allotted_count)

    @property
    def is_vehicle_limit_reached(self):
        limit = self.pvm_no_of_vehicles or 0
        if limit <= 0:
            return True
        return self.allotted_count >= limit

    @classmethod
    def active_valid_queryset(cls, on_date=None):
        check_date = on_date or timezone.localdate()
        return cls.objects.filter(
            pvm_is_active=True,
            pvm_valid_from__lte=check_date,
            pvm_valid_to__gte=check_date,
        )

    def __str__(self):
        return f"{self.pvm_vendor} ({self.pvm_vehicletype})"
