from datetime import datetime, date
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from ..models import DriverLogSheet, DrivermasterInfo, VehicletypeInfo, VehiclemasterInfo
from ..sub_forms.driver_log_sheet_form import DriverLogSheetForm


@login_required(login_url='login_page')
def driver_log_sheet_list(request):
    first_name = request.session.get('first_name')

    month_val = request.GET.get('month', '').strip()
    if not month_val:
        month_val = date.today().strftime('%Y-%m')

    try:
        dt = datetime.strptime(month_val, '%Y-%m')
        filter_year, filter_month = dt.year, dt.month
    except ValueError:
        today = date.today()
        filter_year, filter_month = today.year, today.month
        month_val = today.strftime('%Y-%m')

    # Pull all drivers from Driver Master with monthly log counts
    month_filter = Q(log_sheets__dl_date__year=filter_year, log_sheets__dl_date__month=filter_month)
    drivers = DrivermasterInfo.objects.select_related('dm_vehiclesource').annotate(
        present_count=Count('log_sheets', filter=month_filter & Q(log_sheets__dl_attendance='Present')),
        absent_count=Count('log_sheets', filter=month_filter & Q(log_sheets__dl_attendance='Absent')),
        halfday_count=Count('log_sheets', filter=month_filter & Q(log_sheets__dl_attendance='Halfday')),
        total_logs=Count('log_sheets', filter=month_filter),
    ).order_by('dm_name')

    return render(request, "asset_mgt_app/driver_log_sheet_list.html", {
        'drivers': drivers,
        'first_name': first_name,
        'month_val': month_val,
    })


@login_required(login_url='login_page')
def driver_log_sheet_add(request, driver_id=0, log_id=0):
    first_name = request.session.get('first_name')
    log_instance = None
    if log_id:
        log_instance = get_object_or_404(DriverLogSheet, pk=log_id)

    if request.method == "POST":
        post_driver_id = request.POST.get('dl_driver') or driver_id
        log_date_str = request.POST.get('dl_date')

        target_instance = log_instance
        if not target_instance and post_driver_id and log_date_str:
            target_instance = DriverLogSheet.objects.filter(
                dl_driver_id=post_driver_id,
                dl_date=log_date_str
            ).first()

        form = DriverLogSheetForm(request.POST, instance=target_instance)
        if form.is_valid():
            log_obj = form.save(commit=False)
            driver = log_obj.dl_driver
            log_obj.dl_driver_name = driver.dm_name
            log_obj.dl_driver_code = driver.dm_id or ''

            username = request.user.username if request.user.is_authenticated else ''
            if not log_obj.pk:
                log_obj.dl_created_by = username
            log_obj.dl_updated_by = username
            log_obj.save()

            messages.success(
                request,
                f"Driver log saved for {driver.dm_name} on {log_obj.dl_date.strftime('%d-%m-%Y')}."
            )

            if request.POST.get('submit_action') == 'save_and_list':
                return redirect('driver_log_sheet_list')

            month_param = log_obj.dl_date.strftime('%Y-%m')
            redirect_url = f"{reverse('driver_log_sheet_calendar', args=[driver.id])}?month={month_param}"
            return redirect(redirect_url)
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = DriverLogSheetForm(instance=log_instance)

    drivers = DrivermasterInfo.objects.all().order_by('dm_name')
    vehicle_types = VehicletypeInfo.objects.all().order_by('vt_vehicletype')
    vehicles = VehiclemasterInfo.objects.select_related('vm_vehicletype').all().order_by('vm_registrationnumber')

    selected_driver_id = ''
    selected_date_str = ''
    selected_month = date.today().strftime('%Y-%m')

    if log_instance:
        selected_driver_id = str(log_instance.dl_driver_id)
        selected_date_str = log_instance.dl_date.strftime('%Y-%m-%d')
        selected_month = log_instance.dl_date.strftime('%Y-%m')
    else:
        if driver_id:
            selected_driver_id = str(driver_id)
        elif request.GET.get('driver_id'):
            selected_driver_id = request.GET.get('driver_id')

        if request.GET.get('date'):
            selected_date_str = request.GET.get('date')
            try:
                parsed = datetime.strptime(selected_date_str, '%Y-%m-%d')
                selected_month = parsed.strftime('%Y-%m')
            except ValueError:
                pass
        elif request.GET.get('month'):
            selected_month = request.GET.get('month')

    selected_driver = None
    if selected_driver_id:
        selected_driver = DrivermasterInfo.objects.filter(pk=selected_driver_id).first()

    return render(request, "asset_mgt_app/driver_log_sheet_add.html", {
        'form': form,
        'first_name': first_name,
        'log_instance': log_instance,
        'drivers': drivers,
        'vehicle_types': vehicle_types,
        'vehicles': vehicles,
        'selected_driver': selected_driver,
        'selected_driver_id': selected_driver_id,
        'selected_date_str': selected_date_str,
        'selected_month': selected_month,
    })


@login_required(login_url='login_page')
def driver_log_sheet_delete(request, log_id):
    log_obj = get_object_or_404(DriverLogSheet, pk=log_id)
    log_obj.delete()
    messages.success(request, "Driver log entry deleted successfully.")
    return redirect('driver_log_sheet_list')


@login_required(login_url='login_page')
def get_driver_calendar_logs(request):
    driver_id = request.GET.get('driver_id')
    month_str = request.GET.get('month', '')  # Expecting YYYY-MM

    if not driver_id:
        return JsonResponse({'error': 'Driver ID is required'}, status=400)

    driver = get_object_or_404(DrivermasterInfo, pk=driver_id)

    try:
        if month_str:
            dt = datetime.strptime(month_str, '%Y-%m')
            year, month = dt.year, dt.month
        else:
            today = date.today()
            year, month = today.year, today.month
    except ValueError:
        today = date.today()
        year, month = today.year, today.month

    logs_qs = DriverLogSheet.objects.filter(
        dl_driver=driver,
        dl_date__year=year,
        dl_date__month=month,
    ).select_related('dl_veh_type', 'dl_veh_assigned')

    logs_map = {}
    for item in logs_qs:
        date_key = item.dl_date.strftime('%Y-%m-%d')
        logs_map[date_key] = {
            'id': item.id,
            'attendance': item.dl_attendance,
            'veh_type_id': item.dl_veh_type_id or '',
            'veh_type_name': item.dl_veh_type.vt_vehicletype if item.dl_veh_type else '',
            'veh_assigned_id': item.dl_veh_assigned_id or '',
            'veh_assigned_reg': item.dl_veh_assigned.vm_registrationnumber if item.dl_veh_assigned else '',
            'remarks': item.dl_remarks or '',
        }

    return JsonResponse({
        'driver': {
            'id': driver.id,
            'name': driver.dm_name,
            'driver_code': driver.dm_id or '',
            'mobile': driver.dm_drivernumber or '',
        },
        'year': year,
        'month': month,
        'logs': logs_map,
    })
