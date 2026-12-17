from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from ..forms import PrimeCustomerMasterForm, PrimeVendorMasterForm
from ..models import PrimeCustomerMaster, PrimeVendorMaster, CustomerInfo, Vendor_info, VehicletypeInfo


@login_required(login_url='login_page')
def prime_customer_master_list(request):
    """List all Prime Customer Master contracts with status, validity, and vehicle quota."""
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    today = timezone.localdate()

    customer_id = request.GET.get('customer', '')
    vehicletype_id = request.GET.get('vehicletype', '')
    status_filter = request.GET.get('status', '')

    qs = PrimeCustomerMaster.objects.select_related(
        'pcm_customer', 'pcm_department', 'pcm_vehicletype', 'pcm_updated_by'
    ).prefetch_related('customer_allotments').order_by('-id')

    if customer_id:
        qs = qs.filter(pcm_customer_id=customer_id)
    if vehicletype_id:
        qs = qs.filter(pcm_vehicletype_id=vehicletype_id)
    if status_filter == 'active':
        qs = qs.filter(pcm_is_active=True)
    elif status_filter == 'inactive':
        qs = qs.filter(pcm_is_active=False)
    elif status_filter == 'valid':
        qs = qs.filter(pcm_is_active=True, pcm_valid_from__lte=today, pcm_valid_to__gte=today)
    elif status_filter == 'expired':
        qs = qs.filter(pcm_valid_to__lt=today)

    return render(request, 'asset_mgt_app/prime_customer_master_list.html', {
        'first_name': first_name,
        'user_id': user_id,
        'customer_masters': qs,
        'customers': CustomerInfo.objects.filter(cu_business_sol__bvm_business__icontains='express').order_by('cu_name'),
        'vehicletypes': VehicletypeInfo.objects.all().order_by('vt_vehicletype'),
        'today': today,
    })


@login_required(login_url='login_page')
def prime_customer_master_add(request, pcm_id=0):
    """Create or update a Prime Customer Master contract."""
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')

    instance = get_object_or_404(PrimeCustomerMaster, pk=pcm_id) if pcm_id else None

    if request.method == 'POST':
        form = PrimeCustomerMasterForm(request.POST, instance=instance)
        if form.is_valid():
            obj = form.save(commit=False)
            if not instance:
                obj.pcm_created_by_id = user_id
            obj.pcm_updated_by_id = user_id
            obj.save()
            messages.success(request, 'Customer Master saved successfully.')
            return redirect('prime_customer_master_list')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = PrimeCustomerMasterForm(instance=instance)

    return render(request, 'asset_mgt_app/prime_customer_master_add.html', {
        'first_name': first_name,
        'user_id': user_id,
        'form': form,
        'instance': instance,
    })


@login_required(login_url='login_page')
def prime_customer_master_toggle(request, pcm_id):
    """Toggle Active/Inactive status for a Prime Customer Master."""
    if request.method == 'POST':
        obj = get_object_or_404(PrimeCustomerMaster, pk=pcm_id)
        obj.pcm_is_active = not obj.pcm_is_active
        obj.pcm_updated_by_id = request.session.get('ses_userID')
        obj.save(update_fields=['pcm_is_active', 'pcm_updated_by', 'pcm_updated_at'])
        state = 'Activated' if obj.pcm_is_active else 'Deactivated'
        messages.success(request, f'Customer Master {state}.')
    return redirect('prime_customer_master_list')


@login_required(login_url='login_page')
def prime_vendor_master_list(request):
    """List all Prime Vendor Master contracts with status, validity, and vehicle quota."""
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    today = timezone.localdate()

    vendor_id = request.GET.get('vendor', '')
    vehicletype_id = request.GET.get('vehicletype', '')
    status_filter = request.GET.get('status', '')

    qs = PrimeVendorMaster.objects.select_related(
        'pvm_vendor', 'pvm_vehicletype', 'pvm_updated_by'
    ).prefetch_related('vendor_allotments').order_by('-id')

    if vendor_id:
        qs = qs.filter(pvm_vendor_id=vendor_id)
    if vehicletype_id:
        qs = qs.filter(pvm_vehicletype_id=vehicletype_id)
    if status_filter == 'active':
        qs = qs.filter(pvm_is_active=True)
    elif status_filter == 'inactive':
        qs = qs.filter(pvm_is_active=False)
    elif status_filter == 'valid':
        qs = qs.filter(pvm_is_active=True, pvm_valid_from__lte=today, pvm_valid_to__gte=today)
    elif status_filter == 'expired':
        qs = qs.filter(pvm_valid_to__lt=today)

    return render(request, 'asset_mgt_app/prime_vendor_master_list.html', {
        'first_name': first_name,
        'user_id': user_id,
        'vendor_masters': qs,
        'vendors': Vendor_info.objects.all().order_by('vend_name'),
        'vehicletypes': VehicletypeInfo.objects.all().order_by('vt_vehicletype'),
        'today': today,
    })


@login_required(login_url='login_page')
def prime_vendor_master_add(request, pvm_id=0):
    """Create or update a Prime Vendor Master contract."""
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')

    instance = get_object_or_404(PrimeVendorMaster, pk=pvm_id) if pvm_id else None

    if request.method == 'POST':
        form = PrimeVendorMasterForm(request.POST, instance=instance)
        if form.is_valid():
            obj = form.save(commit=False)
            if not instance:
                obj.pvm_created_by_id = user_id
            obj.pvm_updated_by_id = user_id
            obj.save()
            messages.success(request, 'Vendor Master saved successfully.')
            return redirect('prime_vendor_master_list')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = PrimeVendorMasterForm(instance=instance)

    return render(request, 'asset_mgt_app/prime_vendor_master_add.html', {
        'first_name': first_name,
        'user_id': user_id,
        'form': form,
        'instance': instance,
    })


@login_required(login_url='login_page')
def prime_vendor_master_toggle(request, pvm_id):
    """Toggle Active/Inactive status for a Prime Vendor Master."""
    if request.method == 'POST':
        obj = get_object_or_404(PrimeVendorMaster, pk=pvm_id)
        obj.pvm_is_active = not obj.pvm_is_active
        obj.pvm_updated_by_id = request.session.get('ses_userID')
        obj.save(update_fields=['pvm_is_active', 'pvm_updated_by', 'pvm_updated_at'])
        state = 'Activated' if obj.pvm_is_active else 'Deactivated'
        messages.success(request, f'Vendor Master {state}.')
    return redirect('prime_vendor_master_list')


@login_required(login_url='login_page')
def prime_get_customer_master_details(request):
    """Return JSON contract details for a selected PrimeCustomerMaster."""
    pcm_id = request.GET.get('pcm_id')
    if not pcm_id:
        return JsonResponse({'success': False, 'message': 'Missing pcm_id'}, status=400)
    try:
        pcm = PrimeCustomerMaster.objects.select_related(
            'pcm_customer', 'pcm_department', 'pcm_vehicletype'
        ).get(pk=pcm_id)
    except PrimeCustomerMaster.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Customer Master not found'}, status=404)

    return JsonResponse({
        'success': True,
        'id': pcm.id,
        'customer_name': pcm.pcm_customer.cu_name if pcm.pcm_customer else '',
        'department_name': pcm.pcm_department.ct_customerdepartment if pcm.pcm_department else '',
        'vehicletype_id': pcm.pcm_vehicletype_id,
        'vehicletype_name': pcm.pcm_vehicletype.vt_vehicletype if pcm.pcm_vehicletype else '',
        'agreed_km': pcm.pcm_agreed_km,
        'agreed_rate': pcm.pcm_agreed_rate,
        'extra_km_rate': pcm.pcm_extra_km_rate,
        'agreed_hrs': pcm.pcm_agreed_hrs,
        'extra_hrs_rate': pcm.pcm_extra_hrs_rate,
        'no_of_vehicles': pcm.pcm_no_of_vehicles,
        'allotted_count': pcm.allotted_count,
        'remaining_vehicles': pcm.remaining_vehicles,
        'is_active': pcm.pcm_is_active,
        'valid_from': pcm.pcm_valid_from.strftime('%Y-%m-%d'),
        'valid_to': pcm.pcm_valid_to.strftime('%Y-%m-%d'),
        'is_valid_today': pcm.is_valid_today,
    })


@login_required(login_url='login_page')
def prime_get_vendor_master_details(request):
    """Return JSON contract details for a selected PrimeVendorMaster."""
    pvm_id = request.GET.get('pvm_id')
    if not pvm_id:
        return JsonResponse({'success': False, 'message': 'Missing pvm_id'}, status=400)
    try:
        pvm = PrimeVendorMaster.objects.select_related(
            'pvm_vendor', 'pvm_vehicletype'
        ).get(pk=pvm_id)
    except PrimeVendorMaster.DoesNotExist:
        return JsonResponse({'success': False, 'message': 'Vendor Master not found'}, status=404)

    return JsonResponse({
        'success': True,
        'id': pvm.id,
        'vendor_id': pvm.pvm_vendor_id,
        'vendor_name': pvm.pvm_vendor.vend_name if pvm.pvm_vendor else '',
        'vehicletype_id': pvm.pvm_vehicletype_id,
        'vehicletype_name': pvm.pvm_vehicletype.vt_vehicletype if pvm.pvm_vehicletype else '',
        'agreed_km': pvm.pvm_agreed_km,
        'agreed_rate': pvm.pvm_agreed_rate,
        'extra_km_rate': pvm.pvm_extra_km_rate,
        'agreed_hrs': pvm.pvm_agreed_hrs,
        'extra_hrs_rate': pvm.pvm_extra_hrs_rate,
        'no_of_vehicles': pvm.pvm_no_of_vehicles,
        'allotted_count': pvm.allotted_count,
        'remaining_vehicles': pvm.remaining_vehicles,
        'is_active': pvm.pvm_is_active,
        'valid_from': pvm.pvm_valid_from.strftime('%Y-%m-%d'),
        'valid_to': pvm.pvm_valid_to.strftime('%Y-%m-%d'),
        'is_valid_today': pvm.is_valid_today,
    })
