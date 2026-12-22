import json
from django.contrib.auth.decorators import login_required
from datetime import date, datetime
from django.contrib import messages
from django.utils import timezone
from django.shortcuts import redirect
from ..forms import WarehoseinaddForm
from ..models import Check_in_out,Dispatch_info,Warehouse_goods_info,Gatein_info,DamagereportInfo,Loadingbay_Info,LocationmasterInfo,UnitInfo,Location_info,StackingInfo,BayInfo
from .locationmaster_add_view import warehousevolme_area_calc
from django.shortcuts import render
from django.core.exceptions import ObjectDoesNotExist

# Add goods
@login_required(login_url='login_page')
def storage_list(request):
    first_name = request.session.get('first_name')
    ses_gatein_id_nam = request.session.get('ses_gatein_id_nam')
    wh_job_id = ses_gatein_id_nam

    if request.method == 'POST' and wh_job_id:
        branch_id = request.POST.get('selected_branch_id') or None
        unit_id = request.POST.get('selected_unit_id') or None
        bay_id = request.POST.get('selected_bay_id') or None
        stack_id = request.POST.get('selected_stack_id') or None
        update_kwargs = {}
        if branch_id:
            update_kwargs['wh_branch_id'] = branch_id
        if unit_id:
            update_kwargs['wh_unit_id'] = unit_id
        if bay_id:
            update_kwargs['wh_bay_id'] = bay_id
        if stack_id:
            update_kwargs['wh_stack_layer_id'] = stack_id
        if branch_id and unit_id and bay_id:
            lm = LocationmasterInfo.objects.filter(
                lm_wh_location_id=branch_id,
                lm_wh_unit_id=unit_id,
                lm_areaside_id=bay_id,
            ).first()
            if lm:
                update_kwargs['wh_available_area'] = lm.lm_available_area
                update_kwargs['wh_available_volume'] = lm.lm_available_volume
        if update_kwargs:
            selected_stock_ids = request.POST.getlist('selected_stock_ids')
            if selected_stock_ids:
                if branch_id and unit_id and bay_id and str(stack_id) != '2':
                    lm_check = LocationmasterInfo.objects.filter(
                        lm_wh_location_id=branch_id,
                        lm_wh_unit_id=unit_id,
                        lm_areaside_id=bay_id,
                    ).select_related('lm_areaside').first()
                    if lm_check:
                        moving_area = sum(
                            (g.wh_goods_area or 0)
                            for g in Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id, id__in=selected_stock_ids)
                            if str(g.wh_bay_id or '') != str(bay_id)
                        )
                        avail_area = lm_check.lm_available_area or 0
                        if moving_area > 0 and moving_area > avail_area:
                            messages.error(
                                request,
                                f'Cannot putaway into Bay {lm_check.lm_areaside}: required {moving_area:.2f} Sq.Ft exceeds available {avail_area:.2f} Sq.Ft.'
                            )
                            return redirect('storage_list')
                updated_count = Warehouse_goods_info.objects.filter(
                    wh_job_no=wh_job_id, id__in=selected_stock_ids
                ).update(**update_kwargs)
                warehousevolme_area_calc(request)
                messages.success(request, f'Putaway location updated for {updated_count} stock item(s).')
            else:
                messages.warning(request, 'Please select at least one stock item to assign putaway.')
        return redirect('storage_list')

    warehousein_form = WarehoseinaddForm()
    arrival_date = ''
    unloading_start_time = ''
    unloading_end_time = ''
    damage_status = 6
    # Gate In Status Check
    try:
        gatein_status = Gatein_info.objects.get(gatein_job_no=wh_job_id).gatein_status  # fetch gatein status
    except ObjectDoesNotExist:
        gatein_status = "No Status"
    # Loading Bay Status Check
    try:
        loadingbay_status = Loadingbay_Info.objects.get(
            lb_job_no=wh_job_id).lb_status  # fetch loadingbay status
    except ObjectDoesNotExist:
        loadingbay_status = "No Status"
    # Damage/Before Status Check
    try:
        damage_before_status = DamagereportInfo.objects.get(
            dam_wh_job_num=wh_job_id).dam_status  # fetch damage report status
    except ObjectDoesNotExist:
        damage_before_status = "No Status"
    # Damage/After Status Check
    try:
        goods_status = Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id).values_list('wh_goods_status',
                                                                                                flat=True)  # count records
        goods_status_list = list(goods_status)
        if goods_status_list != []:
            if goods_status_list[0] == 5:
                result = all(element == (goods_status_list[0]) for element in (goods_status_list))
            else:
                result = False
        else:
            result = False
        if (result):
            damage_after_status = "Completed"  # get goods status
        else:
            damage_after_status = "No Status"  # get goods status
    except ObjectDoesNotExist:
        damage_after_status = "No Status"
    # Warehousein Status Check
    try:
        warehousein_status = Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id).values_list(
            'wh_check_in_out', flat=True)  # count records
        warehousein_status_list = list(warehousein_status)
        if warehousein_status_list != []:
            if warehousein_status_list[0] == 9:
                result = all(element == (warehousein_status_list[0]) for element in (warehousein_status_list))
            else:
                result = False
        else:
            result = False
        if (result):
            warehousein_status = "Completed"  # get goods status
        else:
            warehousein_status = "No Status"  # get goods status
    except ObjectDoesNotExist:
        warehousein_status = "No Status"

    # calculate storage days
    stocks=list(Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id).values_list('wh_qr_rand_num',flat=True))
    for i in stocks:
        goods_status=Warehouse_goods_info.objects.get(wh_qr_rand_num=i).wh_check_in_out
        goods_status_id=Check_in_out.objects.get(check_in_out_name=goods_status).id
        if goods_status_id==1:
            check_in_date = datetime.date(Warehouse_goods_info.objects.get(wh_qr_rand_num=i).wh_checkin_time)
            current_date = date.today()
            date_diff = (current_date - check_in_date)  # Differnce between dates
            date_diff_days = date_diff.days
            Warehouse_goods_info.objects.filter(wh_qr_rand_num=i).update(wh_storage_time=date_diff_days)
        elif goods_status_id==2:
            check_in_date = datetime.date(Warehouse_goods_info.objects.get(wh_qr_rand_num=i).wh_checkin_time)
            check_out_date = datetime.date(Warehouse_goods_info.objects.get(wh_qr_rand_num=i).wh_checkout_time)
            date_diff = (check_out_date - check_in_date)  # Differnce between dates
            date_diff_days = date_diff.days
            Warehouse_goods_info.objects.filter(wh_qr_rand_num=i).update(wh_storage_time=date_diff_days)

    goods_list= Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id)
    for i in goods_list:
        try:
            arrival_date_obj = i.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_arrival_date_time
            arrival_date = arrival_date_obj.astimezone(timezone.get_current_timezone()).strftime('%Y-%m-%d %H:%M')
        except AttributeError:
            messages.error(request, 'Enter Arrival Date in Gate-In tab')
            return redirect(request.META['HTTP_REFERER'])
        try:
            unloading_start_time = i.wh_gate_injob_no_id.gatein_unloading_start_time.astimezone(timezone.get_current_timezone()).strftime('%Y-%m-%d %H:%M')
        except AttributeError:
            messages.error(request, 'Enter Unloading Start Date in Gate-In tab')
            return redirect(request.META['HTTP_REFERER'])
        try:
            unloading_end_time = i.wh_gate_injob_no_id.gatein_unloading_end_time.astimezone(timezone.get_current_timezone()).strftime('%Y-%m-%d %H:%M')
        except AttributeError:
            messages.error(request, 'Enter Unloading End Date in Gate-Out tab')
            return redirect(request.META['HTTP_REFERER'])
        job_id = Gatein_info.objects.get(gatein_job_no=wh_job_id).id

        try:
            damage_status = Warehouse_goods_info.objects.filter(wh_gate_injob_no_id=job_id).exclude(
                wh_damages_id=6).values_list('wh_damages_id', flat=True).first()

            # If no non-6 values are found, default to 6
            damage_status = damage_status if damage_status is not None else 6
        except ObjectDoesNotExist:
            damage_status = 6

    bays_data = []
    for lm in LocationmasterInfo.objects.select_related('lm_wh_location', 'lm_wh_unit', 'lm_areaside').all():
        pct_area = max(0, min(100, round((lm.lm_available_area / lm.lm_size) * 100))) if lm.lm_size and lm.lm_size > 0 else 0
        pct_vol = max(0, min(100, round((lm.lm_available_volume / lm.lm_total_volume) * 100))) if lm.lm_total_volume and lm.lm_total_volume > 0 else 0
        if lm.lm_available_area <= 0:
            bay_status = 'full'
        elif pct_area >= 70:
            bay_status = 'avail'
        else:
            bay_status = 'part'
        bays_data.append({
            'id': lm.id,
            'branch_id': lm.lm_wh_location_id,
            'branch_name': str(lm.lm_wh_location),
            'unit_id': lm.lm_wh_unit_id,
            'unit_name': str(lm.lm_wh_unit),
            'bay_id': lm.lm_areaside_id,
            'bay_name': str(lm.lm_areaside),
            'avail_area': round(lm.lm_available_area or 0, 2),
            'total_area': round(lm.lm_size or 0, 2),
            'avail_vol': round(lm.lm_available_volume or 0, 2),
            'total_vol': round(lm.lm_total_volume or 0, 2),
            'pct_area': pct_area,
            'pct_vol': pct_vol,
            'status': bay_status,
        })

    first_goods = goods_list.first()
    gatein_obj = Gatein_info.objects.filter(gatein_job_no=wh_job_id).first()
    user_branch = (request.session.get('branch') or '').strip()
    is_admin_or_super = request.user.is_superuser or (str(request.session.get('role') or '').strip().lower() == 'admin')
    branches_qs = Location_info.objects.all().order_by('loc_name')
    if user_branch and not is_admin_or_super:
        filtered_branches = branches_qs.filter(loc_name__icontains=user_branch)
        if filtered_branches.exists():
            branches_qs = filtered_branches

    selected_branch_id = (
        first_goods.wh_branch_id if first_goods and first_goods.wh_branch_id else (
            getattr(gatein_obj, 'gatein_branch_id', None)
            or (getattr(gatein_obj.gatein_truck_number_n, 'pregatein_branch_id', None) if gatein_obj and getattr(gatein_obj, 'gatein_truck_number_n', None) else '')
            if gatein_obj else ''
        )
    )
    if user_branch and not is_admin_or_super and branches_qs.count() == 1:
        selected_branch_id = branches_qs.first().id
    selected_unit_id = first_goods.wh_unit_id if first_goods and first_goods.wh_unit_id else ''
    if not selected_unit_id:
        ses_unit_id = request.session.get('ses_unit_id')
        if ses_unit_id:
            selected_unit_id = int(ses_unit_id)
        elif selected_branch_id:
            selected_unit_id = LocationmasterInfo.objects.filter(lm_wh_location_id=selected_branch_id).values_list('lm_wh_unit_id', flat=True).first() or ''
    selected_bay_id = first_goods.wh_bay_id if first_goods and first_goods.wh_bay_id else ''
    selected_stack_id = first_goods.wh_stack_layer_id if first_goods and first_goods.wh_stack_layer_id else ''

    context = {
        'first_name': first_name,
        'warehousein_form': warehousein_form,
        'wh_job_id': wh_job_id,
        'gatein_list': Gatein_info.objects.filter(gatein_job_no=wh_job_id),
        'damagereport_list': DamagereportInfo.objects.filter(dam_wh_job_num=wh_job_id),
        'loadingbay_list': Loadingbay_Info.objects.filter(lb_job_no=wh_job_id),
        'goods_list': goods_list,
        'dispatch_list': Dispatch_info.objects.all(),
        'gatein_status': gatein_status,
        'loadingbay_status': loadingbay_status,
        'damage_before_status': damage_before_status,
        'damage_after_status': damage_after_status,
        'warehousein_status': warehousein_status,
        'locationmaster_list': LocationmasterInfo.objects.all(),
        'branches': branches_qs,
        'units': UnitInfo.objects.all().order_by('unit_name'),
        'stack_layers': StackingInfo.objects.all(),
        'bays_json': json.dumps(bays_data),
        'selected_branch_id': selected_branch_id,
        'selected_unit_id': selected_unit_id,
        'selected_bay_id': selected_bay_id,
        'selected_stack_id': selected_stack_id,
        'arrival_date': arrival_date,
        'unloading_start_time': unloading_start_time,
        'unloading_end_time': unloading_end_time,
        'damage_status': damage_status,
        }
    return render(request, "asset_mgt_app/storage_add.html", context)
