import calendar
from collections import defaultdict
from datetime import datetime, date, time, timedelta
from django.shortcuts import render
from django.http import JsonResponse
from django.db.models import Sum, Count, Q
from django.utils import timezone

from ..models import (
    Vehicle_allotmentInfo,
    EnquirynoteInfo,
    Enquirynotevehicle,
    CustomerInfo,
    TransInvoiceInfo,
    TripdetailInfo,
    ConsignmentdetailInfo,
    ConsignmentgoodsInfo,
    Location_info,
    User_extInfo,
    Vendor_info,
    MyUser,
    MarketBillInfo,
    AttachedBillInfo
)
from .general_utils import is_tms_manager


def ops_dashboard(request):
    """
    Main entry point for Transport Operations (Ops) Dashboard.
    Placed below CS Dashboard in Home Page navigation.
    """
    first_name = request.session.get('first_name', 'Admin')
    user_id = request.session.get('ses_userID')

    default_branch_id = 'all'
    try:
        bvm_maa_loc = Location_info.objects.filter(loc_name='BVM MAA').first()
        if bvm_maa_loc:
            default_branch_id = str(bvm_maa_loc.id)
    except Exception as e:
        print(f"OPS EMPLOYEES EXCEPTION: {e}")
        import traceback
        traceback.print_exc()

    if user_id:
        try:
            current_user_ext = User_extInfo.objects.get(user_id=user_id)
            if current_user_ext.emp_branch_id:
                default_branch_id = str(current_user_ext.emp_branch_id)
        except Exception:
            pass

    branches = Location_info.objects.all().order_by('loc_name')
    today_dt = timezone.localtime(timezone.now()).date()

    # Operations department representatives ONLY (BVM Trans Solutions pvt ltd desk/allotment staff, excluding Drivers)
    ops_employees = []
    try:
        ops_ext_qs = User_extInfo.objects.filter(
            department__dept_name='Operations',
            emp_organisation__bvm_business__icontains='Trans',
            user__is_active=True,
            is_approved=True,
            linked_customer__isnull=True,
            is_lp_customer=False
        ).exclude(
            emp_designation__des_designation_name='Driver'
        ).select_related('user', 'emp_branch').order_by('user__first_name')

        for ue in ops_ext_qs:
            u = ue.user
            b_id = ue.emp_branch_id if ue.emp_branch else ''
            b_name = ue.emp_branch.loc_name if ue.emp_branch else ''
            full_name = u.get_full_name() or u.first_name
            ops_employees.append({
                'id': u.id,
                'name': full_name,
                'branch_id': b_id,
                'branch_name': b_name,
            })
    except Exception as e:
        print(f"OPS EMPLOYEES EXCEPTION: {e}")

    # Default to Last 30 Days so active operational transactions appear immediately
    default_from_date = today_dt - timedelta(days=30)
    default_to_date = today_dt

    month_start = today_dt.replace(day=1)
    start_of_week = today_dt - timedelta(days=today_dt.weekday())
    end_of_week = start_of_week + timedelta(days=6)
    last_60_start = today_dt - timedelta(days=60)

    iso_year, iso_week, _ = today_dt.isocalendar()

    current_user_id = user_id if user_id else (request.user.id if request.user.is_authenticated else None)

    context = {
        'first_name': first_name,
        'current_user_id': current_user_id,
        'branches': branches,
        'ops_employees': ops_employees,
        'default_branch_id': default_branch_id,
        'today_date': today_dt.strftime('%Y-%m-%d'),
        'default_from_date': default_from_date.strftime('%Y-%m-%d'),
        'default_to_date': default_to_date.strftime('%Y-%m-%d'),
        'current_week_start': start_of_week.strftime('%Y-%m-%d'),
        'current_week_end': end_of_week.strftime('%Y-%m-%d'),
        'month_start_date': month_start.strftime('%Y-%m-%d'),
        'last_30_start_date': default_from_date.strftime('%Y-%m-%d'),
        'last_60_start_date': last_60_start.strftime('%Y-%m-%d'),
        'current_week_number': iso_week,
        'current_month_name': today_dt.strftime('%B %Y'),
    }
    return render(request, "asset_mgt_app/ops_dashboard.html", context)


def get_ops_dashboard_data(request):
    """
    API returning allotment department data and visual insights for the Ops Transport Dashboard:
    1. Top summary KPI insight cards (Single line of 10 cards)
    2. Allotment department particulars data matrix (Takes full left column, AR strictly excluded)
    3. Multi-dimensional visual charts: Fleet Sourcing mix, Funnel dropoff, Vendor utilization
    4. Top vendors breakdown (Shared side-by-side with market logistics)
    5. Lost Customer: Number of vendors who gave vehicles in the past month from selected filter but none in current period
    """
    today_dt = timezone.localtime(timezone.now()).date()

    branch_id = request.GET.get('branch_id', 'all')
    from_date_str = request.GET.get('from_date')
    to_date_str = request.GET.get('to_date')
    scale = request.GET.get('scale', 'branch')
    ops_user_id = request.GET.get('ops_user_id', 'all')
    trip_type = request.GET.get('trip_type', 'all').lower()

    target_ops_id = None
    if ops_user_id and ops_user_id != 'all':
        try:
            target_ops_id = int(ops_user_id)
        except ValueError:
            target_ops_id = None
    elif scale == 'personal':
        ses_uid = request.session.get('ses_userID') or (request.user.id if request.user.is_authenticated else None)
        if ses_uid:
            try:
                target_ops_id = int(ses_uid)
            except ValueError:
                target_ops_id = None

    # Selected period range (default to last 30 days)
    if from_date_str and to_date_str:
        try:
            period_start = datetime.strptime(from_date_str, '%Y-%m-%d').date()
            period_end = datetime.strptime(to_date_str, '%Y-%m-%d').date()
        except Exception:
            period_start = today_dt - timedelta(days=30)
            period_end = today_dt
    else:
        period_start = today_dt - timedelta(days=30)
        period_end = today_dt

    # Month-till-Date (MTD) definition
    if period_start.year == today_dt.year and period_start.month == today_dt.month:
        mtd_start = date(today_dt.year, today_dt.month, 1)
        mtd_end = today_dt
    else:
        mtd_year = period_start.year
        mtd_month = period_start.month
        mtd_start = date(mtd_year, mtd_month, 1)
        _, last_day_of_month = calendar.monthrange(mtd_year, mtd_month)
        mtd_end = date(mtd_year, mtd_month, last_day_of_month)

    iso_year, iso_week, _ = period_end.isocalendar()

    # Branch filters
    branch_user_ids = []
    branch_code = None
    if branch_id and branch_id != 'all':
        branch_loc = Location_info.objects.filter(id=branch_id).only('id', 'loc_name').first()
        if branch_loc and branch_loc.loc_name:
            branch_code = branch_loc.loc_name.split()[-1]
        branch_user_ids = list(User_extInfo.objects.filter(
            emp_branch_id=branch_id,
            user__is_active=True
        ).values_list('user_id', flat=True))

    local_tz = timezone.get_current_timezone()
    now_ops_dt = timezone.localtime(timezone.now(), local_tz)

    def date_bounds_aware(start_d, end_d):
        start_dt = timezone.make_aware(datetime.combine(start_d, time.min), local_tz)
        end_dt_excl = timezone.make_aware(datetime.combine(end_d + timedelta(days=1), time.min), local_tz)
        return start_dt, end_dt_excl

    def to_local_date(dt_val):
        if timezone.is_aware(dt_val):
            return timezone.localtime(dt_val, local_tz).date()
        return dt_val.date()

    def make_aware_local(dt_val):
        if timezone.is_naive(dt_val):
            return timezone.make_aware(dt_val, local_tz)
        return dt_val

    def merge_date_ranges(ranges):
        valid = sorted((s, e) for s, e in ranges if s <= e)
        if not valid:
            return []
        merged = [valid[0]]
        for s, e in valid[1:]:
            prev_s, prev_e = merged[-1]
            if s <= prev_e + timedelta(days=1):
                if e > prev_e:
                    merged[-1] = (prev_s, e)
            else:
                merged.append((s, e))
        return merged

    def apply_branch_and_ops_filter(qs):
        if branch_id and branch_id != 'all':
            b_q = Q(en_assignedto_id__in=branch_user_ids)
            if branch_code:
                b_q |= Q(en_enquirynumber__icontains=branch_code)
            qs = qs.filter(b_q)
        if target_ops_id:
            qs = qs.filter(
                Q(vehicle_allotmentinfo__va_updated_by_id=target_ops_id) |
                Q(en_assignedto_id=target_ops_id)
            ).distinct()
        return qs

    # Date windows
    past_month_start = period_start - timedelta(days=30)
    past_month_end = period_start - timedelta(days=1)
    m_past_month_start = mtd_start - timedelta(days=30)
    m_past_month_end = mtd_start - timedelta(days=1)

    try:
        cal_year = int(request.GET.get('cal_year') or period_end.year)
        cal_month = int(request.GET.get('cal_month') or period_end.month)
    except (TypeError, ValueError):
        cal_year = period_end.year
        cal_month = period_end.month

    _, num_days = calendar.monthrange(cal_year, cal_month)
    cal_month_start = date(cal_year, cal_month, 1)
    cal_month_end = date(cal_year, cal_month, num_days)

    # Fetch all created-date enquiries across merged overlapping windows in ONE lean query
    merged_created_ranges = merge_date_ranges([
        (period_start, period_end),
        (past_month_start, past_month_end),
        (mtd_start, mtd_end),
        (m_past_month_start, m_past_month_end),
        (cal_month_start, cal_month_end),
    ])

    enq_meta_by_id = {}
    p_enq_ids = set()
    past_enq_ids = set()
    m_enq_ids = set()
    m_past_enq_ids = set()
    cal_enq_ids = set()

    if merged_created_ranges:
        range_q = Q()
        for rs, re in merged_created_ranges:
            s_dt, e_dt_excl = date_bounds_aware(rs, re)
            range_q |= Q(en_created_at__gte=s_dt, en_created_at__lt=e_dt_excl)
        created_enq_qs = apply_branch_and_ops_filter(EnquirynoteInfo.objects.filter(range_q))
        for row in created_enq_qs.values(
            'id',
            'en_created_at',
            'en_trip_type_id',
            'en_status_id',
            'en_customername_id',
            'en_pickupdatetime',
            'en_requested_arrival_time',
        ):
            eid = row['id']
            enq_meta_by_id[eid] = row
            c_dt = row['en_created_at']
            if not c_dt:
                continue
            c_date = to_local_date(c_dt)
            if period_start <= c_date <= period_end:
                p_enq_ids.add(eid)
            if past_month_start <= c_date <= past_month_end:
                past_enq_ids.add(eid)
            if mtd_start <= c_date <= mtd_end:
                m_enq_ids.add(eid)
            if m_past_month_start <= c_date <= m_past_month_end:
                m_past_enq_ids.add(eid)
            if cal_month_start <= c_date <= cal_month_end:
                cal_enq_ids.add(eid)

    # Fetch Booking-vs-Allotted enquiries by requested date in ONE lean query
    bva_base_enq_ids = set()
    if period_start <= period_end:
        bva_s_dt, bva_e_dt_excl = date_bounds_aware(period_start, period_end)
        bva_qs = apply_branch_and_ops_filter(
            EnquirynoteInfo.objects.filter(
                Q(en_pickupdatetime__gte=bva_s_dt, en_pickupdatetime__lt=bva_e_dt_excl) |
                Q(
                    en_pickupdatetime__isnull=True,
                    en_requested_arrival_time__gte=bva_s_dt,
                    en_requested_arrival_time__lt=bva_e_dt_excl,
                )
            )
        )
        for row in bva_qs.values(
            'id',
            'en_created_at',
            'en_trip_type_id',
            'en_status_id',
            'en_customername_id',
            'en_pickupdatetime',
            'en_requested_arrival_time',
        ):
            eid = row['id']
            if eid not in enq_meta_by_id:
                enq_meta_by_id[eid] = row
            bva_base_enq_ids.add(eid)

    # Fetch ALL enquiry vehicle quantities once
    all_qty_enq_ids = p_enq_ids | m_enq_ids | bva_base_enq_ids | cal_enq_ids
    enq_qty_by_id = {}
    if all_qty_enq_ids:
        enq_qty_by_id = dict(
            Enquirynotevehicle.objects.filter(env_enquirynumber_id__in=all_qty_enq_ids)
            .values('env_enquirynumber_id')
            .annotate(total=Sum('env_quantity'))
            .values_list('env_enquirynumber_id', 'total')
        )

    def calc_booking_qty(enq_id_set):
        total = 0
        for eid in enq_id_set:
            q_val = enq_qty_by_id.get(eid)
            if q_val is not None:
                total += q_val
        return total if total else len(enq_id_set)

    # Fetch ALL relevant Vehicle_allotmentInfo rows once (narrow columns only)
    all_va_enq_ids = (
        p_enq_ids | past_enq_ids | m_enq_ids | m_past_enq_ids | bva_base_enq_ids | cal_enq_ids
    )
    active_va_by_enq = defaultdict(list)
    canc_cnt_by_enq = defaultdict(int)
    if all_va_enq_ids:
        va_qs = Vehicle_allotmentInfo.objects.filter(va_enquirynumber_id__in=all_va_enq_ids)
        if target_ops_id:
            va_qs = va_qs.filter(va_updated_by_id=target_ops_id)
        for va in va_qs.values(
            'id',
            'va_enquirynumber_id',
            'va_status_id',
            'va_vehiclesource_id',
            'va_vendor_id',
            'va_vendor__vend_name',
            'va_created_at',
        ):
            eid = va['va_enquirynumber_id']
            st_id = va['va_status_id']
            if st_id == 4:
                canc_cnt_by_enq[eid] += 1
                continue
            if st_id == 2:
                continue
            active_va_by_enq[eid].append(va)

    def summarize_allots(enq_id_set):
        placed = 0
        own = 0
        attc = 0
        mkt_local = 0
        mkt_os = 0
        vendors_local = set()
        vendors_os = set()
        all_vendors = set()
        for eid in enq_id_set:
            vas = active_va_by_enq.get(eid)
            if not vas:
                continue
            tt_id = enq_meta_by_id[eid]['en_trip_type_id']
            for va in vas:
                placed += 1
                src = va['va_vehiclesource_id']
                vid = va['va_vendor_id']
                if vid is not None:
                    all_vendors.add(vid)
                if src == 1:
                    own += 1
                elif src == 2:
                    attc += 1
                elif src == 3:
                    if tt_id == 1:
                        mkt_local += 1
                        if vid is not None:
                            vendors_local.add(vid)
                    elif tt_id == 2:
                        mkt_os += 1
                        if vid is not None:
                            vendors_os.add(vid)
        return placed, own, attc, mkt_local, mkt_os, len(vendors_local), len(vendors_os), all_vendors

    # Scoped invoice reconciliation (only for period + MTD consignments/trips/goods — no full-table scans!)
    inv_enq_union = p_enq_ids | m_enq_ids
    p_ready_inv = p_invoiced = 0
    m_ready_inv = m_invoiced = 0
    if inv_enq_union:
        cnotes_qs = ConsignmentdetailInfo.objects.filter(co_enquirynumber_id__in=inv_enq_union)
        if branch_code:
            cnotes_qs = cnotes_qs.filter(co_consignmentnumber__icontains=branch_code)
        p_cnote_ids = set()
        m_cnote_ids = set()
        all_cnote_ids = set()
        for cid, eid in cnotes_qs.values_list('id', 'co_enquirynumber_id'):
            all_cnote_ids.add(cid)
            if eid in p_enq_ids:
                p_cnote_ids.add(cid)
            if eid in m_enq_ids:
                m_cnote_ids.add(cid)

        if all_cnote_ids:
            inv_trip_rows = list(
                TripdetailInfo.objects.filter(tr_consignmentnumber_id__in=all_cnote_ids)
                .values_list('id', 'tr_consignmentnumber_id', 'tc_financestatus_id')
            )
            if inv_trip_rows:
                all_inv_trip_ids_list = [r[0] for r in inv_trip_rows]
                inv_trip_ids = set(
                    TransInvoiceInfo.objects.filter(ti_trip_id__in=all_inv_trip_ids_list)
                    .values_list('ti_trip_id', flat=True)
                )
                inv_cons_ids = set(
                    TransInvoiceInfo.objects.filter(ti_consignment_id__in=all_cnote_ids)
                    .values_list('ti_consignment_id', flat=True)
                )
                goods_to_cons = dict(
                    ConsignmentgoodsInfo.objects.filter(cg_consignmentnumber_id__in=all_cnote_ids)
                    .values_list('id', 'cg_consignmentnumber_id')
                )
                if goods_to_cons:
                    inv_goods_ids = TransInvoiceInfo.objects.filter(
                        ti_goods_id__in=goods_to_cons.keys()
                    ).values_list('ti_goods_id', flat=True)
                    for gid in inv_goods_ids:
                        inv_cons_ids.add(goods_to_cons[gid])

                for tid, cid, fin_status in inv_trip_rows:
                    is_invoiced = (tid in inv_trip_ids) or (cid in inv_cons_ids)
                    if cid in p_cnote_ids:
                        if is_invoiced:
                            p_invoiced += 1
                        elif fin_status == 9:
                            p_ready_inv += 1
                    if cid in m_cnote_ids:
                        if is_invoiced:
                            m_invoiced += 1
                        elif fin_status == 9:
                            m_ready_inv += 1

    # 1. Selected Period Data
    p_booking = calc_booking_qty(p_enq_ids)
    (
        p_placed,
        p_placed_own,
        p_placed_attc,
        p_placed_mkt_local,
        p_placed_mkt_os,
        p_vendors_mkt_local,
        p_vendors_mkt_os,
        current_period_vendors,
    ) = summarize_allots(p_enq_ids)

    p_unplaced = max(p_booking - p_placed, 0)
    p_booking_placed_pct = round((p_placed / p_booking) * 100, 1) if p_booking > 0 else 0.0

    p_total_invoiced_or_ready = p_ready_inv + p_invoiced
    p_pending_billing = max(p_placed - p_total_invoiced_or_ready, 0)
    p_placed_invoiced_pct = round((p_total_invoiced_or_ready / p_placed) * 100, 1) if p_placed > 0 else 0.0

    p_own_share = round((p_placed_own / p_placed) * 100, 1) if p_placed > 0 else 0.0
    p_attc_share = round((p_placed_attc / p_placed) * 100, 1) if p_placed > 0 else 0.0
    p_mkt_local_share = round((p_placed_mkt_local / p_placed) * 100, 1) if p_placed > 0 else 0.0
    p_mkt_os_share = round((p_placed_mkt_os / p_placed) * 100, 1) if p_placed > 0 else 0.0

    p_avg_local_per_vendor = round(p_placed_mkt_local / p_vendors_mkt_local, 1) if p_vendors_mkt_local > 0 else 0.0
    p_avg_os_per_vendor = round(p_placed_mkt_os / p_vendors_mkt_os, 1) if p_vendors_mkt_os > 0 else 0.0

    # Customer dynamics: New Customers (single query for both Period & MTD)
    p_cust_s, p_cust_e = date_bounds_aware(period_start, period_end)
    m_cust_s, m_cust_e = date_bounds_aware(mtd_start, mtd_end)
    p_cust_q = Q(cu_created_at__gte=p_cust_s, cu_created_at__lt=p_cust_e)
    m_cust_q = Q(cu_created_at__gte=m_cust_s, cu_created_at__lt=m_cust_e)
    if target_ops_id:
        p_cust_ids = {enq_meta_by_id[eid]['en_customername_id'] for eid in p_enq_ids if enq_meta_by_id[eid]['en_customername_id'] is not None}
        m_cust_ids = {enq_meta_by_id[eid]['en_customername_id'] for eid in m_enq_ids if enq_meta_by_id[eid]['en_customername_id'] is not None}
        p_cust_q &= Q(id__in=p_cust_ids)
        m_cust_q &= Q(id__in=m_cust_ids)
    cust_agg = CustomerInfo.objects.filter(p_cust_q | m_cust_q).aggregate(
        p_cnt=Count('id', filter=p_cust_q),
        m_cnt=Count('id', filter=m_cust_q),
    )
    p_new_cust = cust_agg['p_cnt'] or 0
    m_new_cust = cust_agg['m_cnt'] or 0

    # Lost Customer (vendors active in past month from selected filter, none in current period)
    past_month_vendors = {
        va['va_vendor_id']
        for eid in past_enq_ids
        for va in active_va_by_enq.get(eid, ())
        if va['va_vendor_id'] is not None
    }
    lost_vendor_ids = past_month_vendors - current_period_vendors
    p_lost_cust = len(lost_vendor_ids)
    lost_vendor_names = (
        list(Vendor_info.objects.filter(id__in=lost_vendor_ids).values_list('vend_name', flat=True)[:10])
        if lost_vendor_ids else []
    )

    # 2. Month-till-Date (MTD) Data (computed purely in memory from fetched sets!)
    m_booking = calc_booking_qty(m_enq_ids)
    (
        m_placed,
        m_placed_own,
        m_placed_attc,
        m_placed_mkt_local,
        m_placed_mkt_os,
        m_vendors_mkt_local,
        m_vendors_mkt_os,
        m_curr_vends,
    ) = summarize_allots(m_enq_ids)

    m_booking_placed_pct = round((m_placed / m_booking) * 100, 1) if m_booking > 0 else 0.0
    m_total_invoiced_or_ready = m_ready_inv + m_invoiced
    m_placed_invoiced_pct = round((m_total_invoiced_or_ready / m_placed) * 100, 1) if m_placed > 0 else 0.0

    m_own_share = round((m_placed_own / m_placed) * 100, 1) if m_placed > 0 else 0.0
    m_attc_share = round((m_placed_attc / m_placed) * 100, 1) if m_placed > 0 else 0.0
    m_mkt_local_share = round((m_placed_mkt_local / m_placed) * 100, 1) if m_placed > 0 else 0.0
    m_mkt_os_share = round((m_placed_mkt_os / m_placed) * 100, 1) if m_placed > 0 else 0.0

    m_past_vends = {
        va['va_vendor_id']
        for eid in m_past_enq_ids
        for va in active_va_by_enq.get(eid, ())
        if va['va_vendor_id'] is not None
    }
    m_lost_cust = len(m_past_vends - m_curr_vends)

    # 3. Top Market Vendors Utilized (Insight Ranking, computed in memory)
    vendor_trips_map = {}
    for eid in p_enq_ids:
        vas = active_va_by_enq.get(eid)
        if not vas:
            continue
        tt_id = enq_meta_by_id[eid]['en_trip_type_id']
        for va in vas:
            if va['va_vehiclesource_id'] != 3 or va['va_vendor_id'] is None:
                continue
            v_name_key = va['va_vendor__vend_name']
            rec = vendor_trips_map.get(v_name_key)
            if rec is None:
                rec = [0, 0, 0]  # total, local, os
                vendor_trips_map[v_name_key] = rec
            rec[0] += 1
            if tt_id == 1:
                rec[1] += 1
            elif tt_id == 2:
                rec[2] += 1

    mkt_total_placed = p_placed_mkt_local + p_placed_mkt_os
    top_vendors_sorted = sorted(
        vendor_trips_map.items(),
        key=lambda item: (-item[1][0], item[0] or '')
    )[:8]

    top_vendors_list = []
    top_vendors_chart_names = []
    top_vendors_chart_counts = []
    for v_name_raw, (tot_t, loc_t, os_t) in top_vendors_sorted:
        v_name = v_name_raw or 'Unknown Vendor'
        top_vendors_list.append({
            'name': v_name,
            'total': tot_t,
            'local': loc_t,
            'os': os_t,
            'share_pct': f"{round((tot_t / mkt_total_placed) * 100, 1)}%" if mkt_total_placed > 0 else "0.0%"
        })
        top_vendors_chart_names.append(v_name[:15])
        top_vendors_chart_counts.append(tot_t)

    # 4. Particulars Matrix (The 10 core allotment department items, AR strictly excluded!)
    particulars_table = [
        {
            'name': 'New Customer On-board',
            'icon': 'fas fa-user-plus',
            'icon_color': '#38bdf8',
            'period_val': str(p_new_cust),
            'mtd_val': str(m_new_cust),
            'insight': f"+{p_new_cust} New Accounts",
            'badge_color': '#38bdf8',
            'badge_bg': 'rgba(56, 189, 248, 0.15)',
            'subtext': 'Direct onboardings'
        },
        {
            'name': 'Lost Customer',
            'icon': 'fas fa-user-minus',
            'icon_color': '#f87171',
            'period_val': str(p_lost_cust),
            'mtd_val': str(m_lost_cust),
            'insight': f"{p_lost_cust} Inactive Vendors",
            'badge_color': '#f87171' if p_lost_cust > 0 else '#10b981',
            'badge_bg': 'rgba(239, 68, 68, 0.15)' if p_lost_cust > 0 else 'rgba(16, 185, 129, 0.15)',
            'subtext': 'Zero vehicles from past month'
        },
        # AR is strictly EXCLUDED as requested
        {
            'name': 'Booking Vs Placed',
            'icon': 'fas fa-truck-loading',
            'icon_color': '#60a5fa',
            'period_val': f"{p_booking_placed_pct:.1f}%",
            'mtd_val': f"{m_booking_placed_pct:.1f}%",
            'insight': f"{p_placed} Placed / {p_booking} Demanded",
            'badge_color': '#10b981' if p_booking_placed_pct >= 90 else '#f59e0b',
            'badge_bg': 'rgba(16, 185, 129, 0.15)' if p_booking_placed_pct >= 90 else 'rgba(245, 158, 11, 0.15)',
            'subtext': f"{p_unplaced} Demands unfulfilled"
        },
        {
            'name': 'Placed Vs Invoiced',
            'icon': 'fas fa-file-invoice-dollar',
            'icon_color': '#06b6d4',
            'period_val': f"{p_placed_invoiced_pct:.1f}%",
            'mtd_val': f"{m_placed_invoiced_pct:.1f}%",
            'insight': f"{p_total_invoiced_or_ready} Invoiced / {p_placed} Placed",
            'badge_color': '#10b981' if p_placed_invoiced_pct >= 80 else '#f59e0b',
            'badge_bg': 'rgba(16, 185, 129, 0.15)' if p_placed_invoiced_pct >= 80 else 'rgba(245, 158, 11, 0.15)',
            'subtext': f"{p_pending_billing} Pending invoicing"
        },
        {
            'name': 'Placed OWN',
            'icon': 'fas fa-truck-moving',
            'icon_color': '#0ea5e9',
            'period_val': f"{p_placed_own} ({p_own_share}%)",
            'mtd_val': f"{m_placed_own} ({m_own_share}%)",
            'insight': f"{p_own_share}% Fleet Share",
            'badge_color': '#38bdf8',
            'badge_bg': 'rgba(14, 165, 233, 0.15)',
            'subtext': 'Company owned assets'
        },
        {
            'name': 'Placed ATTC',
            'icon': 'fas fa-link',
            'icon_color': '#f59e0b',
            'period_val': f"{p_placed_attc} ({p_attc_share}%)",
            'mtd_val': f"{m_placed_attc} ({m_attc_share}%)",
            'insight': f"{p_attc_share}% Fleet Share",
            'badge_color': '#f59e0b',
            'badge_bg': 'rgba(245, 158, 11, 0.15)',
            'subtext': 'Contract attached fleet'
        },
        {
            'name': 'Placed MKT (Local)',
            'icon': 'fas fa-city',
            'icon_color': '#10b981',
            'period_val': f"{p_placed_mkt_local} ({p_mkt_local_share}%)",
            'mtd_val': f"{m_placed_mkt_local} ({m_mkt_local_share}%)",
            'insight': f"{p_mkt_local_share}% Fleet Share",
            'badge_color': '#10b981',
            'badge_bg': 'rgba(16, 185, 129, 0.15)',
            'subtext': f"{p_avg_local_per_vendor} trips/vendor"
        },
        {
            'name': 'Placed MKT (OS)',
            'icon': 'fas fa-road',
            'icon_color': '#a855f7',
            'period_val': f"{p_placed_mkt_os} ({p_mkt_os_share}%)",
            'mtd_val': f"{m_placed_mkt_os} ({m_mkt_os_share}%)",
            'insight': f"{p_mkt_os_share}% Fleet Share",
            'badge_color': '#a855f7',
            'badge_bg': 'rgba(168, 85, 247, 0.15)',
            'subtext': f"{p_avg_os_per_vendor} trips/vendor"
        },
        {
            'name': 'MKT (Local) No of vendors used',
            'icon': 'fas fa-store-alt',
            'icon_color': '#6366f1',
            'period_val': str(p_vendors_mkt_local),
            'mtd_val': str(m_vendors_mkt_local),
            'insight': f"{p_vendors_mkt_local} Distinct Vendors",
            'badge_color': '#818cf8',
            'badge_bg': 'rgba(99, 102, 241, 0.15)',
            'subtext': f"{p_avg_local_per_vendor} avg load/vendor"
        },
        {
            'name': 'MKT (OS) No of vendors used',
            'icon': 'fas fa-warehouse',
            'icon_color': '#14b8a6',
            'period_val': str(p_vendors_mkt_os),
            'mtd_val': str(m_vendors_mkt_os),
            'insight': f"{p_vendors_mkt_os} Distinct Vendors",
            'badge_color': '#2dd4bf',
            'badge_bg': 'rgba(20, 184, 166, 0.15)',
            'subtext': f"{p_avg_os_per_vendor} avg load/vendor"
        },
    ]

    # Top highlight cards
    top_cards = {
        'booking_placed_rate': f"{p_booking_placed_pct:.1f}%",
        'booking_placed_sub': f"{p_placed} Placed / {p_booking} Demanded",
        'placed_invoiced_rate': f"{p_placed_invoiced_pct:.1f}%",
        'placed_invoiced_sub': f"{p_total_invoiced_or_ready} Invoiced / {p_placed} Placed",
        'placed_own': p_placed_own,
        'placed_own_pct': f"{p_own_share}%",
        'placed_attc': p_placed_attc,
        'placed_attc_pct': f"{p_attc_share}%",
        'placed_mkt_local': p_placed_mkt_local,
        'placed_mkt_local_pct': f"{p_mkt_local_share}%",
        'placed_mkt_os': p_placed_mkt_os,
        'placed_mkt_os_pct': f"{p_mkt_os_share}%",
        'vendors_mkt_local': p_vendors_mkt_local,
        'vendors_mkt_os': p_vendors_mkt_os,
        'new_customers': p_new_cust,
        'lost_customers': p_lost_cust,
        'total_placed': p_placed,
        'total_demanded': p_booking,
    }

    # Chart 1: Fleet Sourcing Breakdown
    chart_sourcing = {
        'labels': ['Placed OWN', 'Placed ATTC', 'Placed MKT (Local)', 'Placed MKT (OS)'],
        'data': [p_placed_own, p_placed_attc, p_placed_mkt_local, p_placed_mkt_os],
        'colors': ['rgba(14, 165, 233, 0.88)', 'rgba(245, 158, 11, 0.88)', 'rgba(16, 185, 129, 0.88)', 'rgba(168, 85, 247, 0.88)'],
        'border_colors': ['#0ea5e9', '#f59e0b', '#10b981', '#a855f7'],
    }

    # Chart 2: Fulfillment & Invoicing Multi-stage Conversion Funnel
    chart_funnel = {
        'labels': ['1. Demanded Bookings', '2. Placed Allotments', '3. Invoiced / Ready'],
        'data': [p_booking, p_placed, p_total_invoiced_or_ready],
        'colors': ['rgba(59, 130, 246, 0.85)', 'rgba(14, 165, 233, 0.85)', 'rgba(6, 182, 212, 0.85)'],
        'border_colors': ['#3b82f6', '#0ea5e9', '#06b6d4'],
        'fulfillment_pct': p_booking_placed_pct,
        'invoicing_pct': p_placed_invoiced_pct
    }

    # Chart 3: Market Logistics Local vs OS Comparison
    chart_market_comp = {
        'labels': ['Market Local', 'Market Outstation (OS)'],
        'placed': [p_placed_mkt_local, p_placed_mkt_os],
        'vendors': [p_vendors_mkt_local, p_vendors_mkt_os],
        'avg_per_vendor': [p_avg_local_per_vendor, p_avg_os_per_vendor],
        'placed_colors': ['rgba(16, 185, 129, 0.85)', 'rgba(168, 85, 247, 0.85)'],
        'placed_borders': ['#10b981', '#a855f7'],
        'vendor_colors': ['rgba(99, 102, 241, 0.85)', 'rgba(20, 184, 166, 0.85)'],
        'vendor_borders': ['#6366f1', '#14b8a6']
    }

    # Chart 4: Top Vendors Breakdown
    chart_top_vendors = {
        'labels': top_vendors_chart_names,
        'data': top_vendors_chart_counts
    }

    # Operations SLA & Performance Meters (8-Meter Grid, filtered by Local / Outstation toggle)
    if trip_type == 'local':
        sla_enq_ids = {eid for eid in p_enq_ids if enq_meta_by_id[eid]['en_trip_type_id'] == 1}
        bva_enq_ids = {eid for eid in bva_base_enq_ids if enq_meta_by_id[eid]['en_trip_type_id'] == 1}
    elif trip_type == 'outstation':
        sla_enq_ids = {eid for eid in p_enq_ids if enq_meta_by_id[eid]['en_trip_type_id'] == 2}
        bva_enq_ids = {eid for eid in bva_base_enq_ids if enq_meta_by_id[eid]['en_trip_type_id'] == 2}
    else:
        sla_enq_ids = p_enq_ids
        bva_enq_ids = bva_base_enq_ids

    # 1. BOOKING NOTE vs VEHICLE ALLOTTED
    bva_booking = calc_booking_qty(bva_enq_ids)
    bva_actual = sum(len(active_va_by_enq.get(eid, ())) for eid in bva_enq_ids)
    bva_target = bva_actual if (bva_booking == 0 and bva_actual > 0) else bva_booking
    bva_unable = max(bva_target - bva_actual, 0)
    bva_pct = round((bva_actual / bva_target) * 100) if bva_target > 0 else 0
    bva_cancelled_count = sum(canc_cnt_by_enq.get(eid, 0) for eid in bva_enq_ids)

    # Detailed list of Enquiries for Booking vs Allotted modal (Past / Present / Future split-up)
    future_created_enq_ids = set()
    for eid in sla_enq_ids:
        meta = enq_meta_by_id[eid]
        pu_dt = meta['en_pickupdatetime']
        req_arr_dt = meta['en_requested_arrival_time']
        if pu_dt:
            if to_local_date(pu_dt) > today_dt:
                future_created_enq_ids.add(eid)
        elif req_arr_dt:
            if to_local_date(req_arr_dt) > today_dt:
                future_created_enq_ids.add(eid)

    modal_enq_ids = bva_enq_ids | future_created_enq_ids

    unplaced_enquiries = []
    booking_enquiries = []
    bva_split_counts = {'past': 0, 'present': 0, 'future': 0}
    unplaced_split_counts = {'past': 0, 'present': 0, 'future': 0}
    customer_cancelled_count = 0

    if modal_enq_ids:
        modal_rows = (
            EnquirynoteInfo.objects.filter(id__in=modal_enq_ids)
            .values(
                'id',
                'en_enquirynumber',
                'en_customername__cu_name',
                'en_customer_new_name',
                'en_fromlocaion__place_name',
                'en_tolocation__place_name',
                'en_status_id',
                'en_status__status_title',
                'en_assignedto_id',
                'en_assignedto__first_name',
                'en_assignedto__last_name',
                'en_assignedto__username',
                'en_created_at',
                'en_pickupdatetime',
                'en_requested_arrival_time',
            )
            .order_by('-en_pickupdatetime', '-en_created_at')
        )
        for e in modal_rows:
            eid = e['id']
            dem_q = enq_qty_by_id.get(eid) or 1
            plc_q = len(active_va_by_enq.get(eid, ()))
            canc_q = canc_cnt_by_enq.get(eid, 0)
            pend_q = max(dem_q - plc_q - canc_q, 0)
            cust_name = e['en_customername__cu_name'] if e['en_customername__cu_name'] else (e['en_customer_new_name'] or 'N/A')
            from_loc = e['en_fromlocaion__place_name'] or '-'
            to_loc = e['en_tolocation__place_name'] or '-'
            if e['en_assignedto_id'] is not None:
                full_name = f"{e['en_assignedto__first_name'] or ''} {e['en_assignedto__last_name'] or ''}".strip()
                assigned_name = full_name or e['en_assignedto__username']
            else:
                assigned_name = 'Unassigned'
            created_str = timezone.localtime(e['en_created_at'], local_tz).strftime('%d-%m-%Y %H:%M') if e['en_created_at'] else '-'
            req_dt_raw = e['en_pickupdatetime'] or e['en_requested_arrival_time']
            if req_dt_raw:
                req_dt_loc = timezone.localtime(req_dt_raw, local_tz) if timezone.is_aware(req_dt_raw) else req_dt_raw
                req_date_only = req_dt_loc.date()
                req_date_str = req_dt_loc.strftime('%d-%m-%Y %H:%M')
            else:
                req_date_only = today_dt
                req_date_str = '-'

            if req_date_only < today_dt:
                t_bucket = 'past'
            elif req_date_only == today_dt:
                t_bucket = 'present'
            else:
                t_bucket = 'future'
            bva_split_counts[t_bucket] += 1

            row_obj = {
                'enquiry_no': e['en_enquirynumber'] or f'ENQ-{eid}',
                'customer': cust_name,
                'route': f"{from_loc} -> {to_loc}",
                'demanded': dem_q,
                'placed': plc_q,
                'cancelled': canc_q,
                'pending': pend_q,
                'status': e['en_status__status_title'] or 'Open',
                'assigned_to': assigned_name,
                'created_at': created_str,
                'req_date': req_date_str,
                'time_bucket': t_bucket,
            }
            booking_enquiries.append(row_obj)
            st_id = e['en_status_id']
            if st_id in (8, 9, 10):
                if pend_q > 0:
                    customer_cancelled_count += pend_q
            elif pend_q > 0 and st_id != 5:
                unplaced_split_counts[t_bucket] += pend_q
                if t_bucket != 'future':
                    unplaced_enquiries.append(row_obj)

    # 2. ONTIME PLACEMENT (computed in memory for ALL, LOCAL, and OUTSTATION in one pass)
    def calc_otp_for_enqs(enq_id_set):
        tot = 0
        ok = 0
        for eid in enq_id_set:
            vas = active_va_by_enq.get(eid)
            if not vas:
                continue
            meta = enq_meta_by_id[eid]
            req_dt = meta['en_pickupdatetime'] or meta['en_requested_arrival_time']
            if not req_dt:
                continue
            r_dt = make_aware_local(req_dt)
            for va in vas:
                va_c = va['va_created_at']
                if va_c:
                    tot += 1
                    if make_aware_local(va_c) <= r_dt:
                        ok += 1
        return tot, ok

    otp_target, otp_actual = calc_otp_for_enqs(sla_enq_ids)
    otp_pct = round((otp_actual / otp_target) * 100) if otp_target > 0 else 0

    # 3 & 4. Fetch ALL TripdetailInfo rows for period + calendar ONCE (narrow columns only, no DISTINCT over full row!)
    trip_enq_union = p_enq_ids | cal_enq_ids
    p_trips_all = []
    cal_trips_all = []
    if trip_enq_union:
        for t in TripdetailInfo.objects.filter(tr_enquirynumber_id__in=trip_enq_union).values(
            'id',
            'tr_enquirynumber_id',
            'tr_tripnumber',
            'tr_vehiclesource_id',
            'tr_vehiclenumber',
            'tr_category_id',
            'tr_unloading_time',
            'tr_reporteddate_delivery',
            'tr_reporteddate',
            'tr_reporteddate_pickup',
            'tr_reportedkm_pickup',
            'tr_reportedkm_delivery',
            'tr_departedkm',
            'tr_reportedkm',
            'tr_departeddate',
            'tr_created_at',
        ):
            eid = t['tr_enquirynumber_id']
            if eid in p_enq_ids:
                p_trips_all.append(t)
            if eid in cal_enq_ids:
                cal_trips_all.append(t)

    # Vendor Bill lookup maps (kept unfiltered so delayed/backdated bills are never missed)
    mb_map = {}
    for mb in MarketBillInfo.objects.values_list('mb_selected_trips', 'mb_bill_date', 'mb_created_at'):
        sel_trips, b_date, b_created = mb
        if sel_trips:
            for tid in str(sel_trips).split(','):
                tid = tid.strip()
                if tid and tid not in mb_map:
                    mb_map[tid] = (b_date, b_created)

    ab_map = {}
    for ab in AttachedBillInfo.objects.values_list('ab_selected_trips', 'ab_bill_date', 'ab_created_at'):
        sel_trips, b_date, b_created = ab
        if sel_trips:
            for tno in str(sel_trips).split(','):
                tno = tno.strip()
                if tno and tno not in ab_map:
                    ab_map[tno] = (b_date, b_created)

    def calc_vbs_for_trips(trips_iterable):
        closed_cnt = 0
        target = 0
        actual = 0
        for t in trips_iterable:
            src_id = t['tr_vehiclesource_id']
            if src_id not in (2, 3):
                continue
            close_dt = t['tr_unloading_time'] or t['tr_reporteddate_delivery'] or t['tr_reporteddate']
            if not close_dt:
                continue
            close_dt = make_aware_local(close_dt)
            closed_cnt += 1
            if now_ops_dt > (close_dt + timedelta(days=3)):
                target += 1
            bill_pair = mb_map.get(str(t['id'])) if src_id == 3 else ab_map.get(t['tr_tripnumber'])
            if bill_pair:
                b_date, b_created = bill_pair
                if b_date:
                    if (b_date - timezone.localtime(close_dt, local_tz).date()) <= timedelta(days=3):
                        actual += 1
                elif b_created:
                    if (make_aware_local(b_created) - close_dt) <= timedelta(days=3):
                        actual += 1
        pct = round((actual / target) * 100) if target > 0 else (100 if closed_cnt > 0 else 0)
        return closed_cnt, target, actual, pct

    if trip_type == 'local':
        p_trips_filtered = [t for t in p_trips_all if enq_meta_by_id[t['tr_enquirynumber_id']]['en_trip_type_id'] == 1]
    elif trip_type == 'outstation':
        p_trips_filtered = [t for t in p_trips_all if enq_meta_by_id[t['tr_enquirynumber_id']]['en_trip_type_id'] == 2]
    else:
        p_trips_filtered = p_trips_all

    vbs_closed_cnt, vbs_target, vbs_actual, vbs_pct = calc_vbs_for_trips(p_trips_filtered)

    # Top 4 SLA Local / Outstation Split-up (computed purely in memory — 0 extra DB queries!)
    def calc_top4_splitup(tt_id_val):
        s_bva_enq_ids = {eid for eid in bva_base_enq_ids if enq_meta_by_id[eid]['en_trip_type_id'] == tt_id_val}
        s_enq_ids = {eid for eid in p_enq_ids if enq_meta_by_id[eid]['en_trip_type_id'] == tt_id_val}
        s_booking = calc_booking_qty(s_bva_enq_ids)
        s_placed = sum(len(active_va_by_enq.get(eid, ())) for eid in s_bva_enq_ids)
        s_bva_target = s_placed if (s_booking == 0 and s_placed > 0) else s_booking
        s_bva_pct = round((s_placed / s_bva_target) * 100) if s_bva_target > 0 else 0

        s_otp_target, s_otp_actual = calc_otp_for_enqs(s_enq_ids)
        s_otp_pct = round((s_otp_actual / s_otp_target) * 100) if s_otp_target > 0 else 0

        s_trips = [t for t in p_trips_all if enq_meta_by_id[t['tr_enquirynumber_id']]['en_trip_type_id'] == tt_id_val]
        _, s_vbs_target, s_vbs_actual, s_vbs_pct = calc_vbs_for_trips(s_trips)

        return {
            'booking_vs_allotted': {'target': s_bva_target, 'actual': s_placed, 'pct': f"{s_bva_pct}%"},
            'ontime_placement': {'target': s_otp_target, 'actual': s_otp_actual, 'pct': f"{s_otp_pct}%"},
            'departure_arrival': {'target': 'N/A', 'actual': 'N/A', 'pct': 'N/A', 'is_na': True},
            'vendor_bill': {'target': s_vbs_target, 'actual': s_vbs_actual, 'pct': f"{s_vbs_pct}%"},
        }

    top4_splitup = {
        'local': calc_top4_splitup(1),
        'outstation': calc_top4_splitup(2),
    }

    # 5-8. OWN & ATTC VEHICLE UTILIZATION (reusing p_trips_all — 0 extra DB queries!)
    working_days = sum(
        1 for i in range((period_end - period_start).days + 1)
        if (period_start + timedelta(days=i)).weekday() != 6
    )

    def calc_veh_km_overall(src_id, daily_km_target=92):
        veh_stats = {}
        total_km = 0
        for t in p_trips_all:
            if t['tr_vehiclesource_id'] != src_id:
                continue
            v = (t['tr_vehiclenumber'] or '').strip()
            if not v:
                continue
            if v not in veh_stats:
                veh_stats[v] = {
                    'vehicle_no': v,
                    'local_km': 0,
                    'outstation_km': 0,
                    'total_km': 0,
                    'local_trips': 0,
                    'outstation_trips': 0,
                    'total_trips': 0,
                    'daily_km': defaultdict(float),
                }
            pu_km = t['tr_reportedkm_pickup'] or 0
            del_km = t['tr_reportedkm_delivery'] or 0
            dep_km = t['tr_departedkm'] or 0
            rep_km = t['tr_reportedkm'] or 0
            cat_id = t['tr_category_id']

            if cat_id in (2, 3) and pu_km and rep_km and rep_km >= pu_km:
                trip_km = rep_km - pu_km
            elif pu_km and del_km and del_km >= pu_km:
                trip_km = del_km - pu_km
            elif dep_km and rep_km and rep_km >= dep_km:
                trip_km = rep_km - dep_km
            elif pu_km and rep_km and rep_km >= pu_km:
                trip_km = rep_km - pu_km
            else:
                trip_km = 0

            meta = enq_meta_by_id.get(t['tr_enquirynumber_id'])
            tt_id = meta['en_trip_type_id'] if meta else None
            veh_stats[v]['total_trips'] += 1
            if tt_id == 1:
                veh_stats[v]['local_trips'] += 1
            elif tt_id == 2:
                veh_stats[v]['outstation_trips'] += 1

            dt = t['tr_departeddate'] or t['tr_created_at'] or (meta['en_created_at'] if meta else None)
            d_val = to_local_date(dt) if dt else period_start

            # Guard against single-trip odometer entry typos (> 10,000 KM)
            if 0 < trip_km <= 10000:
                total_km += trip_km
                veh_stats[v]['total_km'] += trip_km
                veh_stats[v]['daily_km'][d_val] += trip_km
                if tt_id == 1:
                    veh_stats[v]['local_km'] += trip_km
                elif tt_id == 2:
                    veh_stats[v]['outstation_km'] += trip_km
            else:
                veh_stats[v]['daily_km'][d_val] += 0

        vehicles_list = []
        completed_cnt = 0
        for v_data in veh_stats.values():
            t_km = round(v_data['total_km'])
            d_map = v_data['daily_km']
            active_days = len(d_map)
            days_reached = sum(1 for k_val in d_map.values() if k_val >= daily_km_target)
            is_comp = days_reached > 0
            if is_comp:
                completed_cnt += 1
            vehicles_list.append({
                'vehicle_no': v_data['vehicle_no'],
                'local_km': round(v_data['local_km']),
                'outstation_km': round(v_data['outstation_km']),
                'total_km': t_km,
                'local_trips': v_data['local_trips'],
                'outstation_trips': v_data['outstation_trips'],
                'total_trips': v_data['total_trips'],
                'days_reached': days_reached,
                'active_days': active_days,
                'completed': is_comp,
            })
        vehicles_list.sort(key=lambda x: (-x['days_reached'], -x['total_km'], x['vehicle_no']))

        veh_cnt = len(vehicles_list)
        km_pct = round((completed_cnt / veh_cnt) * 100) if veh_cnt > 0 else 0
        return {
            'target': veh_cnt,
            'actual': completed_cnt,
            'pct': f"{km_pct}%",
            'total_km': round(total_km),
            'veh_count': veh_cnt,
            'km_threshold': daily_km_target,
            'working_days': working_days,
            'vehicles': vehicles_list,
            'weightage': '25%'
        }

    def calc_veh_trip_idx(src_id, trip_idx_target):
        trip_cnt = sum(1 for t in p_trips_filtered if t['tr_vehiclesource_id'] == src_id)
        trip_idx = round(working_days / trip_cnt, 2) if trip_cnt > 0 else 0.0
        idx_pct = round((trip_idx / trip_idx_target) * 100) if trip_idx_target > 0 else 0
        return {
            'target': trip_idx_target,
            'actual': trip_idx,
            'pct': f"{idx_pct}%",
            'trip_count': trip_cnt,
            'working_days': working_days,
            'weightage': '25%'
        }

    own_km_util = calc_veh_km_overall(1, 92)
    attc_km_util = calc_veh_km_overall(2, 92)
    own_idx_util = calc_veh_trip_idx(1, 1.5)
    attc_idx_util = calc_veh_trip_idx(2, 1.8)

    ops_sla_matrix = {
        'trip_type': trip_type,
        'booking_vs_allotted': {
            'summary': f"{bva_actual} vs {bva_target}",
            'unable': f"{bva_unable} pending",
            'target': bva_target,
            'actual': bva_actual,
            'pct': f"{bva_pct}%",
            'weightage': '25%',
            'unplaced_enquiries': unplaced_enquiries,
            'booking_enquiries': booking_enquiries,
            'split_counts': bva_split_counts,
            'unplaced_split_counts': unplaced_split_counts,
            'unable_to_place_count': unplaced_split_counts['past'] + unplaced_split_counts['present'] + unplaced_split_counts['future'],
            'cancelled_count': bva_cancelled_count,
            'customer_cancelled_count': customer_cancelled_count
        },
        'ontime_placement': {
            'sla': 'Allotted <= Req. Date/Time',
            'target': otp_target,
            'actual': otp_actual,
            'pct': f"{otp_pct}%",
            'weightage': '25%'
        },
        'departure_arrival': {
            'sla': 'Trip Departure vs Arrival (On-time/Delay)',
            'target': 'N/A',
            'actual': 'N/A',
            'pct': 'N/A',
            'is_na': True,
            'weightage': '25%'
        },
        'vendor_bill': {
            'sla': 'Within 3 days',
            'target': vbs_target,
            'actual': vbs_actual,
            'pct': f"{vbs_pct}%",
            'weightage': '25%'
        },
        'own_util_km': own_km_util,
        'own_util_trip_idx': own_idx_util,
        'attc_util_km': attc_km_util,
        'attc_util_trip_idx': attc_idx_util,
        'splitup': top4_splitup
    }

    period_hdr = f"Selected Period ({period_start.strftime('%d %b')} - {period_end.strftime('%d %b %Y')})"
    mtd_hdr = f"Month till Date ({mtd_start.strftime('%d %b')} - {mtd_end.strftime('%d %b %Y')})"

    # Monthly Calendar Map (computed purely in memory — 0 extra DB queries!)
    def score_sla_slab(pct_val):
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

    cal_daily_demanded = defaultdict(int)
    cal_daily_cancelled = defaultdict(int)
    cal_daily_placed = defaultdict(int)
    cal_daily_tg_ok = defaultdict(int)

    for eid in cal_enq_ids:
        enq = enq_meta_by_id[eid]
        c_dt = enq['en_created_at']
        if c_dt:
            d_key = to_local_date(c_dt)
            qty = enq_qty_by_id.get(eid) or 1
            cal_daily_demanded[d_key] += qty
            if enq['en_status_id'] in (8, 9, 10):
                cal_daily_cancelled[d_key] += qty

        vas = active_va_by_enq.get(eid)
        if vas:
            en_trip_type = enq['en_trip_type_id']
            limit = timedelta(hours=2) if en_trip_type == 1 else timedelta(hours=6)
            for va in vas:
                va_c = va['va_created_at']
                ref_dt = c_dt if c_dt else va_c
                if not ref_dt:
                    continue
                va_d_key = to_local_date(ref_dt)
                cal_daily_placed[va_d_key] += 1
                if c_dt and va_c:
                    if (make_aware_local(va_c) - make_aware_local(c_dt)) <= limit:
                        cal_daily_tg_ok[va_d_key] += 1

    cal_daily_otp_tot = defaultdict(int)
    cal_daily_otp_ok = defaultdict(int)
    cal_daily_vbs_closed = defaultdict(int)
    cal_daily_vbs_tot = defaultdict(int)
    cal_daily_vbs_ok = defaultdict(int)

    for t in cal_trips_all:
        enq = enq_meta_by_id.get(t['tr_enquirynumber_id'])
        if not enq or not enq['en_created_at']:
            continue
        d_key = to_local_date(enq['en_created_at'])
        placed_dt = t['tr_reporteddate'] or t['tr_reporteddate_pickup']
        pickup_dt = enq['en_pickupdatetime']
        if pickup_dt and placed_dt:
            cal_daily_otp_tot[d_key] += 1
            if make_aware_local(placed_dt) <= make_aware_local(pickup_dt):
                cal_daily_otp_ok[d_key] += 1
        src_id = t['tr_vehiclesource_id']
        if src_id in (2, 3):
            close_dt = t['tr_unloading_time'] or t['tr_reporteddate_delivery'] or t['tr_reporteddate']
            if close_dt:
                close_dt = make_aware_local(close_dt)
                cal_daily_vbs_closed[d_key] += 1
                if now_ops_dt > (close_dt + timedelta(days=3)):
                    cal_daily_vbs_tot[d_key] += 1
                bill_pair = mb_map.get(str(t['id'])) if src_id == 3 else ab_map.get(t['tr_tripnumber'])
                if bill_pair:
                    b_date, b_created = bill_pair
                    if b_date:
                        if (b_date - timezone.localtime(close_dt, local_tz).date()) <= timedelta(days=3):
                            cal_daily_vbs_ok[d_key] += 1
                    elif b_created:
                        if (make_aware_local(b_created) - close_dt) <= timedelta(days=3):
                            cal_daily_vbs_ok[d_key] += 1

    calendar_map = {}
    for day in range(1, num_days + 1):
        d = date(cal_year, cal_month, day)
        d_str = d.strftime('%Y-%m-%d')
        demanded_d = cal_daily_demanded.get(d, 0)
        placed_d = cal_daily_placed.get(d, 0)
        if demanded_d == 0 and placed_d > 0:
            demanded_d = placed_d

        has_activity = (demanded_d > 0 or placed_d > 0 or cal_daily_otp_tot.get(d, 0) > 0)
        if has_activity:
            pct_booking = round((placed_d / demanded_d) * 100) if demanded_d > 0 else 0
            pct_tg = round((cal_daily_tg_ok.get(d, 0) / placed_d) * 100) if placed_d > 0 else 0
            otp_t = cal_daily_otp_tot.get(d, 0)
            pct_otp = round((cal_daily_otp_ok.get(d, 0) / otp_t) * 100) if otp_t > 0 else 0
            vbs_t = cal_daily_vbs_tot.get(d, 0)
            vbs_c = cal_daily_vbs_closed.get(d, 0)
            pct_vbs = round((cal_daily_vbs_ok.get(d, 0) / vbs_t) * 100) if vbs_t > 0 else (100 if vbs_c > 0 else 0)

            s_booking = score_sla_slab(pct_booking)
            s_tg = score_sla_slab(pct_tg)
            s_otp = score_sla_slab(pct_otp)
            s_vbs = score_sla_slab(pct_vbs)
            consolidated_pct = s_booking + s_tg + s_otp + s_vbs

            if consolidated_pct >= 100:
                status = 'green'
            elif consolidated_pct >= 71:
                status = 'yellow'
            elif consolidated_pct >= 51:
                status = 'orange'
            else:
                status = 'red'
        else:
            pct_booking = pct_tg = pct_otp = pct_vbs = 0
            s_booking = s_tg = s_otp = s_vbs = 0
            consolidated_pct = None
            status = 'none'

        calendar_map[d_str] = {
            'day': day,
            'status': status,
            'pct': consolidated_pct,
            'scores': {
                'booking': {'pct': pct_booking, 'pts': s_booking},
                'time_gap': {'pct': pct_tg, 'pts': s_tg},
                'ontime': {'pct': pct_otp, 'pts': s_otp},
                'vendor_bill': {'pct': pct_vbs, 'pts': s_vbs},
            }
        }

    return JsonResponse({
        'status': 'success',
        'period_header': period_hdr,
        'mtd_header': mtd_hdr,
        'week_number': iso_week,
        'top_cards': top_cards,
        'particulars_table': particulars_table,
        'ops_sla_matrix': ops_sla_matrix,
        'calendar_data': calendar_map,
        'chart_sourcing': chart_sourcing,
        'chart_funnel': chart_funnel,
        'chart_market_comp': chart_market_comp,
        'chart_top_vendors': chart_top_vendors,
        'top_vendors_list': top_vendors_list,
        'lost_vendors_list': lost_vendor_names
    })
