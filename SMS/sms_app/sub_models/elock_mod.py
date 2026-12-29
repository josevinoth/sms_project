from django.conf import settings
from django.db import models
from .location_info_mod import Location_info
from .tripdetail_mod import TripdetailInfo


class ELock(models.Model):
    STATUS_CHOICES = [
        ('AVAILABLE', 'Available'),
        ('IN_TRIP', 'In Trip'),
        ('RETURNING', 'Returning'),
        ('RETURNED', 'Returned'),
    ]

    elock_id = models.CharField(max_length=100, unique=True)
    device_name = models.CharField(max_length=150, blank=True, default='')
    branch = models.ForeignKey(
        Location_info,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='elocks',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='AVAILABLE')
    is_locked = models.BooleanField(default=False)
    battery_level = models.IntegerField(null=True, blank=True)
    device_status = models.CharField(max_length=60, blank=True, default='')
    tamper_status = models.CharField(max_length=60, blank=True, default='No Issue')
    tamper_time = models.DateTimeField(null=True, blank=True)
    last_latitude = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    last_longitude = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    last_location_name = models.CharField(max_length=255, blank=True, default='')
    last_updated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['elock_id']

    def __str__(self):
        return f"{self.elock_id} ({self.status})"


class ELockTrip(models.Model):
    STATUS_CHOICES = [
        ('STARTED', 'Started'),
        ('RETURNING', 'Returning'),
        ('ENDED', 'Ended'),
    ]

    elock = models.ForeignKey(ELock, on_delete=models.CASCADE, related_name='elock_trips')
    trip = models.ForeignKey(
        TripdetailInfo,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='elock_trips',
    )
    trip_number = models.CharField(max_length=50)
    vehicle_number = models.CharField(max_length=30)
    from_location = models.CharField(max_length=255)
    to_location = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='STARTED')
    intugine_trip_id = models.CharField(max_length=120, blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    return_courier_name = models.CharField(max_length=120, blank=True, default='')
    return_awb_number = models.CharField(max_length=120, blank=True, default='')
    return_expected_date = models.DateField(null=True, blank=True)
    return_remarks = models.CharField(max_length=255, blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_elock_trips',
    )

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.elock.elock_id} -> {self.trip_number} ({self.status})"


class ELockAlert(models.Model):
    elock = models.ForeignKey(ELock, on_delete=models.CASCADE, related_name='alerts')
    elock_trip = models.ForeignKey(
        ELockTrip,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='alerts',
    )
    event_id = models.CharField(max_length=120, unique=True, null=True, blank=True)
    alert_type = models.CharField(max_length=100)
    message = models.TextField(blank=True, default='')
    latitude = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    acknowledged = models.BooleanField(default=False)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-received_at']

    def __str__(self):
        return f"{self.elock.elock_id} - {self.alert_type}"
