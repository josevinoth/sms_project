import json
from datetime import datetime
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse

from ..forms import PrimeVehicleAllotmentForm
from ..models import (
    VehiclemasterInfo, PrimeEnquirynoteInfo, PrimeVehicleAllotmentInfo, VehicletypeInfo,
    PrimeEnquiryVehicle, PrimeCustomerMaster, PrimeVendorMaster
)
from ..sub_models.vendor_info_mod import Vendor_info
from .vehicle_allotment_view import get_va_auto_recipients, va_send_allotment_email
from .general_utils import generate_next_number, get_financial_year, get_branch_code, get_session_branch_id


def _generate_prime_job_number(request):
    """Auto-generate the next Prime Job Number like: 26-27_MAA_PJB_000001"""
    fy = get_financial_year()
    branch_id = get_session_branch_id(request)
    branch_code = get_branch_code(branch_id)
    prefix = f"{fy}_{branch_code}_PJB_"
    job_num = generate_next_number(PrimeVehicleAllotmentInfo, 'pva_prime_job_number', prefix, 6)
    return job_num


@login_required(login_url='login_page')
def prime_vehicle_allotment_add(request, pev_id=None, vehicle_allotment_id=0, cm_id=None):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    today = timezone.localdate()

    va = None
    pev = None
    enquiry = None
    enquiry_id = None
    customer_master = None

    # 1. Update existing allotment
    if vehicle_allotment_id != 0:
        va = get_object_or_404(PrimeVehicleAllotmentInfo, pk=vehicle_allotment_id)
        pev_id = va.pva_prime_enquiry_vehicle_id
        enquiry_id = va.pva_enquirynumber_id
        customer_master = va.pva_customer_master
        if pev_id:
            pev = get_object_or_404(PrimeEnquiryVehicle, pk=pev_id)
        if enquiry_id:
            enquiry = get_object_or_404(PrimeEnquirynoteInfo, id=enquiry_id)
    # 2. New allotment from Customer Master URL
    elif cm_id is not None:
        customer_master = get_object_or_404(PrimeCustomerMaster, pk=cm_id)
        if not customer_master.is_currently_valid(today):
            messages.error(request, "Cannot allot vehicle: Selected Customer Master is inactive or outside its validity dates.")
            return redirect('prime_customer_master_list')
        if customer_master.is_vehicle_limit_reached:
            messages.error(request, f"Cannot allot vehicle: All {customer_master.pcm_no_of_vehicles} vehicle(s) for this Customer Master are already allotted.")
            return redirect('prime_customer_master_list')
    # 3. Legacy Booking Note allotment
    elif pev_id is not None:
        pev = get_object_or_404(PrimeEnquiryVehicle, pk=pev_id)
        enquiry_id = pev.pev_enquirynumber_id
        enquiry = get_object_or_404(PrimeEnquirynoteInfo, id=enquiry_id)
        if pev.is_allotment_complete:
            messages.error(
                request,
                f"Cannot allot vehicle: All {pev.pev_quantity} requested vehicle(s) have already been allotted."
            )
            existing_va = pev.get_allotment
            if existing_va:
                return redirect('prime_vehicle_allotment_update', vehicle_allotment_id=existing_va.id)
            return redirect('prime_vehicle_allotment_list')

    active_customer_masters = PrimeCustomerMaster.active_valid_queryset(today).select_related(
        'pcm_customer', 'pcm_department', 'pcm_vehicletype'
    ).order_by('-id')
    active_vendor_masters = PrimeVendorMaster.active_valid_queryset(today).select_related(
        'pvm_vendor', 'pvm_vehicletype'
    ).order_by('-id')

    if request.method == "GET":
        if vehicle_allotment_id == 0:
            initial_data = {}
            if customer_master:
                initial_data = {
                    'pva_customer_master': customer_master.id,
                    'pva_vehicletype': customer_master.pcm_vehicletype_id,
                    'pva_sale': customer_master.pcm_agreed_rate,
                }
            elif pev:
                initial_data = {'pva_vehicletype': pev.pev_vehicletype_id}
            form = PrimeVehicleAllotmentForm(initial=initial_data)
            next_job_number = _generate_prime_job_number(request)
        else:
            form = PrimeVehicleAllotmentForm(instance=va)
            next_job_number = va.pva_prime_job_number or _generate_prime_job_number(request)

        # Include current linked master in dropdown even if later expired/inactive
        cm_qs = active_customer_masters
        if va and va.pva_customer_master_id:
            cm_qs = PrimeCustomerMaster.objects.filter(
                Q(id__in=active_customer_masters.values('id')) | Q(id=va.pva_customer_master_id)
            ).select_related('pcm_customer', 'pcm_department', 'pcm_vehicletype').order_by('-id')
        vm_qs = active_vendor_masters
        if va and va.pva_vendor_master_id:
            vm_qs = PrimeVendorMaster.objects.filter(
                Q(id__in=active_vendor_masters.values('id')) | Q(id=va.pva_vendor_master_id)
            ).select_related('pvm_vendor', 'pvm_vehicletype').order_by('-id')

        form.fields['pva_customer_master'].queryset = cm_qs
        form.fields['pva_vendor_master'].queryset = vm_qs

        if customer_master:
            allotment_list_qs = PrimeVehicleAllotmentInfo.objects.filter(pva_customer_master=customer_master)
        elif pev_id:
            allotment_list_qs = PrimeVehicleAllotmentInfo.objects.filter(pva_prime_enquiry_vehicle_id=pev_id)
        else:
            allotment_list_qs = PrimeVehicleAllotmentInfo.objects.filter(pva_customer_master__isnull=False).order_by('-id')[:15]

        context = {
            'first_name': first_name,
            'user_id': user_id,
            'vehicle_allotment_form': form,
            'va': va,
            'pev_id': pev_id,
            'enquiry_num_id': enquiry_id,
            'customer_master': customer_master,
            'active_customer_masters': cm_qs,
            'active_vendor_masters': vm_qs,
            'vehicle_allotment_list': allotment_list_qs,
            'vehicles_data': VehiclemasterInfo.objects.filter(Q(vm_status_id=1) | Q(vm_status__isnull=True)),
            'customer_name': (
                customer_master.pcm_customer.cu_name if customer_master and customer_master.pcm_customer
                else (enquiry.pen_customername.cu_name if enquiry and enquiry.pen_customername else "")
            ),
            'from_location': enquiry.pen_fromlocaion.place_name if enquiry and enquiry.pen_fromlocaion else "",
            'to_location': enquiry.pen_tolocation.place_name if enquiry and enquiry.pen_tolocation else "",
            'all_vehicletypes': VehicletypeInfo.objects.all(),
            'all_vendors': Vendor_info.objects.all(),
            'pev': pev,
            'enquiry': enquiry,
            'next_job_number': next_job_number,
        }
        return render(request, "asset_mgt_app/prime_vehicle_allotment_add.html", context)

    # POST SAVE (ADD + UPDATE)
    if request.method == "POST":
        if vehicle_allotment_id == 0:
            form = PrimeVehicleAllotmentForm(request.POST)
        else:
            form = PrimeVehicleAllotmentForm(request.POST, instance=va)

        if not form.is_valid():
            error_msgs = "; ".join([f"{field}: {', '.join(errors)}" for field, errors in form.errors.items()])
            messages.error(request, f"Invalid form data: {error_msgs}")
            return redirect(request.META.get('HTTP_REFERER', '/'))

        obj = form.save(commit=False)

        # Resolve Customer Master vs Legacy Enquiry
        selected_cm = obj.pva_customer_master or customer_master
        if selected_cm:
            is_new_or_changed_cm = (vehicle_allotment_id == 0) or (va and va.pva_customer_master_id != selected_cm.id)
            if is_new_or_changed_cm:
                if not selected_cm.is_currently_valid(today):
                    messages.error(request, "Selected Customer Master is inactive or outside its validity dates.")
                    return redirect(request.META.get('HTTP_REFERER', '/'))
                if selected_cm.is_vehicle_limit_reached:
                    messages.error(request, f"Cannot allot vehicle: Customer Master limit ({selected_cm.pcm_no_of_vehicles}) reached.")
                    return redirect(request.META.get('HTTP_REFERER', '/'))

            obj.pva_customer_master = selected_cm
            obj.pva_vehicletype_id = obj.pva_vehicletype_id or selected_cm.pcm_vehicletype_id
            obj.pva_vehicletype_placed_id = obj.pva_vehicletype_placed_id or obj.pva_vehicletype_id
            obj.pva_sale = selected_cm.pcm_agreed_rate
            obj.pva_customer_agreed_km = selected_cm.pcm_agreed_km
            obj.pva_customer_agreed_rate = selected_cm.pcm_agreed_rate
            obj.pva_customer_extra_km_rate = selected_cm.pcm_extra_km_rate
            obj.pva_customer_agreed_hrs = selected_cm.pcm_agreed_hrs
            obj.pva_customer_extra_hrs_rate = selected_cm.pcm_extra_hrs_rate
        elif enquiry_id and pev_id:
            obj.pva_enquirynumber_id = enquiry_id
            obj.pva_prime_enquiry_vehicle_id = pev_id
        else:
            messages.error(request, "Please select an active & valid Customer Master contract.")
            return redirect(request.META.get('HTTP_REFERER', '/'))

        if not obj.pva_vehicletype_placed_id and obj.pva_vehicletype_id:
            obj.pva_vehicletype_placed_id = obj.pva_vehicletype_id

        # Resolve Vendor Master if selected (allowed ONLY when Vehicle Source is Attached / id == 2)
        selected_vm = obj.pva_vendor_master
        if obj.pva_vehiclesource_id != 2:
            selected_vm = None
            obj.pva_vendor_master = None
            obj.pva_vendor = None
            obj.pva_vendor_agreed_km = None
            obj.pva_vendor_agreed_rate = None
            obj.pva_vendor_extra_km_rate = None
            obj.pva_vendor_agreed_hrs = None
            obj.pva_vendor_extra_hrs_rate = None
        if selected_vm:
            is_new_or_changed_vm = (vehicle_allotment_id == 0) or (va and va.pva_vendor_master_id != selected_vm.id)
            if is_new_or_changed_vm:
                if not selected_vm.is_currently_valid(today):
                    messages.error(request, "Selected Vendor Master is inactive or outside its validity dates.")
                    return redirect(request.META.get('HTTP_REFERER', '/'))
                if selected_vm.is_vehicle_limit_reached:
                    messages.error(request, f"Cannot allot vehicle: Vendor Master limit ({selected_vm.pvm_no_of_vehicles}) reached.")
                    return redirect(request.META.get('HTTP_REFERER', '/'))

            obj.pva_vendor_master = selected_vm
            obj.pva_vendor_id = selected_vm.pvm_vendor_id
            obj.pva_standardbuy = selected_vm.pvm_agreed_rate
            obj.pva_vendor_agreed_km = selected_vm.pvm_agreed_km
            obj.pva_vendor_agreed_rate = selected_vm.pvm_agreed_rate
            obj.pva_vendor_extra_km_rate = selected_vm.pvm_extra_km_rate
            obj.pva_vendor_agreed_hrs = selected_vm.pvm_agreed_hrs
            obj.pva_vendor_extra_hrs_rate = selected_vm.pvm_extra_hrs_rate

        # Ensure status is updated from POST if provided
        status_id = request.POST.get('pva_status')
        if status_id:
            obj.pva_status_id = status_id

        # Save Prime-specific fields
        obj.pva_prime_trip_no = (request.POST.get('pva_prime_trip_no') or request.POST.get('va_prime_trip_no') or '').strip() or None
        obj.pva_prime_from_date = request.POST.get('pva_prime_from_date') or request.POST.get('va_prime_from_date') or None
        obj.pva_prime_from_time = request.POST.get('pva_prime_from_time') or request.POST.get('va_prime_from_time') or None
        obj.pva_prime_from_km = request.POST.get('pva_prime_from_km') or request.POST.get('va_prime_from_km') or None

        # Auto-generate job number ONLY on new record
        if vehicle_allotment_id == 0:
            vehicle_source = obj.pva_vehiclesource_id
            if selected_cm:
                duplicate_qs = PrimeVehicleAllotmentInfo.objects.filter(pva_customer_master=selected_cm)
            else:
                duplicate_qs = PrimeVehicleAllotmentInfo.objects.filter(pva_prime_enquiry_vehicle_id=pev_id)

            if vehicle_source in [1, 2] and obj.pva_vehiclenumber:
                duplicate_qs = duplicate_qs.filter(pva_vehiclenumber=obj.pva_vehiclenumber)
            elif vehicle_source == 3 and obj.pva_vehiclenumber_mkt:
                duplicate_qs = duplicate_qs.filter(pva_vehiclenumber_mkt__iexact=obj.pva_vehiclenumber_mkt.strip())

            if duplicate_qs.exists():
                messages.error(request, "This vehicle number is already allotted for this contract/request.")
                return redirect(request.META.get('HTTP_REFERER', '/'))

            obj.pva_prime_job_number = _generate_prime_job_number(request)

        obj.save()

        # Email Trigger (only when linked to legacy enquiry or if customer email exists)
        submit_and_email = request.POST.get('submit_and_email')
        if submit_and_email and enquiry_id:
            try:
                enquiry_full = PrimeEnquirynoteInfo.objects.select_related(
                    'pen_customername', 'pen_customerdepartment', 'pen_fromlocaion', 'pen_tolocation'
                ).get(id=enquiry_id)
                customer_id = enquiry_full.pen_customername_id if enquiry_full.pen_customername else None
                department_id = enquiry_full.pen_customerdepartment_id if enquiry_full.pen_customerdepartment else None
                recipients = get_va_auto_recipients(customer_id, department_id)

                if recipients:
                    success, result = va_send_allotment_email(obj, enquiry_full, recipients)
                    if success:
                        obj.pva_email_sent = True
                        obj.save(update_fields=['pva_email_sent'])
                        messages.success(request, f"Vehicle Allotment Saved. Alert sent to: {', '.join(recipients)}")
                    else:
                        messages.success(request, "Vehicle Allotment Saved. Email failed to send.")
                else:
                    messages.warning(request, "Vehicle Allotment Saved. No email ID found for this customer.")
            except Exception:
                messages.success(request, "Vehicle Allotment Saved Successfully")
        else:
            messages.success(request, "Vehicle Allotment Saved Successfully")

        return redirect('prime_vehicle_allotment_update', vehicle_allotment_id=obj.id)


@login_required(login_url='login_page')
def prime_vehicle_allotment_list(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')

    enquiry_number = request.GET.get('enquiry_number', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    select_all = request.GET.get('select_all', '')

    # Fetch vehicle allotments linked to Prime Customer Masters or legacy Prime Enquiries
    vehicle_allotment_queryset = PrimeVehicleAllotmentInfo.objects.filter(
        Q(pva_customer_master__isnull=False) | Q(pva_enquirynumber__pen_enquirynumber__icontains='_ENP_')
    ).select_related(
        'pva_enquirynumber', 'pva_enquirynumber__pen_customername',
        'pva_customer_master', 'pva_customer_master__pcm_customer', 'pva_customer_master__pcm_department',
        'pva_vendor_master', 'pva_vendor_master__pvm_vendor',
        'pva_vehicletype', 'pva_vehicletype_placed', 'pva_vehiclesource', 'pva_vendor', 'pva_status',
        'pva_vehiclenumber', 'pva_updated_by'
    ).order_by('-id')

    # Apply search filters
    if enquiry_number:
        vehicle_allotment_queryset = vehicle_allotment_queryset.filter(
            Q(pva_enquirynumber__pen_enquirynumber__icontains=enquiry_number) |
            Q(pva_prime_job_number__icontains=enquiry_number) |
            Q(pva_customer_master__pcm_customer__cu_name__icontains=enquiry_number)
        )

    if date_from:
        vehicle_allotment_queryset = vehicle_allotment_queryset.filter(
            pva_created_at__date__gte=date_from
        )

    if date_to:
        vehicle_allotment_queryset = vehicle_allotment_queryset.filter(
            pva_created_at__date__lte=date_to
        )

    return render(request, "asset_mgt_app/prime_vehicle_allotment_list.html", {
        'first_name': first_name,
        'user_id': user_id,
        'vehicle_allotment_list': vehicle_allotment_queryset,
        'select_all': select_all,
        'vehicles_data': VehiclemasterInfo.objects.filter(Q(vm_status_id=1) | Q(vm_status__isnull=True)),
    })






@login_required(login_url='login_page')
def prime_vehicle_revert_replace(request):
    if request.method == 'POST':
        try:
            allotment_id = request.POST.get('allotment_id')
            va = PrimeVehicleAllotmentInfo.objects.get(id=allotment_id)
            
            if va.pva_replacement_reason:
                # Restore original values
                va.pva_vehiclenumber = va.pva_original_vehiclenumber
                va.pva_vehiclenumber_mkt = va.pva_original_vehiclenumber_mkt
                va.pva_drivername = va.pva_original_drivername
                va.pva_drivernumber = va.pva_original_drivernumber
                va.pva_driver_lic = va.pva_original_driver_lic
                va.pva_driver_lic_expiry = va.pva_original_driver_lic_expiry
                
                # Clear original backups
                va.pva_original_vehiclenumber = None
                va.pva_original_vehiclenumber_mkt = None
                va.pva_original_drivername = None
                va.pva_original_drivernumber = None
                va.pva_original_driver_lic = None
                va.pva_original_driver_lic_expiry = None
                
                # Clear replacement status
                va.pva_replacement_reason = None
                va.pva_replacement_date = None
                va.pva_status_id = 1 # Back to standard Allotted status
                va.pva_updated_by_id = request.session.get('ses_userID')
                va.save()
                return JsonResponse({'success': True})
            return JsonResponse({'success': False, 'message': 'Not a replaced vehicle'})
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})
    return JsonResponse({'success': False, 'message': 'Invalid request'})


@login_required(login_url='login_page')
def prime_vehicle_simplified_replace(request):
    if request.method == 'POST':
        try:
            allotment_id = request.POST.get('allotment_id')
            replace_type = request.POST.get('replace_type') # 'vehicle' or 'driver'
            reason = request.POST.get('reason')
            
            va = PrimeVehicleAllotmentInfo.objects.get(id=allotment_id)
            
            # Backup original fields if this is the first replacement
            if not va.pva_replacement_reason:
                va.pva_original_vehiclenumber = va.pva_vehiclenumber
                va.pva_original_vehiclenumber_mkt = va.pva_vehiclenumber_mkt
                va.pva_original_drivername = va.pva_drivername
                va.pva_original_drivernumber = va.pva_drivernumber
                va.pva_original_driver_lic = va.pva_driver_lic
                va.pva_original_driver_lic_expiry = va.pva_driver_lic_expiry

            if replace_type == 'vehicle':
                if va.pva_replacement_reason and 'Driver:' in va.pva_replacement_reason:
                    va.pva_status_id = 5 # Both Replaced
                    va.pva_replacement_reason = 'Both: ' + va.pva_replacement_reason.replace('Driver:', '').strip() + ' & ' + reason
                else:
                    va.pva_status_id = 4 # Vehicle Replaced
                    va.pva_replacement_reason = 'Vehicle: ' + reason
                
                new_vehicle = request.POST.get('new_vehicle_number')
                if new_vehicle:
                    va.pva_vehiclenumber_mkt = new_vehicle
                    va.pva_vehiclenumber = None  # Clear own vehicle ID to prevent conflicts
                    
            elif replace_type == 'driver':
                if va.pva_replacement_reason and 'Vehicle:' in va.pva_replacement_reason:
                    va.pva_status_id = 5 # Both Replaced
                    va.pva_replacement_reason = 'Both: ' + va.pva_replacement_reason.replace('Vehicle:', '').strip() + ' & ' + reason
                else:
                    va.pva_status_id = 3 # Driver Replaced
                    va.pva_replacement_reason = 'Driver: ' + reason
                    
                new_driver = request.POST.get('new_driver_name')
                new_driver_num = request.POST.get('new_driver_number')
                new_driver_lic = request.POST.get('new_driver_lic')
                new_driver_lic_expiry = request.POST.get('new_driver_lic_expiry')
                
                if new_driver:
                    va.pva_drivername = new_driver
                if new_driver_num:
                    va.pva_drivernumber = new_driver_num
                if new_driver_lic:
                    va.pva_driver_lic = new_driver_lic
                if new_driver_lic_expiry:
                    va.pva_driver_lic_expiry = new_driver_lic_expiry
            
            elif replace_type == 'both':
                va.pva_status_id = 5 # Both Replaced
                va.pva_replacement_reason = 'Both: ' + reason
                new_vehicle = request.POST.get('new_vehicle_number')
                if new_vehicle:
                    va.pva_vehiclenumber_mkt = new_vehicle
                    va.pva_vehiclenumber = None
                
                new_driver = request.POST.get('new_driver_name')
                new_driver_num = request.POST.get('new_driver_number')
                new_driver_lic = request.POST.get('new_driver_lic')
                new_driver_lic_expiry = request.POST.get('new_driver_lic_expiry')
                
                if new_driver:
                    va.pva_drivername = new_driver
                if new_driver_num:
                    va.pva_drivernumber = new_driver_num
                if new_driver_lic:
                    va.pva_driver_lic = new_driver_lic
                if new_driver_lic_expiry:
                    va.pva_driver_lic_expiry = new_driver_lic_expiry
            
            va.pva_replacement_date = timezone.now()
            va.pva_updated_by_id = request.session.get('ses_userID')
            va.save()
            return JsonResponse({'success': True})
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})
    return JsonResponse({'success': False, 'message': 'Invalid request'})
