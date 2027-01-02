import calendar as py_calendar
from collections import defaultdict
from datetime import datetime, date, timedelta, time

from django.db.models import Q, Min
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from audit.models import SystemAuditLog
from ..sub_models.DmrInfo_report import DmrInfo
from ..sub_models.consignmentdetail_mod import ConsignmentdetailInfo
from ..sub_models.enquirynote_mod import EnquirynoteInfo
from ..sub_models.enquirynote_vehicle_mod import Enquirynotevehicle
from ..sub_models.location_info_mod import Location_info
from ..sub_models.my_user_mod import MyUser
from ..sub_models.rtratemaster_mod import RtratemasterInfo
from ..sub_models.trans_customer_claims_mod import TransCustomerClaimsInfo
from ..sub_models.trans_invoice_mod import TransInvoiceInfo
from ..sub_models.tripdetail_mod import TripdetailInfo, TripAttachmentInfo, Trip_closure_files_Info
from ..sub_models.user_ext_mod import User_extInfo
from ..sub_models.vehicle_allotment_mod import Vehicle_allotmentInfo
from .general_utils import is_tms_manager

CS_DEPARTMENT_ID = 4


def get_color_code(percentage):
    """
    Color coding rules:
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
    elif percentage <= 99:
        return 'yellow', '#facc15', 'Yellow'
    elif percentage <= 100:
        return 'green', '#10b981', 'Green'
    else:
        return 'blue', '#3b82f6', 'Blue'


def cs_kpi_dashboard(request):
    first_name = request.session.get('first_name', 'Admin')
    user_id = request.session.get('ses_userID')

    current_user_ext = None
    user_role_id = None
    current_user_id = None
    dropdown_disabled = False
    default_employee_id = 'all'
    try:
        bvm_maa_loc = Location_info.objects.filter(loc_name='BVM MAA').first()
        if bvm_maa_loc:
            default_branch_id = str(bvm_maa_loc.id)
    except Exception:
        pass

    if user_id:
        try:
            current_user_ext = User_extInfo.objects.get(user_id=user_id)
            user_role_id = current_user_ext.emp_role_id if current_user_ext.emp_role else None
            current_user_id = user_id
            if current_user_ext.emp_branch_id:
                default_branch_id = str(current_user_ext.emp_branch_id)
        except Exception:
            pass

    is_cs_user = (current_user_ext and current_user_ext.department_id == CS_DEPARTMENT_ID)
    _is_tms_mgr = is_tms_manager(user_id)

    if user_role_id in [1, 3] or _is_tms_mgr or not user_id:
        dropdown_disabled = False
        default_employee_id = 'all'
    elif is_cs_user:
        dropdown_disabled = True
        default_employee_id = str(current_user_id)
    else:
        dropdown_disabled = False
        default_employee_id = 'all'

    # Customer Service representatives
    cs_employees_data = []
    try:
        cs_qs = User_extInfo.objects.filter(
            department_id=CS_DEPARTMENT_ID,
            user__is_active=True
        ).exclude(emp_role_id=4).only('id', 'user_id', 'department_id', 'emp_branch_id', 'emp_role_id').select_related('user', 'emp_branch').order_by('user__first_name')
        for emp in cs_qs:
            cs_employees_data.append({
                'id': emp.user.id,
                'name': emp.user.first_name or emp.user.username,
                'branch_id': str(emp.emp_branch_id) if emp.emp_branch_id else '',
                'branch_name': emp.emp_branch.loc_name if emp.emp_branch else 'General'
            })
    except Exception:
        pass

    if not cs_employees_data:
        try:
            users = MyUser.objects.filter(is_active=True).order_by('first_name')
            for u in users:
                cs_employees_data.append({
                    'id': u.id,
                    'name': u.first_name or u.username,
                    'branch_name': 'General'
                })
        except Exception:
            pass

    # Branches
    branches = Location_info.objects.all().order_by('loc_name')

    today_str = timezone.localtime(timezone.now()).strftime('%Y-%m-%d')

    context = {
        'first_name': first_name,
        'cs_employees': cs_employees_data,
        'dropdown_disabled': dropdown_disabled,
        'default_employee_id': default_employee_id,
        'default_branch_id': default_branch_id,
        'user_role_id': user_role_id,
        'current_user_id': current_user_id,
        'branches': branches,
        'today_date': today_str,
    }
    return render(request, "asset_mgt_app/cs_kpi_dashboard.html", context)


def _get_trip_closed_timestamps(trip_ids):
    """Return {str(trip_id): earliest_audit_timestamp} strictly when tc_financestatus changed to 'Trip Closed'."""
    id_strs = [str(tid) for tid in trip_ids]
    if not id_strs:
        return {}
    ts_map = {}
    logs = SystemAuditLog.objects.filter(
        model_name='TripdetailInfo',
        record_id__in=id_strs,
        action='UPDATE',
        changed_data__tc_financestatus__to='Trip Closed'
    ).values_list('record_id', 'timestamp')
    for rid, ts in logs:
        if rid not in ts_map or ts < ts_map[rid]:
            ts_map[rid] = ts
    return ts_map


def _safe_num(val):
    if val is None or val == '':
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def _to_local_date(dt, tz):
    if not dt:
        return None
    return timezone.localtime(dt, tz).date() if timezone.is_aware(dt) else dt.date()


def _date_to_bounds(date_str, tz):
    """Parse YYYY-MM-DD into (date_obj, aware_day_start, aware_next_day_start)."""
    if not date_str:
        return None, None, None
    try:
        d = datetime.strptime(date_str, '%Y-%m-%d').date()
    except Exception:
        return None, None, None
    start_dt = timezone.make_aware(datetime.combine(d, time.min), tz)
    next_dt = timezone.make_aware(datetime.combine(d + timedelta(days=1), time.min), tz)
    return d, start_dt, next_dt


def _lookup_env_special_sell(env_rows, vt_req_id, vt_placed_id):
    """In-memory equivalent of invoice_documents_view.get_enquiry_special_sell."""
    if not env_rows:
        return 0.0
    candidates = []
    if vt_req_id:
        for row in env_rows:
            if row['env_vehicletype_id'] == vt_req_id:
                candidates.append(row)
                break
    if vt_placed_id:
        for row in env_rows:
            if row['env_vehicletype_id'] == vt_placed_id:
                candidates.append(row)
                break
    candidates.append(env_rows[0])
    for env_obj in candidates:
        sp = env_obj['env_special_sale']
        if sp is not None and float(sp) > 0:
            return float(sp)
        sa = env_obj['env_sale']
        if sa is not None and float(sa) > 0:
            return float(sa)
    return 0.0


def _lookup_env_standard_sell(env_rows, allot_rows, trip):
    """In-memory equivalent of invoice_documents_view.get_enquiry_standard_sell."""
    vt_req_id = trip['tr_vehicletype_id']
    vt_placed_id = trip['tr_vehicletype_placed_id']
    if env_rows:
        if vt_req_id:
            for row in env_rows:
                if row['env_vehicletype_id'] == vt_req_id:
                    sa = row['env_sale']
                    if sa is not None and float(sa) > 0:
                        return float(sa)
                    break
        if vt_placed_id:
            for row in env_rows:
                if row['env_vehicletype_id'] == vt_placed_id:
                    sa = row['env_sale']
                    if sa is not None and float(sa) > 0:
                        return float(sa)
                    break
        sa = env_rows[0]['env_sale']
        if sa is not None and float(sa) > 0:
            return float(sa)
    for a in allot_rows:
        if a['va_sale'] is not None and float(a['va_sale']) > 0:
            return float(a['va_sale'])
    tc = trip['tc_tripcost']
    if tc is not None and float(tc) > 0:
        return float(tc)
    return 0.0


def _lookup_allotment_sale_rate_no_rm(env_rows, allot_rows, trip):
    """Steps 1 & 2 of tripclosure_add_view.get_allotment_sale_rate (before RtratemasterInfo fallback)."""
    val = _lookup_env_special_sell(env_rows, trip['tr_vehicletype_id'], trip['tr_vehicletype_placed_id'])
    if val > 0:
        return val
    if allot_rows:
        target_veh = (trip['tr_vehiclenumber'] or '').strip().replace(' ', '').replace('-', '').upper()
        if target_veh:
            for a in allot_rows:
                reg = a['va_vehiclenumber__vm_registrationnumber'] or a['va_vehiclenumber_mkt'] or ''
                reg = reg.strip().replace(' ', '').replace('-', '').upper()
                if reg and reg == target_veh:
                    if a['va_special_sale'] is not None and float(a['va_special_sale']) > 0:
                        return float(a['va_special_sale'])
                    if a['va_sale'] is not None and float(a['va_sale']) > 0:
                        return float(a['va_sale'])
        for a in allot_rows:
            if a['va_special_sale'] is not None and float(a['va_special_sale']) > 0:
                return float(a['va_special_sale'])
            if a['va_sale'] is not None and float(a['va_sale']) > 0:
                return float(a['va_sale'])
    return 0.0


def _calc_billed_trip_invoice_total(trip, env_rows, allot_rows):
    """In-memory equivalent of trans_invoice_view.calculate_trip_invoice_total."""
    if trip['tc_special_sell_check']:
        val = trip['tc_special_sell']
        if val is not None and float(val) > 0:
            transport = float(val)
        else:
            transport = float(_lookup_env_special_sell(env_rows, trip['tr_vehicletype_id'], trip['tr_vehicletype_placed_id']) or 0.0)
    elif trip['tc_tripcost_check']:
        val = float(trip['tc_tripcost'] or 0.0)
        if val <= 0:
            val = float(_lookup_env_standard_sell(env_rows, allot_rows, trip) or 0.0)
        transport = val
    else:
        transport = 0.0

    days = float(trip['tc_no_of_days_halting'] or 1.0)
    if days <= 0:
        days = 1.0
    tot_cost = float(trip['tc_total_halting_cost'] or 0.0)
    day_cost = float(trip['tc_haltingcost'] or 0.0)
    if trip['tc_total_halting_cost_check']:
        halting = tot_cost if tot_cost > 0 else (day_cost * days if day_cost > 0 else 0.0)
    elif trip['tc_haltingcost_check']:
        halting = day_cost * days if day_cost > 0 else 0.0
    else:
        halting = 0.0

    toll = float(trip['tc_tollcost'] or 0) if trip['tc_tollcost_check'] else 0.0
    parking = float(trip['tc_parkingcost'] or 0) if trip['tc_parkingcost_check'] else 0.0
    loading = float(trip['tc_loadingcost'] or 0) if trip['tc_loadingcost_check'] else 0.0
    unloading = float(trip['tc_unloadingcost'] or 0) if trip['tc_unloadingcost_check'] else 0.0
    weighment = float(trip['tc_weighmentcost'] or 0) if trip['tc_weighmentcost_check'] else 0.0
    handling = (
        (float(trip['tc_handlingcost'] or 0) if trip['tc_handlingcost_check'] else 0.0) +
        (float(trip['tc_supervisorcost'] or 0) if trip['tc_supervisorcost_check'] else 0.0)
    )
    cancellation = float(trip['tc_cancellation'] or 0) if trip['tc_cancellation_check'] else 0.0
    return transport + toll + parking + loading + unloading + halting + weighment + handling + cancellation


def _score_sla_slab(pct_val):
    if pct_val >= 100:
        return 25
    elif pct_val >= 81:
        return 20
    elif pct_val >= 61:
        return 15
    elif pct_val >= 41:
        return 10
    elif pct_val >= 21:
        return 5
    return 0


_TRIP_VALUES_FIELDS = (
    'id', 'tr_enquirynumber_id', 'tr_consignmentnumber_id', 'tr_tripnumber',
    'tr_vehiclenumber', 'tr_vehiclesource_id', 'tr_vehicletype_id',
    'tr_vehicletype_placed_id', 'tc_financestatus_id',
    'tr_departedlocation_id', 'tr_reportedlocation_id',
    'tr_unloading_time', 'tr_reporteddate_delivery', 'tr_reporteddate',
    'tr_departeddate', 'tr_loading_time', 'tr_created_at', 'tr_updated_at',
    'tc_pod_attachment', 'td_pod',
    'tc_no_of_days_halting', 'tc_total_halting_cost', 'tc_haltingcost',
    'tc_total_halting_cost_check', 'tc_haltingcost_check',
    'tc_special_sell_check', 'tc_special_sell',
    'tc_tripcost_check', 'tc_tripcost',
    'tc_tollcost', 'tc_tollcost_check',
    'tc_parkingcost', 'tc_parkingcost_check',
    'tc_loadingcost', 'tc_loadingcost_check',
    'tc_unloadingcost', 'tc_unloadingcost_check',
    'tc_weighmentcost', 'tc_weighmentcost_check',
    'tc_handlingcost', 'tc_handlingcost_check',
    'tc_supervisorcost', 'tc_supervisorcost_check',
    'tc_rtocost', 'tc_rtocost_check',
    'tc_cancellation', 'tc_cancellation_check',
)


def get_cs_kpi_dashboard_data(request):
    user_id = request.session.get('ses_userID')
    user_role_id = None
    current_user_ext = None
    enforce_user_filter = False

    if user_id:
        try:
            current_user_ext = User_extInfo.objects.only('id', 'user_id', 'emp_role_id', 'department_id').get(user_id=user_id)
            user_role_id = current_user_ext.emp_role_id
        except Exception:
            pass

    is_cs_user = (current_user_ext and current_user_ext.department_id == CS_DEPARTMENT_ID)
    _is_tms_mgr = is_tms_manager(user_id)

    employee_id = request.GET.get('employee_id')
    if user_role_id in [1, 3] or _is_tms_mgr or not user_id:
        pass
    elif is_cs_user:
        enforce_user_filter = True
        employee_id = str(user_id)

    if enforce_user_filter and (employee_id == 'all' or not employee_id):
        employee_id = str(user_id)

    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')
    branch_id = request.GET.get('branch_id')
    is_sample_requested = (request.GET.get('is_sample') == '1')

    local_tz = timezone.get_current_timezone()
    now_dt = timezone.localtime(timezone.now(), local_tz)
    today_date_obj = now_dt.date()

    # Determine the count of CS representatives for scaling targets
    if employee_id and employee_id != 'all':
        cs_count = 1
    else:
        cs_qs = User_extInfo.objects.filter(
            department_id=CS_DEPARTMENT_ID,
            user__is_active=True,
        ).exclude(emp_role_id=4)
        if branch_id and branch_id != 'all':
            cs_qs = cs_qs.filter(emp_branch_id=branch_id)
        cs_count = cs_qs.count() or 1

    # Determine the count of working days in the selected date range
    # (Matching BVM operational policy: except Sunday all are working days)
    d_start, from_start_dt, _ = _date_to_bounds(from_date, local_tz)
    d_end, _, to_end_excl_dt = _date_to_bounds(to_date, local_tz)

    working_days_count = 1
    if d_start and d_end and d_start <= d_end:
        w_count = 0
        cur_d = d_start
        while cur_d <= d_end:
            if cur_d.weekday() != 6:  # Exclude Sunday (6)
                w_count += 1
            cur_d += timedelta(days=1)
        working_days_count = max(w_count, 1)

    # Base targets (per single CS representative per working day) scaled by CS count and working days
    base_cnote_target = int(request.GET.get('cnote_target', 30) or 30)
    base_invoice_target = int(request.GET.get('invoice_target', 30) or 30)
    base_pod_target = int(request.GET.get('pod_target', 30) or 30)
    base_sow_target = int(request.GET.get('sow_target', 30) or 30)
    base_appreciation_target = int(request.GET.get('appreciation_target', 1) or 1)
    base_complaint_target = int(request.GET.get('complaint_target', 1) or 1)

    multiplier = cs_count * working_days_count

    cnote_target = base_cnote_target * multiplier
    sow_target = base_sow_target * multiplier
    appreciation_target = base_appreciation_target * multiplier
    complaint_target = base_complaint_target * multiplier

    # Monthly calendar range
    cal_year = int(request.GET.get('cal_year', from_date[:4] if from_date else timezone.now().strftime('%Y')))
    cal_month = int(request.GET.get('cal_month', from_date[5:7] if from_date else timezone.now().strftime('%m')))
    _, num_days = py_calendar.monthrange(cal_year, cal_month)
    month_start = date(cal_year, cal_month, 1)
    month_end = date(cal_year, cal_month, num_days)
    month_start_dt = timezone.make_aware(datetime.combine(month_start, time.min), local_tz)
    month_end_excl_dt = timezone.make_aware(datetime.combine(month_end + timedelta(days=1), time.min), local_tz)

    # Branch & employee cohort filter
    branch_code = None
    branch_q = Q()
    if branch_id and branch_id != 'all':
        branch_loc = Location_info.objects.filter(id=branch_id).only('id', 'loc_name').first()
        if branch_loc and branch_loc.loc_name:
            branch_code = branch_loc.loc_name.split()[-1]
        branch_user_ids = list(User_extInfo.objects.filter(
            emp_branch_id=branch_id,
            user__is_active=True
        ).values_list('user_id', flat=True))
        branch_q = Q(en_assignedto_id__in=branch_user_ids)
        if branch_code:
            branch_q |= Q(en_enquirynumber__icontains=branch_code)

    base_enq_q = Q()
    if branch_id and branch_id != 'all':
        base_enq_q &= branch_q
    if employee_id and employee_id != 'all':
        base_enq_q &= Q(en_assignedto_id=employee_id)

    # Build timezone-equivalent datetime bounds for cohort enquiries (sargable, exact match to __date__gte/lte)
    cohort_date_q = Q()
    cohort_dates_parsed = True
    if from_date:
        if from_start_dt is not None:
            cohort_date_q &= Q(en_created_at__gte=from_start_dt)
        else:
            cohort_date_q &= Q(en_created_at__date__gte=from_date)
            cohort_dates_parsed = False
    if to_date:
        if to_end_excl_dt is not None:
            cohort_date_q &= Q(en_created_at__lt=to_end_excl_dt)
        else:
            cohort_date_q &= Q(en_created_at__date__lte=to_date)
            cohort_dates_parsed = False

    month_date_q = Q(en_created_at__gte=month_start_dt, en_created_at__lt=month_end_excl_dt)

    # Single query fetching union of cohort + calendar month enquiries
    enq_fields = (
        'id', 'en_created_at', 'en_customername_id',
        'en_customerdepartment_id', 'en_fromlocaion_id', 'en_tolocation_id',
    )
    cohort_inside_month = bool(d_start and d_end and d_start >= month_start and d_end <= month_end)
    union_date_q = month_date_q if cohort_inside_month else (cohort_date_q | month_date_q)
    if not from_date and not to_date:
        union_date_q = Q()

    enq_rows = list(EnquirynoteInfo.objects.filter(base_enq_q & union_date_q).values(*enq_fields))
    enq_info_map = {}
    enq_local_date = {}
    month_enq_ids = set()
    cohort_enq_ids = set()

    for row in enq_rows:
        eid = row['id']
        enq_info_map[eid] = row
        ld = _to_local_date(row['en_created_at'], local_tz)
        enq_local_date[eid] = ld
        if ld and month_start <= ld <= month_end:
            month_enq_ids.add(eid)
        if cohort_dates_parsed:
            in_cohort = True
            if d_start is not None:
                in_cohort = in_cohort and (ld is not None and ld >= d_start)
            if d_end is not None:
                in_cohort = in_cohort and (ld is not None and ld <= d_end)
            if in_cohort:
                cohort_enq_ids.add(eid)

    if not cohort_dates_parsed:
        cohort_enq_ids = set(
            EnquirynoteInfo.objects.filter(base_enq_q & cohort_date_q).values_list('id', flat=True)
        )

    all_enq_ids = cohort_enq_ids | month_enq_ids

    # Fetch all C-Notes for union enquiries (1 query)
    cnotes_qs = ConsignmentdetailInfo.objects.filter(co_enquirynumber_id__in=all_enq_ids) if all_enq_ids else ConsignmentdetailInfo.objects.none()
    if branch_code and all_enq_ids:
        cnotes_qs = cnotes_qs.filter(co_consignmentnumber__icontains=branch_code)
    all_cnote_rows = list(cnotes_qs.values_list('id', 'co_enquirynumber_id')) if all_enq_ids else []

    cohort_cnote_ids = set()
    month_cnote_ids = set()
    all_cnote_ids = set()
    cnote_enq_map = {}
    cnotes_by_enq = defaultdict(int)
    cnotes_by_date = defaultdict(int)
    cohort_cnote_enq_ids = set()

    for cid, eid in all_cnote_rows:
        all_cnote_ids.add(cid)
        cnote_enq_map[cid] = eid
        if eid in cohort_enq_ids:
            cohort_cnote_ids.add(cid)
            cnotes_by_enq[eid] += 1
            cohort_cnote_enq_ids.add(eid)
        if eid in month_enq_ids:
            month_cnote_ids.add(cid)
            d_key = enq_local_date.get(eid)
            if d_key is not None:
                cnotes_by_date[d_key] += 1

    # Fetch all C-Note-linked trips (1 query) + cancelled trips by enquiry (1 query)
    all_trips = list(
        TripdetailInfo.objects.filter(tr_consignmentnumber_id__in=all_cnote_ids).values(*_TRIP_VALUES_FIELDS)
    ) if all_cnote_ids else []

    cancelled_enq_trips = list(
        TripdetailInfo.objects.filter(
            tr_enquirynumber_id__in=all_enq_ids,
            tc_financestatus_id__in=[10, 11],
        ).values('id', 'tr_enquirynumber_id', 'tr_consignmentnumber_id', 'tr_vehiclenumber', 'tc_financestatus_id')
    ) if all_enq_ids else []

    cohort_trips = []
    month_trips = []
    cohort_trip_ids = set()
    universe_trip_ids = set()
    universe_cons_ids = set()
    universe_trip_cons_pairs = []

    for t in all_trips:
        tid = t['id']
        cid = t['tr_consignmentnumber_id']
        universe_trip_ids.add(tid)
        if cid is not None:
            universe_cons_ids.add(cid)
        universe_trip_cons_pairs.append((tid, cid))
        if cid in cohort_cnote_ids:
            cohort_trips.append(t)
            cohort_trip_ids.add(tid)
        if cid in month_cnote_ids:
            month_trips.append(t)

    for ct in cancelled_enq_trips:
        tid = ct['id']
        cid = ct['tr_consignmentnumber_id']
        if tid not in universe_trip_ids:
            universe_trip_ids.add(tid)
            if cid is not None:
                universe_cons_ids.add(cid)
            universe_trip_cons_pairs.append((tid, cid))

    # Load any rare tr_enquirynumber_id not already in enq_info_map
    missing_enq_ids = {
        t['tr_enquirynumber_id']
        for t in cohort_trips
        if t['tr_enquirynumber_id'] and t['tr_enquirynumber_id'] not in enq_info_map
    }
    if missing_enq_ids:
        for row in EnquirynoteInfo.objects.filter(id__in=missing_enq_ids).values(*enq_fields):
            enq_info_map[row['id']] = row
            enq_local_date[row['id']] = _to_local_date(row['en_created_at'], local_tz)

    # Scoped invoice lookup (only trips/consignments in the cohort & calendar month, NOT the whole DB)
    invoiced_trip_ids_set = set()
    direct_inv_row_counts = defaultdict(int)
    invoices_by_trip = {}
    sow_achieved = 0
    if universe_trip_ids:
        for tid, total, sow_id in TransInvoiceInfo.objects.filter(
            ti_trip_id__in=universe_trip_ids
        ).values_list('ti_trip_id', 'ti_total', 'ti_sow_id'):
            invoiced_trip_ids_set.add(tid)
            direct_inv_row_counts[tid] += 1
            if tid in cohort_trip_ids:
                invoices_by_trip[tid] = total
                if sow_id is not None:
                    sow_achieved += 1

    invoiced_cons_ids_set = set()
    invoices_by_cons = {}
    cons_from_goods_set = set()
    if universe_cons_ids:
        for cid, total in TransInvoiceInfo.objects.filter(
            ti_consignment_id__in=universe_cons_ids
        ).values_list('ti_consignment_id', 'ti_total'):
            invoiced_cons_ids_set.add(cid)
            if cid in cohort_cnote_ids and total != 0:
                invoices_by_cons[cid] = total
        cons_from_goods_set = set(
            TransInvoiceInfo.objects.filter(
                ti_goods__isnull=False,
                ti_goods__cg_consignmentnumber_id__in=universe_cons_ids,
            ).values_list('ti_goods__cg_consignmentnumber_id', flat=True).distinct()
        )

    all_invoiced_ids = set()
    for tid, cid in universe_trip_cons_pairs:
        if tid in invoiced_trip_ids_set or (
            cid is not None and (cid in invoiced_cons_ids_set or cid in cons_from_goods_set)
        ):
            all_invoiced_ids.add(tid)

    # Fetch Vehicle_allotmentInfo once for union enquiries + unbilled trip enquiries
    cohort_trip_enq_ids = {t['tr_enquirynumber_id'] for t in cohort_trips if t['tr_enquirynumber_id']}
    rev_enq_ids = cohort_cnote_enq_ids | {
        t['tr_enquirynumber_id']
        for t in cohort_trips
        if t['id'] not in all_invoiced_ids and t['tc_financestatus_id'] != 11
    } | {
        t['tr_enquirynumber_id']
        for t in cohort_trips
        if t['id'] in all_invoiced_ids and t['tc_financestatus_id'] != 11
    }
    rev_enq_ids.discard(None)
    all_allot_enq_ids = all_enq_ids | rev_enq_ids

    allot_rows = list(
        Vehicle_allotmentInfo.objects.filter(va_enquirynumber_id__in=all_allot_enq_ids)
        .values(
            'id', 'va_enquirynumber_id', 'va_status_id',
            'va_vehiclenumber_id', 'va_vehiclenumber__vm_registrationnumber',
            'va_vehiclenumber_mkt', 'va_vehiclesource_id',
            'va_sale', 'va_special_sale',
            'va_vehicletype_id', 'va_vehicletype_placed_id',
        )
    ) if all_allot_enq_ids else []

    veh_allotted = 0
    valid_allotted_count = 0
    veh_cancelled_base = 0
    allots_by_enq = defaultdict(int)
    allotment_by_date = defaultdict(int)
    allotment_map = defaultdict(list)

    for a in allot_rows:
        eid = a['va_enquirynumber_id']
        st = a['va_status_id']
        has_veh = (a['va_vehiclenumber_id'] is not None) or bool(a['va_vehiclenumber_mkt'])
        if eid in rev_enq_ids:
            allotment_map[eid].append(a)
        if eid in cohort_enq_ids:
            if st == 4:
                veh_cancelled_base += 1
            elif st not in (2, 4):
                veh_allotted += 1
                allots_by_enq[eid] += 1
                if has_veh:
                    valid_allotted_count += 1
        if eid in month_enq_ids and st not in (2, 4) and has_veh:
            d_key = enq_local_date.get(eid)
            if d_key is not None:
                allotment_by_date[d_key] += 1

    # Fetch Enquirynotevehicle once for cohort enquiries + revenue enquiries
    all_env_enq_ids = cohort_enq_ids | rev_enq_ids
    veh_requested = 0
    env_by_enq = defaultdict(list)
    if all_env_enq_ids:
        for row in Enquirynotevehicle.objects.filter(
            env_enquirynumber_id__in=all_env_enq_ids
        ).order_by('env_enquirynumber_id', 'id').values(
            'env_enquirynumber_id', 'env_vehicletype_id',
            'env_special_sale', 'env_sale', 'env_quantity',
        ):
            eid = row['env_enquirynumber_id']
            if eid in rev_enq_ids:
                env_by_enq[eid].append(row)
            if eid in cohort_enq_ids and row['env_quantity'] is not None:
                veh_requested += row['env_quantity']

    # 1. Operational Funnel: Left Table Metrics (in-memory single pass)
    veh_not_allotted = max(veh_requested - veh_allotted, 0)
    cnotes_created = len(cohort_cnote_ids)

    veh_allotted_no_cnote = 0
    for eid, a_cnt in allots_by_enq.items():
        c_cnt = cnotes_by_enq.get(eid, 0)
        if a_cnt > c_cnt:
            veh_allotted_no_cnote += (a_cnt - c_cnt)

    cnotes_with_trip_ids = set()
    awaiting_trip_approval = 0
    trip_started = 0
    trip_closed = 0
    awaiting_trip_settlement = 0
    trip_settled = 0
    canc_no_bill_cnote = 0
    canc_bill_cnote = 0
    ready_for_invoice = 0
    invoiced_trips = 0
    cnote_canc_pairs_11 = set()
    cnote_canc_pairs_10 = set()

    for t in cohort_trips:
        cnotes_with_trip_ids.add(t['tr_consignmentnumber_id'])
        if t['id'] in all_invoiced_ids:
            invoiced_trips += 1
        else:
            st = t['tc_financestatus_id']
            if st == 8:
                awaiting_trip_approval += 1
            elif st == 1:
                trip_started += 1
            elif st == 2:
                trip_closed += 1
            elif st == 4:
                awaiting_trip_settlement += 1
            elif st == 7:
                trip_settled += 1
            elif st == 11:
                canc_no_bill_cnote += 1
                cnote_canc_pairs_11.add((t['tr_enquirynumber_id'], t['tr_vehiclenumber']))
            elif st == 10:
                canc_bill_cnote += 1
                cnote_canc_pairs_10.add((t['tr_enquirynumber_id'], t['tr_vehiclenumber']))
            elif st == 9:
                ready_for_invoice += 1

    not_associated_with_trip = len(cohort_cnote_ids - cnotes_with_trip_ids)

    cohort_no_cnote_pairs_11 = set()
    cohort_no_cnote_pairs_10 = set()
    month_no_cnote_cancelled_pairs = set()
    month_cnote_cancelled_pairs = set()
    for ct in cancelled_enq_trips:
        if ct['id'] in all_invoiced_ids:
            continue
        eid = ct['tr_enquirynumber_id']
        cid = ct['tr_consignmentnumber_id']
        veh = ct['tr_vehiclenumber']
        st = ct['tc_financestatus_id']
        if eid in cohort_enq_ids and cid is None:
            if st == 11:
                cohort_no_cnote_pairs_11.add((eid, veh))
            elif st == 10:
                cohort_no_cnote_pairs_10.add((eid, veh))
        if eid in month_enq_ids:
            d_key = enq_local_date.get(eid)
            if cid is None:
                month_no_cnote_cancelled_pairs.add((d_key, eid, veh))
            else:
                month_cnote_cancelled_pairs.add((d_key, eid, veh))

    no_cnote_canc_without_billing_pairs = cohort_no_cnote_pairs_11 - cnote_canc_pairs_11
    no_cnote_canc_with_billing_pairs = cohort_no_cnote_pairs_10 - cnote_canc_pairs_10
    no_cnote_cancelled_count = len(no_cnote_canc_without_billing_pairs | no_cnote_canc_with_billing_pairs)

    cancellation_without_billing = canc_no_bill_cnote + len(no_cnote_canc_without_billing_pairs)
    cancellation_with_billing = canc_bill_cnote + len(no_cnote_canc_with_billing_pairs)

    if is_sample_requested:
        veh_requested = 35
        veh_not_allotted = 1
        veh_allotted = 34
        veh_allotted_no_cnote = 2
        cnotes_created = 32
        not_associated_with_trip = 2
        awaiting_trip_approval = 2
        trip_started = 15
        trip_closed = 5
        awaiting_trip_settlement = 2
        trip_settled = 2
        cancellation_without_billing = 0
        cancellation_with_billing = 0
        ready_for_invoice = 4
        invoiced_trips = 0

    reconciliation_total = (
        not_associated_with_trip +
        awaiting_trip_approval +
        trip_started +
        trip_closed +
        awaiting_trip_settlement +
        trip_settled +
        cancellation_without_billing +
        cancellation_with_billing +
        ready_for_invoice +
        invoiced_trips
    )

    # 2. Performance Targets & Achievements
    cnote_achieved = 25 if is_sample_requested else (cnotes_created if cnotes_created > 0 else 0)
    cnote_pct = round((cnote_achieved / cnote_target) * 100) if cnote_target > 0 else 0
    cnote_code_key, cnote_code_color, cnote_code_label = get_color_code(cnote_pct)

    def add_n_working_days(start_d, n_days=3):
        d = start_d
        count = 0
        while count < n_days:
            d = d + timedelta(days=1)
            if d.weekday() != 6:  # Exclude Sunday
                count += 1
        return d

    curr_date_obj = d_start if d_start else timezone.now().date()
    sla_due_date = add_n_working_days(curr_date_obj, 3)
    sla_due_date_str = sla_due_date.strftime('%d-%m-%Y')

    current_day_total_trips = len(cohort_trips)
    invoice_achieved_num = 26 if is_sample_requested else (ready_for_invoice + invoiced_trips)
    invoice_base_cnotes = cnotes_created if cnotes_created > 0 else current_day_total_trips
    invoice_pct = round((invoice_achieved_num / invoice_base_cnotes) * 100) if invoice_base_cnotes > 0 else 0
    inv_code_key, inv_code_color, inv_code_label = get_color_code(invoice_pct)

    pending_trips_for_sla = max(current_day_total_trips - invoice_achieved_num, 0)
    if current_day_total_trips > 0 and pending_trips_for_sla == 0:
        sla_status = 'met'
        sla_badge_text = '✅ 100% SLA Met<br><span style="font-size:0.63rem; opacity:0.9;">(Within 3 Days)</span>'
        sla_badge_color = '#10b981'
    elif today_date_obj > sla_due_date and pending_trips_for_sla > 0:
        sla_status = 'overdue'
        sla_badge_text = f'⚠️ Overdue: {pending_trips_for_sla} Pending<br><span style="font-size:0.63rem; opacity:0.9;">(>3 Days SLA)</span>'
        sla_badge_color = '#ef4444'
    else:
        d_temp = today_date_obj
        days_left = 0
        while d_temp < sla_due_date:
            d_temp += timedelta(days=1)
            if d_temp.weekday() != 6:
                days_left += 1
        sla_status = 'in_progress'
        days_text = f"{days_left} Day{'s' if days_left != 1 else ''} Left"
        sla_badge_text = f'⏳ SLA Due: {sla_due_date_str}<br><span style="font-size:0.63rem; opacity:0.9;">({days_text})</span>'
        sla_badge_color = '#38bdf8'

    # Partition closed & DMR trips for cohort + month
    cohort_closed_trips = [
        t for t in cohort_trips
        if t['tc_financestatus_id'] in (2, 4, 7, 9) or t['id'] in all_invoiced_ids
    ]
    cohort_pod_trips = [t for t in cohort_closed_trips if t['tc_financestatus_id'] != 11]
    cohort_dmr_trips = [
        t for t in cohort_trips
        if t['tc_financestatus_id'] in (1, 2, 4, 7, 9) or t['id'] in all_invoiced_ids
    ]
    month_closed_trips = [
        t for t in month_trips
        if t['tc_financestatus_id'] in (2, 4, 7, 9) or t['id'] in all_invoiced_ids
    ]
    month_dmr_trips = [
        t for t in month_trips
        if t['tc_financestatus_id'] in (1, 2, 4, 7, 9) or t['id'] in all_invoiced_ids
    ]

    # Single query for TripAttachmentInfo covering KPI 3 + calendar + summary matrix
    cohort_pod_trip_nums = {t['tr_tripnumber'] for t in cohort_pod_trips if t['tr_tripnumber'] is not None}
    all_ta_trip_nums = (
        cohort_pod_trip_nums
        | {t['tr_tripnumber'] for t in cohort_closed_trips if t['tr_tripnumber']}
        | {t['tr_tripnumber'] for t in month_closed_trips if t['tr_tripnumber']}
    )
    all_pod_upload_map = dict(
        TripAttachmentInfo.objects.filter(ta_tripnumber__in=all_ta_trip_nums, ta_category='POD')
        .exclude(ta_file='')
        .values('ta_tripnumber')
        .annotate(first_pod=Min('ta_uploaded_at'))
        .values_list('ta_tripnumber', 'first_pod')
    ) if all_ta_trip_nums else {}

    if cohort_pod_trip_nums:
        pod_trip_nums_ta = {tn for tn in all_pod_upload_map if tn in cohort_pod_trip_nums}
        pod_trip_nums_closure = set(
            Trip_closure_files_Info.objects.filter(tcf_tripnumber__in=cohort_pod_trip_nums)
            .exclude(tcf_pod__isnull=True).exclude(tcf_pod='')
            .values_list('tcf_tripnumber', flat=True)
        )
        try:
            from ..sub_models.invoice_document_mod import InvoiceDocumentInfo
            pod_trip_nums_inv = set(
                InvoiceDocumentInfo.objects.filter(id_tripnumber__in=cohort_pod_trip_nums)
                .exclude(id_pod_doc__isnull=True).exclude(id_pod_doc='')
                .values_list('id_tripnumber', flat=True)
            )
        except Exception:
            pod_trip_nums_inv = set()
    else:
        pod_trip_nums_ta = set()
        pod_trip_nums_closure = set()
        pod_trip_nums_inv = set()

    pod_trip_nums_direct = {
        t['tr_tripnumber']
        for t in cohort_pod_trips
        if (t['tc_pod_attachment'] is not None and t['tc_pod_attachment'] != '')
        or (t['td_pod'] is not None and t['td_pod'] != '')
    }
    all_pod_trip_nums = pod_trip_nums_ta | pod_trip_nums_closure | pod_trip_nums_direct | pod_trip_nums_inv
    pod_scanned_count = sum(1 for t in cohort_pod_trips if t['tr_tripnumber'] in all_pod_trip_nums)
    pod_base_trips = (
        trip_closed + awaiting_trip_settlement + trip_settled + ready_for_invoice + invoiced_trips
    ) if is_sample_requested else len(cohort_pod_trips)
    if is_sample_requested:
        pod_scanned_count = min(pod_base_trips, 10)

    pod_achieved_display = str(pod_scanned_count)
    pod_pct = round((pod_scanned_count / pod_base_trips) * 100) if pod_base_trips > 0 else 0
    pod_code_key, pod_code_color, pod_code_label = get_color_code(pod_pct)

    pending_pods = max(pod_base_trips - pod_scanned_count, 0)
    if pod_base_trips > 0 and pending_pods == 0:
        pod_status = 'met'
        pod_badge_text = '✅ 100% PODs Scanned<br><span style="font-size:0.63rem; opacity:0.9;">(All Closed Trips Scanned)</span>'
        pod_badge_color = '#10b981'
    elif pending_pods > 0:
        pod_status = 'pending'
        pod_badge_text = f'⚠️ Pending: {pending_pods} Awaiting POD<br><span style="font-size:0.63rem; opacity:0.9;">({pod_scanned_count} of {pod_base_trips} Closed)</span>'
        pod_badge_color = pod_code_color
    else:
        pod_status = 'none'
        pod_badge_text = '📑 No Closed Trips<br><span style="font-size:0.63rem; opacity:0.9;">(No PODs Required)</span>'
        pod_badge_color = '#38bdf8'

    # KPI 4: SOW, SOP, Ratesheet (already computed in scoped TransInvoiceInfo query)
    if is_sample_requested:
        sow_achieved = 10
    sow_pct = round((sow_achieved / sow_target) * 100) if sow_target > 0 else 0
    sow_code_key, sow_code_color, sow_code_label = get_color_code(sow_pct)

    # KPI 5: Customer -Appreciations
    appreciation_achieved = 0
    appreciation_pct = round((appreciation_achieved / appreciation_target) * 100) if appreciation_target > 0 else 0
    appr_code_key, appr_code_color, appr_code_label = get_color_code(appreciation_pct)

    # KPI 6: Customer -Complaints
    complaints_count = TransCustomerClaimsInfo.objects.filter(
        (Q(tcc_trip_date__gte=from_date) if from_date else Q()) &
        (Q(tcc_trip_date__lte=to_date) if to_date else Q())
    ).count()
    complaints_achieved = 0 if is_sample_requested else complaints_count
    complaints_pct = round((complaints_achieved / complaint_target) * 100) if complaint_target > 0 else 0
    comp_code_key, comp_code_color, comp_code_label = get_color_code(complaints_pct)

    kpi_rows = [
        {
            'name': 'C-Notes Created',
            'target': str(cnote_target),
            'achieved': str(cnote_achieved),
            'pct': f"{cnote_pct}%",
            'code_color': cnote_code_color,
            'code_label': cnote_code_label,
            'cs_count': cs_count,
            'days_count': working_days_count,
            'is_header': False
        },
        {
            'name': 'Invoice Submitted',
            'target': str(invoice_base_cnotes),
            'cnotes_count': invoice_base_cnotes,
            'achieved': str(invoice_achieved_num),
            'pct': f"{invoice_pct}%",
            'code_color': inv_code_color,
            'code_label': inv_code_label,
            'sla_status': sla_status,
            'sla_badge_text': sla_badge_text,
            'sla_badge_color': sla_badge_color,
            'sla_due_date': sla_due_date_str,
            'cs_count': cs_count,
            'days_count': working_days_count,
            'is_header': False
        },
        {
            'name': 'POD SCAN',
            'target': str(pod_base_trips),
            'cnotes_count': pod_base_trips,
            'closed_trips_count': pod_base_trips,
            'achieved': pod_achieved_display,
            'pct': f"{pod_pct}%",
            'code_color': pod_code_color,
            'code_label': pod_code_label,
            'pending_count': pending_pods,
            'pod_badge_text': pod_badge_text,
            'pod_badge_color': pod_badge_color,
            'pod_status': pod_status,
            'cs_count': cs_count,
            'days_count': working_days_count,
            'is_header': False
        },
        {
            'name': 'SOW, SOP, Ratesheet',
            'target': str(sow_target),
            'achieved': str(sow_achieved),
            'pct': f"{sow_pct}%",
            'code_color': sow_code_color,
            'code_label': sow_code_label,
            'cs_count': cs_count,
            'days_count': working_days_count,
            'is_header': False
        },
        {
            'name': 'Customer -Appreciations',
            'target': str(appreciation_target),
            'achieved': str(appreciation_achieved),
            'pct': f"{appreciation_pct}%",
            'code_color': appr_code_color,
            'code_label': appr_code_label,
            'cs_count': cs_count,
            'days_count': working_days_count,
            'is_header': False
        },
        {
            'name': 'Customer -Complaints',
            'target': str(complaint_target),
            'achieved': str(complaints_achieved),
            'pct': f"{complaints_pct}%",
            'code_color': comp_code_color,
            'code_label': comp_code_label,
            'cs_count': cs_count,
            'days_count': working_days_count,
            'is_header': False
        }
    ]

    funnel_metrics = {
        'veh_requested': veh_requested,
        'veh_not_allotted': veh_not_allotted,
        'veh_allotted': veh_allotted,
        'veh_allotted_no_cnote': veh_allotted_no_cnote,
        'cnotes_created': cnotes_created,
        'not_associated_with_trip': not_associated_with_trip,
        'awaiting_trip_approval': awaiting_trip_approval,
        'trip_started': trip_started,
        'trip_closed': trip_closed,
        'awaiting_trip_settlement': awaiting_trip_settlement,
        'trip_settled': trip_settled,
        'cancellation_without_billing': cancellation_without_billing,
        'cancellation_with_billing': cancellation_with_billing,
        'ready_for_invoice': ready_for_invoice,
        'invoice_completed': invoiced_trips,
        'pod_scanned': pod_scanned_count,
        'reconciliation_total': reconciliation_total,
    }

    allotment_pct = round((veh_allotted / veh_requested) * 100, 1) if veh_requested > 0 else 0
    cnote_conv_pct = round((cnotes_created / veh_allotted) * 100, 1) if veh_allotted > 0 else 0
    trip_start_pct = round((trip_started / cnotes_created) * 100, 1) if cnotes_created > 0 else 0
    pod_comp_pct = round((pod_scanned_count / pod_base_trips) * 100, 1) if pod_base_trips > 0 else 0

    conversion_metrics = {
        'allotment_pct': f"{allotment_pct}%",
        'cnote_conv_pct': f"{cnote_conv_pct}%",
        'trip_start_pct': f"{trip_start_pct}%",
        'pod_comp_pct': f"{pod_comp_pct}%",
    }

    # 3. Revenue & Billing Calculation (zero N+1 queries)
    if is_sample_requested:
        total_revenue = 450000.0
        total_billed = 180000.0
        total_unbilled = 270000.0
        shares = {
            'own': {'name': 'Own', 'total': 90000.0, 'share_pct': '20.0%', 'billed': 45000.0, 'unbilled': 45000.0, 'total_formatted': '₹ 90,000.00', 'billed_formatted': '₹ 45,000.00', 'unbilled_formatted': '₹ 45,000.00', 'trips': 6, 'icon': 'fa-truck-moving', 'color': '#38bdf8'},
            'attached': {'name': 'Attached', 'total': 60000.0, 'share_pct': '13.3%', 'billed': 20000.0, 'unbilled': 40000.0, 'total_formatted': '₹ 60,000.00', 'billed_formatted': '₹ 20,000.00', 'unbilled_formatted': '₹ 40,000.00', 'trips': 4, 'icon': 'fa-link', 'color': '#fbbf24'},
            'market': {'name': 'Market', 'total': 300000.0, 'share_pct': '66.7%', 'billed': 115000.0, 'unbilled': 185000.0, 'total_formatted': '₹ 300,000.00', 'billed_formatted': '₹ 115,000.00', 'unbilled_formatted': '₹ 185,000.00', 'trips': 20, 'icon': 'fa-store', 'color': '#a78bfa'},
        }
    else:
        shares = {
            'own': {'name': 'Own', 'billed': 0.0, 'unbilled': 0.0, 'trips': 0, 'icon': 'fa-truck-moving', 'color': '#38bdf8'},
            'attached': {'name': 'Attached', 'billed': 0.0, 'unbilled': 0.0, 'trips': 0, 'icon': 'fa-link', 'color': '#fbbf24'},
            'market': {'name': 'Market', 'billed': 0.0, 'unbilled': 0.0, 'trips': 0, 'icon': 'fa-store', 'color': '#a78bfa'},
        }

        total_billed = 0.0
        total_unbilled = 0.0
        rm_fallback_trips = []

        for trip in cohort_trips:
            if trip['tc_financestatus_id'] == 11:
                continue
            eid = trip['tr_enquirynumber_id']
            env_rows = env_by_enq.get(eid, ())
            al_list = allotment_map.get(eid, ())
            src_id = trip['tr_vehiclesource_id']
            cat = 'own' if src_id == 1 else ('attached' if src_id == 2 else 'market')

            if trip['id'] in all_invoiced_ids:
                inv_amt = invoices_by_trip.get(trip['id'])
                if inv_amt is None and trip['tr_consignmentnumber_id']:
                    inv_amt = invoices_by_cons.get(trip['tr_consignmentnumber_id'])

                if inv_amt is not None and _safe_num(inv_amt) > 0:
                    val = _safe_num(inv_amt)
                else:
                    val = _calc_billed_trip_invoice_total(trip, env_rows, al_list) or _safe_num(trip['tc_tripcost'])
                total_billed += val
                shares[cat]['billed'] += val
                shares[cat]['trips'] += 1
            else:
                halting_days = _safe_num(trip['tc_no_of_days_halting'])
                if halting_days <= 0:
                    halting_days = 1.0
                tc_tot_cost = _safe_num(trip['tc_total_halting_cost'])
                tc_day_cost = _safe_num(trip['tc_haltingcost'])
                if trip['tc_total_halting_cost_check'] or trip['tc_haltingcost_check']:
                    if tc_tot_cost > 0:
                        halting_val = tc_tot_cost
                    elif tc_day_cost > 0:
                        halting_val = tc_day_cost * halting_days
                    else:
                        halting_val = 0.0
                else:
                    halting_val = 0.0

                is_settled = trip['tc_financestatus_id'] in (7, 9)
                is_special_sell_check = bool(trip['tc_special_sell_check'])
                is_tripcost_check = bool(trip['tc_tripcost_check'])
                needs_rm_fallback = False

                if is_settled:
                    if is_special_sell_check:
                        transport_val = _safe_num(trip['tc_special_sell'])
                        if transport_val <= 0:
                            transport_val = _safe_num(_lookup_env_special_sell(env_rows, trip['tr_vehicletype_id'], trip['tr_vehicletype_placed_id']))
                    elif is_tripcost_check:
                        transport_val = _safe_num(trip['tc_tripcost'])
                        if transport_val <= 0:
                            transport_val = _safe_num(_lookup_env_standard_sell(env_rows, al_list, trip))
                    else:
                        transport_val = 0.0
                else:
                    if is_special_sell_check:
                        transport_val = _safe_num(trip['tc_special_sell'])
                        if transport_val <= 0:
                            transport_val = _safe_num(_lookup_env_special_sell(env_rows, trip['tr_vehicletype_id'], trip['tr_vehicletype_placed_id']))
                    elif is_tripcost_check and _safe_num(trip['tc_tripcost']) > 0:
                        transport_val = _safe_num(trip['tc_tripcost'])
                    else:
                        transport_val = _safe_num(_lookup_allotment_sale_rate_no_rm(env_rows, al_list, trip))
                        if transport_val <= 0 and eid:
                            needs_rm_fallback = True

                extras = (
                    (_safe_num(trip['tc_tollcost']) if trip['tc_tollcost_check'] else 0) +
                    (_safe_num(trip['tc_parkingcost']) if trip['tc_parkingcost_check'] else 0) +
                    (_safe_num(trip['tc_loadingcost']) if trip['tc_loadingcost_check'] else 0) +
                    (_safe_num(trip['tc_unloadingcost']) if trip['tc_unloadingcost_check'] else 0) +
                    halting_val +
                    (_safe_num(trip['tc_rtocost']) if trip['tc_rtocost_check'] else 0) +
                    (_safe_num(trip['tc_weighmentcost']) if trip['tc_weighmentcost_check'] else 0) +
                    (_safe_num(trip['tc_handlingcost']) if trip['tc_handlingcost_check'] else 0) +
                    (_safe_num(trip['tc_cancellation']) if trip['tc_cancellation_check'] else 0)
                )
                if needs_rm_fallback:
                    rm_fallback_trips.append((trip, extras, cat))
                else:
                    row_total = _safe_num(transport_val) + extras
                    if row_total <= 0:
                        row_total = _safe_num(trip['tc_tripcost'])
                    total_unbilled += row_total
                    shares[cat]['unbilled'] += row_total
                    shares[cat]['trips'] += 1

        # Batch RtratemasterInfo fallback only for trips that genuinely missed env & allotment rates
        if rm_fallback_trips:
            rm_cust_ids = set()
            rm_from_ids = set()
            rm_to_ids = set()
            for trip, _, _ in rm_fallback_trips:
                enq = enq_info_map.get(trip['tr_enquirynumber_id'])
                if not enq:
                    continue
                fl = trip['tr_departedlocation_id'] or enq['en_fromlocaion_id']
                tl = trip['tr_reportedlocation_id'] or enq['en_tolocation_id']
                cid = enq['en_customername_id']
                if fl and tl and cid:
                    rm_cust_ids.add(cid)
                    rm_from_ids.add(fl)
                    rm_to_ids.add(tl)

            rm_map = defaultdict(list)
            if rm_cust_ids and rm_from_ids and rm_to_ids:
                for rm in RtratemasterInfo.objects.filter(
                    ro_customer_id__in=rm_cust_ids,
                    ro_fromlocation_id__in=rm_from_ids,
                    ro_tolocation_id__in=rm_to_ids,
                ).values('ro_customer_id', 'ro_fromlocation_id', 'ro_tolocation_id', 'ro_vehicletype_id', 'ro_customerdepartment_id', 'ro_rate'):
                    rm_map[(rm['ro_customer_id'], rm['ro_fromlocation_id'], rm['ro_tolocation_id'])].append(rm)

            for trip, extras, cat in rm_fallback_trips:
                transport_val = 0.0
                enq = enq_info_map.get(trip['tr_enquirynumber_id'])
                if enq:
                    fl = trip['tr_departedlocation_id'] or enq['en_fromlocaion_id']
                    tl = trip['tr_reportedlocation_id'] or enq['en_tolocation_id']
                    vt_id = trip['tr_vehicletype_id'] or trip['tr_vehicletype_placed_id']
                    cid = enq['en_customername_id']
                    dept_id = enq['en_customerdepartment_id']
                    if fl and tl and cid:
                        bucket = rm_map.get((cid, fl, tl), ())
                        matched = None
                        if dept_id:
                            for rm in bucket:
                                if (not vt_id or rm['ro_vehicletype_id'] == vt_id) and rm['ro_customerdepartment_id'] == dept_id:
                                    matched = rm
                                    break
                        if not matched:
                            for rm in bucket:
                                if not vt_id or rm['ro_vehicletype_id'] == vt_id:
                                    matched = rm
                                    break
                        if matched and matched['ro_rate']:
                            transport_val = float(matched['ro_rate'])
                row_total = _safe_num(transport_val) + extras
                if row_total <= 0:
                    row_total = _safe_num(trip['tc_tripcost'])
                total_unbilled += row_total
                shares[cat]['unbilled'] += row_total
                shares[cat]['trips'] += 1

        # Include C-Notes without any trips (in-memory rate lookup)
        for cid, eid in all_cnote_rows:
            if cid not in cohort_cnote_ids or cid in cnotes_with_trip_ids:
                continue
            al_list = allotment_map.get(eid, ())
            rate = 0.0
            src_id = None
            if al_list:
                al = al_list[0]
                src_id = al['va_vehiclesource_id']
                vt_id = al['va_vehicletype_placed_id'] or al['va_vehicletype_id']
                if vt_id:
                    for env in env_by_enq.get(eid, ()):
                        if env['env_vehicletype_id'] == vt_id:
                            rate = float(env['env_special_sale'] or env['env_sale'] or 0)
                            break
                if rate <= 0:
                    rate = _safe_num(al['va_special_sale']) or _safe_num(al['va_sale'])
            total_unbilled += rate
            cat = 'own' if src_id == 1 else ('attached' if src_id == 2 else 'market')
            shares[cat]['unbilled'] += rate
            shares[cat]['trips'] += 1

        total_revenue = total_billed + total_unbilled

        for cat in ['own', 'attached', 'market']:
            cat_tot = shares[cat]['billed'] + shares[cat]['unbilled']
            shares[cat]['total'] = round(cat_tot, 2)
            shares[cat]['billed'] = round(shares[cat]['billed'], 2)
            shares[cat]['unbilled'] = round(shares[cat]['unbilled'], 2)
            shares[cat]['share_pct'] = f"{round((cat_tot / total_revenue) * 100, 1)}%" if total_revenue > 0 else "0.0%"
            shares[cat]['total_formatted'] = f"₹ {cat_tot:,.2f}"
            shares[cat]['billed_formatted'] = f"₹ {shares[cat]['billed']:,.2f}"
            shares[cat]['unbilled_formatted'] = f"₹ {shares[cat]['unbilled']:,.2f}"

    billed_share_pct = round((total_billed / total_revenue) * 100, 1) if total_revenue > 0 else 0.0
    unbilled_share_pct = round((total_unbilled / total_revenue) * 100, 1) if total_revenue > 0 else 0.0

    revenue_metrics = {
        'total_revenue': round(total_revenue, 2),
        'total_billed': round(total_billed, 2),
        'value_unbilled': round(total_unbilled, 2),
        'total_revenue_formatted': f"₹ {total_revenue:,.2f}",
        'total_billed_formatted': f"₹ {total_billed:,.2f}",
        'value_unbilled_formatted': f"₹ {total_unbilled:,.2f}",
        'billed_share_pct': f"{billed_share_pct}%",
        'unbilled_share_pct': f"{unbilled_share_pct}%",
        'share_breakdown': shares,
    }

    # Monthly Calendar & Summary Matrix shared fetches (1 DmrInfo query + 1 SystemAuditLog query)
    for d_key, _eid, _veh in (month_no_cnote_cancelled_pairs - month_cnote_cancelled_pairs):
        if d_key in allotment_by_date:
            allotment_by_date[d_key] = max(allotment_by_date[d_key] - 1, 0)

    trips_by_date = defaultdict(int)
    ready_only_by_date = defaultdict(int)
    invoiced_by_date = defaultdict(int)
    for t in month_trips:
        eid = cnote_enq_map.get(t['tr_consignmentnumber_id'])
        d_key = enq_local_date.get(eid)
        if d_key is not None:
            trips_by_date[d_key] += 1
            inv_cnt = direct_inv_row_counts.get(t['id'], 0)
            if inv_cnt:
                invoiced_by_date[d_key] += inv_cnt
            elif t['tc_financestatus_id'] == 9:
                ready_only_by_date[d_key] += 1

    all_dmr_cust_ids = set()
    for t in month_dmr_trips:
        eid = cnote_enq_map.get(t['tr_consignmentnumber_id'])
        enq = enq_info_map.get(eid)
        if enq and enq['en_customername_id']:
            all_dmr_cust_ids.add(enq['en_customername_id'])
    for t in cohort_dmr_trips:
        enq = enq_info_map.get(t['tr_enquirynumber_id'])
        if enq and enq['en_customername_id']:
            all_dmr_cust_ids.add(enq['en_customername_id'])

    dmr_by_cust = defaultdict(list)
    if all_dmr_cust_ids:
        for cid, sent_at in DmrInfo.objects.filter(dmr_customer_id__in=all_dmr_cust_ids).values_list('dmr_customer_id', 'dmr_sent_at'):
            if sent_at:
                dmr_by_cust[cid].append(
                    timezone.make_aware(sent_at, local_tz) if timezone.is_naive(sent_at) else sent_at
                )

    all_closed_ids = {t['id'] for t in month_closed_trips} | {t['id'] for t in cohort_closed_trips}
    closed_ts_map = _get_trip_closed_timestamps(all_closed_ids)

    daily_sla_counts = defaultdict(lambda: {
        'closed': 0,
        'pod_target': 0, 'pod': 0,
        'rfi_target': 0, 'rfi': 0,
        'dmr_trips': 0, 'dmr_target': 0, 'dmr': 0,
    })
    six_hours = timedelta(hours=6)
    three_days = timedelta(days=3)

    for t in month_closed_trips:
        eid = cnote_enq_map.get(t['tr_consignmentnumber_id'])
        d_key = enq_local_date.get(eid)
        if not d_key:
            continue
        daily_sla_counts[d_key]['closed'] += 1

        close_dt = closed_ts_map.get(str(t['id']))
        if close_dt and timezone.is_naive(close_dt):
            close_dt = timezone.make_aware(close_dt, local_tz)

        # 1. POD (Within 6 hours)
        p_dt = all_pod_upload_map.get(t['tr_tripnumber'])
        pod_met = False
        if p_dt and close_dt:
            if timezone.is_naive(p_dt):
                p_dt = timezone.make_aware(p_dt, local_tz)
            if (p_dt - close_dt) <= six_hours:
                pod_met = True
        if pod_met:
            daily_sla_counts[d_key]['pod_target'] += 1
            daily_sla_counts[d_key]['pod'] += 1
        elif close_dt and now_dt > (close_dt + six_hours):
            daily_sla_counts[d_key]['pod_target'] += 1

        # 2. Ready for Invoice (Within 3 days)
        rfi_met = False
        if t['tc_financestatus_id'] == 9 or t['id'] in all_invoiced_ids:
            upd_dt = t['tr_updated_at']
            if upd_dt and close_dt:
                if timezone.is_naive(upd_dt):
                    upd_dt = timezone.make_aware(upd_dt, local_tz)
                if (upd_dt - close_dt) <= three_days:
                    rfi_met = True
        if rfi_met:
            daily_sla_counts[d_key]['rfi_target'] += 1
            daily_sla_counts[d_key]['rfi'] += 1
        elif close_dt and now_dt > (close_dt + three_days):
            daily_sla_counts[d_key]['rfi_target'] += 1

    # 3. DMR to Customer (Next Day Morning before 10:00 AM) - Calendar
    for t in month_dmr_trips:
        eid = cnote_enq_map.get(t['tr_consignmentnumber_id'])
        enq = enq_info_map.get(eid)
        d_key = enq_local_date.get(eid)
        if not enq or not d_key:
            continue
        daily_sla_counts[d_key]['dmr_trips'] += 1

        dmr_ref_dt = (
            t['tr_unloading_time']
            or t['tr_reporteddate_delivery']
            or t['tr_reporteddate']
            or t['tr_departeddate']
            or t['tr_loading_time']
            or t['tr_created_at']
            or t['tr_updated_at']
        )
        if dmr_ref_dt and timezone.is_naive(dmr_ref_dt):
            dmr_ref_dt = timezone.make_aware(dmr_ref_dt, local_tz)

        cid = enq['en_customername_id']
        if dmr_ref_dt and cid:
            local_ref = timezone.localtime(dmr_ref_dt, local_tz)
            deadline = timezone.make_aware(
                datetime.combine(local_ref.date() + timedelta(days=1), time(10, 0)),
                local_tz
            )
            dmr_met = any(dmr_ref_dt <= sent_dt <= deadline for sent_dt in dmr_by_cust.get(cid, ()))
            if dmr_met:
                daily_sla_counts[d_key]['dmr_target'] += 1
                daily_sla_counts[d_key]['dmr'] += 1
            elif now_dt > deadline:
                daily_sla_counts[d_key]['dmr_target'] += 1

    calendar_map = {}
    for day in range(1, num_days + 1):
        d = date(cal_year, cal_month, day)
        d_str = d.strftime('%Y-%m-%d')
        allotted = allotment_by_date.get(d, 0)
        cnote_cnt = cnotes_by_date.get(d, 0)
        ready = ready_only_by_date.get(d, 0)
        invoiced = invoiced_by_date.get(d, 0)
        sla_c = daily_sla_counts.get(d)
        closed_cnt = sla_c['closed'] if sla_c else 0

        has_activity = (allotted > 0 or cnote_cnt > 0 or trips_by_date.get(d, 0) > 0)
        if has_activity:
            pct_cnote = round((cnote_cnt / allotted) * 100) if allotted > 0 else 0
            pct_pod = round((sla_c['pod'] / sla_c['pod_target']) * 100) if (sla_c and sla_c['pod_target'] > 0) else 0
            pct_rfi = round((sla_c['rfi'] / sla_c['rfi_target']) * 100) if (sla_c and sla_c['rfi_target'] > 0) else 0
            pct_dmr = round((sla_c['dmr'] / sla_c['dmr_target']) * 100) if (sla_c and sla_c['dmr_target'] > 0) else 0

            s_cnote = _score_sla_slab(pct_cnote)
            s_pod = _score_sla_slab(pct_pod)
            s_rfi = _score_sla_slab(pct_rfi)
            s_dmr = _score_sla_slab(pct_dmr)
            consolidated_pct = s_cnote + s_pod + s_rfi + s_dmr

            if consolidated_pct >= 100:
                status = 'green'
            elif consolidated_pct >= 71:
                status = 'yellow'
            elif consolidated_pct >= 51:
                status = 'orange'
            else:
                status = 'red'
        else:
            pct_cnote = pct_pod = pct_rfi = pct_dmr = 0
            s_cnote = s_pod = s_rfi = s_dmr = 0
            consolidated_pct = None
            status = 'none'

        calendar_map[d_str] = {
            'day': day,
            'allotted': max(allotted, trips_by_date.get(d, 0)),
            'cnotes': cnote_cnt,
            'ready': ready,
            'invoiced': invoiced,
            'closed': closed_cnt,
            'pct': consolidated_pct,
            'scores': {
                'cnote': {'pct': pct_cnote, 'pts': s_cnote},
                'pod': {'pct': pct_pod, 'pts': s_pod},
                'rfi': {'pct': pct_rfi, 'pts': s_rfi},
                'dmr': {'pct': pct_dmr, 'pts': s_dmr},
            },
            'status': status
        }

    # Summary Matrix KPIs
    effective_allotted_for_score = max(valid_allotted_count - no_cnote_cancelled_count, 0)
    veh_cancelled_count = veh_cancelled_base + no_cnote_cancelled_count
    effective_not_loaded = max(veh_allotted_no_cnote - no_cnote_cancelled_count, 0)
    cnote_allot_pct = round((cnotes_created / effective_allotted_for_score) * 100) if effective_allotted_for_score > 0 else 0

    pod_target_due = 0
    pod_within_6h = 0
    rfi_target_due = 0
    rfi_within_3d = 0
    dmr_target_due = 0
    dmr_before_10am = 0

    for t in cohort_closed_trips:
        close_dt = closed_ts_map.get(str(t['id']))
        if close_dt and timezone.is_naive(close_dt):
            close_dt = timezone.make_aware(close_dt, local_tz)

        # 1. POD scanned within 6 hours of trip closure
        p_dt = all_pod_upload_map.get(t['tr_tripnumber'])
        pod_met = False
        if p_dt and close_dt:
            if timezone.is_naive(p_dt):
                p_dt = timezone.make_aware(p_dt, local_tz)
            if (p_dt - close_dt) <= six_hours:
                pod_met = True
        if pod_met:
            pod_target_due += 1
            pod_within_6h += 1
        elif close_dt and now_dt > (close_dt + six_hours):
            pod_target_due += 1

        # 2. Ready for Invoice / Invoiced within 3 days of trip closure
        rfi_met = False
        if t['tc_financestatus_id'] == 9 or t['id'] in all_invoiced_ids:
            upd_dt = t['tr_updated_at']
            if upd_dt and close_dt:
                if timezone.is_naive(upd_dt):
                    upd_dt = timezone.make_aware(upd_dt, local_tz)
                if (upd_dt - close_dt) <= three_days:
                    rfi_met = True
        if rfi_met:
            rfi_target_due += 1
            rfi_within_3d += 1
        elif close_dt and now_dt > (close_dt + three_days):
            rfi_target_due += 1

    # 3. DMR sent before next day 10:00 AM - Selected Cohort
    for t in cohort_dmr_trips:
        dmr_ref_dt = (
            t['tr_unloading_time']
            or t['tr_reporteddate_delivery']
            or t['tr_reporteddate']
            or t['tr_departeddate']
            or t['tr_loading_time']
            or t['tr_created_at']
            or t['tr_updated_at']
        )
        if dmr_ref_dt and timezone.is_naive(dmr_ref_dt):
            dmr_ref_dt = timezone.make_aware(dmr_ref_dt, local_tz)

        enq = enq_info_map.get(t['tr_enquirynumber_id'])
        if dmr_ref_dt and enq:
            cid = enq['en_customername_id']
            local_ref = timezone.localtime(dmr_ref_dt, local_tz)
            deadline = timezone.make_aware(
                datetime.combine(local_ref.date() + timedelta(days=1), time(10, 0)),
                local_tz
            )
            dmr_met = any(dmr_ref_dt <= sent_dt <= deadline for sent_dt in dmr_by_cust.get(cid, ()))
            if dmr_met:
                dmr_target_due += 1
                dmr_before_10am += 1
            elif now_dt > deadline:
                dmr_target_due += 1

    pod_sla_pct = round((pod_within_6h / pod_target_due) * 100) if pod_target_due > 0 else 0
    rfi_sla_pct = round((rfi_within_3d / rfi_target_due) * 100) if rfi_target_due > 0 else 0
    dmr_pct = round((dmr_before_10am / dmr_target_due) * 100) if dmr_target_due > 0 else 0

    kpi_summary_table = {
        'cnote_vs_allotted': {
            'summary': f"{cnotes_created} vs {valid_allotted_count}",
            'not_loaded': f"{effective_not_loaded} veh not loaded",
            'cancelled': f"{veh_cancelled_count} veh cancelled",
            'cancelled_no_cnote': no_cnote_cancelled_count,
            'target': valid_allotted_count,
            'actual': cnotes_created,
            'pct': f"{cnote_allot_pct}%",
        },
        'trip_closed_vs_pod': {
            'sla': 'Within 6 hours',
            'target': pod_target_due,
            'actual': pod_within_6h,
            'pct': f"{pod_sla_pct}%",
        },
        'trip_closed_vs_rfi': {
            'sla': 'Within 3 days',
            'target': rfi_target_due,
            'actual': rfi_within_3d,
            'pct': f"{rfi_sla_pct}%",
        },
        'dmr_to_customer': {
            'sla': 'Next Day Morning before 10:00',
            'target': dmr_target_due,
            'actual': dmr_before_10am,
            'pct': f"{dmr_pct}%",
        },
    }

    return JsonResponse({
        'status': 'success',
        'funnel': funnel_metrics,
        'kpi_rows': kpi_rows,
        'revenue_metrics': revenue_metrics,
        'kpi_summary_table': kpi_summary_table,
        'conversion': conversion_metrics,
        'calendar_data': calendar_map,
        'thresholds': {
            'red': '<= 50%',
            'orange': '51% - 70%',
            'yellow': '71% - 99%',
            'green': '100%',
            'blue': '> 100%'
        }
    })


