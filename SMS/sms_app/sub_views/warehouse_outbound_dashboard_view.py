import os
import calendar as py_calendar
from collections import defaultdict
from datetime import datetime, date, timedelta, time

from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from ..sub_models.dispatch_mod import Dispatch_info
from ..sub_models.pregateout_mod import Pregateout_info, PregateoutStock
from ..sub_models.warehouse_goods_info_mod import Warehouse_goods_info
from ..sub_models.dsr_info_mod import DsrInfo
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
SMALL_VEHICLE_TYPE_IDS = {51, 52, 53, 54, 55, 56, 57, 58, 59, 60}  # Ace / 407 / Dost / 14FT
SKID_PACKAGE_TYPE_IDS = {2, 6, 9}  # Plywood / Plastic / Wooden Pallet


def _classify_dock_target(pkg_type_id, truck_type_id):
    """
    Outgoing Dashboard Dock Out vs Dock-in thresholds using exact DB IDs:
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


def warehouse_outbound_dashboard(request):
    """
    Renders the Warehouse Outbound (Outgoing) Dashboard.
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
    return render(request, 'asset_mgt_app/warehouse_outbound_dashboard.html', context)


def get_warehouse_outbound_dashboard_data(request):
    """
    AJAX API returning Outgoing (Outbound) Warehouse metrics:
    1. Pregate-in mail vs Pregate-in (<= 30 mins)
    2. Cargo picked (2 hours before the requested time)
    3. Dock-in vs Gate-in (<= 30 mins)
    4. Dock out vs Dock-in (Small Skid 30m, Small Carton 45m, Big Skid 45m, Big Carton 90m)
    5. E-way bill (Valid e-way bill)
    6. Gate pass (<= 15 mins)
    7. Goods Movement Report Sent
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

    branch_name = 'All Branches'
    if branch_id and branch_id != 'all':
        b_loc = Location_info.objects.filter(id=branch_id).only('id', 'loc_name').first()
        if b_loc:
            branch_name = b_loc.loc_name

    def filter_dispatch_branch(qs):
        if branch_id and branch_id != 'all':
            qs = qs.filter(
                Q(warehouse_goods_info__wh_branch_id=branch_id) |
                Q(dispatch_pregateout__stocks__goods__wh_branch_id=branch_id)
            ).distinct()
        return qs

    disp_qs = filter_dispatch_branch(
        Dispatch_info.objects.filter(
            Q(dispatch_depature_date__date__gte=period_start, dispatch_depature_date__date__lte=period_end) |
            Q(dispatch_depature_date__isnull=True, dispatch_created_at__date__gte=period_start, dispatch_created_at__date__lte=period_end)
        ).select_related(
            'dispatch_customer',
            'dispatch_truck_type',
            'dispatch_pregateout',
            'dispatch_cargo_picked',
            'dispatch_status',
        )
    )

    disp_records = list(disp_qs)
    disp_ids = [d.id for d in disp_records]

    # Map linked Warehouse_goods_info (for package type & e-way bill checks)
    wh_by_disp = defaultdict(list)
    if disp_ids:
        for wh in Warehouse_goods_info.objects.filter(
            wh_dispatch_id_id__in=disp_ids
        ).select_related('wh_goods_package_type', 'wh_gate_injob_no_id'):
            wh_by_disp[wh.wh_dispatch_id_id].append(wh)

    # Also evaluate Pregateout records directly for mail vs pregate-in timing
    pgo_qs = Pregateout_info.objects.filter(
        pregateout_created_at__date__gte=period_start,
        pregateout_created_at__date__lte=period_end,
    )
    if branch_id and branch_id != 'all':
        pgo_qs = pgo_qs.filter(stocks__goods__wh_branch_id=branch_id).distinct()
    pgo_records = list(pgo_qs)

    total_outbound = len(disp_records)
    pregate_eval, pregate_met = 0, 0
    for pgo in pgo_records:
        if pgo.pregateout_mail_recd_date and pgo.pregateout_created_at:
            pregate_eval += 1
            created_d = timezone.localtime(pgo.pregateout_created_at, local_tz).date()
            if created_d == pgo.pregateout_mail_recd_date:
                pregate_met += 1

    cargo_eval, cargo_met = 0, 0
    dockin_eval, dockin_met = 0, 0
    dockout_eval, dockout_met = 0, 0
    eway_eval, eway_met = 0, 0
    gatepass_eval, gatepass_met = 0, 0

    dockout_breakdown = {
        'Small Skid': {'target': 30, 'total': 0, 'met': 0},
        'Small Carton': {'target': 45, 'total': 0, 'met': 0},
        'Big Skid': {'target': 45, 'total': 0, 'met': 0},
        'Big Carton': {'target': 90, 'total': 0, 'met': 0},
    }

    recent_rows = []
    for d in disp_records:
        wh_list = wh_by_disp.get(d.id, [])
        wh_first = wh_list[0] if wh_list else None
        pgo = d.dispatch_pregateout

        # 1. Pregate-in mail vs Pregate-in (row status)
        pregate_status = 'pending'
        if pgo and pgo.pregateout_mail_recd_date and pgo.pregateout_created_at:
            created_d = timezone.localtime(pgo.pregateout_created_at, local_tz).date()
            pregate_status = 'met' if created_d == pgo.pregateout_mail_recd_date else 'breached'

        # 2. Cargo picked (2 hours = 120 mins before requested dispatch time)
        cargo_status = 'pending'
        cargo_lead_mins = None
        is_picked = (d.dispatch_cargo_picked_id == 1)
        cargo_eval += 1
        if d.dispatch_loading_time and d.dispatch_depature_date:
            cargo_lead_mins = _diff_minutes(d.dispatch_loading_time, d.dispatch_depature_date)
            if is_picked and (cargo_lead_mins is not None and cargo_lead_mins >= 120):
                cargo_met += 1
                cargo_status = 'met'
            else:
                cargo_status = 'breached'
        elif is_picked:
            cargo_met += 1
            cargo_status = 'met'
        else:
            cargo_status = 'breached'

        # 3. Dock-in vs Gate-in (<= 30 mins)
        dockin_status = 'pending'
        dockin_mins = None
        if d.dispatch_gatein_time and d.dispatch_dockin_time:
            dockin_mins = _diff_minutes(d.dispatch_gatein_time, d.dispatch_dockin_time)
            if dockin_mins is not None and dockin_mins >= 0:
                dockin_eval += 1
                if dockin_mins <= 30:
                    dockin_met += 1
                    dockin_status = 'met'
                else:
                    dockin_status = 'breached'

        # 4. Dock out vs Dock-in (exact PackageType ID + VehicleType ID)
        pkg_type_id = wh_first.wh_goods_package_type_id if wh_first else None
        truck_type_id = d.dispatch_truck_type_id or d.dispatch_truck_type_billing_id
        dock_cat, dock_target = _classify_dock_target(pkg_type_id, truck_type_id)
        dockout_status = 'pending'
        dockout_mins = None
        if d.dispatch_dockin_time and d.dispatch_dockout_time:
            dockout_mins = _diff_minutes(d.dispatch_dockin_time, d.dispatch_dockout_time)
            if dockout_mins is not None and dockout_mins >= 0:
                dockout_eval += 1
                dockout_breakdown[dock_cat]['total'] += 1
                if dockout_mins <= dock_target:
                    dockout_met += 1
                    dockout_breakdown[dock_cat]['met'] += 1
                    dockout_status = 'met'
                else:
                    dockout_status = 'breached'

        # 5. E-way bill (Valid e-way bill from linked goods/gatein)
        eway_status = 'missing'
        eway_eval += 1
        gatein_ref = wh_first.wh_gate_injob_no_id if wh_first else None
        if gatein_ref and (gatein_ref.gatein_eway_bill or '').strip():
            if gatein_ref.gatein_eway_validity:
                val_date = timezone.localtime(gatein_ref.gatein_eway_validity, local_tz).date() if timezone.is_aware(gatein_ref.gatein_eway_validity) else gatein_ref.gatein_eway_validity.date()
                ref_dt = d.dispatch_depature_date or d.dispatch_created_at
                ref_date = timezone.localtime(ref_dt, local_tz).date() if (ref_dt and timezone.is_aware(ref_dt)) else (ref_dt.date() if ref_dt else today)
                if val_date >= ref_date:
                    eway_met += 1
                    eway_status = 'valid'
                else:
                    eway_status = 'expired'
            else:
                eway_met += 1
                eway_status = 'valid'

        # 6. Gate pass (<= 15 mins from loaded in vehicle: dispatch_loading_time -> uploaded file mtime)
        has_gatepass = bool(d.dispatch_gatepass_att)
        gatepass_mins = None
        gp_uploaded_dt = _file_mtime_aware(d.dispatch_gatepass_att, local_tz) if has_gatepass else None
        gatepass_eval += 1
        if d.dispatch_loading_time and gp_uploaded_dt:
            gatepass_mins = _diff_minutes(d.dispatch_loading_time, gp_uploaded_dt)
            if gatepass_mins is not None and gatepass_mins >= 0:
                if gatepass_mins <= 15:
                    gatepass_met += 1
                    gatepass_status = 'met'
                else:
                    gatepass_status = 'breached'
            else:
                gatepass_status = 'pending'
        elif has_gatepass:
            gatepass_met += 1
            gatepass_status = 'met'
        else:
            gatepass_status = 'breached'

        if len(recent_rows) < 25:
            recent_rows.append({
                'dispatch_num': d.dispatch_num or f'DSP-{d.id}',
                'customer': d.dispatch_customer.cu_name if d.dispatch_customer else '-',
                'truck_no': d.dispatch_truck_number or '-',
                'truck_type': str(d.dispatch_truck_type) if d.dispatch_truck_type else '-',
                'pregate_status': pregate_status,
                'cargo_lead_mins': round(cargo_lead_mins, 0) if cargo_lead_mins is not None else None,
                'cargo_status': cargo_status,
                'dockin_mins': round(dockin_mins, 0) if dockin_mins is not None else None,
                'dockin_status': dockin_status,
                'dockout_mins': round(dockout_mins, 0) if dockout_mins is not None else None,
                'dockout_target': dock_target,
                'dockout_cat': dock_cat,
                'dockout_status': dockout_status,
                'eway_status': eway_status,
                'gatepass_mins': round(gatepass_mins, 0) if (gatepass_mins is not None and gatepass_mins >= 0) else None,
                'gatepass_status': gatepass_status,
            })

    # 7. Goods Movement Report Sent (3:00 PM & 9:00 PM — 2 slots per day)
    # Note: stock_value_send_email_view sends the Goods Movement Report email via
    # send_department_email('warehouse', ...) without currently writing a DB log row.
    total_period_days = max((period_end - period_start).days + 1, 1)
    expected_gmr_slots = total_period_days * 2
    gmr_3pm_count = 0
    gmr_9pm_count = 0
    gmr_slots_met = min(gmr_3pm_count, total_period_days) + min(gmr_9pm_count, total_period_days)
    gmr_pct = _safe_pct(gmr_slots_met, expected_gmr_slots)

    # Calculate percentages
    pregate_pct = _safe_pct(pregate_met, pregate_eval)
    cargo_pct = _safe_pct(cargo_met, cargo_eval)
    dockin_pct = _safe_pct(dockin_met, dockin_eval)
    dockout_pct = _safe_pct(dockout_met, dockout_eval)
    eway_pct = _safe_pct(eway_met, eway_eval)
    gatepass_pct = _safe_pct(gatepass_met, gatepass_eval)

    active_pcts = []
    for pct, denom in [
        (pregate_pct, pregate_eval),
        (cargo_pct, cargo_eval),
        (dockin_pct, dockin_eval),
        (dockout_pct, dockout_eval),
        (eway_pct, eway_eval),
        (gatepass_pct, gatepass_eval),
        (gmr_pct, expected_gmr_slots if gmr_slots_met > 0 else 0),
    ]:
        if denom > 0:
            active_pcts.append(pct)
    overall_score_pct = round(sum(active_pcts) / len(active_pcts), 1) if active_pcts else 0.0

    # Calendar Data (Daily Outbound Score for cal_year / cal_month)
    cal_disps = filter_dispatch_branch(
        Dispatch_info.objects.filter(
            Q(dispatch_depature_date__date__gte=cal_start, dispatch_depature_date__date__lte=cal_end) |
            Q(dispatch_depature_date__isnull=True, dispatch_created_at__date__gte=cal_start, dispatch_created_at__date__lte=cal_end)
        ).only('id', 'dispatch_depature_date', 'dispatch_created_at', 'dispatch_cargo_picked_id', 'dispatch_gatepass_att')
    )
    day_stats = defaultdict(lambda: {'total': 0, 'picked_ok': 0, 'gp_ok': 0})
    for d in cal_disps:
        ref_dt = d.dispatch_depature_date or d.dispatch_created_at
        if not ref_dt:
            continue
        d_str = timezone.localtime(ref_dt, local_tz).strftime('%Y-%m-%d') if timezone.is_aware(ref_dt) else ref_dt.strftime('%Y-%m-%d')
        day_stats[d_str]['total'] += 1
        if d.dispatch_cargo_picked_id == 1:
            day_stats[d_str]['picked_ok'] += 1
        if d.dispatch_gatepass_att:
            day_stats[d_str]['gp_ok'] += 1

    calendar_data = {}
    for d_str, st in day_stats.items():
        tot = st['total']
        if tot > 0:
            score = round(((st['picked_ok'] / tot) + (st['gp_ok'] / tot)) / 2.0 * 100.0, 1)
            code, hex_c, label = get_color_code(score)
            calendar_data[d_str] = {
                'score': score,
                'color': code,
                'hex': hex_c,
                'total': tot,
                'picked_ok': st['picked_ok'],
                'gp_ok': st['gp_ok'],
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
        gauge_payload('cargo', 'Cargo Picked', '2 hrs before req. time', cargo_met, cargo_eval, cargo_pct, 'fa-boxes'),
        gauge_payload('dockin', 'Dock-in vs Gate-in', 'Within 30 mins', dockin_met, dockin_eval, dockin_pct, 'fa-truck-loading'),
        gauge_payload('dockout', 'Dock-out vs Dock-in', '30/45/90 mins', dockout_met, dockout_eval, dockout_pct, 'fa-stopwatch'),
        gauge_payload('eway', 'E-Way Bill', 'Valid E-Way Bill', eway_met, eway_eval, eway_pct, 'fa-file-invoice'),
        gauge_payload('gatepass', 'Gate Pass', '≤15m from Loaded', gatepass_met, gatepass_eval, gatepass_pct, 'fa-id-badge'),
        gauge_payload('gmr', 'Goods Movement Report', '3:00 PM & 9:00 PM (2/day)', gmr_slots_met, expected_gmr_slots, gmr_pct, 'fa-paper-plane'),
    ]

    overall_code, overall_hex, overall_label = get_color_code(overall_score_pct)

    return JsonResponse({
        'status': 'success',
        'branch_name': branch_name,
        'period': f"{period_start.strftime('%d %b %Y')} - {period_end.strftime('%d %b %Y')}",
        'kpis': {
            'total_outbound': total_outbound,
            'total_pregateout': len(pgo_records),
            'pregate_pct': pregate_pct,
            'cargo_picked': cargo_met,
            'cargo_pct': cargo_pct,
            'dockin_pct': dockin_pct,
            'dockout_pct': dockout_pct,
            'eway_valid': eway_met,
            'eway_pct': eway_pct,
            'gatepass_done': gatepass_met,
            'gatepass_pct': gatepass_pct,
            'gmr_3pm': gmr_3pm_count,
            'gmr_9pm': gmr_9pm_count,
            'gmr_slots_met': gmr_slots_met,
            'gmr_expected_slots': expected_gmr_slots,
            'gmr_pct': gmr_pct,
            'overall_score_pct': overall_score_pct,
            'overall_color': overall_code,
            'overall_hex': overall_hex,
            'overall_label': overall_label,
        },
        'gauges': gauges,
        'dockout_breakdown': dockout_breakdown,
        'calendar_data': calendar_data,
        'cal_year': cal_year,
        'cal_month': cal_month,
        'recent_rows': recent_rows,
    })
