from django import forms
from ..sub_models.vehicle_maintenance_mod import (
    VehicleMaintenance,
    VehicleMaintenanceCompletion,
    VehicleMaintenanceReceiving,
)
from ..sub_models.vehiclemaster_mod import VehiclemasterInfo
from ..sub_models.vehicletype_mod import VehicletypeInfo
from ..sub_models.driver_master_mod import DrivermasterInfo


class VehicleMaintenanceForm(forms.ModelForm):
    class Meta:
        model = VehicleMaintenance
        fields = [
            "vmr_date",
            "vmr_vehicle",
            "vmr_vehicle_type",
            "vmr_complaint_category",
            "vmr_complaint_description",
            "vmr_complaint_classification",
            "vmr_driver",
            "vmr_driver_code",
        ]
        widgets = {
            "vmr_date": forms.DateInput(attrs={"type": "date"}),
            "vmr_complaint_description": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Describe the complaint or select a category to auto-fill...",
                }
            ),
            "vmr_driver_code": forms.TextInput(
                attrs={"placeholder": "Auto-filled from Driver Name or enter manually"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vmr_vehicle"].queryset = VehiclemasterInfo.objects.select_related(
            "vm_vehicletype"
        ).order_by("vm_registrationnumber")
        self.fields["vmr_vehicle"].empty_label = "-- Select Vehicle No --"
        self.fields["vmr_vehicle_type"].queryset = VehicletypeInfo.objects.all().order_by(
            "vt_vehicletype"
        )
        self.fields["vmr_vehicle_type"].empty_label = "-- Select Vehicle Type --"
        self.fields["vmr_vehicle_type"].required = False
        self.fields["vmr_driver"].queryset = DrivermasterInfo.objects.all().order_by(
            "dm_name"
        )
        self.fields["vmr_driver"].empty_label = "-- Select Driver --"
        self.fields["vmr_driver"].required = False
        self.fields["vmr_driver_code"].required = False
        self.fields["vmr_complaint_category"].choices = [
            ("", "-- Select Category --")
        ] + VehicleMaintenance.COMPLAINT_CATEGORY_CHOICES
        self.fields["vmr_complaint_classification"].choices = [
            ("", "-- Select Classification --")
        ] + VehicleMaintenance.CLASSIFICATION_CHOICES


class VehicleMaintenanceReceivingForm(forms.ModelForm):
    class Meta:
        model = VehicleMaintenanceReceiving
        fields = [
            "workshop_name",
            "received_datetime",
            "initial_inspection_remarks",
            "root_cause",
            "repair_required",
            "spare_parts_required",
            "estimated_repair_cost",
            "estimated_completion_date",
            "approval_required",
            "repair_status",
        ]
        widgets = {
            "workshop_name": forms.TextInput(
                attrs={"placeholder": "Garage / Service Centre name"}
            ),
            "received_datetime": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "initial_inspection_remarks": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Findings by maintenance team"}
            ),
            "root_cause": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Identified reason"}
            ),
            "repair_required": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Detailed repair description"}
            ),
            "spare_parts_required": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Parts and quantities"}
            ),
            "estimated_repair_cost": forms.NumberInput(
                attrs={"step": "0.01", "min": "0", "placeholder": "Expected amount"}
            ),
            "estimated_completion_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["received_datetime"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
        ]


class VehicleMaintenanceCompletionForm(forms.ModelForm):
    class Meta:
        model = VehicleMaintenanceCompletion
        fields = [
            "actual_completed_datetime",
            "final_repair_details",
            "spare_parts_replaced",
            "final_repair_cost",
            "workshop_invoice",
            "vehicle_trial_run",
            "maintenance_team_clearance",
            "operations_verification",
            "vehicle_release_datetime",
            "vehicle_available_for_operations",
            "driver_confirmation",
            "remarks",
        ]
        widgets = {
            "actual_completed_datetime": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "final_repair_details": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Work carried out"}
            ),
            "spare_parts_replaced": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Parts replaced"}
            ),
            "final_repair_cost": forms.NumberInput(
                attrs={"step": "0.01", "min": "0", "placeholder": "Actual expense"}
            ),
            "vehicle_release_datetime": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "remarks": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Final comments"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        dt_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]
        self.fields["actual_completed_datetime"].input_formats = dt_formats
        self.fields["vehicle_release_datetime"].input_formats = dt_formats
        self.fields["vehicle_release_datetime"].required = False
