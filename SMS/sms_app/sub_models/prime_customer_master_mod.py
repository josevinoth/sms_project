from django.db import models
from django.db.models import Q
from django.utils import timezone

from ..models import CustomerInfo, CustomerdepartmentInfo, VehicletypeInfo, MyUser


class PrimeCustomerMaster(models.Model):
    """Contract master for Prime customers defining agreed KM, hours, rates, vehicle limits, and validity."""
    pcm_customer = models.ForeignKey(CustomerInfo, on_delete=models.CASCADE, related_name='prime_customer_masters')
    pcm_department = models.ForeignKey(CustomerdepartmentInfo, on_delete=models.CASCADE, null=True, blank=True, related_name='prime_customer_masters')
    pcm_vehicletype = models.ForeignKey(VehicletypeInfo, on_delete=models.CASCADE, related_name='prime_customer_masters')

    pcm_agreed_km = models.FloatField(default=0.0)
    pcm_agreed_rate = models.FloatField(default=0.0)
    pcm_extra_km_rate = models.FloatField(default=0.0)
    pcm_agreed_hrs = models.FloatField(default=0.0)
    pcm_extra_hrs_rate = models.FloatField(default=0.0)
    pcm_no_of_vehicles = models.IntegerField(default=1)

    pcm_is_active = models.BooleanField(default=True)
    pcm_valid_from = models.DateField()
    pcm_valid_to = models.DateField()

    pcm_created_at = models.DateTimeField(auto_now_add=True, null=True)
    pcm_updated_at = models.DateTimeField(auto_now=True, null=True)
    pcm_created_by = models.ForeignKey(MyUser, related_name='pcm_created_by', on_delete=models.SET_NULL, null=True, blank=True)
    pcm_updated_by = models.ForeignKey(MyUser, related_name='pcm_updated_by', on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        db_table = 'PrimeCustomerMaster'
        ordering = ['-id']

    def is_currently_valid(self, on_date=None):
        """Return True if contract is active and within validity start/end dates."""
        if not self.pcm_is_active:
            return False
        check_date = on_date or timezone.localdate()
        return self.pcm_valid_from <= check_date <= self.pcm_valid_to

    @property
    def is_valid_today(self):
        return self.is_currently_valid()

    @property
    def allotted_count(self):
        return self.customer_allotments.count()

    @property
    def remaining_vehicles(self):
        return max(0, (self.pcm_no_of_vehicles or 0) - self.allotted_count)

    @property
    def is_vehicle_limit_reached(self):
        limit = self.pcm_no_of_vehicles or 0
        if limit <= 0:
            return True
        return self.allotted_count >= limit

    @classmethod
    def active_valid_queryset(cls, on_date=None):
        check_date = on_date or timezone.localdate()
        return cls.objects.filter(
            pcm_is_active=True,
            pcm_valid_from__lte=check_date,
            pcm_valid_to__gte=check_date,
        )

    def __str__(self):
        dept = f" - {self.pcm_department}" if self.pcm_department else ""
        return f"{self.pcm_customer}{dept} ({self.pcm_vehicletype})"
