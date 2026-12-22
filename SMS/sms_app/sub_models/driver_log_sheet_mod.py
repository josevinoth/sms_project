from django.db import models
from .driver_master_mod import DrivermasterInfo
from .vehicletype_mod import VehicletypeInfo
from .vehiclemaster_mod import VehiclemasterInfo


class DriverLogSheet(models.Model):
    ATTENDANCE_CHOICES = [
        ('Present', 'Present'),
        ('Absent', 'Absent'),
        ('Halfday', 'Halfday'),
    ]

    dl_driver = models.ForeignKey(
        DrivermasterInfo,
        on_delete=models.CASCADE,
        related_name='log_sheets'
    )
    dl_date = models.DateField()
    dl_driver_name = models.CharField(max_length=100, default='', blank=True)
    dl_driver_code = models.CharField(max_length=100, null=True, blank=True)
    dl_attendance = models.CharField(
        max_length=20,
        choices=ATTENDANCE_CHOICES,
        default='Present'
    )
    dl_veh_type = models.ForeignKey(
        VehicletypeInfo,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    dl_veh_assigned = models.ForeignKey(
        VehiclemasterInfo,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    dl_remarks = models.TextField(null=True, blank=True)
    dl_created_by = models.CharField(max_length=150, null=True, blank=True)
    dl_created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    dl_updated_by = models.CharField(max_length=150, null=True, blank=True)
    dl_updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        unique_together = ('dl_driver', 'dl_date')
        ordering = ['-dl_date', 'dl_driver_name']

    def __str__(self):
        return f"{self.dl_driver_name} - {self.dl_date} ({self.dl_attendance})"
