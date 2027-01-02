from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.core.paginator import Paginator
from django.utils import timezone
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from .send_department_email import send_department_email
from ..forms import DsrForm
from ..models import CustomerInfo, Warehouse_goods_info
from ..sub_models.emailmaster_mod import Emailmaster
from django.shortcuts import redirect
import openpyxl
from io import BytesIO
from datetime import datetime
from ..sub_models.damagereport_mod import DamagereportInfo
from ..sub_models.gatein_mod import Gatein_info
from ..sub_models.na_dimension_mod import Nadimension
from django.core.exceptions import ObjectDoesNotExist

from django.http import JsonResponse
from django.db.models import Q


@login_required(login_url='login_page')
def get_dsr_email_details(request):
    customer_id = request.GET.get("customer_id")
    if not customer_id:
        return JsonResponse({'status': False})

    qs = Emailmaster.objects.filter(em_Customer_name_id=customer_id)
    email_obj = qs.filter(em_emailtype__email_type__icontains='Report').first() or qs.first()

    if not email_obj or (not email_obj.em_to_names and not email_obj.em_cc_names):
        return JsonResponse({'status': False})

    return JsonResponse({
        'status': True,
        'to_mail': email_obj.em_to_names or '',
        'cc_mail': email_obj.em_cc_names or ''
    })


@login_required(login_url='login_page')
def dsr_reports(request):
    first_name = request.session.get('first_name')

    # Note: Using request.GET or request.POST for customer_name so it works with AJAX
    customer_name = request.GET.get('ds_customer', request.POST.get('ds_customer', ''))
    form = DsrForm(initial={'ds_customer': customer_name})

    goods_list = Warehouse_goods_info.objects.select_related(
        'wh_gate_injob_no_id', 'wh_lb_job_no_id'
    ).order_by('-wh_gate_injob_no_id__gatein_arrival_date', 'wh_gate_injob_no_id__gatein_invoice', 'wh_job_no', 'id')

    if customer_name:
        goods_list = goods_list.filter(wh_customer_name=customer_name)

    # Check if this is a DataTables AJAX request
    if request.GET.get('draw') or request.POST.get('draw'):
        draw = int(request.GET.get('draw') or request.POST.get('draw') or 1)
        start = int(request.GET.get('start', 0))
        length = int(request.GET.get('length', 10))
        search_value = request.GET.get('search[value]', '')

        if search_value:
            goods_list = goods_list.filter(
                Q(wh_job_no__icontains=search_value) |
                Q(wh_qr_rand_num__icontains=search_value) |
                Q(wh_customer_name__cu_name__icontains=search_value)
            )

        total_records_filtered = goods_list.count()
        total_records_unfiltered = Warehouse_goods_info.objects.count()
        paginator = Paginator(goods_list, length if length > 0 else total_records_filtered)
        page_number = (start // length) + 1 if length > 0 else 1
        page_obj = paginator.get_page(page_number)

        data = []
        for stock_value in page_obj:
            gatein = stock_value.wh_gate_injob_no_id
            lb = stock_value.wh_lb_job_no_id

            data.append([
                str(stock_value.wh_job_no or 'None'),
                str(stock_value.wh_qr_rand_num or 'None'),
                str(stock_value.wh_customer_name or 'None'),
                format_dt_str(gatein.gatein_arrival_date) if gatein else 'None',
                format_dt_str(gatein.gatein_unloading_start_time) if gatein else 'None',
                format_dt_str(gatein.gatein_unloading_end_time) if gatein else 'None',
                str((gatein.gatein_transporter or (
                    gatein.gatein_truck_number_n.pregatein_transporter_name if gatein.gatein_truck_number_n else '')) if gatein else 'None'),
                str((gatein.gatein_truck_number or (
                    gatein.gatein_truck_number_n.pregatein_truck_number if gatein.gatein_truck_number_n else '')) if gatein else 'None'),
                str(stock_value.wh_consigner or (lb.lb_shipper if lb else '') or 'None'),
                str(stock_value.wh_consignee or (lb.lb_consignee if lb else '') or 'None'),
                str(lb.lb_packing_list if lb else 'None'),
                str((gatein.gatein_hawb if gatein and gatein.gatein_hawb else (lb.lb_hawb if lb else '')) or 'None'),
                str((gatein.gatein_destination if gatein and gatein.gatein_destination else (
                    lb.lb_destination if lb else '')) or 'None'),
                str((gatein.gatein_invoice if gatein and gatein.gatein_invoice else (
                    lb.lb_invoice if lb else '')) or 'None'),
                str(stock_value.wh_po_num or 'None'),
                str(stock_value.wh_total_qty or 'None'),
                str(stock_value.wh_gross_weight or 'None'),
                str(stock_value.wh_invoice_weight_unit or 'None'),
                str(stock_value.wh_uom or 'None'),
                str(stock_value.wh_goods_length or 'None'),
                str(stock_value.wh_goods_width or 'None'),
                str(stock_value.wh_goods_height or 'None'),
                str(stock_value.wh_goods_pieces or 'None'),
                str(stock_value.wh_goods_package_type or 'None'),
                str(stock_value.wh_chargeable_weight or 'None'),
                str(stock_value.wh_cbm or 'None'),
                str(stock_value.wh_invoice_value or 'None'),
                str(lb.lb_stock_invoice_currency if lb else 'None'),
                str(stock_value.wh_invoice_amount_inr or 'None'),
                str((lb.lb_eway_bill if lb and lb.lb_eway_bill else (
                    gatein.gatein_eway_bill if gatein else '')) or 'None'),
                format_dt_str(lb.lb_validity_date if lb and lb.lb_validity_date else (
                    gatein.gatein_eway_validity if gatein else None)),
                str(stock_value.wh_fumigation_process or 'None'),
                str(stock_value.wh_check_in_out or 'None'),
                str(stock_value.wh_branch or 'None'),
                str(stock_value.wh_unit or 'None'),
                str(stock_value.wh_bay or 'None'),
                str(stock_value.wh_storage_time or 'None')
            ])

        return JsonResponse({
            'draw': draw,
            'recordsTotal': total_records_unfiltered,
            'recordsFiltered': total_records_filtered,
            'data': data
        })

    context = {
        'first_name': first_name,
        'form': form,
        'customer_name': customer_name,
    }
    return render(request, "asset_mgt_app/dsr_report.html", context)


def format_dt_str(dt):
    if not dt:
        return "None"
    dt = timezone.localtime(dt)
    return dt.strftime("%d-%m-%Y %I:%M %p")


def format_dt_excel(dt):
    """
    Return timezone-naive datetime for Excel.
    Excel does NOT support tz-aware datetime.
    """
    if not dt:
        return None

    # Convert to local time (IST)
    local_dt = timezone.localtime(dt)

    # Remove timezone info (Excel requirement)
    return local_dt.replace(tzinfo=None)


def format_dt_no_seconds(dt):
    """
    Return a string date/time without seconds for DAMCO exports.
    If dt is falsy, return an empty string.
    Uses local timezone and produces YYYY-MM-DD HH:MM (no seconds) so Excel shows no trailing :00.
    """
    if not dt:
        return ""
    local_dt = timezone.localtime(dt)
    # Year-month-day hour:minute (24h), no seconds
    return local_dt.strftime("%Y-%m-%d %H:%M")


def format_carton_no_from_qty(qty):
    """
    Given a quantity (possibly float or None), return a carton no string like '1-30'.
    If qty is falsy or zero, return an empty string.
    """
    try:
        if qty is None:
            return ""
        # if qty is float but represents an integer, cast to int to avoid trailing .0
        if isinstance(qty, float) and qty.is_integer():
            qty_val = int(qty)
        else:
            qty_val = qty
        if not qty_val:
            return ""
        return f"1-{qty_val}"
    except Exception:
        return ""


def format_storage_days_if_over_7(days):
    """
    If 'days' is provided and greater than 7, return it as a string (no trailing .0 for whole floats).
    Otherwise return empty string.
    """
    try:
        if days is None:
            return ""
        if isinstance(days, float) and days.is_integer():
            days_val = int(days)
        else:
            days_val = days
        if not days_val:
            return ""
        return str(days_val) if days_val > 7 else ""
    except Exception:
        return ""


def compute_cargo_condition_for_job(job_no):
    """
    Return cargo condition string for the given job number.
    - If there's no DamagereportInfo for this job, return 'Good'.
    - If there is a damage/deviation indicated (any of the related fields are set), return dam_comments if present, otherwise 'Damaged'.
    - If there is no damage/deviation, return 'Good'.
    """
    try:
        dr = DamagereportInfo.objects.filter(dam_wh_job_num=job_no).first()
        if not dr:
            return "Good"

        # Check for damage/deviation presence
        has_issue = False

        # Many-to-many fields
        try:
            if getattr(dr, 'dam_damages1', None) and dr.dam_damages1.exists():
                has_issue = True
        except Exception:
            pass

        try:
            if getattr(dr, 'dam_deviation1', None) and dr.dam_deviation1.exists():
                has_issue = True
        except Exception:
            pass

        # Single FK fields that could indicate damage
        if getattr(dr, 'dam_damages', None):
            # default value in model is 6 for 'no damage'; treat non-null as issue
            has_issue = True

        # Additional optional fields that may imply deviation/damage
        if getattr(dr, 'dam_damage_type', None):
            has_issue = True

        if not has_issue:
            return "Good"

        # If issue exists, prefer comments text
        return (dr.dam_comments.strip() if dr.dam_comments else "Damaged")
    except Exception:
        return "Good"


@login_required(login_url='login_page')
def dsr_send_email_view(request, pre_gatein_id=None, customer_name=None, subject=None, recipient_list=None,
                        message=None, cc_list=None):
    print('Entering dsr_send_email_view')
    header_font = Font(name="Arial", bold=True, size=11)  # Make the header row bold
    cell_font = Font(name="Arial", bold=False, size=10)  # settings fro cells
    yellow_fill = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")  # Yellow fill
    border_style = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin'),
    )
    if request.method == 'POST' or pre_gatein_id:
        if recipient_list is None:
            recipient = request.POST.get('recipient')
            if recipient:
                recipient_list = [email.strip() for email in recipient.split(',') if email.strip()]
            else:
                recipient_list = []
        if cc_list is None:
            cc = request.POST.get('cc')
            if cc:
                cc_list = [email.strip() for email in cc.split(',') if email.strip()]
            else:
                cc_list = []

        if message is None:
            message = request.POST.get('message', '')

        customer_name_1 = customer_name
        if customer_name_1 is None:
            customer_name = request.POST.get('ds_customer')
        else:
            customer_name = customer_name

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "DSR Report"

        customer_obj = CustomerInfo.objects.get(id=customer_name)
        customer_name_str = customer_obj.cu_name.upper()

        # Step 1: Choose headers based on customer
        if "DHL" in customer_name_str:
            headers = ["S.No", "Date & Time Of Arrival", "Un-Loading Start Date & Time", "Un-Loading End Date & Time",
                       "Transporter", "Truck Number", "Consigner", "Consignee",
                       "Docs Received", "HAWB", "Destination", "Invoice Number", "PO Number",
                       "Invoice Qty", "Invoice Weight (kg)", "Checkin Weight (kg)", "UOM", "Length",
                       "Width", "Height", "Dims Qty",
                       "Invoice Value", "Invoice Currency", "Invoice (INR)", "E-Way Bill#", "E-Way Bill Validity",
                       "Fumigation Status", "Branch", "Storage Days", "Job Number", "Stock Number", "Remarks",
                       "Fumigation"
                       ]
        elif "EIPL" in customer_name_str:
            headers = ["S:NO", "DATE & TIME OF ARRIVAL", "DATE & MAIL RECEIVED", "UNLODING START DATE & TIME",
                       "UNLODING END DATE & TIME", "TRANSPORTERS", "TRUCK NUM", "SHIPPER NAME", "CONSIGNEE",
                       "DOCS RECEIVED", "CUSTOMER SERVICE NAME", "CHA", "HAWB", "DESTINATION", "INVOICE NUM", "CASE NO",
                       "TOTAL NO OF PCS", "INVOICE WEIGHT(kg)", "ACTUAL WEIGHT(kg)", "L CMS",
                       "B CMS", "H CMS", "Carton in DIM", "VOLUME WEIGHT", "CBM",
                       "INVOICE VALUE", "CURRENCY TYPE", "VALUE IN INR", "E-WAY BILL NO", "VALID TILL",
                       "FUMIGATION STATUS", "LOCATION", "DAYS IN WAREHOUSE", "Job Number", "Stock Number", "REMARKS"]
        elif "DBS" in customer_name_str:
            headers = ["S:NO", "DATE OF ARRIVAL", "UNLODING START DATE & TIME", "UNLODING END DATE & TIME", "TRUCK NUM",
                       "SHIPPER NAME",
                       "DESTINATION", "VALUE IN", "INVOICE VALUE", "ORDER NO", "INVOICE NUM", "INVOICE WEIGHT",
                       "TOTAL NO OF PCS", "TOTAL WEIGHT", "L CMS",
                       "B CMS", "H CMS", "Carton in DIM", "VOLUME WEIGHT", "DOCS RECD", "LOCATION", "DAYS IN WAREHOUSE",
                       "E-WAY BILL NO", "E-WAY BILL VALID DATE", "Job Number", "Stock Number", "REMARKS"]

        elif "JEENA" in customer_name_str:
            headers = ["S:NO", "DATE", "Dock Intime at unloading bay", "Dock Outime from unloading bay", "TRUCK NUM",
                       "SHIPPER NAME", "CONSIGNEE", "DESTINATION",
                       "VALUE IN", "Invoice Value", "Invoice Number", "INVOICE WEIGHT", "Total No of Cartons",
                       "Gross Weight", "L CMS",
                       "B CMS", "H CMS", "Carton in DIM", "Volume weight", "LOCATION", "Documents received with goods",
                       "Job Number", "Stock Number", "REMARKS"]
        elif "MAERSK" in customer_name_str:
            headers = ["S:NO", "IN DATE", "Dock Intime at unloading bay",
                       "Dock Outime from unloading bay", "TRUCK NUM", "SHIPPER NAME", "Invoice Number", "PO NO",
                       "DESTINATION", "Total No of Cartons",
                       "QTY AS PER INV", "CBM",
                       "INVOICE WEIGHT", "GROSS WEIGHT", "L CMS",
                       "B CMS", "H CMS", "Cartons", "Volume weight", "LOCATION", "DOCS RECEIVED WITH GOODS",
                       "OTL NO",
                       "Job Number", "Stock Number", "REMARKS"]
        elif "DSV" in customer_name_str:
            headers = ["S:NO", "DATE", "Dock Intime at unloading bay", "Dock Outime from unloading bay", "TRUCK NUM",
                       "SHIPPER NAME", "CONSIGNEE", "DESTINATION",
                       "VALUE IN", "VALUE", "Invoice Number", "PO NUMBER/BATCH NO", "INVOICE WEIGHT",
                       "Total No of Cartons",
                       "WH WEIGHT", "L CMS",
                       "B CMS", "H CMS", "Cartons", "Volume weight", "LOCATION", "Documents received with goods",
                       "E-Way Bill", "E-Way Bill Validity",
                       "Job Number", "Stock Number", "REMARKS"]
        elif "GEODIS(H&M)" in customer_name_str:
            headers = [
                "Ageing", "SL NO", "Origin", "No of ctns", "No of Pcs", "Supplier",
                "cargo rcvd date", "WMS JOB NUMBER", "Invoice #", "invoice date", "Po numbers",
                "HSN CODE", "GST", "GST%", "Invoice value INR", "Invoice Wt", "Wh Wt",
                "Vol Wt /CFT", "Char. Wt", "CBM",
                "Dimensions 1", "Dimensions 2", "Dimensions 3", "Dimensions 4", "Dimensions 5",
                "Description", "E-Way Bill", "Date", "Vehicle No.", "Remark",
                "Qty Received (as per Shipper docs)"
            ]
        elif "DAMCO" in customer_name_str:
            headers = [
                "S.No", "STORAGE > 7 Days in BVM", "DATE", "Truck reporting at Warehouse (Time)",
                "Truck into unloading bay", "Dock outtime from unloading bay", "TRUCK NO", "Shipper", "Invoice Number",
                "PO NO", "SO NUMBER", "DESTINATION", "Total No of Cartons", "QTY AS PER INV", "CBM", "INVOICE WEIGHT",
                "WH WEIGHT", "L cms", "W cms", "H cms", "Cartons", "Volume weight", "Location", "Carton No.",
                "DOCS RECEIVED WITH GOODS", "Cargo Condition", "OTL NO", "REMARKS", "Warehouse Job Number",
            ]

        else:
            headers = [
                "Job Number", "Stock Number", "Customer", "Date Of Arrival", "Unloading Start Time",
                "Unloading End Time", "Transporter", "Truck Number", "Consignor", "Consignee",
                "Docs Received", "HAWB", "Destination", "Invoice Number", "Case Number",
                "Invoice Qty", "Invoice Weight (kg)", "Checkin Weight (kg)", "UOM", "Length",
                "Width", "Height", "Dims Qty", "Package Type", "Volume Weight", "CBM",
                "Invoice Value", "Invoice Currency", "Invoice (INR)", "E-Way Bill#", "E-Way Bill Validity",
                "Fumigation Status", "Check In-Out?", "Branch", "Unit", "Bay", "Storage Days",
                "Damage/Deviation?", "GRN Number", "Damages", "Deviations", "Remarks"
            ]
        ws.append(headers)
        gate_in_ids = Gatein_info.objects.filter(gatein_pre_id=pre_gatein_id).values_list('id', flat=True)
        stock_values = None

        if customer_name and gate_in_ids.exists():
            stock_values = Warehouse_goods_info.objects.filter(
                wh_customer_name=customer_name,
                wh_gate_injob_no_id__in=list(gate_in_ids)
            )
        elif customer_name:
            stock_values = Warehouse_goods_info.objects.filter(wh_customer_name=customer_name)
        elif gate_in_ids.exists():
            stock_values = Warehouse_goods_info.objects.filter(wh_gate_injob_no_id__in=list(gate_in_ids))

        if stock_values is not None:
            stock_values = stock_values.filter(
                wh_check_in_out="1"
            ).order_by('-wh_gate_injob_no_id__gatein_arrival_date', 'wh_gate_injob_no_id__gatein_invoice', 'wh_job_no',
                       'id')

            # 👇 ADD HERE
            print("Total stock rows:", stock_values.count())
            print("Unique jobs:", stock_values.values('wh_job_no').distinct().count())

            seen_jobs = set()
            row_index = 0

            job_chk_qty = {}
            job_last_id = {}
            for _sv in stock_values:
                _jn = _sv.wh_job_no
                job_chk_qty[_jn] = job_chk_qty.get(_jn, 0.0) + float(_sv.wh_goods_pieces or 0)
                job_last_id[_jn] = _sv.id
            for stock_value in stock_values:

                # Determine if this customer requires job-level grouping
                is_grouped_cust = any(k in customer_name_str for k in ["GEODIS(H&M)"])

                if is_grouped_cust:
                    if stock_value.wh_job_no in seen_jobs:
                        continue
                    seen_jobs.add(stock_value.wh_job_no)

                i = row_index
                row_index += 1

                _inv_q = float(getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg', 0) or 0)
                _chk_q = job_chk_qty.get(stock_value.wh_job_no, 0.0)
                _is_last_job_row = (stock_value.id == job_last_id.get(stock_value.wh_job_no))
                if _is_last_job_row and _inv_q > 0 and _chk_q < _inv_q:
                    qty_remark = f"{int(_inv_q - _chk_q)} BOX RECEIVED SHORTAGE"
                elif _is_last_job_row and _inv_q > 0 and _chk_q > _inv_q:
                    qty_remark = f"{int(_chk_q - _inv_q)} BOX RECEIVED EXCESS"
                else:
                    _c = str(stock_value.wh_comments or '')
                    if _inv_q > 0 and _chk_q == _inv_q and (
                            'BOX RECEIVED SHORTAGE' in _c.upper() or 'BOX RECEIVED EXCESS' in _c.upper()):
                        qty_remark = ''
                    else:
                        qty_remark = stock_value.wh_comments
                if "DHL" in customer_name_str:
                    is_first_job_row = stock_value.wh_job_no not in seen_jobs
                    seen_jobs.add(stock_value.wh_job_no)
                    eipl_total_pcs = getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg', '') if is_first_job_row else 0
                    eipl_inv_wt = getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_job_row else 0
                    damage_report = DamagereportInfo.objects.filter(dam_wh_job_num=stock_value.wh_job_no).first()

                    remarks = damage_report.dam_comments if damage_report else ""

                    row = [
                        i + 1,
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_arrival_date),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_start_time),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_end_time),
                        (getattr(stock_value.wh_gate_injob_no_id, "gatein_transporter", "") if getattr(
                            stock_value.wh_gate_injob_no_id, "gatein_transporter", "") not in (None, '', 'None') else (
                            stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_transporter_name if stock_value.wh_gate_injob_no_id and stock_value.wh_gate_injob_no_id.gatein_truck_number_n else "")),
                        (getattr(stock_value.wh_gate_injob_no_id, "gatein_truck_number", "") if getattr(
                            stock_value.wh_gate_injob_no_id, "gatein_truck_number", "") not in (None, '', 'None') else (
                            stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_truck_number if stock_value.wh_gate_injob_no_id and stock_value.wh_gate_injob_no_id.gatein_truck_number_n else "")),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_consignee', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_packing_list', '')),
                        getattr(stock_value.wh_gate_injob_no_id, 'gatein_hawb', '') or getattr(
                            stock_value.wh_lb_job_no_id, 'lb_hawb', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_destination', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_invoice', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_po_num', ''),
                        eipl_total_pcs,
                        eipl_inv_wt,
                        stock_value.wh_gross_weight,
                        str(stock_value.wh_uom),
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        stock_value.wh_goods_pieces,
                        stock_value.wh_invoice_value,
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_stock_invoice_currency', '')),
                        stock_value.wh_invoice_amount_inr,
                        getattr(stock_value.wh_gate_injob_no_id, 'gatein_eway_bill', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_validity_date', "") or getattr(
                            stock_value.wh_gate_injob_no_id, 'gatein_eway_validity', "") or ""),
                        str(stock_value.wh_fumigation_process or 'None'),
                        str(stock_value.wh_branch),
                        stock_value.wh_storage_time,
                        stock_value.wh_job_no,
                        stock_value.wh_qr_rand_num,
                        qty_remark,
                        str(getattr(stock_value.wh_fumigation_action, 'action_taken_by', '') or 'None')

                    ]
                elif "EIPL" in customer_name_str:
                    is_first_eipl_row = stock_value.wh_job_no not in seen_jobs
                    seen_jobs.add(stock_value.wh_job_no)
                    eipl_total_pcs = getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg',
                                             '') if is_first_eipl_row else 0
                    eipl_inv_wt = getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_eipl_row else 0
                    row = [
                        i + 1,
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_arrival_date),
                        (stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_mail_recd_date.strftime(
                            '%Y-%m-%d') if stock_value.wh_gate_injob_no_id and stock_value.wh_gate_injob_no_id.gatein_truck_number_n and stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_mail_recd_date else ''),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_start_time),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_end_time),
                        (
                            stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_transporter_name if stock_value.wh_gate_injob_no_id and stock_value.wh_gate_injob_no_id.gatein_truck_number_n else ""),
                        (
                            stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_truck_number if stock_value.wh_gate_injob_no_id and stock_value.wh_gate_injob_no_id.gatein_truck_number_n else ""),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_consignee', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_packing_list', '')),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_customer_service_name', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_cha', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_hawb', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_destination', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_invoice', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_po_num', ''),
                        eipl_total_pcs,
                        eipl_inv_wt,
                        stock_value.wh_gross_weight,
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        stock_value.wh_goods_pieces,
                        stock_value.wh_chargeable_weight,
                        stock_value.wh_cbm,
                        stock_value.wh_invoice_value,
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_stock_invoice_currency', '')),
                        stock_value.wh_invoice_amount_inr,
                        getattr(stock_value.wh_gate_injob_no_id, 'gatein_eway_bill', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_validity_date', "") or getattr(
                            stock_value.wh_gate_injob_no_id, 'gatein_eway_validity', "") or ""),
                        str(stock_value.wh_fumigation_process or 'None'),
                        str(stock_value.wh_branch),
                        stock_value.wh_storage_time,
                        stock_value.wh_job_no,
                        stock_value.wh_qr_rand_num,
                        qty_remark,
                    ]

                elif "DBS" in customer_name_str:
                    is_first_job_row = stock_value.wh_job_no not in seen_jobs
                    seen_jobs.add(stock_value.wh_job_no)
                    row = [
                        i + 1,
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_arrival_date),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_start_time),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_end_time),
                        getattr(stock_value.wh_gate_injob_no_id, "gatein_truck_number", ""),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_destination', ''),
                        stock_value.wh_invoice_amount_inr,
                        stock_value.wh_invoice_value,
                        getattr(stock_value.wh_lb_job_no_id, 'lb_po_num', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_invoice', ''),
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_job_row else 0),
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg', '') if is_first_job_row else 0),
                        stock_value.wh_gross_weight,
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        stock_value.wh_goods_pieces,
                        stock_value.wh_chargeable_weight,
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_packing_list', '')),
                        str(stock_value.wh_branch),
                        stock_value.wh_storage_time,
                        getattr(stock_value.wh_gate_injob_no_id, 'gatein_eway_bill', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_validity_date', "") or getattr(
                            stock_value.wh_gate_injob_no_id, 'gatein_eway_validity', "") or ""),
                        stock_value.wh_job_no,
                        stock_value.wh_qr_rand_num,
                        qty_remark,

                    ]
                elif "JEENA" in customer_name_str:
                    is_first_job_row = stock_value.wh_job_no not in seen_jobs
                    seen_jobs.add(stock_value.wh_job_no)
                    row = [
                        i + 1,
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_arrival_date),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_start_time),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_end_time),
                        getattr(stock_value.wh_gate_injob_no_id, "gatein_truck_number", ""),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_consignee', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_destination', ''),
                        stock_value.wh_invoice_amount_inr,
                        stock_value.wh_invoice_value,
                        getattr(stock_value.wh_lb_job_no_id, 'lb_invoice', ''),
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_job_row else 0),
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg', '') if is_first_job_row else 0),
                        stock_value.wh_gross_weight,
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        stock_value.wh_goods_pieces,
                        stock_value.wh_chargeable_weight,
                        str(stock_value.wh_branch),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_packing_list', '')),
                        stock_value.wh_job_no,
                        stock_value.wh_qr_rand_num,
                        qty_remark,
                    ]

                elif "MAERSK" in customer_name_str:
                    is_first_job_row = stock_value.wh_job_no not in seen_jobs
                    seen_jobs.add(stock_value.wh_job_no)
                    row = [
                        i + 1,
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_arrival_date),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_start_time),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_end_time),
                        getattr(stock_value.wh_gate_injob_no_id, "gatein_truck_number", ""),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_invoice', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_po_num', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_destination', ''),
                        stock_value.wh_goods_pieces,
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg', '') if is_first_job_row else 0),
                        stock_value.wh_cbm,
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_job_row else 0),
                        stock_value.wh_gross_weight,
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        stock_value.wh_goods_pieces,
                        stock_value.wh_chargeable_weight,
                        str(stock_value.wh_branch),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_packing_list', '')),
                        getattr(stock_value.wh_gate_injob_no_id, 'gatein_otl', ''),
                        stock_value.wh_job_no,
                        stock_value.wh_qr_rand_num,
                        qty_remark,
                    ]

                elif "DSV" in customer_name_str:
                    is_first_job_row = stock_value.wh_job_no not in seen_jobs
                    seen_jobs.add(stock_value.wh_job_no)
                    row = [
                        i + 1,
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_arrival_date),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_start_time),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_end_time),
                        getattr(stock_value.wh_gate_injob_no_id, "gatein_truck_number", ""),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_consignee', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_destination', ''),
                        stock_value.wh_invoice_value,
                        stock_value.wh_invoice_amount_inr,
                        getattr(stock_value.wh_lb_job_no_id, 'lb_invoice', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_po_num', ''),
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_job_row else 0),
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg', '') if is_first_job_row else 0),
                        stock_value.wh_gross_weight,
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        stock_value.wh_goods_pieces,
                        stock_value.wh_chargeable_weight,
                        str(stock_value.wh_branch),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_packing_list', '')),
                        getattr(stock_value.wh_gate_injob_no_id, 'gatein_eway_bill', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_validity_date', "") or getattr(
                            stock_value.wh_gate_injob_no_id, 'gatein_eway_validity', "") or ""),
                        stock_value.wh_job_no,
                        stock_value.wh_qr_rand_num,
                        qty_remark,
                    ]
                elif "GEODIS(H&M)" in customer_name_str:

                    gate = stock_value.wh_gate_injob_no_id
                    lb = stock_value.wh_lb_job_no_id

                    # Get all rows for same Job Number
                    same_job_rows = stock_values.filter(
                        wh_job_no=stock_value.wh_job_no
                    )

                    dimensions = []

                    # Aggregation variables
                    total_ctns = 0
                    total_invoice_wt = 0
                    total_wh_wt = 0
                    total_inv_value_inr = 0

                    highest_vol = -1
                    best_pkg = stock_value

                    # collect unique dimensions, aggregate weights/values, and find highest dimension pkg
                    for pkg in same_job_rows:
                        # Dimensions mapping
                        l = pkg.wh_goods_length or 0.0
                        w = pkg.wh_goods_width or 0.0
                        h = pkg.wh_goods_height or 0.0
                        pcs = pkg.wh_goods_pieces or 0.0

                        if l and w and h:
                            dim_string = f"({l}*{w}*{h})={int(pcs)}"
                            if dim_string not in dimensions:
                                dimensions.append(dim_string)

                        # Aggregate sums
                        total_ctns += pcs
                        total_invoice_wt += (pkg.wh_invoice_weight_unit or 0.0)
                        total_wh_wt += (pkg.wh_gross_weight or 0.0)
                        total_inv_value_inr += (pkg.wh_invoice_amount_inr or 0.0)

                        # Find highest dimension set
                        current_vol = l * w * h
                        if current_vol > highest_vol:
                            highest_vol = current_vol
                            best_pkg = pkg

                    # Assign up to 5 dimension columns
                    dim1 = dimensions[0] if len(dimensions) > 0 else ""
                    dim2 = dimensions[1] if len(dimensions) > 1 else ""
                    dim3 = dimensions[2] if len(dimensions) > 2 else ""
                    dim4 = dimensions[3] if len(dimensions) > 3 else ""
                    dim5 = dimensions[4] if len(dimensions) > 4 else ""

                    # Use highest dimension package for CBM and Vol Wt
                    bl = best_pkg.wh_goods_length or 0.0
                    bw = best_pkg.wh_goods_width or 0.0
                    bh = best_pkg.wh_goods_height or 0.0
                    bpcs = best_pkg.wh_goods_pieces or 0.0

                    # Compute CBM: (L*W*H*total_ctns)/1000000
                    try:
                        cbm_cell = (bl * bw * bh * total_ctns) / 1000000.0
                    except Exception:
                        cbm_cell = 0.0

                    # Compute New Volume Weight: (L*W*H/27000)*7*total_ctns
                    try:
                        vol_cell = round(((bl * bw * bh) / 27000.0) * 7.0 * total_ctns, 2)
                    except Exception:
                        vol_cell = 0.0

                    char_cell = vol_cell

                    # Commodity/Description fix
                    commodity_str = ""
                    if gate and gate.gatein_comodity:
                        commodity_str = str(gate.gatein_comodity.stock_type)

                    row = [
                        stock_value.wh_storage_time,
                        i + 1,
                        getattr(lb, "lb_destination", ""),
                        total_ctns,  # Aggregated
                        getattr(gate, "gatein_no_of_pcs", ""),
                        getattr(lb, "lb_shipper", ""),
                        format_dt_excel(gate.gatein_arrival_date),
                        stock_value.wh_job_no,
                        getattr(lb, "lb_invoice", ""),
                        format_dt_excel(getattr(lb, "lb_invoice_date", None)),
                        getattr(lb, "lb_po_num", ""),
                        getattr(gate, "gatein_HSC", ""),
                        getattr(gate, "gatein_GST", ""),
                        getattr(gate, "gatein_GST_percent", ""),

                        total_inv_value_inr,  # Aggregated
                        getattr(lb, "lb_weight", ""),
                        total_wh_wt,  # Aggregated

                        vol_cell,
                        char_cell,
                        cbm_cell,

                        dim1,
                        dim2,
                        dim3,
                        dim4,
                        dim5,

                        stock_value.wh_comments,
                        getattr(gate, "gatein_eway_bill", ""),
                        format_dt_excel(getattr(gate, "gatein_eway_validity", None)),
                        getattr(gate, "gatein_truck_number", ""),
                        commodity_str,  # Fixed: commodity name
                        getattr(lb, "lb_packing_list", ""),
                    ]


                elif "DAMCO" in customer_name_str:

                    gate = stock_value.wh_gate_injob_no_id
                    lb = stock_value.wh_lb_job_no_id

                    # aggregate total pieces for the job from Nadimension or fallback
                    same_job_rows = stock_values.filter(wh_job_no=stock_value.wh_job_no)
                    # Compute total for summary fields (if needed)
                    total_pieces_for_job = 0
                    for pkg in same_job_rows:
                        try:
                            nad_pkg = Nadimension.objects.get(nad_item=pkg.wh_qr_rand_num)
                            total_pieces_for_job += (nad_pkg.nad_quantity or 0)
                        except ObjectDoesNotExist:
                            total_pieces_for_job += (pkg.wh_goods_pieces or 0)

                    # Per-dimension value for this row
                    try:
                        nad_row = Nadimension.objects.get(nad_item=stock_value.wh_qr_rand_num)
                        per_dimension_cartons = nad_row.nad_quantity or 0
                    except ObjectDoesNotExist:
                        per_dimension_cartons = stock_value.wh_goods_pieces or 0

                    # Show QTY AS PER INV only for the first row of each job
                    is_first_job_row = stock_value.wh_job_no not in seen_jobs
                    qty_as_per_inv = ""
                    if is_first_job_row:
                        qty_as_per_inv = getattr(gate, "gatein_no_of_pcs", "")
                        seen_jobs.add(stock_value.wh_job_no)

                    # Standardized CBM and Volume Weight calculation
                    try:
                        l_val = float(stock_value.wh_goods_length) if stock_value.wh_goods_length is not None else 0.0
                        w_val = float(stock_value.wh_goods_width) if stock_value.wh_goods_width is not None else 0.0
                        h_val = float(stock_value.wh_goods_height) if stock_value.wh_goods_height is not None else 0.0
                    except Exception:
                        l_val = w_val = h_val = 0.0

                    try:
                        cbm_calc = (l_val * w_val * h_val * float(per_dimension_cartons or 0)) / 1000000.0
                    except Exception:
                        cbm_calc = 0.0

                    try:
                        vol_wt_calc = round((l_val * w_val * h_val * float(per_dimension_cartons or 0)) / 6000.0, 2)
                    except Exception:
                        vol_wt_calc = 0.0

                    # compute cargo condition from damage report
                    cargo_condition = compute_cargo_condition_for_job(stock_value.wh_job_no)

                    row = [
                        i + 1,
                        format_storage_days_if_over_7(stock_value.wh_storage_time),
                        format_dt_no_seconds(getattr(gate, 'gatein_arrival_date', None)),
                        format_dt_no_seconds(getattr(gate, 'gatein_arrival_date', None)),  # truck reporting time
                        format_dt_no_seconds(getattr(gate, 'gatein_unloading_start_time', None)),
                        format_dt_no_seconds(getattr(gate, 'gatein_unloading_end_time', None)),
                        getattr(gate, "gatein_truck_number", ""),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(lb, "lb_invoice", ""),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_po_num', ''),
                        getattr(gate, "gatein_so_number", ""),
                        getattr(lb, "lb_destination", ""),
                        per_dimension_cartons,  # <-- FIXED: show per-dimension value
                        qty_as_per_inv,
                        cbm_calc,
                        (getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_job_row else 0),
                        stock_value.wh_gross_weight,
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        per_dimension_cartons,  # Cartons column also per-dimension
                        vol_wt_calc,
                        stock_value.wh_bay,
                        format_carton_no_from_qty(total_pieces_for_job),  # still show total for carton no
                        getattr(lb, "lb_packing_list", ""),
                        cargo_condition,
                        getattr(gate, "gatein_otl", ""),
                        stock_value.wh_comments,
                        getattr(gate, "gatein_job_no", "")
                    ]

                else:
                    is_first_job_row = stock_value.wh_job_no not in seen_jobs
                    seen_jobs.add(stock_value.wh_job_no)
                    eipl_total_pcs = getattr(stock_value.wh_lb_job_no_id, 'lb_no_of_pkg', '') if is_first_job_row else 0
                    eipl_inv_wt = getattr(stock_value.wh_lb_job_no_id, 'lb_weight', '') if is_first_job_row else 0
                    damage_report = DamagereportInfo.objects.filter(dam_wh_job_num=stock_value.wh_job_no).first()
                    damage_names = ", ".join(
                        damage_report.dam_damages1.values_list('damage_name', flat=True)) if damage_report else ""
                    deviation_names = ", ".join(
                        damage_report.dam_deviation1.values_list('deviation_name', flat=True)) if damage_report else ""
                    grn_number = damage_report.dam_GRN_num if damage_report else ""
                    remarks = damage_report.dam_comments if damage_report else ""
                    damage_check_flag = False  # Default to False if field is not present

                    row = [
                        stock_value.wh_job_no,
                        stock_value.wh_qr_rand_num,
                        str(stock_value.wh_customer_name or ""),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_arrival_date),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_start_time),
                        format_dt_excel(stock_value.wh_gate_injob_no_id.gatein_unloading_end_time),
                        (
                            stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_transporter_name if stock_value.wh_gate_injob_no_id and stock_value.wh_gate_injob_no_id.gatein_truck_number_n else ''),
                        (
                            stock_value.wh_gate_injob_no_id.gatein_truck_number_n.pregatein_truck_number if stock_value.wh_gate_injob_no_id and stock_value.wh_gate_injob_no_id.gatein_truck_number_n else ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_shipper', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_consignee', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_packing_list', '')),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_hawb', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_destination', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_invoice', ''),
                        getattr(stock_value.wh_lb_job_no_id, 'lb_po_num', ''),
                        eipl_total_pcs,
                        eipl_inv_wt,
                        stock_value.wh_gross_weight,
                        str(stock_value.wh_uom),
                        stock_value.wh_goods_length,
                        stock_value.wh_goods_width,
                        stock_value.wh_goods_height,
                        stock_value.wh_goods_pieces,
                        str(stock_value.wh_goods_package_type),
                        stock_value.wh_chargeable_weight,
                        stock_value.wh_cbm,
                        stock_value.wh_invoice_value,
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_stock_invoice_currency', '')),
                        stock_value.wh_invoice_amount_inr,
                        getattr(stock_value.wh_gate_injob_no_id, 'gatein_eway_bill', ''),
                        str(getattr(stock_value.wh_lb_job_no_id, 'lb_validity_date', "") or getattr(
                            stock_value.wh_gate_injob_no_id, 'gatein_eway_validity', "") or ""),
                        str(stock_value.wh_fumigation_process or 'None'),
                        "Stock on Hand" if str(stock_value.wh_check_in_out) == "Checked-In" else "Checked-In",
                        str(stock_value.wh_branch),
                        str(stock_value.wh_unit),
                        str(stock_value.wh_bay),
                        stock_value.wh_storage_time,
                        "Yes" if damage_check_flag else "No",
                        grn_number,
                        damage_names,
                        deviation_names,
                        remarks,
                    ]

                safe_row = []
                for val in row:
                    if val is None:
                        safe_row.append("")
                    elif isinstance(val, (int, float, datetime)):
                        safe_row.append(val)
                    else:
                        safe_row.append(str(val))

                ws.append(safe_row)

        for cell in ws[1]:
            cell.font = header_font
            cell.fill = yellow_fill
            cell.border = border_style
            cell.alignment = Alignment(horizontal='center', vertical='center')

        for col in ws.columns:
            max_length = 0
            column = col[0].column_letter
            for cell in col:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(cell.value)
                except:
                    pass
            ws.column_dimensions[column].width = max(max_length + 4, 20)

        excel_file = BytesIO()
        wb.save(excel_file)
        excel_file.seek(0)
        wb.close()
        attachment = excel_file
        attachment_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

        file_name = f"{customer_obj.cu_name}_DSR_report.xlsx"
        if subject is None:
            subject = f"{customer_obj.cu_name}_DSR Report"

        message = message.replace('\n', '<br>')
        if pre_gatein_id is None:
            pre_gatein_id = request.session.get('ses_pre_gatein_id')
        send_department_email('warehouse', subject, message, recipient_list, attachment, attachment_type, file_name,
                              cc_list=cc_list)
        messages.success(request, "E-mail sent successfully")
        return redirect(request.META['HTTP_REFERER'])

    else:
        messages.error(request, 'Invalid input in the email form.')
    return redirect(request.META['HTTP_REFERER'])
