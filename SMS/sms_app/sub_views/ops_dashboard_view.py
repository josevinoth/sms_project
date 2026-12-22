import calendar
from collections import defaultdict
from datetime import datetime, date, timedelta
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
        branch_loc = Location_info.objects.filter(id=branch_id).first()
        if branch_loc and branch_loc.loc_name:
            branch_code = branch_loc.loc_name.split()[-1]
        branch_user_ids = list(User_extInfo.objects.filter(
            emp_branch_id=branch_id,
            user__is_active=True
        ).values_list('user_id', flat=True))

    def filter_enquiries(start_d, end_d):
        qs = EnquirynoteInfo.objects.filter(
            en_created_at__date__gte=start_d,
            en_created_at__date__lte=end_d
        )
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

    def filter_enquiries_by_req_date(start_d, end_d):
        qs = EnquirynoteInfo.objects.filter(
            Q(en_pickupdatetime__date__gte=start_d, en_pickupdatetime__date__lte=end_d) |
            Q(en_pickupdatetime__isnull=True, en_requested_arrival_time__date__gte=start_d, en_requested_arrival_time__date__lte=end_d)
        )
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

    def filter_allots(enquiries_qs):
        qs = Vehicle_allotmentInfo.objects.filter(
            va_enquirynumber__in=enquiries_qs
        ).exclude(va_status_id__in=[2, 4])
        if target_ops_id:
            qs = qs.filter(va_updated_by_id=target_ops_id)
        return qs

    # Invoice reconciliation strictly matching CS KPI Dashboard / Billing Pipeline logic
    invoiced_trip_ids = list(TransInvoiceInfo.objects.filter(
        ti_trip__isnull=False
    ).values_list('ti_trip_id', flat=True))

    invoiced_cons_ids = TransInvoiceInfo.objects.filter(
        ti_consignment__isnull=False
    ).values_list('ti_consignment_id', flat=True)

    trips_from_cons = TripdetailInfo.objects.filter(
        tr_consignmentnumber_id__in=invoiced_cons_ids
    ).values_list('id', flat=True)

    invoiced_goods_ids = TransInvoiceInfo.objects.filter(
        ti_goods__isnull=False
    ).values_list('ti_goods_id', flat=True)

    cons_from_goods = ConsignmentgoodsInfo.objects.filter(
        id__in=invoiced_goods_ids
    ).values_list('cg_consignmentnumber_id', flat=True)

    trips_from_goods = TripdetailInfo.objects.filter(
        tr_consignmentnumber_id__in=cons_from_goods
    ).values_list('id', flat=True)

    all_invoiced_ids = set(invoiced_trip_ids) | set(trips_from_cons) | set(trips_from_goods)

    def calc_invoicing_metrics(enquiries_qs):
        cnotes_qs = ConsignmentdetailInfo.objects.filter(
            co_enquirynumber__in=enquiries_qs
        ).distinct()
        if branch_code:
            cnotes_qs = cnotes_qs.filter(co_consignmentnumber__icontains=branch_code)

        trips_qs = TripdetailInfo.objects.filter(
            tr_consignmentnumber__in=cnotes_qs
        ).distinct()

        non_inv = trips_qs.exclude(id__in=all_invoiced_ids)
        ready_inv = non_inv.filter(tc_financestatus_id=9).count()
        inv_done = trips_qs.filter(id__in=all_invoiced_ids).count()
        return ready_inv, inv_done, ready_inv + inv_done

    # 1. Selected Period Data
    p_enquiries = filter_enquiries(period_start, period_end)
    p_allots = filter_allots(p_enquiries)

    # Booking (Demanded)
    p_booking = Enquirynotevehicle.objects.filter(
        env_enquirynumber__in=p_enquiries
    ).aggregate(total=Sum('env_quantity'))['total']
    if p_booking is None or p_booking == 0:
        p_booking = p_enquiries.count()

    p_placed = p_allots.count()
    p_unplaced = max(p_booking - p_placed, 0)
    p_booking_placed_pct = round((p_placed / p_booking) * 100, 1) if p_booking > 0 else 0.0

    # Invoiced trips linked to period enquiries/allotments (Ready for Invoice + Invoiced Completed)
    p_ready_inv, p_invoiced, p_total_invoiced_or_ready = calc_invoicing_metrics(p_enquiries)
    p_pending_billing = max(p_placed - p_total_invoiced_or_ready, 0)
    p_placed_invoiced_pct = round((p_total_invoiced_or_ready / p_placed) * 100, 1) if p_placed > 0 else 0.0

    # Fleet source breakdowns (OWN, ATTC, MKT Local, MKT OS)
    p_placed_own = p_allots.filter(va_vehiclesource_id=1).count()
    p_placed_attc = p_allots.filter(va_vehiclesource_id=2).count()
    p_placed_mkt_local = p_allots.filter(va_vehiclesource_id=3, va_enquirynumber__en_trip_type_id=1).count()
    p_placed_mkt_os = p_allots.filter(va_vehiclesource_id=3, va_enquirynumber__en_trip_type_id=2).count()

    p_own_share = round((p_placed_own / p_placed) * 100, 1) if p_placed > 0 else 0.0
    p_attc_share = round((p_placed_attc / p_placed) * 100, 1) if p_placed > 0 else 0.0
    p_mkt_local_share = round((p_placed_mkt_local / p_placed) * 100, 1) if p_placed > 0 else 0.0
    p_mkt_os_share = round((p_placed_mkt_os / p_placed) * 100, 1) if p_placed > 0 else 0.0

    # Distinct vendors used
    p_vendors_mkt_local = p_allots.filter(
        va_vehiclesource_id=3,
        va_enquirynumber__en_trip_type_id=1,
        va_vendor__isnull=False
    ).values('va_vendor').distinct().count()

    p_vendors_mkt_os = p_allots.filter(
        va_vehiclesource_id=3,
        va_enquirynumber__en_trip_type_id=2,
        va_vendor__isnull=False
    ).values('va_vendor').distinct().count()

    p_avg_local_per_vendor = round(p_placed_mkt_local / p_vendors_mkt_local, 1) if p_vendors_mkt_local > 0 else 0.0
    p_avg_os_per_vendor = round(p_placed_mkt_os / p_vendors_mkt_os, 1) if p_vendors_mkt_os > 0 else 0.0

    # Customer dynamics: New Customers
    if target_ops_id:
        p_cust_qs = CustomerInfo.objects.filter(
            id__in=p_enquiries.values_list('en_customername_id', flat=True),
            cu_created_at__date__gte=period_start,
            cu_created_at__date__lte=period_end
        )
    else:
        p_cust_qs = CustomerInfo.objects.filter(
            cu_created_at__date__gte=period_start,
            cu_created_at__date__lte=period_end
        )
    p_new_cust = p_cust_qs.count()

    # Lost Customer: Defined strictly as the number of vendors who gave vehicles in the past month from selected filter,
    # but did not provide any vehicles in the current selected filter period
    past_month_start = period_start - timedelta(days=30)
    past_month_end = period_start - timedelta(days=1)

    past_month_enquiries = filter_enquiries(past_month_start, past_month_end)
    past_month_allots = filter_allots(past_month_enquiries).filter(va_vendor__isnull=False)
    past_month_vendors = set(past_month_allots.values_list('va_vendor_id', flat=True))

    current_period_allots = p_allots.filter(va_vendor__isnull=False)
    current_period_vendors = set(current_period_allots.values_list('va_vendor_id', flat=True))

    lost_vendor_ids = past_month_vendors - current_period_vendors
    p_lost_cust = len(lost_vendor_ids)
    lost_vendor_names = list(Vendor_info.objects.filter(id__in=lost_vendor_ids).values_list('vend_name', flat=True)[:10])

    # 2. Month-till-Date (MTD) Data
    m_enquiries = filter_enquiries(mtd_start, mtd_end)
    m_allots = filter_allots(m_enquiries)

    m_booking = Enquirynotevehicle.objects.filter(
        env_enquirynumber__in=m_enquiries
    ).aggregate(total=Sum('env_quantity'))['total']
    if m_booking is None or m_booking == 0:
        m_booking = m_enquiries.count()

    m_placed = m_allots.count()
    m_booking_placed_pct = round((m_placed / m_booking) * 100, 1) if m_booking > 0 else 0.0

    m_ready_inv, m_invoiced, m_total_invoiced_or_ready = calc_invoicing_metrics(m_enquiries)
    m_placed_invoiced_pct = round((m_total_invoiced_or_ready / m_placed) * 100, 1) if m_placed > 0 else 0.0

    m_placed_own = m_allots.filter(va_vehiclesource_id=1).count()
    m_placed_attc = m_allots.filter(va_vehiclesource_id=2).count()
    m_placed_mkt_local = m_allots.filter(va_vehiclesource_id=3, va_enquirynumber__en_trip_type_id=1).count()
    m_placed_mkt_os = m_allots.filter(va_vehiclesource_id=3, va_enquirynumber__en_trip_type_id=2).count()

    m_own_share = round((m_placed_own / m_placed) * 100, 1) if m_placed > 0 else 0.0
    m_attc_share = round((m_placed_attc / m_placed) * 100, 1) if m_placed > 0 else 0.0
    m_mkt_local_share = round((m_placed_mkt_local / m_placed) * 100, 1) if m_placed > 0 else 0.0
    m_mkt_os_share = round((m_placed_mkt_os / m_placed) * 100, 1) if m_placed > 0 else 0.0

    m_vendors_mkt_local = m_allots.filter(
        va_vehiclesource_id=3,
        va_enquirynumber__en_trip_type_id=1,
        va_vendor__isnull=False
    ).values('va_vendor').distinct().count()

    m_vendors_mkt_os = m_allots.filter(
        va_vehiclesource_id=3,
        va_enquirynumber__en_trip_type_id=2,
        va_vendor__isnull=False
    ).values('va_vendor').distinct().count()

    if target_ops_id:
        m_new_cust = CustomerInfo.objects.filter(
            id__in=m_enquiries.values_list('en_customername_id', flat=True),
            cu_created_at__date__gte=mtd_start,
            cu_created_at__date__lte=mtd_end
        ).count()
    else:
        m_new_cust = CustomerInfo.objects.filter(
            cu_created_at__date__gte=mtd_start,
            cu_created_at__date__lte=mtd_end
        ).count()

    # MTD Lost Customer (vendors from month prior to mtd_start not active in MTD)
    m_past_month_start = mtd_start - timedelta(days=30)
    m_past_month_end = mtd_start - timedelta(days=1)
    m_past_enquiries = filter_enquiries(m_past_month_start, m_past_month_end)
    m_past_vends = set(filter_allots(m_past_enquiries).filter(va_vendor__isnull=False).values_list('va_vendor_id', flat=True))
    m_curr_vends = set(m_allots.filter(va_vendor__isnull=False).values_list('va_vendor_id', flat=True))
    m_lost_cust = len(m_past_vends - m_curr_vends)

    # 3. Top Market Vendors Utilized (Insight Ranking)
    top_vendors_qs = p_allots.filter(
        va_vehiclesource_id=3,
        va_vendor__isnull=False
    ).values('va_vendor__vend_name').annotate(
        total_trips=Count('id'),
        local_trips=Count('id', filter=Q(va_enquirynumber__en_trip_type_id=1)),
        os_trips=Count('id', filter=Q(va_enquirynumber__en_trip_type_id=2))
    ).order_by('-total_trips')[:8]

    top_vendors_list = []
    top_vendors_chart_names = []
    top_vendors_chart_counts = []
    for tv in top_vendors_qs:
        v_name = tv['va_vendor__vend_name'] or 'Unknown Vendor'
        top_vendors_list.append({
            'name': v_name,
            'total': tv['total_trips'],
            'local': tv['local_trips'],
            'os': tv['os_trips'],
            'share_pct': f"{round((tv['total_trips'] / (p_placed_mkt_local + p_placed_mkt_os)) * 100, 1)}%" if (p_placed_mkt_local + p_placed_mkt_os) > 0 else "0.0%"
        })
        top_vendors_chart_names.append(v_name[:15])
        top_vendors_chart_counts.append(tv['total_trips'])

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

    # Top highlight cards: Display the selected period values of the particulars (matching filter and CS Dashboard)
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

    # Chart 1: Fleet Sourcing Breakdown (Matching KPI Cards 3, 4, 5, 6: Ocean Slate Blue, Warm Topaz Gold, Emerald Green, Imperial Purple)
    chart_sourcing = {
        'labels': ['Placed OWN', 'Placed ATTC', 'Placed MKT (Local)', 'Placed MKT (OS)'],
        'data': [p_placed_own, p_placed_attc, p_placed_mkt_local, p_placed_mkt_os],
        'colors': ['rgba(14, 165, 233, 0.88)', 'rgba(245, 158, 11, 0.88)', 'rgba(16, 185, 129, 0.88)', 'rgba(168, 85, 247, 0.88)'],
        'border_colors': ['#0ea5e9', '#f59e0b', '#10b981', '#a855f7'],
    }

    # Chart 2: Fulfillment & Invoicing Multi-stage Conversion Funnel (Matching KPI Cards 1, 3, 2: Royal Sapphire, Ocean Slate Blue, Cyan Arctic Teal)
    chart_funnel = {
        'labels': ['1. Demanded Bookings', '2. Placed Allotments', '3. Invoiced / Ready'],
        'data': [p_booking, p_placed, p_total_invoiced_or_ready],
        'colors': ['rgba(59, 130, 246, 0.85)', 'rgba(14, 165, 233, 0.85)', 'rgba(6, 182, 212, 0.85)'],
        'border_colors': ['#3b82f6', '#0ea5e9', '#06b6d4'],
        'fulfillment_pct': p_booking_placed_pct,
        'invoicing_pct': p_placed_invoiced_pct
    }

    # Chart 3: Market Logistics Local vs OS Comparison (Matching KPI Cards 5, 6, 7, 8)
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
    local_tz = timezone.get_current_timezone()
    if trip_type == 'local':
        m_enquiries = p_enquiries.filter(en_trip_type_id=1)
        m_allots = p_allots.filter(va_enquirynumber__en_trip_type_id=1)
        m_booking = Enquirynotevehicle.objects.filter(
            env_enquirynumber__in=m_enquiries
        ).aggregate(total=Sum('env_quantity'))['total']
        if m_booking is None or m_booking == 0:
            m_booking = m_enquiries.count()
        m_placed = m_allots.count()
    elif trip_type == 'outstation':
        m_enquiries = p_enquiries.filter(en_trip_type_id=2)
        m_allots = p_allots.filter(va_enquirynumber__en_trip_type_id=2)
        m_booking = Enquirynotevehicle.objects.filter(
            env_enquirynumber__in=m_enquiries
        ).aggregate(total=Sum('env_quantity'))['total']
        if m_booking is None or m_booking == 0:
            m_booking = m_enquiries.count()
        m_placed = m_allots.count()
    else:
        m_enquiries = p_enquiries
        m_allots = p_allots
        m_booking = p_booking
        m_placed = p_placed

    # 1. BOOKING NOTE vs VEHICLE ALLOTTED (Target & Actual based on Enquiry Requested Date)
    bva_base_enq = filter_enquiries_by_req_date(period_start, period_end)
    if trip_type == 'local':
        bva_enquiries = bva_base_enq.filter(en_trip_type_id=1)
    elif trip_type == 'outstation':
        bva_enquiries = bva_base_enq.filter(en_trip_type_id=2)
    else:
        bva_enquiries = bva_base_enq
    bva_allots = filter_allots(bva_enquiries)

    bva_booking = Enquirynotevehicle.objects.filter(
        env_enquirynumber__in=bva_enquiries
    ).aggregate(total=Sum('env_quantity'))['total']
    if bva_booking is None or bva_booking == 0:
        bva_booking = bva_enquiries.count()
    bva_actual = bva_allots.count()
    bva_target = bva_actual if (bva_booking == 0 and bva_actual > 0) else bva_booking
    bva_unable = max(bva_target - bva_actual, 0)
    bva_pct = round((bva_actual / bva_target) * 100) if bva_target > 0 else 0

    # Detailed list of Enquiries for Booking vs Allotted modal (Past / Present / Future split-up)
    future_created_enq = m_enquiries.filter(
        Q(en_pickupdatetime__date__gt=today_dt) |
        Q(en_pickupdatetime__isnull=True, en_requested_arrival_time__date__gt=today_dt)
    )
    modal_enq_qs = (bva_enquiries | future_created_enq).distinct()
    modal_allots_qs = filter_allots(modal_enq_qs)

    p_enq_qty_map = dict(
        Enquirynotevehicle.objects.filter(env_enquirynumber__in=modal_enq_qs)
        .values('env_enquirynumber_id')
        .annotate(total=Sum('env_quantity'))
        .values_list('env_enquirynumber_id', 'total')
    )
    p_va_cnt_map = dict(
        modal_allots_qs.values('va_enquirynumber_id')
        .annotate(cnt=Count('id'))
        .values_list('va_enquirynumber_id', 'cnt')
    )
    cancelled_va_qs = Vehicle_allotmentInfo.objects.filter(
        va_enquirynumber__in=modal_enq_qs,
        va_status_id=4
    )
    if target_ops_id:
        cancelled_va_qs = cancelled_va_qs.filter(va_updated_by_id=target_ops_id)
    p_va_canc_map = dict(
        cancelled_va_qs.values('va_enquirynumber_id')
        .annotate(cnt=Count('id'))
        .values_list('va_enquirynumber_id', 'cnt')
    )
    bva_canc_qs = Vehicle_allotmentInfo.objects.filter(
        va_enquirynumber__in=bva_enquiries,
        va_status_id=4
    )
    if target_ops_id:
        bva_canc_qs = bva_canc_qs.filter(va_updated_by_id=target_ops_id)
    bva_cancelled_count = bva_canc_qs.count()

    unplaced_enquiries = []
    booking_enquiries = []
    bva_split_counts = {'past': 0, 'present': 0, 'future': 0}
    unplaced_split_counts = {'past': 0, 'present': 0, 'future': 0}
    customer_cancelled_count = 0

    for e in modal_enq_qs.select_related(
        'en_customername', 'en_status', 'en_assignedto', 'en_fromlocaion', 'en_tolocation'
    ).order_by('-en_pickupdatetime', '-en_created_at'):
        dem_q = p_enq_qty_map.get(e.id) or 1
        plc_q = p_va_cnt_map.get(e.id) or 0
        canc_q = p_va_canc_map.get(e.id) or 0
        pend_q = max(dem_q - plc_q - canc_q, 0)
        cust_name = e.en_customername.cu_name if e.en_customername else (e.en_customer_new_name or 'N/A')
        from_loc = e.en_fromlocaion.place_name if e.en_fromlocaion else '-'
        to_loc = e.en_tolocation.place_name if e.en_tolocation else '-'
        assigned_name = (e.en_assignedto.get_full_name() or e.en_assignedto.username) if e.en_assignedto else 'Unassigned'
        created_str = timezone.localtime(e.en_created_at, local_tz).strftime('%d-%m-%Y %H:%M') if e.en_created_at else '-'
        req_dt_raw = e.en_pickupdatetime or e.en_requested_arrival_time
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
            'enquiry_no': e.en_enquirynumber or f'ENQ-{e.id}',
            'customer': cust_name,
            'route': f"{from_loc} -> {to_loc}",
            'demanded': dem_q,
            'placed': plc_q,
            'cancelled': canc_q,
            'pending': pend_q,
            'status': e.en_status.status_title if e.en_status else 'Open',
            'assigned_to': assigned_name,
            'created_at': created_str,
            'req_date': req_date_str,
            'time_bucket': t_bucket,
        }
        booking_enquiries.append(row_obj)
        if e.en_status_id in (8, 9, 10):
            if pend_q > 0:
                customer_cancelled_count += pend_q
        elif pend_q > 0 and e.en_status_id != 5:
            unplaced_split_counts[t_bucket] += pend_q
            if t_bucket != 'future':
                unplaced_enquiries.append(row_obj)

    # 2. ONTIME PLACEMENT (VEH REQ. vs VEH PLACED - Count of allotted vehicles placed <= requested date & time)
    otp_target = 0
    otp_actual = 0
    for a in m_allots.select_related('va_enquirynumber'):
        enq = a.va_enquirynumber
        if not enq:
            continue
        req_dt = enq.en_pickupdatetime or enq.en_requested_arrival_time
        if req_dt and a.va_created_at:
            va_dt = timezone.make_aware(a.va_created_at, local_tz) if timezone.is_naive(a.va_created_at) else a.va_created_at
            r_dt = timezone.make_aware(req_dt, local_tz) if timezone.is_naive(req_dt) else req_dt
            otp_target += 1
            if va_dt <= r_dt:
                otp_actual += 1
    otp_pct = round((otp_actual / otp_target) * 100) if otp_target > 0 else 0

    # 3. DEPARTURE vs ARRIVAL (On-time/Delay) - Pending logic update (N/A)
    p_trips_list = list(TripdetailInfo.objects.filter(tr_enquirynumber__in=m_enquiries).select_related('tr_enquirynumber').distinct())

    # 4. VENDOR BILL SUBMISSION (Within 3 days of trip closure)
    mb_map = {}
    for mb in MarketBillInfo.objects.values('mb_selected_trips', 'mb_bill_date', 'mb_created_at'):
        if mb['mb_selected_trips']:
            for tid in str(mb['mb_selected_trips']).split(','):
                tid = tid.strip()
                if tid and tid not in mb_map:
                    mb_map[tid] = (mb['mb_bill_date'], mb['mb_created_at'])
    ab_map = {}
    for ab in AttachedBillInfo.objects.values('ab_selected_trips', 'ab_bill_date', 'ab_created_at'):
        if ab['ab_selected_trips']:
            for tno in str(ab['ab_selected_trips']).split(','):
                tno = tno.strip()
                if tno and tno not in ab_map:
                    ab_map[tno] = (ab['ab_bill_date'], ab['ab_created_at'])

    vbs_closed_cnt = 0
    vbs_target = 0
    vbs_actual = 0
    now_ops_dt = timezone.localtime(timezone.now(), local_tz)
    for t in p_trips_list:
        if t.tr_vehiclesource_id not in (2, 3):
            continue
        close_dt = t.tr_unloading_time or t.tr_reporteddate_delivery or t.tr_reporteddate
        if not close_dt:
            continue
        if timezone.is_naive(close_dt):
            close_dt = timezone.make_aware(close_dt, local_tz)
        vbs_closed_cnt += 1
        if now_ops_dt > (close_dt + timedelta(days=3)):
            vbs_target += 1
        bill_pair = mb_map.get(str(t.id)) if t.tr_vehiclesource_id == 3 else ab_map.get(t.tr_tripnumber)
        if bill_pair:
            b_date, b_created = bill_pair
            if b_date:
                if (b_date - timezone.localtime(close_dt, local_tz).date()) <= timedelta(days=3):
                    vbs_actual += 1
            elif b_created:
                if timezone.is_naive(b_created):
                    b_created = timezone.make_aware(b_created, local_tz)
                if (b_created - close_dt) <= timedelta(days=3):
                    vbs_actual += 1
    vbs_pct = round((vbs_actual / vbs_target) * 100) if vbs_target > 0 else (100 if vbs_closed_cnt > 0 else 0)

    def calc_top4_splitup(tt_id_val):
        s_bva_enq = bva_base_enq.filter(en_trip_type_id=tt_id_val)
        s_bva_allots = filter_allots(s_bva_enq)
        s_enq = p_enquiries.filter(en_trip_type_id=tt_id_val)
        s_allots = p_allots.filter(va_enquirynumber__en_trip_type_id=tt_id_val)
        s_booking = Enquirynotevehicle.objects.filter(env_enquirynumber__in=s_bva_enq).aggregate(total=Sum('env_quantity'))['total']
        if s_booking is None or s_booking == 0:
            s_booking = s_bva_enq.count()
        s_placed = s_bva_allots.count()
        s_bva_target = s_placed if (s_booking == 0 and s_placed > 0) else s_booking
        s_bva_pct = round((s_placed / s_bva_target) * 100) if s_bva_target > 0 else 0

        s_otp_target, s_otp_actual = 0, 0
        for a in s_allots.select_related('va_enquirynumber'):
            enq = a.va_enquirynumber
            if not enq:
                continue
            req_dt = enq.en_pickupdatetime or enq.en_requested_arrival_time
            if req_dt and a.va_created_at:
                va_dt = timezone.make_aware(a.va_created_at, local_tz) if timezone.is_naive(a.va_created_at) else a.va_created_at
                r_dt = timezone.make_aware(req_dt, local_tz) if timezone.is_naive(req_dt) else req_dt
                s_otp_target += 1
                if va_dt <= r_dt:
                    s_otp_actual += 1
        s_otp_pct = round((s_otp_actual / s_otp_target) * 100) if s_otp_target > 0 else 0

        s_trips = TripdetailInfo.objects.filter(tr_enquirynumber__in=s_enq, tr_vehiclesource_id__in=[2, 3]).distinct()
        s_vbs_closed, s_vbs_target, s_vbs_actual = 0, 0, 0
        for t in s_trips:
            close_dt = t.tr_unloading_time or t.tr_reporteddate_delivery or t.tr_reporteddate
            if not close_dt:
                continue
            if timezone.is_naive(close_dt):
                close_dt = timezone.make_aware(close_dt, local_tz)
            s_vbs_closed += 1
            if now_ops_dt > (close_dt + timedelta(days=3)):
                s_vbs_target += 1
            bill_pair = mb_map.get(str(t.id)) if t.tr_vehiclesource_id == 3 else ab_map.get(t.tr_tripnumber)
            if bill_pair:
                b_date, b_created = bill_pair
                if b_date:
                    if (b_date - timezone.localtime(close_dt, local_tz).date()) <= timedelta(days=3):
                        s_vbs_actual += 1
                elif b_created:
                    if timezone.is_naive(b_created):
                        b_created = timezone.make_aware(b_created, local_tz)
                    if (b_created - close_dt) <= timedelta(days=3):
                        s_vbs_actual += 1
        s_vbs_pct = round((s_vbs_actual / s_vbs_target) * 100) if s_vbs_target > 0 else (100 if s_vbs_closed > 0 else 0)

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

    # 5-8. OWN & ATTC VEHICLE UTILIZATION (KM >= 2375 Vehicle Count & Working-Days/Trips Index)
    working_days = sum(
        1 for i in range((period_end - period_start).days + 1)
        if (period_start + timedelta(days=i)).weekday() != 6
    )

    # 5-8. OWN & ATTC VEHICLE UTILIZATION
    # KM Utilization (>= 2375 KM) is ALWAYS overall (unfiltered by Local/Outstation toggle) with per-vehicle Local/OS splitup
    p_all_trips_for_km = list(
        TripdetailInfo.objects.filter(
            tr_enquirynumber__in=p_enquiries,
            tr_vehiclesource_id__in=[1, 2]
        ).select_related('tr_enquirynumber').distinct()
    )

    def calc_veh_km_overall(src_id, daily_km_target=92):
        sub_trips = [t for t in p_all_trips_for_km if t.tr_vehiclesource_id == src_id]
        veh_stats = {}
        total_km = 0
        for t in sub_trips:
            v = (t.tr_vehiclenumber or '').strip()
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
            pu_km = t.tr_reportedkm_pickup or 0
            del_km = t.tr_reportedkm_delivery or 0
            dep_km = t.tr_departedkm or 0
            rep_km = t.tr_reportedkm or 0

            if t.tr_category_id in (2, 3) and pu_km and rep_km and rep_km >= pu_km:
                trip_km = rep_km - pu_km
            elif pu_km and del_km and del_km >= pu_km:
                trip_km = del_km - pu_km
            elif dep_km and rep_km and rep_km >= dep_km:
                trip_km = rep_km - dep_km
            elif pu_km and rep_km and rep_km >= pu_km:
                trip_km = rep_km - pu_km
            else:
                trip_km = 0

            tt_id = t.tr_enquirynumber.en_trip_type_id if t.tr_enquirynumber else None
            veh_stats[v]['total_trips'] += 1
            if tt_id == 1:
                veh_stats[v]['local_trips'] += 1
            elif tt_id == 2:
                veh_stats[v]['outstation_trips'] += 1

            dt = t.tr_departeddate or t.tr_created_at or (t.tr_enquirynumber.en_created_at if t.tr_enquirynumber else None)
            d_val = (timezone.localtime(dt, local_tz).date() if timezone.is_aware(dt) else dt.date()) if dt else period_start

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
        trip_cnt = sum(1 for t in p_trips_list if t.tr_vehiclesource_id == src_id)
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

    # Monthly Calendar Map (Ops Consolidated 4-SLA Scoring)
    try:
        cal_year = int(request.GET.get('cal_year') or period_end.year)
        cal_month = int(request.GET.get('cal_month') or period_end.month)
    except (TypeError, ValueError):
        cal_year = period_end.year
        cal_month = period_end.month

    _, num_days = calendar.monthrange(cal_year, cal_month)
    cal_month_start = date(cal_year, cal_month, 1)
    cal_month_end = date(cal_year, cal_month, num_days)

    cal_enquiries = filter_enquiries(cal_month_start, cal_month_end)
    cal_allots = filter_allots(cal_enquiries)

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
    enq_qty_map = dict(
        Enquirynotevehicle.objects.filter(env_enquirynumber__in=cal_enquiries)
        .values('env_enquirynumber_id')
        .annotate(q=Sum('env_quantity'))
        .values_list('env_enquirynumber_id', 'q')
    )
    for enq in cal_enquiries:
        if not enq.en_created_at:
            continue
        d_key = timezone.localtime(enq.en_created_at, local_tz).date() if timezone.is_aware(enq.en_created_at) else enq.en_created_at.date()
        qty = enq_qty_map.get(enq.id) or 1
        cal_daily_demanded[d_key] += qty
        if enq.en_status_id in (8, 9, 10):
            cal_daily_cancelled[d_key] += qty

    cal_daily_placed = defaultdict(int)
    cal_daily_tg_ok = defaultdict(int)
    for a in cal_allots.select_related('va_enquirynumber'):
        enq = a.va_enquirynumber
        ref_dt = enq.en_created_at if (enq and enq.en_created_at) else a.va_created_at
        if not ref_dt:
            continue
        d_key = timezone.localtime(ref_dt, local_tz).date() if timezone.is_aware(ref_dt) else ref_dt.date()
        cal_daily_placed[d_key] += 1
        if enq and enq.en_created_at and a.va_created_at:
            va_dt = timezone.make_aware(a.va_created_at, local_tz) if timezone.is_naive(a.va_created_at) else a.va_created_at
            en_dt = timezone.make_aware(enq.en_created_at, local_tz) if timezone.is_naive(enq.en_created_at) else enq.en_created_at
            limit = timedelta(hours=2) if enq.en_trip_type_id == 1 else timedelta(hours=6)
            if (va_dt - en_dt) <= limit:
                cal_daily_tg_ok[d_key] += 1

    cal_daily_otp_tot = defaultdict(int)
    cal_daily_otp_ok = defaultdict(int)
    cal_daily_vbs_closed = defaultdict(int)
    cal_daily_vbs_tot = defaultdict(int)
    cal_daily_vbs_ok = defaultdict(int)
    for t in TripdetailInfo.objects.filter(tr_enquirynumber__in=cal_enquiries).select_related('tr_enquirynumber').distinct():
        enq = t.tr_enquirynumber
        if not enq or not enq.en_created_at:
            continue
        d_key = timezone.localtime(enq.en_created_at, local_tz).date() if timezone.is_aware(enq.en_created_at) else enq.en_created_at.date()
        placed_dt = t.tr_reporteddate or t.tr_reporteddate_pickup
        if enq.en_pickupdatetime and placed_dt:
            req_dt = timezone.make_aware(enq.en_pickupdatetime, local_tz) if timezone.is_naive(enq.en_pickupdatetime) else enq.en_pickupdatetime
            p_dt = timezone.make_aware(placed_dt, local_tz) if timezone.is_naive(placed_dt) else placed_dt
            cal_daily_otp_tot[d_key] += 1
            if p_dt <= req_dt:
                cal_daily_otp_ok[d_key] += 1
        if t.tr_vehiclesource_id in (2, 3):
            close_dt = t.tr_unloading_time or t.tr_reporteddate_delivery or t.tr_reporteddate
            if close_dt:
                if timezone.is_naive(close_dt):
                    close_dt = timezone.make_aware(close_dt, local_tz)
                cal_daily_vbs_closed[d_key] += 1
                if now_ops_dt > (close_dt + timedelta(days=3)):
                    cal_daily_vbs_tot[d_key] += 1
                bill_pair = mb_map.get(str(t.id)) if t.tr_vehiclesource_id == 3 else ab_map.get(t.tr_tripnumber)
                if bill_pair:
                    b_date, b_created = bill_pair
                    if b_date:
                        if (b_date - timezone.localtime(close_dt, local_tz).date()) <= timedelta(days=3):
                            cal_daily_vbs_ok[d_key] += 1
                    elif b_created:
                        if timezone.is_naive(b_created):
                            b_created = timezone.make_aware(b_created, local_tz)
                        if (b_created - close_dt) <= timedelta(days=3):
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
