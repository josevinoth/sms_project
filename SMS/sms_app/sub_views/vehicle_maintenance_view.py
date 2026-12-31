import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..sub_forms.vehicle_maintenance_form import (
    VehicleMaintenanceCompletionForm,
    VehicleMaintenanceForm,
    VehicleMaintenanceReceivingForm,
)
from ..sub_models.driver_master_mod import DrivermasterInfo
from ..sub_models.vehicle_maintenance_mod import (
    VehicleMaintenance,
    VehicleMaintenanceCompletion,
    VehicleMaintenancePhoto,
    VehicleMaintenanceReceiving,
)
from ..sub_models.vehiclemaster_mod import VehiclemasterInfo
from ..utils.page_catalog import get_user_page_crud_permissions
from .general_utils import get_financial_year


def _generate_complaint_id():
    fy_str = get_financial_year()
    prefix = f"VM/{fy_str}/"
    last_id = (
        VehicleMaintenance.objects.filter(vmr_complaint_id__startswith=prefix)
        .aggregate(Max("vmr_complaint_id"))
        .get("vmr_complaint_id__max")
    )
    if last_id:
        try:
            next_num = int(last_id.split("/")[-1]) + 1
        except (ValueError, IndexError):
            next_num = 1
    else:
        next_num = 1
    return f"{prefix}{next_num:04d}"


def _local_dt_input(dt=None):
    """Format a datetime (default: now) for HTML datetime-local input in local TZ."""
    if dt is None:
        dt = timezone.now()
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.strftime("%Y-%m-%dT%H:%M")


def _stepper_context(instance=None, active_form_step=1):
    if instance:
        flow_status = instance.vmr_status
        flow_step_num = instance.flow_step_number
        has_receiving = instance.has_receiving
        has_completion = instance.has_completion
        status_logs = instance.status_logs.all()[:20]
    else:
        flow_status = VehicleMaintenance.FLOW_COMPLAINT_REGISTERED
        flow_step_num = 1
        has_receiving = False
        has_completion = False
        status_logs = []

    return {
        "record": instance,
        "active_step": active_form_step,
        "flow_status": flow_status,
        "flow_step_num": flow_step_num,
        "flow_steps": VehicleMaintenance.FLOW_STATUS_STEPS,
        "has_receiving": has_receiving,
        "has_completion": has_completion,
        "status_logs": status_logs,
    }


def _next_action_for(record):
    """Return smart CTA metadata guiding the user straight to the next step."""
    st = record.vmr_status
    if st == VehicleMaintenance.FLOW_COMPLAINT_REGISTERED:
        return {
            "label": "Inspect",
            "icon": "fa-search",
            "btn_class": "btn-info",
            "url_name": "vehicle_maintenance_receiving",
        }
    if st == VehicleMaintenance.FLOW_UNDER_INSPECTION:
        return {
            "label": "Update Inspection",
            "icon": "fa-tools",
            "btn_class": "btn-primary",
            "url_name": "vehicle_maintenance_receiving",
        }
    if st == VehicleMaintenance.FLOW_APPROVAL_PENDING:
        if record.is_approval_rejected:
            return {
                "label": "Revise & Resubmit",
                "icon": "fa-redo",
                "btn_class": "btn-danger",
                "url_name": "vehicle_maintenance_receiving",
            }
        return {
            "label": "Awaiting Approval",
            "icon": "fa-hourglass-half",
            "btn_class": "btn-warning",
            "url_name": "vehicle_maintenance_receiving",
        }
    if st == VehicleMaintenance.FLOW_IN_PROGRESS:
        return {
            "label": "Update Repair",
            "icon": "fa-wrench",
            "btn_class": "btn-primary",
            "url_name": "vehicle_maintenance_receiving",
        }
    if st == VehicleMaintenance.FLOW_REPAIR_COMPLETED:
        return {
            "label": "Completion / Clear",
            "icon": "fa-clipboard-check",
            "btn_class": "btn-outline-primary",
            "url_name": "vehicle_maintenance_completion",
        }
    if st == VehicleMaintenance.FLOW_AWAITING_OPS_CLEARANCE:
        return {
            "label": "Ops Verify & Release",
            "icon": "fa-check-double",
            "btn_class": "btn-warning",
            "url_name": "vehicle_maintenance_completion",
        }
    return {
        "label": "View Closed",
        "icon": "fa-check-circle",
        "btn_class": "btn-success",
        "url_name": "vehicle_maintenance_completion",
    }


def _form_context(form, title, instance=None):
    ctx = _stepper_context(instance=instance, active_form_step=1)
    ctx.update(
        {
            "form": form,
            "page_title": title,
            "category_descriptions_json": json.dumps(
                VehicleMaintenance.COMPLAINT_CATEGORY_DESCRIPTIONS
            ),
            "existing_photos": instance.photos.all() if instance else [],
        }
    )
    return ctx


@login_required(login_url="login_page")
def vehicle_maintenance_list(request):
    category_filter = request.GET.get("category", "").strip()
    classification_filter = request.GET.get("classification", "").strip()
    from_date = request.GET.get("from_date", "").strip()
    to_date = request.GET.get("to_date", "").strip()
    status_filter = request.GET.get("status", "").strip()

    filtered_qs = VehicleMaintenance.objects.all()
    if category_filter:
        filtered_qs = filtered_qs.filter(vmr_complaint_category=category_filter)
    if classification_filter:
        filtered_qs = filtered_qs.filter(vmr_complaint_classification=classification_filter)
    if from_date:
        filtered_qs = filtered_qs.filter(vmr_date__gte=from_date)
    if to_date:
        filtered_qs = filtered_qs.filter(vmr_date__lte=to_date)

    raw_counts = dict(
        filtered_qs.values_list("vmr_status").annotate(total=Count("id"))
    )
    flow_summary = []
    for step in VehicleMaintenance.FLOW_STATUS_STEPS:
        flow_summary.append(
            {
                **step,
                "count": raw_counts.get(step["status"], 0),
            }
        )
    total_count = sum(item["count"] for item in flow_summary)

    records_qs = (
        filtered_qs.select_related(
            "vmr_vehicle",
            "vmr_vehicle_type",
            "vmr_driver",
            "receiving",
            "completion",
        )
        .prefetch_related("photos")
        .order_by("-vmr_date", "-id")
    )

    if not status_filter:
        legacy_stage = request.GET.get("stage", "").strip()
        if legacy_stage == "Requirement":
            status_filter = VehicleMaintenance.FLOW_COMPLAINT_REGISTERED
        elif legacy_stage == "Receiving":
            records_qs = records_qs.filter(receiving__isnull=False, completion__isnull=True)
        elif legacy_stage == "Completed":
            status_filter = VehicleMaintenance.FLOW_CLOSED_AVAILABLE

    if status_filter:
        records_qs = records_qs.filter(vmr_status=status_filter)

    records = list(records_qs)
    for r in records:
        r.next_action = _next_action_for(r)

    return render(
        request,
        "asset_mgt_app/vehicle_maintenance_list.html",
        {
            "records": records,
            "flow_summary": flow_summary,
            "total_count": total_count,
            "categories": [c[0] for c in VehicleMaintenance.COMPLAINT_CATEGORY_CHOICES],
            "classifications": [c[0] for c in VehicleMaintenance.CLASSIFICATION_CHOICES],
            "category_filter": category_filter,
            "classification_filter": classification_filter,
            "from_date": from_date,
            "to_date": to_date,
            "status_filter": status_filter,
        },
    )


@login_required(login_url="login_page")
def vehicle_maintenance_add(request):
    if request.method == "POST":
        form = VehicleMaintenanceForm(request.POST, request.FILES)
        if form.is_valid():
            user_name = request.user.get_full_name() or request.user.username
            obj = form.save(commit=False)
            obj.vmr_complaint_id = _generate_complaint_id()
            if not obj.vmr_vehicle_type and obj.vmr_vehicle:
                obj.vmr_vehicle_type = obj.vmr_vehicle.vm_vehicletype
            if not obj.vmr_driver_code and obj.vmr_driver:
                obj.vmr_driver_code = obj.vmr_driver.dm_id or ""
            obj.vmr_status = VehicleMaintenance.FLOW_COMPLAINT_REGISTERED
            obj.vmr_created_by = user_name
            obj.save()

            obj.sync_flow_status(
                changed_by=user_name,
                note="Complaint registered by Operations.",
                force_log=True,
            )

            for uploaded_file in request.FILES.getlist("photographs"):
                VehicleMaintenancePhoto.objects.create(
                    maintenance=obj, photo=uploaded_file
                )

            if request.POST.get("save_action") == "save_and_next":
                messages.success(
                    request,
                    f"Complaint {obj.vmr_complaint_id} registered. Proceed to Maintenance Receiving (Inspection).",
                )
                return redirect("vehicle_maintenance_receiving", id=obj.id)

            messages.success(
                request,
                f"Complaint {obj.vmr_complaint_id} registered ({obj.vmr_status}).",
            )
            return redirect("vehicle_maintenance_list")
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = VehicleMaintenanceForm()

    return render(
        request,
        "asset_mgt_app/vehicle_maintenance_form.html",
        _form_context(form, "Register Vehicle Maintenance Complaint"),
    )


@login_required(login_url="login_page")
def vehicle_maintenance_edit(request, id):
    record = get_object_or_404(VehicleMaintenance, id=id)

    if request.method == "POST":
        form = VehicleMaintenanceForm(request.POST, request.FILES, instance=record)
        if form.is_valid():
            user_name = request.user.get_full_name() or request.user.username
            obj = form.save(commit=False)
            if not obj.vmr_vehicle_type and obj.vmr_vehicle:
                obj.vmr_vehicle_type = obj.vmr_vehicle.vm_vehicletype
            if not obj.vmr_driver_code and obj.vmr_driver:
                obj.vmr_driver_code = obj.vmr_driver.dm_id or ""
            obj.vmr_updated_by = user_name
            obj.save()

            for uploaded_file in request.FILES.getlist("photographs"):
                VehicleMaintenancePhoto.objects.create(
                    maintenance=obj, photo=uploaded_file
                )

            if request.POST.get("save_action") == "save_and_next":
                messages.success(
                    request,
                    f"Complaint {obj.vmr_complaint_id} updated. Proceeding to Maintenance Receiving.",
                )
                return redirect("vehicle_maintenance_receiving", id=obj.id)

            messages.success(
                request,
                f"Complaint {obj.vmr_complaint_id} updated successfully.",
            )
            return redirect("vehicle_maintenance_list")
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = VehicleMaintenanceForm(instance=record)

    return render(
        request,
        "asset_mgt_app/vehicle_maintenance_form.html",
        _form_context(form, "Edit Vehicle Maintenance Complaint", instance=record),
    )


@login_required(login_url="login_page")
def vehicle_maintenance_receiving(request, id):
    record = get_object_or_404(
        VehicleMaintenance.objects.select_related(
            "vmr_vehicle", "vmr_vehicle_type", "vmr_driver"
        ),
        id=id,
    )
    receiving_obj = VehicleMaintenanceReceiving.objects.filter(maintenance=record).first()

    if request.method == "POST":
        form = VehicleMaintenanceReceivingForm(request.POST, instance=receiving_obj)
        if form.is_valid():
            user_name = request.user.get_full_name() or request.user.username
            save_action = request.POST.get("save_action", "save")
            obj = form.save(commit=False)
            obj.maintenance = record
            if not receiving_obj:
                obj.created_by = user_name
            obj.updated_by = user_name

            log_note = ""
            force_log = False

            if save_action == "send_for_approval":
                obj.approval_required = True
                obj.repair_approval = "Pending"
                obj.repair_status = "Pending"
                was_rejected = receiving_obj is not None and receiving_obj.repair_approval == "Rejected"
                est_label = f" (Est: {obj.estimated_repair_cost})" if obj.estimated_repair_cost is not None else ""
                log_note = (
                    f"Resubmitted for cost approval{est_label}."
                    if was_rejected
                    else f"Sent for cost approval{est_label}."
                )
                force_log = True
            elif save_action == "start_repair":
                if not obj.approval_required or obj.repair_approval == "Approved":
                    obj.repair_status = "In Progress"
                    log_note = "Repair work started."
                else:
                    obj.repair_status = "Pending"
                    messages.warning(
                        request,
                        "Cost approval is required before starting repairs. Please wait for approval on the Vehicle Maintenance Approval page, or uncheck 'Cost Approval Required'.",
                    )
            elif save_action in ("complete_repair", "save_and_next"):
                if save_action == "complete_repair":
                    if obj.approval_required and obj.repair_approval != "Approved":
                        obj.repair_status = "Pending"
                        messages.warning(
                            request,
                            "Cost approval is pending. Please wait for approval on the Vehicle Maintenance Approval page before completing repairs.",
                        )
                    else:
                        obj.repair_status = "Completed"
                        log_note = "Maintenance repair work marked completed."
            else:
                if (
                    obj.approval_required
                    and obj.repair_approval != "Approved"
                    and obj.repair_status in ("In Progress", "Completed")
                ):
                    obj.repair_status = "Pending"
                    messages.warning(
                        request,
                        "Cost approval is required before moving to In Progress or Completed. Please get approval on the Vehicle Maintenance Approval page first.",
                    )

            obj.save()

            old_status = record.vmr_status
            completion_obj = VehicleMaintenanceCompletion.objects.filter(
                maintenance=record
            ).first()
            new_status = record.sync_flow_status(
                changed_by=user_name,
                note=log_note,
                force_log=force_log,
                receiving=obj,
                completion=completion_obj,
            )

            if save_action in ("complete_repair", "save_and_next") and (
                not obj.approval_required or obj.repair_approval == "Approved"
            ):
                messages.success(
                    request,
                    f"{record.vmr_complaint_id} status: {new_status}. Proceed to Maintenance Completion.",
                )
                return redirect("vehicle_maintenance_completion", id=record.id)

            if save_action in ("send_for_approval", "start_repair"):
                messages.success(
                    request,
                    f"{record.vmr_complaint_id} updated — Status: {new_status}.",
                )
                return redirect("vehicle_maintenance_receiving", id=record.id)

            msg_suffix = (
                f" ({old_status} → {new_status})"
                if old_status != new_status
                else f" (Status: {new_status})"
            )
            messages.success(
                request,
                f"Maintenance Receiving saved for {record.vmr_complaint_id}{msg_suffix}.",
            )
            return redirect("vehicle_maintenance_list")
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        initial = {}
        if receiving_obj and receiving_obj.received_datetime:
            initial["received_datetime"] = _local_dt_input(receiving_obj.received_datetime)
        elif not receiving_obj:
            initial["received_datetime"] = _local_dt_input()
        form = VehicleMaintenanceReceivingForm(instance=receiving_obj, initial=initial)

    ctx = _stepper_context(instance=record, active_form_step=2)
    approval_perms = get_user_page_crud_permissions(
        request.user, "tms_vehicle_maintenance_approval"
    )
    ctx.update(
        {
            "form": form,
            "receiving": receiving_obj,
            "can_access_vm_approval": approval_perms.get("can_view", False),
            "page_title": "Maintenance Receiving & Repair Tracking",
        }
    )
    return render(request, "asset_mgt_app/vehicle_maintenance_receiving.html", ctx)


@login_required(login_url="login_page")
def vehicle_maintenance_completion(request, id):
    record = get_object_or_404(
        VehicleMaintenance.objects.select_related(
            "vmr_vehicle", "vmr_vehicle_type", "vmr_driver", "receiving"
        ),
        id=id,
    )
    if not record.has_receiving:
        messages.warning(
            request,
            "Please complete Maintenance Receiving (Inspection) before opening Maintenance Completion.",
        )
        return redirect("vehicle_maintenance_receiving", id=record.id)

    completion_obj = VehicleMaintenanceCompletion.objects.filter(maintenance=record).first()

    if request.method == "POST":
        form = VehicleMaintenanceCompletionForm(
            request.POST, request.FILES, instance=completion_obj
        )
        if form.is_valid():
            user_name = request.user.get_full_name() or request.user.username
            save_action = request.POST.get("save_action", "save")
            obj = form.save(commit=False)
            obj.maintenance = record
            if not completion_obj:
                obj.created_by = user_name
            obj.updated_by = user_name

            log_note = ""
            force_log = False

            if save_action == "clear_for_ops":
                obj.vehicle_trial_run = "Completed"
                obj.maintenance_team_clearance = "Approved"
                log_note = f"Maintenance clearance approved by {user_name}. Awaiting Operations clearance."
                force_log = True
            elif save_action == "verify_and_release":
                obj.vehicle_trial_run = "Completed"
                obj.maintenance_team_clearance = "Approved"
                obj.operations_verification = "Approved"
                obj.vehicle_available_for_operations = "Yes"
                if not obj.vehicle_release_datetime:
                    obj.vehicle_release_datetime = timezone.now()
                log_note = f"Operations verified and released vehicle for operations ({user_name})."
                force_log = True
            elif (
                obj.maintenance_team_clearance == "Approved"
                and obj.operations_verification == "Approved"
                and obj.vehicle_available_for_operations == "Yes"
                and not obj.vehicle_release_datetime
            ):
                obj.vehicle_release_datetime = timezone.now()

            obj.save()

            receiving_obj = record.receiving
            if receiving_obj.repair_status != "Completed":
                receiving_obj.repair_status = "Completed"
                receiving_obj.updated_by = user_name
                receiving_obj.save(
                    update_fields=["repair_status", "updated_by", "updated_at"]
                )

            old_status = record.vmr_status
            new_status = record.sync_flow_status(
                changed_by=user_name,
                note=log_note,
                force_log=force_log,
                receiving=receiving_obj,
                completion=obj,
            )

            if save_action == "clear_for_ops":
                messages.success(
                    request,
                    f"{record.vmr_complaint_id} cleared by Maintenance — Status: {new_status}.",
                )
                return redirect("vehicle_maintenance_completion", id=record.id)

            msg_suffix = (
                f" ({old_status} → {new_status})"
                if old_status != new_status
                else f" (Status: {new_status})"
            )
            messages.success(
                request,
                f"Maintenance Completion saved for {record.vmr_complaint_id}{msg_suffix}.",
            )
            return redirect("vehicle_maintenance_list")
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        initial = {}
        if completion_obj:
            if completion_obj.actual_completed_datetime:
                initial["actual_completed_datetime"] = _local_dt_input(
                    completion_obj.actual_completed_datetime
                )
            if completion_obj.vehicle_release_datetime:
                initial["vehicle_release_datetime"] = _local_dt_input(
                    completion_obj.vehicle_release_datetime
                )
        else:
            initial["actual_completed_datetime"] = _local_dt_input()
        form = VehicleMaintenanceCompletionForm(instance=completion_obj, initial=initial)

    ctx = _stepper_context(instance=record, active_form_step=3)
    ctx.update(
        {
            "form": form,
            "receiving": record.receiving,
            "completion": completion_obj,
            "page_title": "Maintenance Completion & Operations Release",
        }
    )
    return render(request, "asset_mgt_app/vehicle_maintenance_completion.html", ctx)


@login_required(login_url="login_page")
@require_POST
def vehicle_maintenance_delete(request, id):
    record = get_object_or_404(VehicleMaintenance, id=id)
    complaint_id = record.vmr_complaint_id
    record.delete()
    messages.success(request, f"Vehicle maintenance record {complaint_id} deleted.")
    return redirect("vehicle_maintenance_list")


@login_required(login_url="login_page")
@require_POST
def vehicle_maintenance_photo_delete(request, photo_id):
    photo = get_object_or_404(VehicleMaintenancePhoto, id=photo_id)
    maintenance_id = photo.maintenance_id
    photo.photo.delete(save=False)
    photo.delete()
    messages.success(request, "Photograph removed.")
    return redirect("vehicle_maintenance_edit", id=maintenance_id)


@login_required(login_url="login_page")
def fetch_vm_vehicle_info(request):
    vehicle_id = request.GET.get("vehicle_id")
    vehicle = (
        VehiclemasterInfo.objects.select_related("vm_vehicletype")
        .filter(id=vehicle_id)
        .first()
    )
    if not vehicle:
        return JsonResponse({}, status=404)
    return JsonResponse(
        {
            "vehicle_type_id": vehicle.vm_vehicletype_id or "",
            "vehicle_type_name": (
                vehicle.vm_vehicletype.vt_vehicletype
                if vehicle.vm_vehicletype
                else ""
            ),
        }
    )


@login_required(login_url="login_page")
def fetch_vm_driver_info(request):
    driver_id = request.GET.get("driver_id")
    driver = DrivermasterInfo.objects.filter(id=driver_id).first()
    if not driver:
        return JsonResponse({}, status=404)
    return JsonResponse(
        {
            "driver_id": driver.dm_id or "",
            "driver_name": driver.dm_name or "",
        }
    )


# ==================================================
# SEPARATE COST APPROVAL PAGE (RESTRICTED VIA USER CONTROL)
# ==================================================
@login_required(login_url="login_page")
def vehicle_maintenance_approval_list(request):
    if not get_user_page_crud_permissions(
        request.user, "tms_vehicle_maintenance_approval"
    ).get("can_view", False):
        messages.error(request, "You do not have access to the Vehicle Maintenance Approval page.")
        return redirect("vehicle_maintenance_list")

    tab = request.GET.get("tab", "pending").strip().lower()
    if tab not in ("pending", "rejected", "approved"):
        tab = "pending"

    base_qs = (
        VehicleMaintenance.objects.select_related(
            "vmr_vehicle",
            "vmr_vehicle_type",
            "vmr_driver",
            "receiving",
        )
        .prefetch_related("photos")
        .filter(receiving__isnull=False, receiving__approval_required=True)
    )

    pending_qs = base_qs.filter(
        vmr_status=VehicleMaintenance.FLOW_APPROVAL_PENDING,
        receiving__repair_approval="Pending",
    ).order_by("-vmr_date", "-id")
    rejected_qs = base_qs.filter(
        receiving__repair_approval="Rejected",
    ).order_by("-receiving__updated_at", "-id")
    approved_qs = base_qs.filter(
        receiving__repair_approval="Approved",
    ).order_by("-receiving__updated_at", "-id")

    if tab == "rejected":
        records = rejected_qs
    elif tab == "approved":
        records = approved_qs
    else:
        records = pending_qs

    return render(
        request,
        "asset_mgt_app/vehicle_maintenance_approval_list.html",
        {
            "records": records,
            "active_tab": tab,
            "pending_count": pending_qs.count(),
            "rejected_count": rejected_qs.count(),
            "approved_count": approved_qs.count(),
        },
    )


@login_required(login_url="login_page")
@require_POST
def vehicle_maintenance_approve(request, id):
    if not get_user_page_crud_permissions(
        request.user, "tms_vehicle_maintenance_approval"
    ).get("can_view", False):
        messages.error(request, "You are not authorised to approve vehicle maintenance costs.")
        return redirect("vehicle_maintenance_list")

    record = get_object_or_404(
        VehicleMaintenance.objects.select_related("receiving"),
        id=id,
    )
    receiving = getattr(record, "receiving", None)
    if not receiving or not receiving.approval_required:
        messages.warning(request, "This complaint does not require cost approval.")
        return redirect("vehicle_maintenance_approval_list")

    if record.vmr_status != VehicleMaintenance.FLOW_APPROVAL_PENDING:
        messages.warning(
            request,
            f"{record.vmr_complaint_id} is not pending cost approval (current status: {record.vmr_status}).",
        )
        return redirect("vehicle_maintenance_approval_list")

    user_name = request.user.get_full_name() or request.user.username
    remarks = request.POST.get("approval_remarks", "").strip()

    receiving.repair_approval = "Approved"
    receiving.approval_by = user_name
    if receiving.repair_status == "Pending":
        receiving.repair_status = "In Progress"
    receiving.updated_by = user_name
    receiving.save(
        update_fields=[
            "repair_approval",
            "approval_by",
            "repair_status",
            "updated_by",
            "updated_at",
        ]
    )

    note = f"Repair cost approved by {user_name}. Repair started."
    if remarks:
        note += f" Remarks: {remarks}"

    completion_obj = VehicleMaintenanceCompletion.objects.filter(maintenance=record).first()
    record.sync_flow_status(
        changed_by=user_name,
        note=note,
        force_log=True,
        receiving=receiving,
        completion=completion_obj,
    )
    messages.success(
        request,
        f"Approved {record.vmr_complaint_id} — moved to Repair In Progress.",
    )
    return redirect("vehicle_maintenance_approval_list")


@login_required(login_url="login_page")
@require_POST
def vehicle_maintenance_reject(request, id):
    if not get_user_page_crud_permissions(
        request.user, "tms_vehicle_maintenance_approval"
    ).get("can_view", False):
        messages.error(request, "You are not authorised to reject vehicle maintenance costs.")
        return redirect("vehicle_maintenance_list")

    record = get_object_or_404(
        VehicleMaintenance.objects.select_related("receiving"),
        id=id,
    )
    receiving = getattr(record, "receiving", None)
    if not receiving or not receiving.approval_required:
        messages.warning(request, "This complaint does not require cost approval.")
        return redirect("vehicle_maintenance_approval_list")

    if record.vmr_status != VehicleMaintenance.FLOW_APPROVAL_PENDING:
        messages.warning(
            request,
            f"{record.vmr_complaint_id} is not pending cost approval (current status: {record.vmr_status}).",
        )
        return redirect("vehicle_maintenance_approval_list")

    user_name = request.user.get_full_name() or request.user.username
    remarks = request.POST.get("approval_remarks", "").strip()

    receiving.repair_approval = "Rejected"
    receiving.approval_by = user_name
    receiving.repair_status = "Pending"
    receiving.updated_by = user_name
    receiving.save(
        update_fields=[
            "repair_approval",
            "approval_by",
            "repair_status",
            "updated_by",
            "updated_at",
        ]
    )

    note = f"Repair cost rejected by {user_name}."
    if remarks:
        note += f" Reason: {remarks}"

    completion_obj = VehicleMaintenanceCompletion.objects.filter(maintenance=record).first()
    record.sync_flow_status(
        changed_by=user_name,
        note=note,
        force_log=True,
        receiving=receiving,
        completion=completion_obj,
    )
    messages.warning(
        request,
        f"Rejected {record.vmr_complaint_id}. Returned to workshop team for revision.",
    )
    return redirect("vehicle_maintenance_approval_list")
