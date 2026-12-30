from django.db import models


class PkProductionTeam(models.Model):
    """Production team master with daily headcount, shift hours, and OT capacity."""
    name = models.CharField(max_length=100, unique=True)
    headcount = models.PositiveIntegerField(default=10)
    skilled_count = models.PositiveIntegerField(default=0)
    unskilled_count = models.PositiveIntegerField(default=0)
    helper_count = models.PositiveIntegerField(default=0)
    shift_hours = models.FloatField(default=8.0)
    max_ot_hours = models.FloatField(default=2.0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.headcount} workers)"

    @property
    def regular_capacity_hours(self):
        return round(self.headcount * self.shift_hours, 2)

    @property
    def max_capacity_hours(self):
        return round(self.headcount * (self.shift_hours + self.max_ot_hours), 2)


class PkBoxProductivityNorm(models.Model):
    """Dimension-based effort norm: for a given dimension & requirement type, how many man-hours to complete 1 unit."""
    requirement_type = models.ForeignKey('sms_app.Packreuqirementinfo', on_delete=models.CASCADE, null=True, blank=True)
    max_length_m = models.FloatField(default=2.0)
    max_width_m = models.FloatField(default=2.0)
    max_height_m = models.FloatField(default=2.0)
    man_hours_per_unit = models.FloatField(default=8.0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['max_length_m', 'max_width_m', 'max_height_m']

    def __str__(self):
        req = self.requirement_type.pack_requirement if self.requirement_type else 'Any'
        return f"{req} <= {self.max_length_m}x{self.max_width_m}x{self.max_height_m}m : {self.man_hours_per_unit}h/unit"


class PkTeamDailyAttendance(models.Model):
    """Daily attendance and cross-team manpower transfer for a team."""
    team = models.ForeignKey(PkProductionTeam, on_delete=models.CASCADE, related_name='daily_attendance')
    date = models.DateField()
    present_workers = models.PositiveIntegerField(default=10)
    borrowed_workers = models.PositiveIntegerField(default=0)
    loaned_from_team = models.ForeignKey(PkProductionTeam, on_delete=models.SET_NULL, null=True, blank=True, related_name='loaned_out')

    class Meta:
        unique_together = ('team', 'date')
        ordering = ['-date', 'team__name']

    def __str__(self):
        return f"{self.team.name} ({self.date}): {self.present_workers} + {self.borrowed_workers} borrowed"

    @property
    def effective_workers(self):
        return self.present_workers + self.borrowed_workers


class PkProductionSchedule(models.Model):
    """Scheduled production task assigned to a team on a specific date."""
    STATUS_CHOICES = [
        ('Scheduled', 'Scheduled'),
        ('Indent Created', 'Indent Created'),
        ('In Progress', 'In Progress'),
        ('Completed', 'Completed'),
    ]

    po = models.ForeignKey('sms_app.PkpurchaseorderInfo', on_delete=models.CASCADE, related_name='production_schedules')
    po_dimension = models.ForeignKey('sms_app.POdimension', on_delete=models.SET_NULL, null=True, blank=True)
    team = models.ForeignKey(PkProductionTeam, on_delete=models.CASCADE, related_name='schedules')
    scheduled_date = models.DateField()
    delivery_date = models.DateField()
    qty = models.FloatField(default=1.0)
    man_hours_required = models.FloatField(default=8.0)
    ot_hours = models.FloatField(default=0.0)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='Scheduled')
    job_no = models.CharField(max_length=100, blank=True, default='')
    notes = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['scheduled_date', 'team__name', 'id']

    def __str__(self):
        return f"{self.po.po_num or self.po_id} -> {self.team.name} ({self.scheduled_date})"
