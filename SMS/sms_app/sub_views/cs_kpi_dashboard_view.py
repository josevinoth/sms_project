from django.shortcuts import render
from django.http import JsonResponse
from django.db.models import Count, Sum, Q, F, Min
from django.utils import timezone
from datetime import datetime, date, timedelta, time

from ..sub_models.tripdetail_mod import TripdetailInfo, TripAttachmentInfo, Trip_closure_files_Info
from ..sub_models.enquirynote_mod import EnquirynoteInfo
from ..sub_models.enquirynote_vehicle_mod import Enquirynotevehicle
from ..sub_models.vehicle_allotment_mod import Vehicle_allotmentInfo
from ..sub_models.consignmentdetail_mod import ConsignmentdetailInfo
from ..sub_models.trans_invoice_mod import TransInvoiceInfo
from ..sub_models.trans_customer_claims_mod import TransCustomerClaimsInfo
from ..sub_models.user_ext_mod import User_extInfo
from ..sub_models.location_info_mod import Location_info
from ..sub_models.my_user_mod import MyUser
from .general_utils import is_tms_manager
from .trans_invoice_view import calculate_trip_invoice_total
from .invoice_documents_view import get_enquiry_special_sell, get_enquiry_standard_sell
from .tripclosure_add_view import get_allotment_sale_rate
from ..sub_models.consignmentgoods_mod import ConsignmentgoodsInfo
from ..sub_models.DmrInfo_report import DmrInfo
from audit.models import SystemAuditLog
from collections import defaultdict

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


def get_cs_kpi_dashboard_data(request):
    user_id = request.session.get('ses_userID')
    user_role_id = None
    current_user_ext = None
    enforce_user_filter = False

    if user_id:
        try:
            current_user_ext = User_extInfo.objects.get(user_id=user_id)
            user_role_id = current_user_ext.emp_role_id if current_user_ext.emp_role else None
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
    else:
        pass

    if enforce_user_filter and (employee_id == 'all' or not employee_id):
        employee_id = str(user_id)

    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')
    branch_id = request.GET.get('branch_id')

    # Determine the count of CS representatives for scaling targets
    if employee_id and employee_id != 'all':
        cs_count = 1
    else:
        if branch_id and branch_id != 'all':
            cs_count = User_extInfo.objects.filter(
                department_id=CS_DEPARTMENT_ID,
                user__is_active=True,
                emp_branch_id=branch_id
            ).exclude(emp_role_id=4).count()
        else:
            cs_count = User_extInfo.objects.filter(
                department_id=CS_DEPARTMENT_ID,
                user__is_active=True
            ).exclude(emp_role_id=4).count()
        if cs_count == 0:
            cs_count = 1

    # Determine the count of working days in the selected date range
    # (Matching BVM operational policy: except Sunday all are working days)
    working_days_count = 1
    if from_date and to_date:
        try:
            d_start = datetime.strptime(from_date, '%Y-%m-%d').date()
            d_end = datetime.strptime(to_date, '%Y-%m-%d').date()
            if d_start <= d_end:
                w_count = 0
                cur_d = d_start
                while cur_d <= d_end:
                    if cur_d.weekday() != 6:  # Exclude Sunday (6)
                        w_count += 1
                    cur_d += timedelta(days=1)
                working_days_count = max(w_count, 1)
        except Exception:
            working_days_count = 1

    # Base targets (per single CS representative per working day) scaled by CS count and working days
    base_cnote_target = int(request.GET.get('cnote_target', 30) or 30)
    base_invoice_target = int(request.GET.get('invoice_target', 30) or 30)
    base_pod_target = int(request.GET.get('pod_target', 30) or 30)
    base_sow_target = int(request.GET.get('sow_target', 30) or 30)
    base_appreciation_target = int(request.GET.get('appreciation_target', 1) or 1)
    base_complaint_target = int(request.GET.get('complaint_target', 1) or 1)

    multiplier = cs_count * working_days_count

    cnote_target = base_cnote_target * multiplier
    invoice_target_total = base_invoice_target * multiplier
    pod_target_total = base_pod_target * multiplier
    sow_target = base_sow_target * multiplier
    appreciation_target = base_appreciation_target * multiplier
    complaint_target = base_complaint_target * multiplier

    # Base QuerySets
    enquiries_qs = EnquirynoteInfo.objects.all()
    if from_date:
        enquiries_qs = enquiries_qs.filter(en_created_at__date__gte=from_date)
    if to_date:
        enquiries_qs = enquiries_qs.filter(en_created_at__date__lte=to_date)

    branch_user_ids = []
    branch_code = None
    branch_q = Q()
    if branch_id and branch_id != 'all':
        branch_loc = Location_info.objects.filter(id=branch_id).first()
        if branch_loc and branch_loc.loc_name:
            branch_code = branch_loc.loc_name.split()[-1]
        branch_user_ids = list(User_extInfo.objects.filter(
            emp_branch_id=branch_id,
            user__is_active=True
        ).values_list('user_id', flat=True))
        branch_q = Q(en_assignedto_id__in=branch_user_ids)
        if branch_code:
            branch_q |= Q(en_enquirynumber__icontains=branch_code)
        enquiries_qs = enquiries_qs.filter(branch_q)

    if employee_id and employee_id != 'all':
        enquiries_qs = enquiries_qs.filter(en_assignedto_id=employee_id)

    # 1. Operational Funnel: Left Table Metrics
    # Veh Requested — sum of env_quantity from Enquirynotevehicle
    # (verified: env_quantity is correctly populated; using enquiry count as fallback was inaccurate)
    veh_requested = Enquirynotevehicle.objects.filter(
        env_enquirynumber__in=enquiries_qs
    ).aggregate(total=Sum('env_quantity'))['total'] or 0

    # Veh Allotted (Exclude cancelled status 4 and replaced status 2 so replacement vehicles are not double-counted)
    allotment_qs = Vehicle_allotmentInfo.objects.filter(va_enquirynumber__in=enquiries_qs).exclude(va_status_id__in=[2, 4])
    veh_allotted = allotment_qs.count()

    # Veh Not Allotted (Demands without vehicle placed)
    veh_not_allotted = max(veh_requested - veh_allotted, 0)

    # C-Notes Created — strictly based on the filtered vehicle requests / enquiries
    cnotes_qs = ConsignmentdetailInfo.objects.filter(
        co_enquirynumber__in=enquiries_qs
    ).distinct()
    if branch_code:
        cnotes_qs = cnotes_qs.filter(co_consignmentnumber__icontains=branch_code)

    cnotes_created = cnotes_qs.count()

    # Veh Allotted but No C-Note Generated (Count of allotted vehicles per enquiry that don't have a C-Note yet)
    allots_by_enq = dict(allotment_qs.values('va_enquirynumber_id').annotate(cnt=Count('id')).values_list('va_enquirynumber_id', 'cnt'))
    cnotes_by_enq = dict(cnotes_qs.values('co_enquirynumber_id').annotate(cnt=Count('id')).values_list('co_enquirynumber_id', 'cnt'))
    veh_allotted_no_cnote = 0
    for eid, a_cnt in allots_by_enq.items():
        c_cnt = cnotes_by_enq.get(eid, 0)
        if a_cnt > c_cnt:
            veh_allotted_no_cnote += (a_cnt - c_cnt)

    # Trips linked to these C-Notes
    trips_qs = TripdetailInfo.objects.filter(
        tr_consignmentnumber__in=cnotes_qs
    ).distinct()

    # C-Notes associated with at least one trip
    cnotes_with_trip_ids = set(
        trips_qs.values_list('tr_consignmentnumber_id', flat=True)
    )

    # Collect all invoiced IDs matching Invoice Pending Report logic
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

    # Non-invoiced trips partitioned cleanly across mutually exclusive lifecycle stages
    non_invoiced_trips = trips_qs.exclude(id__in=all_invoiced_ids)

    # Breakdown Categories (Sum equals total C-Notes for full reconciliation):
    # 1. Not Associated with Trip
    not_associated_with_trip = cnotes_qs.exclude(id__in=cnotes_with_trip_ids).count()

    # 2. Awaiting Trip Approval (tc_financestatus_id = 8)
    awaiting_trip_approval = non_invoiced_trips.filter(tc_financestatus_id=8).count()

    # 3. Trip Started (tc_financestatus_id = 1)
    trip_started = non_invoiced_trips.filter(tc_financestatus_id=1).count()

    # 4. Trip Closed (tc_financestatus_id = 2)
    trip_closed = non_invoiced_trips.filter(tc_financestatus_id=2).count()

    # 5. Awaiting Trip Settlement (tc_financestatus_id = 4)
    awaiting_trip_settlement = non_invoiced_trips.filter(tc_financestatus_id=4).count()

    # 6. Trip Settled (tc_financestatus_id = 7)
    trip_settled = non_invoiced_trips.filter(tc_financestatus_id=7).count()

    def get_distinct_no_cnote_cancellation_pairs(fin_status_id):
        cnote_pairs = set(
            non_invoiced_trips.filter(tc_financestatus_id=fin_status_id)
            .values_list('tr_enquirynumber_id', 'tr_vehiclenumber')
        )
        no_cnote_pairs = set(
            TripdetailInfo.objects.filter(
                tr_enquirynumber__in=enquiries_qs,
                tr_consignmentnumber__isnull=True,
                tc_financestatus_id=fin_status_id,
            )
            .exclude(id__in=all_invoiced_ids)
            .values_list('tr_enquirynumber_id', 'tr_vehiclenumber')
        )
        return no_cnote_pairs - cnote_pairs

    no_cnote_canc_without_billing_pairs = get_distinct_no_cnote_cancellation_pairs(11)
    no_cnote_canc_with_billing_pairs = get_distinct_no_cnote_cancellation_pairs(10)
    no_cnote_cancelled_count = len(no_cnote_canc_without_billing_pairs | no_cnote_canc_with_billing_pairs)

    # 7. Cancellation without Billing (tc_financestatus_id = 11)
    # Include distinct (enquiry, vehicle) cancelled trips without a C-Note
    cancellation_without_billing = (
        non_invoiced_trips.filter(tc_financestatus_id=11).count()
        + len(no_cnote_canc_without_billing_pairs)
    )

    # 8. Cancellation with Billing (tc_financestatus_id = 10)
    # Include distinct (enquiry, vehicle) cancelled trips without a C-Note
    cancellation_with_billing = (
        non_invoiced_trips.filter(tc_financestatus_id=10).count()
        + len(no_cnote_canc_with_billing_pairs)
    )

    # 9. Ready For Invoice (tc_financestatus_id = 9)
    ready_for_invoice = non_invoiced_trips.filter(tc_financestatus_id=9).count()

    # 10. Invoice Completed (Trips with TransInvoiceInfo or linked invoice)
    invoiced_trips = trips_qs.filter(id__in=all_invoiced_ids).count()

    # Only return demo sample data if explicitly requested via query parameter ?is_sample=1
    is_sample_requested = (request.GET.get('is_sample') == '1')
    if is_sample_requested:
        # Default matching exact image values for demo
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

    # 2. Performance Targets & Achievements (Middle/Right Table)
    # KPI 1: No. of C-Notes for the day
    cnote_achieved = 25 if is_sample_requested else (cnotes_created if cnotes_created > 0 else 0)
    cnote_pct = round((cnote_achieved / cnote_target) * 100) if cnote_target > 0 else 0
    cnote_code_key, cnote_code_color, cnote_code_label = get_color_code(cnote_pct)

    # KPI 2: Invoice Submitted (Current date data with 3-working-days SLA tracking)
    def add_n_working_days(start_d, n_days=3):
        d = start_d
        count = 0
        while count < n_days:
            d = d + timedelta(days=1)
            if d.weekday() != 6:  # Exclude Sunday
                count += 1
        return d

    curr_date_obj = None
    if from_date:
        try:
            curr_date_obj = datetime.strptime(from_date, '%Y-%m-%d').date()
        except Exception:
            curr_date_obj = timezone.now().date()
    else:
        curr_date_obj = timezone.now().date()

    # Calculate 3-working-days SLA deadline for this selected date
    sla_due_date = add_n_working_days(curr_date_obj, 3)
    sla_due_date_str = sla_due_date.strftime('%d-%m-%Y')
    today_date_obj = timezone.localtime(timezone.now()).date()

    # Current date's trips and invoice achievements
    current_day_total_trips = trips_qs.count()
    invoice_achieved_num = 26 if is_sample_requested else (ready_for_invoice + invoiced_trips)
    # The percentage is calculated directly against the day's C-Notes count (cnotes_created)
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

    # KPI 3: POD SCAN (Based on Trip Closed and all subsequent statuses)
    closed_and_further_trips_qs = trips_qs.filter(
        Q(id__in=all_invoiced_ids) | Q(tc_financestatus_id__in=[2, 4, 7, 9])
    ).exclude(tc_financestatus_id=11)
    closed_trip_numbers = list(closed_and_further_trips_qs.values_list('tr_tripnumber', flat=True))

    pod_trip_nums_ta = set(TripAttachmentInfo.objects.filter(
        ta_tripnumber__in=closed_trip_numbers,
        ta_category='POD'
    ).exclude(ta_file='').values_list('ta_tripnumber', flat=True))
    pod_trip_nums_closure = set(Trip_closure_files_Info.objects.filter(
        tcf_tripnumber__in=closed_trip_numbers
    ).exclude(tcf_pod__isnull=True).exclude(tcf_pod='').values_list('tcf_tripnumber', flat=True))
    pod_trip_nums_direct = set(closed_and_further_trips_qs.filter(
        Q(tc_pod_attachment__isnull=False, tc_pod_attachment__gt='') |
        Q(td_pod__isnull=False, td_pod__gt='')
    ).values_list('tr_tripnumber', flat=True))
    try:
        from ..sub_models.invoice_document_mod import InvoiceDocumentInfo
        pod_trip_nums_inv = set(InvoiceDocumentInfo.objects.filter(
            id_tripnumber__in=closed_trip_numbers
        ).exclude(id_pod_doc__isnull=True).exclude(id_pod_doc='').values_list('id_tripnumber', flat=True))
    except Exception:
        pod_trip_nums_inv = set()
    all_pod_trip_nums = pod_trip_nums_ta | pod_trip_nums_closure | pod_trip_nums_direct | pod_trip_nums_inv
    pod_scanned_count = closed_and_further_trips_qs.filter(
        tr_tripnumber__in=all_pod_trip_nums
    ).count()
    pod_base_trips = (
        trip_closed + awaiting_trip_settlement + trip_settled + ready_for_invoice + invoiced_trips
    ) if is_sample_requested else closed_and_further_trips_qs.count()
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

    # KPI 4: SOW, SOP, Ratesheet
    sow_achieved = 10 if is_sample_requested else TransInvoiceInfo.objects.filter(ti_trip__in=trips_qs, ti_sow__isnull=False).count()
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

    # 3. Revenue & Billing Calculation (Total Revenue, Total Value Billed, Value Unbilled)
    # Value Unbilled is strictly calculated using the official Invoice Pending Report logic
    # Total Value Billed fetches the total charges invoiced for the cohort C-Notes/trips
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
        def safe_num(val):
            if val is None or val == '':
                return 0.0
            try:
                return float(val)
            except (ValueError, TypeError):
                return 0.0

        shares = {
            'own': {'name': 'Own', 'billed': 0.0, 'unbilled': 0.0, 'trips': 0, 'icon': 'fa-truck-moving', 'color': '#38bdf8'},
            'attached': {'name': 'Attached', 'billed': 0.0, 'unbilled': 0.0, 'trips': 0, 'icon': 'fa-link', 'color': '#fbbf24'},
            'market': {'name': 'Market', 'billed': 0.0, 'unbilled': 0.0, 'trips': 0, 'icon': 'fa-store', 'color': '#a78bfa'},
        }

        # Invoices map for billed trips / C-Notes
        invoices_by_trip = dict(
            TransInvoiceInfo.objects.filter(ti_trip__in=trips_qs)
            .values_list('ti_trip_id', 'ti_total')
        )
        invoices_by_cons = dict(
            TransInvoiceInfo.objects.filter(ti_consignment__in=cnotes_qs)
            .exclude(ti_total=0).values_list('ti_consignment_id', 'ti_total')
        )

        total_billed = 0.0
        for trip in trips_qs.filter(id__in=all_invoiced_ids).exclude(tc_financestatus_id=11):
            inv_amt = invoices_by_trip.get(trip.id)
            if inv_amt is None and trip.tr_consignmentnumber_id:
                inv_amt = invoices_by_cons.get(trip.tr_consignmentnumber_id)

            if inv_amt is not None and safe_num(inv_amt) > 0:
                val = safe_num(inv_amt)
            else:
                val = calculate_trip_invoice_total(trip) or safe_num(trip.tc_tripcost)
            total_billed += val

            src_id = trip.tr_vehiclesource_id
            cat = 'own' if src_id == 1 else ('attached' if src_id == 2 else 'market')
            shares[cat]['billed'] += val
            shares[cat]['trips'] += 1

        # Value Unbilled: Calculated inline using the SAME logic as Invoice Pending Report
        # (no import from transport_reports_view needed - logic is self-contained here)
        # Exclude Cancellation without Billing (tc_financestatus_id = 11) as requested
        unbilled_trips_qs = trips_qs.exclude(id__in=all_invoiced_ids).exclude(tc_financestatus_id=11)

        # Bulk-fetch allotments for unbilled trips
        unbilled_enquiry_ids = set(unbilled_trips_qs.values_list('tr_enquirynumber_id', flat=True))
        cnote_enquiry_ids = set(cnotes_qs.values_list('co_enquirynumber_id', flat=True))
        all_enquiry_ids = unbilled_enquiry_ids | cnote_enquiry_ids

        allotments_qs = Vehicle_allotmentInfo.objects.filter(
            va_enquirynumber_id__in=all_enquiry_ids
        ).select_related('va_vehicletype', 'va_vehicletype_placed', 'va_vehiclenumber')

        allotment_map = defaultdict(list)
        for a in allotments_qs:
            allotment_map[a.va_enquirynumber_id].append(a)

        total_unbilled = 0.0

        for trip in unbilled_trips_qs:
            # Resolve allotment for this trip
            allotment = None
            if trip.tr_enquirynumber_id in allotment_map:
                al_list = allotment_map[trip.tr_enquirynumber_id]
                if trip.tr_vehiclenumber:
                    clean_veh = str(trip.tr_vehiclenumber).replace(' ', '').upper()
                    for a in al_list:
                        a_veh = ''
                        if a.va_vehiclenumber:
                            a_veh = str(a.va_vehiclenumber.vm_registrationnumber)
                        elif a.va_vehiclenumber_mkt:
                            a_veh = str(a.va_vehiclenumber_mkt)
                        if a_veh.replace(' ', '').upper() == clean_veh:
                            allotment = a
                            break
                    if not allotment and al_list:
                        allotment = al_list[0]
                elif al_list:
                    allotment = al_list[0]

            # Halting charge
            halting_days = safe_num(trip.tc_no_of_days_halting)
            if halting_days <= 0:
                halting_days = 1.0
            tc_tot_cost = safe_num(trip.tc_total_halting_cost)
            tc_day_cost = safe_num(trip.tc_haltingcost)
            tc_total_check = getattr(trip, 'tc_total_halting_cost_check', False)
            tc_day_check = getattr(trip, 'tc_haltingcost_check', False)
            if tc_total_check or tc_day_check:
                if tc_tot_cost > 0:
                    halting_val = tc_tot_cost
                elif tc_day_cost > 0:
                    halting_val = tc_day_cost * halting_days
                else:
                    halting_val = 0.0
            else:
                halting_val = 0.0

            # Transport charge — same priority hierarchy as Invoice Pending Report
            is_settled = trip.tc_financestatus_id in [7, 9]
            is_special_sell_check = getattr(trip, 'tc_special_sell_check', False)
            is_tripcost_check = getattr(trip, 'tc_tripcost_check', False)

            if is_settled:
                if is_special_sell_check:
                    transport_val = safe_num(trip.tc_special_sell)
                    if transport_val <= 0:
                        transport_val = safe_num(get_enquiry_special_sell(trip))
                elif is_tripcost_check:
                    transport_val = safe_num(trip.tc_tripcost)
                    if transport_val <= 0:
                        transport_val = safe_num(get_enquiry_standard_sell(trip))
                else:
                    transport_val = 0.0
            else:
                if is_special_sell_check:
                    transport_val = safe_num(trip.tc_special_sell)
                    if transport_val <= 0:
                        transport_val = safe_num(get_enquiry_special_sell(trip))
                elif is_tripcost_check and safe_num(trip.tc_tripcost) > 0:
                    transport_val = safe_num(trip.tc_tripcost)
                else:
                    # Primary: Enquirynotevehicle (va_sale/va_special_sale are now NULL for new allotments)
                    transport_val = safe_num(get_enquiry_special_sell(trip)) or safe_num(get_allotment_sale_rate(trip))

            row_total = (
                safe_num(transport_val) +
                (safe_num(trip.tc_tollcost) if trip.tc_tollcost_check else 0) +
                (safe_num(trip.tc_parkingcost) if trip.tc_parkingcost_check else 0) +
                (safe_num(trip.tc_loadingcost) if trip.tc_loadingcost_check else 0) +
                (safe_num(trip.tc_unloadingcost) if trip.tc_unloadingcost_check else 0) +
                halting_val +
                (safe_num(trip.tc_rtocost) if trip.tc_rtocost_check else 0) +
                (safe_num(trip.tc_weighmentcost) if trip.tc_weighmentcost_check else 0) +
                (safe_num(trip.tc_handlingcost) if trip.tc_handlingcost_check else 0) +
                (safe_num(trip.tc_cancellation) if trip.tc_cancellation_check else 0)
            )
            if row_total <= 0:
                row_total = safe_num(trip.tc_tripcost)
            total_unbilled += row_total

            src_id = trip.tr_vehiclesource_id
            cat = 'own' if src_id == 1 else ('attached' if src_id == 2 else 'market')
            shares[cat]['unbilled'] += row_total
            shares[cat]['trips'] += 1

        # Include C-Notes without any trips (rate from Enquirynotevehicle)
        trips_cnote_ids = set(trips_qs.values_list('tr_consignmentnumber_id', flat=True))
        cnotes_without_trip = cnotes_qs.exclude(id__in=trips_cnote_ids)
        for cn in cnotes_without_trip:
            al_list = allotment_map.get(cn.co_enquirynumber_id, [])
            rate = 0.0
            src_id = None
            if al_list:
                al = al_list[0]
                src_id = getattr(al, 'va_vehiclesource_id', None)
                # Fetch from Enquirynotevehicle first; va_sale/va_special_sale are NULL for new allotments
                vt_id = getattr(al, 'va_vehicletype_placed_id', None) or getattr(al, 'va_vehicletype_id', None)
                if vt_id:
                    env = Enquirynotevehicle.objects.filter(
                        env_enquirynumber_id=cn.co_enquirynumber_id,
                        env_vehicletype_id=vt_id
                    ).first()
                    if env:
                        rate = float(env.env_special_sale or env.env_sale or 0)
                if rate <= 0:
                    rate = safe_num(al.va_special_sale) or safe_num(al.va_sale)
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

    # Monthly Calendar Map
    import calendar as py_calendar
    cal_year = int(request.GET.get('cal_year', from_date[:4] if from_date else timezone.now().strftime('%Y')))
    cal_month = int(request.GET.get('cal_month', from_date[5:7] if from_date else timezone.now().strftime('%m')))

    _, num_days = py_calendar.monthrange(cal_year, cal_month)
    month_start = date(cal_year, cal_month, 1)
    month_end = date(cal_year, cal_month, num_days)

    # Query enquiries in the month strictly matching cohort filters
    month_enquiries = EnquirynoteInfo.objects.filter(
        en_created_at__date__gte=month_start,
        en_created_at__date__lte=month_end
    )
    if branch_id and branch_id != 'all':
        month_enquiries = month_enquiries.filter(branch_q)
    if employee_id and employee_id != 'all':
        month_enquiries = month_enquiries.filter(en_assignedto_id=employee_id)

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

    # Vehicles Allotted for those enquiries (grouped by enquiry creation date, valid vehicle assigned)
    month_allotments = Vehicle_allotmentInfo.objects.filter(
        va_enquirynumber__in=month_enquiries
    ).exclude(va_status_id__in=[2, 4]).filter(
        Q(va_vehiclenumber__isnull=False) | (Q(va_vehiclenumber_mkt__isnull=False) & ~Q(va_vehiclenumber_mkt=''))
    )

    allotment_by_date = dict(
        month_allotments.values('va_enquirynumber__en_created_at__date').annotate(cnt=Count('id')).values_list('va_enquirynumber__en_created_at__date', 'cnt')
    )
    # Exclude distinct (enquiry, vehicle) cancelled trips without a C-Note from calendar allotted target
    month_no_cnote_cancelled_pairs = set(
        TripdetailInfo.objects.filter(
            tr_enquirynumber__in=month_enquiries,
            tr_consignmentnumber__isnull=True,
            tc_financestatus_id__in=[10, 11],
        )
        .exclude(id__in=all_invoiced_ids)
        .values_list('tr_enquirynumber__en_created_at__date', 'tr_enquirynumber_id', 'tr_vehiclenumber')
    )
    month_cnote_cancelled_pairs = set(
        TripdetailInfo.objects.filter(
            tr_enquirynumber__in=month_enquiries,
            tr_consignmentnumber__isnull=False,
            tc_financestatus_id__in=[10, 11],
        )
        .exclude(id__in=all_invoiced_ids)
        .values_list('tr_enquirynumber__en_created_at__date', 'tr_enquirynumber_id', 'tr_vehiclenumber')
    )
    for d_key, _eid, _veh in (month_no_cnote_cancelled_pairs - month_cnote_cancelled_pairs):
        if d_key in allotment_by_date:
            allotment_by_date[d_key] = max(allotment_by_date[d_key] - 1, 0)

    # C-Notes and Trips for those enquiries (grouped by enquiry creation date)
    month_cnotes = ConsignmentdetailInfo.objects.filter(
        co_enquirynumber__in=month_enquiries
    ).distinct()
    if branch_code:
        month_cnotes = month_cnotes.filter(co_consignmentnumber__icontains=branch_code)

    cnotes_by_date = dict(
        month_cnotes.values('co_enquirynumber__en_created_at__date').annotate(cnt=Count('id')).values_list('co_enquirynumber__en_created_at__date', 'cnt')
    )

    month_trips = TripdetailInfo.objects.filter(
        tr_consignmentnumber__in=month_cnotes
    ).distinct()

    trips_by_date = dict(
        month_trips.values('tr_consignmentnumber__co_enquirynumber__en_created_at__date').annotate(cnt=Count('id')).values_list('tr_consignmentnumber__co_enquirynumber__en_created_at__date', 'cnt')
    )
    ready_only_by_date = dict(
        month_trips.filter(tc_financestatus_id=9).exclude(transinvoiceinfo__isnull=False).values('tr_consignmentnumber__co_enquirynumber__en_created_at__date').annotate(cnt=Count('id')).values_list('tr_consignmentnumber__co_enquirynumber__en_created_at__date', 'cnt')
    )
    invoiced_by_date = dict(
        month_trips.filter(transinvoiceinfo__isnull=False).values('tr_consignmentnumber__co_enquirynumber__en_created_at__date').annotate(cnt=Count('id')).values_list('tr_consignmentnumber__co_enquirynumber__en_created_at__date', 'cnt')
    )

    # Daily SLA breakdown for the 4 consolidated metrics
    month_closed_list = list(
        month_trips.filter(
            Q(tc_financestatus_id__in=[2, 4, 7, 9]) | Q(id__in=all_invoiced_ids)
        ).select_related('tr_consignmentnumber__co_enquirynumber')
    )
    m_closed_nums = [t.tr_tripnumber for t in month_closed_list if t.tr_tripnumber]
    m_pod_map = dict(
        TripAttachmentInfo.objects.filter(ta_tripnumber__in=m_closed_nums, ta_category='POD')
        .exclude(ta_file='')
        .values('ta_tripnumber')
        .annotate(first_pod=Min('ta_uploaded_at'))
        .values_list('ta_tripnumber', 'first_pod')
    )
    # DMR trips for the month (from Trip Started stage onwards)
    month_dmr_list = list(
        month_trips.filter(
            Q(tc_financestatus_id__in=[1, 2, 4, 7, 9]) | Q(id__in=all_invoiced_ids)
        ).select_related('tr_consignmentnumber__co_enquirynumber')
    )
    m_cust_ids = set(
        t.tr_consignmentnumber.co_enquirynumber.en_customername_id
        for t in month_dmr_list
        if t.tr_consignmentnumber_id and t.tr_consignmentnumber.co_enquirynumber_id
    )
    m_dmr_by_cust = defaultdict(list)
    if m_cust_ids:
        for d_row in DmrInfo.objects.filter(dmr_customer_id__in=m_cust_ids).values('dmr_customer_id', 'dmr_sent_at'):
            if d_row['dmr_sent_at']:
                m_dmr_by_cust[d_row['dmr_customer_id']].append(d_row['dmr_sent_at'])

    def get_trip_closed_timestamps(trip_objs):
        """Return {str(trip_id): earliest_audit_timestamp} strictly when tc_financestatus changed to 'Trip Closed' (no fallback)."""
        id_strs = [str(t.id) for t in trip_objs]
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

    cal_tz = timezone.get_current_timezone()
    now_dt = timezone.localtime(timezone.now(), cal_tz)
    m_closed_ts_map = get_trip_closed_timestamps(month_closed_list)
    daily_sla_counts = defaultdict(lambda: {
        'closed': 0,
        'pod_target': 0, 'pod': 0,
        'rfi_target': 0, 'rfi': 0,
        'dmr_trips': 0, 'dmr_target': 0, 'dmr': 0,
    })

    for t in month_closed_list:
        enq_obj = t.tr_consignmentnumber.co_enquirynumber if t.tr_consignmentnumber_id else None
        if not enq_obj or not enq_obj.en_created_at:
            continue
        d_key = timezone.localtime(enq_obj.en_created_at, cal_tz).date() if timezone.is_aware(enq_obj.en_created_at) else enq_obj.en_created_at.date()
        daily_sla_counts[d_key]['closed'] += 1

        close_dt = m_closed_ts_map.get(str(t.id))
        if close_dt and timezone.is_naive(close_dt):
            close_dt = timezone.make_aware(close_dt, cal_tz)

        # 1. POD (Within 6 hours) - Count in Target if met OR if 6h cooling period has crossed
        p_dt = m_pod_map.get(t.tr_tripnumber)
        pod_met = False
        if p_dt and close_dt:
            if timezone.is_naive(p_dt):
                p_dt = timezone.make_aware(p_dt, cal_tz)
            if (p_dt - close_dt) <= timedelta(hours=6):
                pod_met = True
        if pod_met:
            daily_sla_counts[d_key]['pod_target'] += 1
            daily_sla_counts[d_key]['pod'] += 1
        elif close_dt and now_dt > (close_dt + timedelta(hours=6)):
            daily_sla_counts[d_key]['pod_target'] += 1

        # 2. Ready for Invoice (Within 3 days) - Count in Target if met OR if 3d cooling period has crossed
        rfi_met = False
        if t.tc_financestatus_id == 9 or t.id in all_invoiced_ids:
            upd_dt = t.tr_updated_at
            if upd_dt and close_dt:
                if timezone.is_naive(upd_dt):
                    upd_dt = timezone.make_aware(upd_dt, cal_tz)
                if (upd_dt - close_dt) <= timedelta(days=3):
                    rfi_met = True
        if rfi_met:
            daily_sla_counts[d_key]['rfi_target'] += 1
            daily_sla_counts[d_key]['rfi'] += 1
        elif close_dt and now_dt > (close_dt + timedelta(days=3)):
            daily_sla_counts[d_key]['rfi_target'] += 1

    # 3. DMR to Customer (Next Day Morning before 10:00 AM) - From Trip Started stage onwards
    for t in month_dmr_list:
        enq_obj = t.tr_consignmentnumber.co_enquirynumber if t.tr_consignmentnumber_id else None
        if not enq_obj or not enq_obj.en_created_at:
            continue
        d_key = timezone.localtime(enq_obj.en_created_at, cal_tz).date() if timezone.is_aware(enq_obj.en_created_at) else enq_obj.en_created_at.date()
        daily_sla_counts[d_key]['dmr_trips'] += 1

        dmr_ref_dt = (
            t.tr_unloading_time
            or t.tr_reporteddate_delivery
            or t.tr_reporteddate
            or t.tr_departeddate
            or t.tr_loading_time
            or t.tr_created_at
            or t.tr_updated_at
        )
        if dmr_ref_dt and timezone.is_naive(dmr_ref_dt):
            dmr_ref_dt = timezone.make_aware(dmr_ref_dt, cal_tz)

        if dmr_ref_dt and enq_obj.en_customername_id:
            cid = enq_obj.en_customername_id
            local_ref = timezone.localtime(dmr_ref_dt, cal_tz)
            deadline = timezone.make_aware(
                datetime.combine(local_ref.date() + timedelta(days=1), time(10, 0)),
                cal_tz
            )
            dmr_met = False
            for sent_dt in m_dmr_by_cust.get(cid, []):
                if timezone.is_naive(sent_dt):
                    sent_dt = timezone.make_aware(sent_dt, cal_tz)
                if dmr_ref_dt <= sent_dt <= deadline:
                    dmr_met = True
                    break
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
        sla_c = daily_sla_counts.get(d, {
            'closed': 0, 'pod_target': 0, 'pod': 0,
            'rfi_target': 0, 'rfi': 0, 'dmr_trips': 0, 'dmr_target': 0, 'dmr': 0,
        })
        closed_cnt = sla_c['closed']

        has_activity = (allotted > 0 or cnote_cnt > 0 or trips_by_date.get(d, 0) > 0)
        if has_activity:
            pct_cnote = round((cnote_cnt / allotted) * 100) if allotted > 0 else 0
            pct_pod = round((sla_c['pod'] / sla_c['pod_target']) * 100) if sla_c['pod_target'] > 0 else 0
            pct_rfi = round((sla_c['rfi'] / sla_c['rfi_target']) * 100) if sla_c['rfi_target'] > 0 else 0
            pct_dmr = round((sla_c['dmr'] / sla_c['dmr_target']) * 100) if sla_c['dmr_target'] > 0 else 0

            s_cnote = score_sla_slab(pct_cnote)
            s_pod = score_sla_slab(pct_pod)
            s_rfi = score_sla_slab(pct_rfi)
            s_dmr = score_sla_slab(pct_dmr)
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


    valid_allotted_qs = allotment_qs.filter(
        Q(va_vehiclenumber__isnull=False) | (Q(va_vehiclenumber_mkt__isnull=False) & ~Q(va_vehiclenumber_mkt=''))
    )
    valid_allotted_count = valid_allotted_qs.count()
    effective_allotted_for_score = max(valid_allotted_count - no_cnote_cancelled_count, 0)
    veh_cancelled_count = (
        Vehicle_allotmentInfo.objects.filter(
            va_enquirynumber__in=enquiries_qs, va_status_id=4
        ).count()
        + no_cnote_cancelled_count
    )
    effective_not_loaded = max(veh_allotted_no_cnote - no_cnote_cancelled_count, 0)
    cnote_allot_pct = round((cnotes_created / effective_allotted_for_score) * 100) if effective_allotted_for_score > 0 else 0

    allot_by_user = {}
    for row in valid_allotted_qs.values('va_enquirynumber__en_assignedto__first_name', 'va_enquirynumber__en_assignedto__username').annotate(cnt=Count('id')):
        uname = row['va_enquirynumber__en_assignedto__first_name'] or row['va_enquirynumber__en_assignedto__username'] or 'Unassigned'
        allot_by_user[uname] = allot_by_user.get(uname, 0) + row['cnt']
    cnote_by_user = {}
    for row in cnotes_qs.values('co_enquirynumber__en_assignedto__first_name', 'co_enquirynumber__en_assignedto__username').annotate(cnt=Count('id')):
        uname = row['co_enquirynumber__en_assignedto__first_name'] or row['co_enquirynumber__en_assignedto__username'] or 'Unassigned'
        cnote_by_user[uname] = cnote_by_user.get(uname, 0) + row['cnt']
    cnote_user_breakdown = []
    for uname in sorted(set(allot_by_user.keys()) | set(cnote_by_user.keys())):
        t_cnt = allot_by_user.get(uname, 0)
        a_cnt = cnote_by_user.get(uname, 0)
        u_pct = round((a_cnt / t_cnt) * 100) if t_cnt > 0 else 0
        cnote_user_breakdown.append({'user': uname, 'target': t_cnt, 'actual': a_cnt, 'pct': f"{u_pct}%"})

    closed_trips_list = list(
        trips_qs.filter(
            Q(tc_financestatus_id__in=[2, 4, 7, 9]) | Q(id__in=all_invoiced_ids)
        ).select_related('tr_enquirynumber', 'tr_enquirynumber__en_assignedto')
    )
    closed_trips_count = len(closed_trips_list)
    closed_trip_nums = [t.tr_tripnumber for t in closed_trips_list if t.tr_tripnumber]
    pod_upload_map = dict(
        TripAttachmentInfo.objects.filter(ta_tripnumber__in=closed_trip_nums, ta_category='POD')
        .exclude(ta_file='')
        .values('ta_tripnumber')
        .annotate(first_pod=Min('ta_uploaded_at'))
        .values_list('ta_tripnumber', 'first_pod')
    )
    # DMR trips: from Trip Started stage onwards from the filtered trips
    dmr_trips_list = list(
        trips_qs.filter(
            Q(tc_financestatus_id__in=[1, 2, 4, 7, 9]) | Q(id__in=all_invoiced_ids)
        ).select_related('tr_enquirynumber', 'tr_enquirynumber__en_assignedto')
    )
    dmr_trips_count = len(dmr_trips_list)
    dmr_cust_ids = set(t.tr_enquirynumber.en_customername_id for t in dmr_trips_list if t.tr_enquirynumber_id)
    dmr_by_cust = defaultdict(list)
    if dmr_cust_ids:
        for d in DmrInfo.objects.filter(dmr_customer_id__in=dmr_cust_ids).values('dmr_customer_id', 'dmr_sent_at'):
            if d['dmr_sent_at']:
                dmr_by_cust[d['dmr_customer_id']].append(d['dmr_sent_at'])

    local_tz = timezone.get_current_timezone()
    now_sla_dt = timezone.localtime(timezone.now(), local_tz)
    closed_ts_map = get_trip_closed_timestamps(closed_trips_list)
    pod_target_due = 0
    pod_within_6h = 0
    rfi_target_due = 0
    rfi_within_3d = 0
    dmr_target_due = 0
    dmr_before_10am = 0
    closed_user_stats = defaultdict(lambda: {'closed': 0, 'pod': 0, 'rfi': 0, 'dmr_trips': 0, 'dmr': 0})

    for t in closed_trips_list:
        rep_user = t.tr_enquirynumber.en_assignedto if t.tr_enquirynumber_id else None
        uname = (rep_user.first_name or rep_user.username) if rep_user else 'Unassigned'
        closed_user_stats[uname]['closed'] += 1

        close_dt = closed_ts_map.get(str(t.id))
        if close_dt and timezone.is_naive(close_dt):
            close_dt = timezone.make_aware(close_dt, local_tz)

        # 1. POD scanned within 6 hours of trip closure (Count in Target if met OR if 6h cooling period crossed)
        p_dt = pod_upload_map.get(t.tr_tripnumber)
        pod_met = False
        if p_dt and close_dt:
            if timezone.is_naive(p_dt):
                p_dt = timezone.make_aware(p_dt, local_tz)
            if (p_dt - close_dt) <= timedelta(hours=6):
                pod_met = True
        if pod_met:
            pod_target_due += 1
            pod_within_6h += 1
            closed_user_stats[uname]['pod'] += 1
        elif close_dt and now_sla_dt > (close_dt + timedelta(hours=6)):
            pod_target_due += 1

        # 2. Ready for Invoice / Invoiced within 3 days of trip closure (Count in Target if met OR if 3d cooling period crossed)
        rfi_met = False
        if t.tc_financestatus_id == 9 or t.id in all_invoiced_ids:
            upd_dt = t.tr_updated_at
            if upd_dt and close_dt:
                if timezone.is_naive(upd_dt):
                    upd_dt = timezone.make_aware(upd_dt, local_tz)
                if (upd_dt - close_dt) <= timedelta(days=3):
                    rfi_met = True
        if rfi_met:
            rfi_target_due += 1
            rfi_within_3d += 1
            closed_user_stats[uname]['rfi'] += 1
        elif close_dt and now_sla_dt > (close_dt + timedelta(days=3)):
            rfi_target_due += 1

    # 3. DMR sent before next day 10:00 AM (from Trip Started stage onwards)
    for t in dmr_trips_list:
        rep_user = t.tr_enquirynumber.en_assignedto if t.tr_enquirynumber_id else None
        uname = (rep_user.first_name or rep_user.username) if rep_user else 'Unassigned'
        closed_user_stats[uname]['dmr_trips'] += 1

        dmr_ref_dt = (
            t.tr_unloading_time
            or t.tr_reporteddate_delivery
            or t.tr_reporteddate
            or t.tr_departeddate
            or t.tr_loading_time
            or t.tr_created_at
            or t.tr_updated_at
        )
        if dmr_ref_dt and timezone.is_naive(dmr_ref_dt):
            dmr_ref_dt = timezone.make_aware(dmr_ref_dt, local_tz)

        if dmr_ref_dt and t.tr_enquirynumber_id:
            cid = t.tr_enquirynumber.en_customername_id
            local_ref = timezone.localtime(dmr_ref_dt, local_tz)
            deadline = timezone.make_aware(
                datetime.combine(local_ref.date() + timedelta(days=1), time(10, 0)),
                local_tz
            )
            dmr_met = False
            for sent_dt in dmr_by_cust.get(cid, []):
                if timezone.is_naive(sent_dt):
                    sent_dt = timezone.make_aware(sent_dt, local_tz)
                if dmr_ref_dt <= sent_dt <= deadline:
                    dmr_met = True
                    break
            if dmr_met:
                dmr_target_due += 1
                dmr_before_10am += 1
                closed_user_stats[uname]['dmr'] += 1
            elif now_sla_dt > deadline:
                dmr_target_due += 1

    pod_user_breakdown = []
    rfi_user_breakdown = []
    dmr_user_breakdown = []
    for uname in sorted(closed_user_stats.keys()):
        st = closed_user_stats[uname]
        c_cnt = st['closed']
        dt_cnt = st['dmr_trips']
        pod_user_breakdown.append({'user': uname, 'target': c_cnt, 'actual': st['pod'], 'pct': f"{round((st['pod'] / c_cnt) * 100) if c_cnt > 0 else 0}%"})
        rfi_user_breakdown.append({'user': uname, 'target': c_cnt, 'actual': st['rfi'], 'pct': f"{round((st['rfi'] / c_cnt) * 100) if c_cnt > 0 else 0}%"})
        dmr_user_breakdown.append({'user': uname, 'target': dt_cnt, 'actual': st['dmr'], 'pct': f"{round((st['dmr'] / dt_cnt) * 100) if dt_cnt > 0 else 0}%"})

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


