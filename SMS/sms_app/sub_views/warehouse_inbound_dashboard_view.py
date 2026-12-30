import os
import calendar as py_calendar
from collections import defaultdict
from datetime import datetime, date, timedelta, time

from django.db.models import Q, Count
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from ..sub_models.warehouse_goods_info_mod import Warehouse_goods_info
from ..sub_models.gatein_mod import Gatein_info
from ..sub_models.pregatein_truck_mod import Pregateintruckinfo
from ..sub_models.loadingbay_mod import Loadingbay_Info, Loadingbayimages_Info
from ..sub_models.damagereport_mod import DamagereportInfo
from ..sub_models.gate_meeting_mod import Gatemeetinginfo
from ..sub_models.location_info_mod import Location_info
from ..sub_models.user_ext_mod import User_extInfo


def get_color_code(percentage):
    """
    Matches CS & Ops Dashboard performance color scale:
    Mild Red: 0% - 50%
    Orange: 51% - 70%
    Yellow: 71% - 99%
    Green: 100%
    Blue: > 100%
    """
    if percentage <= 50:
        return 'red', '#f87171', 'Mild Red'
    elif percentage <= 70:
        return 'orange', '#f97316', 'Orange'
    elif percentage < 100:
        return 'yellow', '#facc15', 'Yellow'
    elif percentage == 100:
        return 'green', '#10b981', 'Green'
    else:
        return 'blue', '#3b82f6', 'Blue'


def _file_mtime_aware(file_field, tz):
    """Return aware datetime of uploaded file's modified time on disk, or None."""
    if not file_field:
        return None
    try:
        fpath = file_field.path
        if fpath and os.path.exists(fpath):
            return timezone.make_aware(datetime.fromtimestamp(os.path.getmtime(fpath)), tz)
    except Exception:
        pass
    return None


def _safe_pct(met, total):
    if not total or total <= 0:
        return 0.0
    return round((met / total) * 100.0, 1)


def _diff_minutes(start_dt, end_dt):
    if not start_dt or not end_dt:
        return None
    if timezone.is_aware(start_dt) and timezone.is_naive(end_dt):
        end_dt = timezone.make_aware(end_dt, start_dt.tzinfo)
    elif timezone.is_naive(start_dt) and timezone.is_aware(end_dt):
        start_dt = timezone.make_aware(start_dt, end_dt.tzinfo)
    return (end_dt - start_dt).total_seconds() / 60.0


# VehicletypeInfo IDs (exact DB primary keys — no substring keyword matching)
SMALL_VEHICLE_TYPE_IDS = {51, 52, 53, 54, 55, 56, 57, 58, 59, 60}  # Ace / 407 / Dost / 14FT (< 45 mins)
LARGE_VEHICLE_TYPE_IDS = {
    61, 62, 63, 64, 65, 66, 67, 68,  # 17FT / 20FT / 22FT / 24FT
    69, 70, 71, 72, 73, 74, 75, 76,  # 32FT SXL / MXL
    77, 78, 79, 80,                  # 20FT / 40FT Trailer
    81, 82, 83, 84, 85, 86, 87,      # Tauras / 32FT variants
}

# Packagetype_info IDs (exact DB primary keys)
SKID_PACKAGE_TYPE_IDS = {2, 6, 9}          # Plywood / Plastic / Wooden Pallet
CARTON_PACKAGE_TYPE_IDS = {1, 3, 4, 5, 7, 8, 10}  # Carton / Wooden / Plastic Box, Bale, Drum, Tyre, Metal Case


def _classify_dock_target(pkg_type_id, truck_type_id):
    """
    Incoming Dashboard Dock Out vs Dock-in thresholds using exact DB IDs:
      - Small Skid: 30 mins
      - Small Carton: 45 mins
      - Big Skid: 45 mins
      - Big Carton: 90 mins
    """
    is_small = (truck_type_id in SMALL_VEHICLE_TYPE_IDS)
    is_skid = (pkg_type_id in SKID_PACKAGE_TYPE_IDS)

    if is_skid and is_small:
        return 'Small Skid', 30
    if is_skid and not is_small:
        return 'Big Skid', 45
    if not is_skid and is_small:
        return 'Small Carton', 45
    return 'Big Carton', 90


def _classify_storage_target(truck_type_id):
    """
    Incoming Dashboard Storage thresholds using exact VehicletypeInfo IDs:
      - Ace / 407 (IDs 51-60): < 45 mins
      - 17FT / 20FT+ (IDs 61-87): < 90 mins
    """
    if truck_type_id in LARGE_VEHICLE_TYPE_IDS:
        return '17FT / 20FT', 90
    return 'Ace / 407', 45


def _get_default_branch_id(request):
    user_id = request.session.get('ses_userID')
    default_branch_id = 'all'
    try:
        bvm_maa_loc = Location_info.objects.filter(loc_name='BVM MAA').first()
        if bvm_maa_loc:
            default_branch_id = str(bvm_maa_loc.id)
    except Exception:
        pass
    if user_id:
        try:
            current_user_ext = User_extInfo.objects.get(user_id=user_id)
            if current_user_ext.emp_branch_id:
                default_branch_id = str(current_user_ext.emp_branch_id)
        except Exception:
            pass
    return default_branch_id


def warehouse_inbound_dashboard(request):
    """
    Renders the Warehouse Inbound (Incoming) Dashboard.
    Reference: CS & Ops Dashboard using dashboard.css & base_modern.html.
    """
    first_name = request.session.get('first_name', 'Admin')
    default_branch_id = _get_default_branch_id(request)
    branches = Location_info.objects.all().order_by('loc_name')

    today = timezone.localtime(timezone.now()).date()
    default_from_date = today.replace(day=1)
    default_to_date = today
    start_of_week = today - timedelta(days=today.weekday())
    end_of_week = start_of_week + timedelta(days=6)
    last_30_start = today - timedelta(days=30)

    context = {
        'first_name': first_name,
        'branches': branches,
        'default_branch_id': default_branch_id,
        'today_date': today.strftime('%Y-%m-%d'),
        'default_from_date': default_from_date.strftime('%Y-%m-%d'),
        'default_to_date': default_to_date.strftime('%Y-%m-%d'),
        'current_week_start': start_of_week.strftime('%Y-%m-%d'),
        'current_week_end': end_of_week.strftime('%Y-%m-%d'),
        'month_start_date': today.replace(day=1).strftime('%Y-%m-%d'),
        'last_30_start_date': last_30_start.strftime('%Y-%m-%d'),
    }
    return render(request, 'asset_mgt_app/warehouse_inbound_dashboard.html', context)


def get_warehouse_inbound_dashboard_data(request):
    """
    AJAX API returning Incoming (Inbound) Warehouse metrics:
    1. Pregate-in mail vs Pregate-in (<= 30 mins)
    2. Dock-in vs Gate-in (<= 30 mins)
    3. Dock out vs Dock-in (Small Skid 30m, Small Carton 45m, Big Skid 45m, Big Carton 90m)
    4. E-way bill (Valid e-way bill)
    5. Inward POD (<= 15 mins)
    6. Damage / Deviation / Ratification
    7. Storage (Ace/407 < 45 mins, 17FT/20FT < 90 mins)
    8. DSR Sent (via Gatemeetinginfo branch-level daily DSR status)
    """
    local_tz = timezone.get_current_timezone()
    now_local = timezone.localtime(timezone.now(), local_tz)
    today = now_local.date()

    branch_id = request.GET.get('branch_id', 'all')
    from_date_str = request.GET.get('from_date')
    to_date_str = request.GET.get('to_date')

    try:
        period_start = datetime.strptime(from_date_str, '%Y-%m-%d').date() if from_date_str else today
        period_end = datetime.strptime(to_date_str, '%Y-%m-%d').date() if to_date_str else today
    except Exception:
        period_start = today
        period_end = today

    try:
        cal_year = int(request.GET.get('cal_year') or period_end.year)
        cal_month = int(request.GET.get('cal_month') or period_end.month)
    except (TypeError, ValueError):
        cal_year, cal_month = period_end.year, period_end.month

    _, num_days = py_calendar.monthrange(cal_year, cal_month)
    cal_start = date(cal_year, cal_month, 1)
    cal_end = date(cal_year, cal_month, num_days)

    branch_code = None
    branch_name = 'All Branches'
    if branch_id and branch_id != 'all':
        b_loc = Location_info.objects.filter(id=branch_id).only('id', 'loc_name').first()
        if b_loc:
            branch_name = b_loc.loc_name
            branch_code = b_loc.loc_name.split()[-1] if b_loc.loc_name else None

    # Base Gatein QuerySet
    def filter_gatein_branch(qs):
        if branch_id and branch_id != 'all':
            q = Q(gatein_pre_id__gatein_pre_branch_id=branch_id) | Q(wh_job_no_id__wh_branch_id=branch_id)
            if branch_code:
                q |= Q(gatein_job_no__icontains=branch_code)
            qs = qs.filter(q).distinct()
        return qs

    gatein_period_qs = filter_gatein_branch(
        Gatein_info.objects.filter(
            gatein_created_at__date__gte=period_start,
            gatein_created_at__date__lte=period_end,
        ).select_related(
            'gatein_customer',
            'gatein_pre_id',
            'gatein_truck_number_n',
            'gatein_truck_number_n__pregatein_truck_type',
            'gatein_status',
        )
    )

    gatein_records = list(gatein_period_qs)
    gatein_ids = [g.id for g in gatein_records]
    job_nos = [g.gatein_job_no for g in gatein_records if g.gatein_job_no]

    # Map related LoadingBay, LoadingBayImages, Warehouse_goods, DamageReport
    lb_by_gatein = {}
    if gatein_ids:
        for lb in Loadingbay_Info.objects.filter(lb_job_no_id_id__in=gatein_ids):
            lb_by_gatein[lb.lb_job_no_id_id] = lb

    lb_img_by_job = {}
    if job_nos:
        for img in Loadingbayimages_Info.objects.filter(lbimg_job_no__in=job_nos):
            if img.lbimg_inward_pod:
                lb_img_by_job[img.lbimg_job_no] = img.lbimg_inward_pod

    wh_by_gatein = defaultdict(list)
    if gatein_ids:
        for wh in Warehouse_goods_info.objects.filter(
            wh_gate_injob_no_id_id__in=gatein_ids
        ).select_related('wh_goods_package_type', 'wh_damages', 'wh_Dam_rep_job_num_id', 'wh_bay'):
            wh_by_gatein[wh.wh_gate_injob_no_id_id].append(wh)

    damage_by_job = {}
    if job_nos:
        for dr in DamagereportInfo.objects.filter(dam_wh_job_num__in=job_nos).select_related(
            'dam_damage_type', 'dam_ratification_process'
        ):
            damage_by_job[dr.dam_wh_job_num] = dr

    # Evaluate metrics
    total_inbound = len(gatein_records)

    pregate_eval, pregate_met = 0, 0
    dockin_eval, dockin_met = 0, 0
    dockout_eval, dockout_met = 0, 0
    eway_eval, eway_met = 0, 0
    inward_pod_eval, inward_pod_met = 0, 0
    damage_total, deviation_total, ratified_total = 0, 0, 0
    storage_eval, storage_met = 0, 0

    dockout_breakdown = {
        'Small Skid': {'target': 30, 'total': 0, 'met': 0},
        'Small Carton': {'target': 45, 'total': 0, 'met': 0},
        'Big Skid': {'target': 45, 'total': 0, 'met': 0},
        'Big Carton': {'target': 90, 'total': 0, 'met': 0},
    }
    storage_breakdown = {
        'Ace / 407': {'target': 45, 'total': 0, 'met': 0},
        '17FT / 20FT': {'target': 90, 'total': 0, 'met': 0},
    }

    recent_rows = []
    for g in gatein_records:
        truck = g.gatein_truck_number_n
        lb = lb_by_gatein.get(g.id)
        wh_list = wh_by_gatein.get(g.id, [])
        wh_first = wh_list[0] if wh_list else None
        dr = damage_by_job.get(g.gatein_job_no) if g.gatein_job_no else None

        # 1. Pregate-in mail vs Pregate-in (<= 30 mins)
        pregate_status = 'pending'
        pregate_mins = None
        mail_dt = g.gatein_date_mail_received
        pregate_dt = truck.pregatein_created_at if truck else None
        if mail_dt and pregate_dt:
            pregate_mins = _diff_minutes(mail_dt, pregate_dt)
            if pregate_mins is not None and pregate_mins >= 0:
                pregate_eval += 1
                if pregate_mins <= 30:
                    pregate_met += 1
                    pregate_status = 'met'
                else:
                    pregate_status = 'breached'
        elif truck and truck.pregatein_mail_recd_date and pregate_dt:
            # Date-only fallback check
            pregate_eval += 1
            if timezone.localtime(pregate_dt, local_tz).date() == truck.pregatein_mail_recd_date:
                pregate_met += 1
                pregate_status = 'met'
            else:
                pregate_status = 'breached'

        # 2. Dock-in vs Gate-in (<= 30 mins)
        dockin_status = 'pending'
        dockin_mins = None
        gatein_dt = g.gatein_arrival_date or g.gatein_created_at
        dockin_dt = (truck.pregatein_dock_in_date_time if truck else None) or g.gatein_unloading_start_time
        if gatein_dt and dockin_dt:
            dockin_mins = _diff_minutes(gatein_dt, dockin_dt)
            if dockin_mins is not None and dockin_mins >= 0:
                dockin_eval += 1
                if dockin_mins <= 30:
                    dockin_met += 1
                    dockin_status = 'met'
                else:
                    dockin_status = 'breached'

        # Resolve exact VehicletypeInfo ID (no substring matching)
        truck_type_id = (
            (truck.pregatein_truck_type_id if truck else None)
            or g.gatein_billing_type_id
            or (wh_first.wh_truck_type_id if wh_first else None)
        )
        t_type_name = g.gatein_truck_type or (str(truck.pregatein_truck_type) if (truck and truck.pregatein_truck_type) else '')

        # 3. Dock out vs Dock-in (exact PackageType ID + VehicleType ID)
        pkg_type_id = wh_first.wh_goods_package_type_id if wh_first else None
        dock_cat, dock_target = _classify_dock_target(pkg_type_id, truck_type_id)
        dockout_status = 'pending'
        dockout_mins = None
        unload_start = g.gatein_unloading_start_time or (lb.lb_stock_unloading_start_time if lb else None) or dockin_dt
        dockout_dt = g.gatein_dock_out_date or (lb.lb_dock_out_time if lb else None) or g.gatein_unloading_end_time
        if unload_start and dockout_dt:
            dockout_mins = _diff_minutes(unload_start, dockout_dt)
            if dockout_mins is not None and dockout_mins >= 0:
                dockout_eval += 1
                dockout_breakdown[dock_cat]['total'] += 1
                if dockout_mins <= dock_target:
                    dockout_met += 1
                    dockout_breakdown[dock_cat]['met'] += 1
                    dockout_status = 'met'
                else:
                    dockout_status = 'breached'

        # 4. E-way bill (strictly from Gatein_info only — no Loadingbay fallback)
        eway_no = (g.gatein_eway_bill or '').strip()
        eway_validity = g.gatein_eway_validity
        eway_status = 'missing'
        eway_eval += 1
        if eway_no:
            if eway_validity:
                val_date = timezone.localtime(eway_validity, local_tz).date() if timezone.is_aware(eway_validity) else eway_validity.date()
                ref_date = timezone.localtime(g.gatein_created_at, local_tz).date() if g.gatein_created_at else today
                if val_date >= ref_date:
                    eway_met += 1
                    eway_status = 'valid'
                else:
                    eway_status = 'expired'
            else:
                eway_met += 1
                eway_status = 'valid'

        # 5. Inward POD (<= 15 mins from storage putaway: wh_checkin_time -> uploaded file mtime)
        pod_file = g.gatein_invoice_att or g.gatein_inbound_pod or lb_img_by_job.get(g.gatein_job_no)
        has_pod = bool(pod_file)
        pod_status = 'pending'
        pod_mins = None
        storage_dt = wh_first.wh_checkin_time if wh_first else None
        pod_uploaded_dt = _file_mtime_aware(pod_file, local_tz) if has_pod else None
        inward_pod_eval += 1
        if storage_dt and pod_uploaded_dt:
            pod_mins = _diff_minutes(storage_dt, pod_uploaded_dt)
            if pod_mins is not None and pod_mins >= 0:
                if pod_mins <= 15:
                    inward_pod_met += 1
                    pod_status = 'met'
                else:
                    pod_status = 'breached'
            else:
                pod_status = 'pending'
        elif has_pod:
            inward_pod_met += 1
            pod_status = 'met'
        else:
            pod_status = 'breached'

        # 6. Damage / Deviation / Ratification
        has_damage = False
        has_deviation = False
        has_ratification = False
        if dr:
            if dr.dam_damage_type_id and dr.dam_damage_type_id != 6:
                has_damage = True
            if (dr.dam_no_of_pcs_damaged or 0) > 0:
                has_damage = True
            if dr.dam_weights_deviation_id == 1 or dr.dam_dimension_deviation_id == 1 or dr.dam_no_of_units_deviation_id == 1:
                has_deviation = True
            if dr.dam_ratification_process_id == 1:
                has_ratification = True
        elif wh_first:
            if wh_first.wh_damage_check_id == 1 or (wh_first.wh_damages_id and wh_first.wh_damages_id != 6):
                has_damage = True
            if wh_first.wh_weights_deviation_id == 1 or wh_first.wh_dimension_deviation_id == 1 or wh_first.wh_no_of_units_deviation_id == 1:
                has_deviation = True

        if has_damage:
            damage_total += 1
        if has_deviation:
            deviation_total += 1
        if has_ratification:
            ratified_total += 1

        # 7. Storage Putaway (exact VehicletypeInfo ID: Ace/407 < 45 mins, 17FT/20FT < 90 mins)
        stor_cat, stor_target = _classify_storage_target(truck_type_id)
        storage_status = 'pending'
        storage_mins = None
        putaway_start = g.gatein_unloading_end_time or (lb.lb_stock_unloading_end_time if lb else None) or dockout_dt
        putaway_end = wh_first.wh_checkin_time if wh_first else None
        if putaway_start and putaway_end:
            storage_mins = _diff_minutes(putaway_start, putaway_end)
            if storage_mins is not None and storage_mins >= 0:
                storage_eval += 1
                storage_breakdown[stor_cat]['total'] += 1
                if storage_mins < stor_target:
                    storage_met += 1
                    storage_breakdown[stor_cat]['met'] += 1
                    storage_status = 'met'
                else:
                    storage_status = 'breached'
        elif wh_first and wh_first.wh_bay_id:
            # Stored in bay without exact end-unloading timestamp
            storage_eval += 1
            storage_breakdown[stor_cat]['total'] += 1
            storage_met += 1
            storage_breakdown[stor_cat]['met'] += 1
            storage_status = 'met'

        if len(recent_rows) < 25:
            recent_rows.append({
                'job_no': g.gatein_job_no or '-',
                'customer': g.gatein_customer.cu_name if g.gatein_customer else '-',
                'truck_no': g.gatein_truck_number or (truck.pregatein_truck_number if truck else '-'),
                'truck_type': t_type_name or '-',
                'pregate_mins': round(pregate_mins, 0) if (pregate_mins is not None and pregate_mins >= 0) else None,
                'pregate_status': pregate_status,
                'dockin_mins': round(dockin_mins, 0) if (dockin_mins is not None and dockin_mins >= 0) else None,
                'dockin_status': dockin_status,
                'dockout_mins': round(dockout_mins, 0) if (dockout_mins is not None and dockout_mins >= 0) else None,
                'dockout_target': dock_target,
                'dockout_cat': dock_cat,
                'dockout_status': dockout_status,
                'eway_status': eway_status,
                'pod_mins': round(pod_mins, 0) if (pod_mins is not None and pod_mins >= 0) else None,
                'pod_status': pod_status,
                'damage': has_damage,
                'deviation': has_deviation,
                'ratified': has_ratification,
                'storage_mins': round(storage_mins, 0) if (storage_mins is not None and storage_mins >= 0) else None,
                'storage_target': stor_target,
                'storage_cat': stor_cat,
                'storage_status': storage_status,
            })

    # 8. DSR Sent (branch-filtered via Gatemeetinginfo)
    total_period_days = max((period_end - period_start).days + 1, 1)
    dsr_sent_days = 0
    try:
        gm_qs = Gatemeetinginfo.objects.filter(
            gm_date__gte=period_start,
            gm_date__lte=period_end,
        )
        if branch_id and branch_id != 'all':
            gm_qs = gm_qs.filter(gm_branch_id=branch_id)
        dsr_sent_days = gm_qs.filter(gm_DSR_sent_to_all_customers_yesterday_id=1).count()
    except Exception:
        dsr_sent_days = 0

    dsr_days_met = min(dsr_sent_days, total_period_days)
    dsr_pct = _safe_pct(dsr_days_met, total_period_days)

    # Calculate percentages
    pregate_pct = _safe_pct(pregate_met, pregate_eval)
    dockin_pct = _safe_pct(dockin_met, dockin_eval)
    dockout_pct = _safe_pct(dockout_met, dockout_eval)
    eway_pct = _safe_pct(eway_met, eway_eval)
    inward_pod_pct = _safe_pct(inward_pod_met, inward_pod_eval)
    storage_pct = _safe_pct(storage_met, storage_eval)

    # Damage/Deviation clean rate (no unresolved damage/deviation)
    issues_count = damage_total + deviation_total
    damage_clean_count = max(total_inbound - issues_count, 0)
    damage_clean_pct = _safe_pct(damage_clean_count, total_inbound)

    # Consolidated Inbound score (weighted average of active metrics)
    active_pcts = []
    for pct, denom in [
        (pregate_pct, pregate_eval),
        (dockin_pct, dockin_eval),
        (dockout_pct, dockout_eval),
        (eway_pct, eway_eval),
        (inward_pod_pct, inward_pod_eval),
        (damage_clean_pct, total_inbound),
        (storage_pct, storage_eval),
        (dsr_pct, total_period_days if dsr_sent_days > 0 else 0),
    ]:
        if denom > 0:
            active_pcts.append(pct)
    overall_score_pct = round(sum(active_pcts) / len(active_pcts), 1) if active_pcts else 0.0

    # Calendar Data (Daily Inbound Score for cal_year / cal_month)
    cal_gateins = filter_gatein_branch(
        Gatein_info.objects.filter(
            gatein_created_at__date__gte=cal_start,
            gatein_created_at__date__lte=cal_end,
        ).only(
            'id', 'gatein_created_at', 'gatein_eway_bill', 'gatein_eway_validity',
            'gatein_inbound_pod', 'gatein_arrival_date', 'gatein_unloading_start_time',
            'gatein_dock_out_date', 'gatein_job_no'
        )
    )
    day_stats = defaultdict(lambda: {'total': 0, 'eway_ok': 0, 'pod_ok': 0})
    for g in cal_gateins:
        d_str = timezone.localtime(g.gatein_created_at, local_tz).strftime('%Y-%m-%d')
        day_stats[d_str]['total'] += 1
        if (g.gatein_eway_bill or '').strip():
            day_stats[d_str]['eway_ok'] += 1
        if g.gatein_inbound_pod:
            day_stats[d_str]['pod_ok'] += 1

    calendar_data = {}
    for d_str, st in day_stats.items():
        tot = st['total']
        if tot > 0:
            score = round(((st['eway_ok'] / tot) + (st['pod_ok'] / tot)) / 2.0 * 100.0, 1)
            code, hex_c, label = get_color_code(score)
            calendar_data[d_str] = {
                'score': score,
                'color': code,
                'hex': hex_c,
                'total': tot,
                'eway_ok': st['eway_ok'],
                'pod_ok': st['pod_ok'],
            }

    def gauge_payload(key, title, target_label, met, total, pct, icon):
        code, hex_c, label = get_color_code(pct)
        return {
            'key': key,
            'title': title,
            'target': target_label,
            'met': met,
            'total': total,
            'pct': pct,
            'color': code,
            'hex': hex_c,
            'label': label,
            'icon': icon,
        }

    gauges = [
        gauge_payload('pregate', 'Pregate-in Mail vs Pregate-in', 'Within 30 mins', pregate_met, pregate_eval, pregate_pct, 'fa-envelope-open-text'),
        gauge_payload('dockin', 'Dock-in vs Gate-in', 'Within 30 mins', dockin_met, dockin_eval, dockin_pct, 'fa-truck-moving'),
        gauge_payload('dockout', 'Dock-out vs Dock-in', '30/45/90 mins', dockout_met, dockout_eval, dockout_pct, 'fa-stopwatch'),
        gauge_payload('eway', 'E-Way Bill', 'Valid E-Way Bill', eway_met, eway_eval, eway_pct, 'fa-file-invoice'),
        gauge_payload('pod', 'Inward POD', '≤15m from Storage', inward_pod_met, inward_pod_eval, inward_pod_pct, 'fa-file-signature'),
        gauge_payload('damage', 'Damage / Dev / Ratification', f'{damage_total} Dmg · {deviation_total} Dev · {ratified_total} Ratif', damage_clean_count, total_inbound, damage_clean_pct, 'fa-shield-alt'),
        gauge_payload('storage', 'Storage Putaway', 'Ace<45m / 17-20FT<90m', storage_met, storage_eval, storage_pct, 'fa-warehouse'),
        gauge_payload('dsr', 'DSR Sent', 'Before 9:00 PM Daily', dsr_days_met, total_period_days, dsr_pct, 'fa-paper-plane'),
    ]

    overall_code, overall_hex, overall_label = get_color_code(overall_score_pct)

    return JsonResponse({
        'status': 'success',
        'branch_name': branch_name,
        'period': f"{period_start.strftime('%d %b %Y')} - {period_end.strftime('%d %b %Y')}",
        'kpis': {
            'total_inbound': total_inbound,
            'pregate_pct': pregate_pct,
            'dockin_pct': dockin_pct,
            'dockout_pct': dockout_pct,
            'eway_valid': eway_met,
            'eway_pct': eway_pct,
            'inward_pod_done': inward_pod_met,
            'inward_pod_pct': inward_pod_pct,
            'damage_count': damage_total,
            'deviation_count': deviation_total,
            'ratified_count': ratified_total,
            'storage_pct': storage_pct,
            'dsr_sent_days': dsr_sent_days,
            'dsr_pct': dsr_pct,
            'overall_score_pct': overall_score_pct,
            'overall_color': overall_code,
            'overall_hex': overall_hex,
            'overall_label': overall_label,
        },
        'gauges': gauges,
        'dockout_breakdown': dockout_breakdown,
        'storage_breakdown': storage_breakdown,
        'calendar_data': calendar_data,
        'cal_year': cal_year,
        'cal_month': cal_month,
        'recent_rows': recent_rows,
    })
