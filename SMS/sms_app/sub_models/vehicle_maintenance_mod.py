from django.db import models
from django.utils import timezone

from .vehiclemaster_mod import VehiclemasterInfo
from .vehicletype_mod import VehicletypeInfo
from .driver_master_mod import DrivermasterInfo


class VehicleMaintenance(models.Model):
    COMPLAINT_CATEGORY_CHOICES = [
        ("Engine", "Engine"),
        ("Tyres", "Tyres"),
        ("Battery & Electrical", "Battery & Electrical"),
        ("Brakes", "Brakes"),
        ("Clutch & Gearbox", "Clutch & Gearbox"),
        ("Suspension", "Suspension"),
        ("Body", "Body"),
        ("Cooling System", "Cooling System"),
        ("Documents", "Documents"),
        ("General Maintenance", "General Maintenance"),
        ("Others", "Others"),
    ]

    COMPLAINT_CATEGORY_DESCRIPTIONS = {
        "Engine": "Engine overheating, starting problem, oil leakage, abnormal noise",
        "Tyres": "Tyre puncture, tyre burst, worn-out tyre, wheel alignment",
        "Battery & Electrical": "Battery failure, alternator issue, wiring, lights not working",
        "Brakes": "Brake failure, brake noise, air pressure issue",
        "Clutch & Gearbox": "Clutch problem, gear shifting issue",
        "Suspension": "Suspension damage, shock absorber issue",
        "Body": "Accident damage, cabin damage, door/lock issue",
        "Cooling System": "Radiator leakage, coolant leakage, AC not working",
        "Documents": "Insurance expiry, FC expiry, permit, fitness, PUC",
        "General Maintenance": "Oil change, periodic service, filter replacement",
        "Others": "",
    }

    CLASSIFICATION_CHOICES = [
        ("Critical", "Critical"),
        ("High", "High"),
        ("Medium", "Medium"),
        ("Low", "Low"),
    ]

    # Exact 7-stage Maintenance Flow from requirements
    FLOW_COMPLAINT_REGISTERED = "Complaint Registered"
    FLOW_UNDER_INSPECTION = "Vehicle Under Inspection"
    FLOW_APPROVAL_PENDING = "Repair Approval Pending"
    FLOW_IN_PROGRESS = "Repair In Progress"
    FLOW_REPAIR_COMPLETED = "Repair Completed"
    FLOW_AWAITING_OPS_CLEARANCE = "Awaiting Operations Clearance"
    FLOW_CLOSED_AVAILABLE = "Closed – Vehicle Available"

    FLOW_STATUS_CHOICES = [
        (FLOW_COMPLAINT_REGISTERED, FLOW_COMPLAINT_REGISTERED),
        (FLOW_UNDER_INSPECTION, FLOW_UNDER_INSPECTION),
        (FLOW_APPROVAL_PENDING, FLOW_APPROVAL_PENDING),
        (FLOW_IN_PROGRESS, FLOW_IN_PROGRESS),
        (FLOW_REPAIR_COMPLETED, FLOW_REPAIR_COMPLETED),
        (FLOW_AWAITING_OPS_CLEARANCE, FLOW_AWAITING_OPS_CLEARANCE),
        (FLOW_CLOSED_AVAILABLE, FLOW_CLOSED_AVAILABLE),
    ]

    FLOW_STATUS_STEPS = [
        {
            "num": 1,
            "status": FLOW_COMPLAINT_REGISTERED,
            "short": "Registered",
            "desc": "Operations team records the complaint.",
            "form_step": 1,
            "color": "#64748b",
            "badge": "badge-secondary",
            "icon": "fa-file-alt",
        },
        {
            "num": 2,
            "status": FLOW_UNDER_INSPECTION,
            "short": "Inspection",
            "desc": "Maintenance team checks the vehicle.",
            "form_step": 2,
            "color": "#0284c7",
            "badge": "badge-info",
            "icon": "fa-search",
        },
        {
            "num": 3,
            "status": FLOW_APPROVAL_PENDING,
            "short": "Approval",
            "desc": "Awaiting cost approval, wherever required.",
            "form_step": 2,
            "color": "#d97706",
            "badge": "badge-warning",
            "icon": "fa-hourglass-half",
        },
        {
            "num": 4,
            "status": FLOW_IN_PROGRESS,
            "short": "In Progress",
            "desc": "Vehicle is undergoing repairs.",
            "form_step": 2,
            "color": "#2563eb",
            "badge": "badge-primary",
            "icon": "fa-tools",
        },
        {
            "num": 5,
            "status": FLOW_REPAIR_COMPLETED,
            "short": "Repaired",
            "desc": "Maintenance work is completed.",
            "form_step": 3,
            "color": "#7c3aed",
            "badge": "badge-purple",
            "icon": "fa-wrench",
        },
        {
            "num": 6,
            "status": FLOW_AWAITING_OPS_CLEARANCE,
            "short": "Ops Clearance",
            "desc": "Operations verifies vehicle availability.",
            "form_step": 3,
            "color": "#ea580c",
            "badge": "badge-orange",
            "icon": "fa-clipboard-check",
        },
        {
            "num": 7,
            "status": FLOW_CLOSED_AVAILABLE,
            "short": "Closed",
            "desc": "Vehicle is released for operations.",
            "form_step": 3,
            "color": "#16a34a",
            "badge": "badge-success",
            "icon": "fa-check-circle",
        },
    ]

    FLOW_STATUS_ORDER = {item["status"]: item["num"] for item in FLOW_STATUS_STEPS}
    FLOW_STATUS_META = {item["status"]: item for item in FLOW_STATUS_STEPS}

    vmr_date = models.DateField(default=timezone.localdate, verbose_name="Date")
    vmr_complaint_id = models.CharField(
        max_length=30, unique=True, null=True, blank=True, verbose_name="Complaint ID"
    )
    vmr_vehicle = models.ForeignKey(
        VehiclemasterInfo,
        on_delete=models.PROTECT,
        related_name="vmr_records",
        verbose_name="Veh No",
    )
    vmr_vehicle_type = models.ForeignKey(
        VehicletypeInfo,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Veh Type",
    )
    vmr_complaint_category = models.CharField(
        max_length=50,
        choices=COMPLAINT_CATEGORY_CHOICES,
        verbose_name="Complaint Category",
    )
    vmr_complaint_description = models.TextField(
        verbose_name="Complaint Category Description"
    )
    vmr_complaint_classification = models.CharField(
        max_length=20,
        choices=CLASSIFICATION_CHOICES,
        verbose_name="Complaint Classification",
    )
    vmr_driver = models.ForeignKey(
        DrivermasterInfo,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="vmr_records",
        verbose_name="Driver Name",
    )
    vmr_driver_code = models.CharField(
        max_length=100, null=True, blank=True, verbose_name="Driver ID"
    )
    vmr_status = models.CharField(
        max_length=40,
        choices=FLOW_STATUS_CHOICES,
        default=FLOW_COMPLAINT_REGISTERED,
        db_index=True,
        verbose_name="Maintenance Flow Status",
    )
    vmr_created_by = models.CharField(max_length=150, null=True, blank=True)
    vmr_created_at = models.DateTimeField(auto_now_add=True)
    vmr_updated_by = models.CharField(max_length=150, null=True, blank=True)
    vmr_updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-vmr_date", "-id"]

    @property
    def has_receiving(self):
        return hasattr(self, "receiving")

    @property
    def has_completion(self):
        return hasattr(self, "completion")

    @property
    def current_stage(self):
        return self.vmr_status

    @property
    def flow_step_number(self):
        return self.FLOW_STATUS_ORDER.get(self.vmr_status, 1)

    @property
    def flow_status_meta(self):
        return self.FLOW_STATUS_META.get(self.vmr_status, self.FLOW_STATUS_STEPS[0])

    @property
    def is_approval_rejected(self):
        return self.has_receiving and self.receiving.repair_approval == "Rejected"

    def compute_flow_status(self, receiving=None, completion=None):
        if receiving is None:
            receiving = VehicleMaintenanceReceiving.objects.filter(maintenance=self).first()
        if completion is None:
            completion = VehicleMaintenanceCompletion.objects.filter(maintenance=self).first()

        if completion is not None:
            if (
                completion.maintenance_team_clearance == "Approved"
                and completion.operations_verification == "Approved"
                and completion.vehicle_available_for_operations == "Yes"
            ):
                return self.FLOW_CLOSED_AVAILABLE
            if completion.maintenance_team_clearance == "Approved":
                return self.FLOW_AWAITING_OPS_CLEARANCE
            return self.FLOW_REPAIR_COMPLETED

        if receiving is not None:
            if receiving.repair_status == "Completed":
                return self.FLOW_REPAIR_COMPLETED
            if receiving.repair_status == "In Progress":
                return self.FLOW_IN_PROGRESS
            if receiving.approval_required:
                if receiving.repair_approval == "Approved":
                    return self.FLOW_IN_PROGRESS
                return self.FLOW_APPROVAL_PENDING
            return self.FLOW_UNDER_INSPECTION

        return self.FLOW_COMPLAINT_REGISTERED

    def sync_flow_status(self, changed_by="", note="", force_log=False, receiving=None, completion=None):
        new_status = self.compute_flow_status(receiving=receiving, completion=completion)
        old_status = self.vmr_status
        changed = new_status != old_status
        if changed:
            self.vmr_status = new_status
            self.save(update_fields=["vmr_status", "vmr_updated_at"])
        if changed or force_log:
            VehicleMaintenanceStatusLog.objects.create(
                maintenance=self,
                status=new_status,
                note=note or self.FLOW_STATUS_META.get(new_status, {}).get("desc", ""),
                changed_by=changed_by or "",
            )
        return new_status

    def __str__(self):
        return self.vmr_complaint_id or f"VehicleMaintenance {self.pk}"


def vehicle_maintenance_photo_path(instance, filename):
    complaint_id = (instance.maintenance.vmr_complaint_id or f"vm_{instance.maintenance_id}").replace("/", "_")
    return f"VehicleMaintenancePhotos/{complaint_id}/{filename}"


class VehicleMaintenancePhoto(models.Model):
    maintenance = models.ForeignKey(
        VehicleMaintenance,
        on_delete=models.CASCADE,
        related_name="photos",
    )
    photo = models.FileField(upload_to=vehicle_maintenance_photo_path)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Photo for {self.maintenance}"


class VehicleMaintenanceReceiving(models.Model):
    REPAIR_APPROVAL_CHOICES = [
        ("Pending", "Pending"),
        ("Approved", "Approved"),
        ("Rejected", "Rejected"),
    ]

    REPAIR_STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("In Progress", "In Progress"),
        ("Completed", "Completed"),
    ]

    maintenance = models.OneToOneField(
        VehicleMaintenance,
        on_delete=models.CASCADE,
        related_name="receiving",
        verbose_name="Complaint ID",
    )
    workshop_name = models.CharField(max_length=200, verbose_name="Workshop Name")
    received_datetime = models.DateTimeField(verbose_name="Vehicle Received Date & Time")
    initial_inspection_remarks = models.TextField(
        null=True, blank=True, verbose_name="Initial Inspection Remarks"
    )
    root_cause = models.TextField(null=True, blank=True, verbose_name="Root Cause")
    repair_required = models.TextField(null=True, blank=True, verbose_name="Repair Required")
    spare_parts_required = models.TextField(
        null=True, blank=True, verbose_name="Spare Parts Required"
    )
    estimated_repair_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Estimated Repair Cost",
    )
    estimated_completion_date = models.DateField(
        null=True, blank=True, verbose_name="Estimated Completion Date"
    )
    approval_required = models.BooleanField(
        default=False,
        verbose_name="Cost Approval Required",
        help_text="Enable when repair cost needs approval before work starts.",
    )
    repair_approval = models.CharField(
        max_length=20,
        choices=REPAIR_APPROVAL_CHOICES,
        default="Pending",
        verbose_name="Repair Approval",
    )
    approval_by = models.CharField(
        max_length=150, null=True, blank=True, verbose_name="Approval By"
    )
    repair_status = models.CharField(
        max_length=20,
        choices=REPAIR_STATUS_CHOICES,
        default="Pending",
        verbose_name="Repair Status",
    )
    created_by = models.CharField(max_length=150, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Receiving - {self.maintenance.vmr_complaint_id or self.maintenance_id}"


def vehicle_maintenance_invoice_path(instance, filename):
    complaint_id = (instance.maintenance.vmr_complaint_id or f"vm_{instance.maintenance_id}").replace("/", "_")
    return f"VehicleMaintenanceInvoices/{complaint_id}/{filename}"


class VehicleMaintenanceCompletion(models.Model):
    TRIAL_RUN_CHOICES = [
        ("Pending", "Pending"),
        ("Completed", "Completed"),
    ]

    CLEARANCE_CHOICES = [
        ("Pending", "Pending"),
        ("Approved", "Approved"),
    ]

    YES_NO_CHOICES = [
        ("Yes", "Yes"),
        ("No", "No"),
    ]

    CONFIRMATION_CHOICES = [
        ("Pending", "Pending"),
        ("Confirmed", "Confirmed"),
    ]

    maintenance = models.OneToOneField(
        VehicleMaintenance,
        on_delete=models.CASCADE,
        related_name="completion",
        verbose_name="Complaint ID",
    )
    actual_completed_datetime = models.DateTimeField(
        verbose_name="Actual Repair Completed Date & Time"
    )
    final_repair_details = models.TextField(
        null=True, blank=True, verbose_name="Final Repair Details"
    )
    spare_parts_replaced = models.TextField(
        null=True, blank=True, verbose_name="Spare Parts Replaced"
    )
    final_repair_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Final Repair Cost",
    )
    workshop_invoice = models.FileField(
        upload_to=vehicle_maintenance_invoice_path,
        null=True,
        blank=True,
        verbose_name="Workshop Invoice",
    )
    vehicle_trial_run = models.CharField(
        max_length=20,
        choices=TRIAL_RUN_CHOICES,
        default="Pending",
        verbose_name="Vehicle Trial Run",
    )
    maintenance_team_clearance = models.CharField(
        max_length=20,
        choices=CLEARANCE_CHOICES,
        default="Pending",
        verbose_name="Maintenance Team Clearance",
    )
    operations_verification = models.CharField(
        max_length=20,
        choices=CLEARANCE_CHOICES,
        default="Pending",
        verbose_name="Operations Verification",
    )
    vehicle_release_datetime = models.DateTimeField(
        null=True, blank=True, verbose_name="Vehicle Release Date & Time"
    )
    vehicle_available_for_operations = models.CharField(
        max_length=10,
        choices=YES_NO_CHOICES,
        default="No",
        verbose_name="Vehicle Available for Operations",
    )
    driver_confirmation = models.CharField(
        max_length=20,
        choices=CONFIRMATION_CHOICES,
        default="Pending",
        verbose_name="Driver Confirmation",
    )
    remarks = models.TextField(null=True, blank=True, verbose_name="Remarks")
    created_by = models.CharField(max_length=150, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.CharField(max_length=150, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Completion - {self.maintenance.vmr_complaint_id or self.maintenance_id}"


class VehicleMaintenanceStatusLog(models.Model):
    maintenance = models.ForeignKey(
        VehicleMaintenance,
        on_delete=models.CASCADE,
        related_name="status_logs",
    )
    status = models.CharField(
        max_length=40,
        choices=VehicleMaintenance.FLOW_STATUS_CHOICES,
    )
    note = models.CharField(max_length=300, blank=True, default="")
    changed_by = models.CharField(max_length=150, blank=True, default="")
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        return f"{self.maintenance} → {self.status}"
