from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib import messages
from django.db.models import Sum, Q
import calendar
from datetime import date as dt_date, timedelta, datetime as dt_datetime
from django.utils import timezone as dj_timezone

from ..sub_forms.attached_bill_form import AttachedBillForm
from ..sub_models.attached_bill_mod import AttachedBillInfo
from ..sub_models.vehiclemaster_mod import VehiclemasterInfo
from ..sub_models.tripdetail_mod import TripdetailInfo
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from django.http import HttpResponse


# ==================================================
# ADD ATTACHED BILL
# ==================================================
@login_required(login_url='login_page')
def attached_bill_add(request):
    if request.method == "POST":
        form = AttachedBillForm(request.POST, request.FILES)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.ab_created_by = request.user
            
            # Extract and store separate trip toll/parking costs as JSON
            import json
            trip_costs = {}
            for key, value in request.POST.items():
                if key.startswith('trip_toll_cost_'):
                    trip_id = key.split('_')[-1]
                    parking_val = request.POST.get(f'trip_parking_cost_{trip_id}', '0')
                    try:
                        toll = float(value) if value else 0.0
                        parking = float(parking_val) if parking_val else 0.0
                        trip_costs[str(trip_id)] = {'toll': toll, 'parking': parking}
                    except ValueError:
                        pass
            
            if trip_costs:
                obj.ab_trip_costs = json.dumps(trip_costs)
                
            obj.save()

            messages.success(request, "Attached Bill saved successfully.")
            return redirect('attached_bill_list')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    else:
        form = AttachedBillForm()

    return render(
        request,
        "asset_mgt_app/attached_bill_add.html",
        {
            "form": form,
            "title": "Add Attached Bill"
        }
    )


# ==================================================
# LIST ATTACHED BILLS
# ==================================================
@login_required(login_url='login_page')
def attached_bill_list(request):
    from_date = request.GET.get('from_date', '')
    to_date = request.GET.get('to_date', '')
    vendor_id = request.GET.get('vendor_id', '')

    bills = AttachedBillInfo.objects.all().order_by('-ab_created_at')
    if from_date:
        bills = bills.filter(ab_from_date__gte=from_date)
    if to_date:
        bills = bills.filter(ab_to_date__lte=to_date)
    if vendor_id:
        bills = bills.filter(ab_vendor_id=vendor_id)

    # Fetch only vendors who have at least one Attached vehicle (ownership_id=2)
    from sms_app.sub_models.vendor_info_mod import Vendor_info
    from sms_app.sub_models.vehiclemaster_mod import VehiclemasterInfo
    attached_vendor_ids = VehiclemasterInfo.objects.filter(vm_ownership_id=2).exclude(vm_vendor=None).values_list('vm_vendor_id', flat=True).distinct()
    vendors = Vendor_info.objects.filter(id__in=attached_vendor_ids).order_by('vend_name')

    return render(
        request,
        "asset_mgt_app/attached_bill_list.html",
        {
            "bills": bills,
            "from_date": from_date,
            "to_date": to_date,
            "vendor_id": vendor_id,
            "vendors": vendors,
        }
    )


# ==================================================
# EDIT ATTACHED BILL
# ==================================================
@login_required(login_url='login_page')
def attached_bill_edit(request, id):
    record = get_object_or_404(AttachedBillInfo, id=id)
    is_readonly = False
    if not request.user.is_superuser:
        from ..models import UserPageAccess
        perm = UserPageAccess.objects.filter(user=request.user, page_key='tms_attached_bill').first()
        is_readonly = not (perm and perm.can_edit)

    if request.method == "POST":
        if is_readonly:
            messages.error(request, "You do not have permission to edit this Attached Bill.")
            return redirect('attached_bill_edit', id=id)
        form = AttachedBillForm(request.POST, request.FILES, instance=record)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.ab_updated_by = request.user
            
            # Extract and store separate trip toll/parking costs as JSON
            import json
            trip_costs = {}
            for key, value in request.POST.items():
                if key.startswith('trip_toll_cost_'):
                    trip_id = key.split('_')[-1]
                    parking_val = request.POST.get(f'trip_parking_cost_{trip_id}', '0')
                    try:
                        toll = float(value) if value else 0.0
                        parking = float(parking_val) if parking_val else 0.0
                        trip_costs[str(trip_id)] = {'toll': toll, 'parking': parking}
                    except ValueError:
                        pass
            
            if trip_costs:
                obj.ab_trip_costs = json.dumps(trip_costs)
            else:
                obj.ab_trip_costs = ""
                
            obj.save()

            messages.success(request, "Attached Bill updated successfully.")
            return redirect('attached_bill_list')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    else:
        form = AttachedBillForm(instance=record)

    return render(
        request,
        "asset_mgt_app/attached_bill_add.html",
        {
            "form": form,
            "record": record,
            "title": "Edit Attached Bill",
            "is_readonly": is_readonly,
        }
    )


# ==================================================
# DELETE ATTACHED BILL
# ==================================================
@login_required(login_url='login_page')
def attached_bill_delete(request, id):
    if request.session.get('ses_role') not in ['Admin', 'Super User']:
        messages.error(request, "You do not have permission to delete this record.")
        return redirect('attached_bill_list')

    record = get_object_or_404(AttachedBillInfo, id=id)
    if request.method == "POST":
        record.delete()
        messages.success(request, "Attached Bill deleted successfully.")
    return redirect('attached_bill_list')


# ==================================================
# QUICK MEDIA UPLOAD
# ==================================================
@login_required(login_url='login_page')
def attached_bill_upload(request, id):
    record = get_object_or_404(AttachedBillInfo, id=id)
    if request.method == "POST" and request.FILES.get('ab_bill_upload'):
        record.ab_bill_upload = request.FILES.get('ab_bill_upload')
        record.save()
        messages.success(request, "File uploaded successfully.")
    return redirect('attached_bill_list')


# ==================================================
# AJAX: GET VEHICLE DETAILS & KM RUN
# ==================================================
@login_required(login_url='login_page')
def get_attached_vehicle_details(request):
    vendor_id = request.GET.get('vendor_id')
    vehicle_id = request.GET.get('vehicle_id')
    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')

    data = {'trips': [], 'total_km_run': 0, 'leave_days': 0, 'vehicle_type': '', 'buy_cost': 0, 'agreed_km': 0, 'extra_km_rate': 0}

    def parse_dt(d_str):
        if not d_str: return None
        try: return dt_date.fromisoformat(d_str)
        except:
            try:
                p = d_str.split('-')
                if len(p) == 3: return dt_date(int(p[2]), int(p[1]), int(p[0]))
            except: pass
        return None

    f_dt_obj = parse_dt(from_date)
    t_dt_obj = parse_dt(to_date)

    try:
        if vehicle_id:
            try:
                vehicle = VehiclemasterInfo.objects.get(id=vehicle_id)
                data.update({
                    'vehicle_type': str(vehicle.vm_vehicletype) if vehicle.vm_vehicletype else "",
                    'buy_cost': float(vehicle.vm_buycost) if vehicle.vm_buycost and str(vehicle.vm_buycost).replace('.','',1).isdigit() else 0.0,
                    'agreed_km': float(vehicle.vm_agreedkm) if vehicle.vm_agreedkm and str(vehicle.vm_agreedkm).replace('.','',1).isdigit() else 0.0,
                    'extra_km_rate': float(vehicle.vm_extrakm) if vehicle.vm_extrakm and str(vehicle.vm_extrakm).replace('.','',1).isdigit() else 0.0,
                })
            except VehiclemasterInfo.DoesNotExist:
                pass
        elif vendor_id:
            pass

        filters = Q()
        if vehicle_id:
            try:
                vehicle = VehiclemasterInfo.objects.get(id=vehicle_id)
                # Strict check: vehicle must belong to selected vendor if vendor_id is given
                if vendor_id and str(vehicle.vm_vendor_id) != str(vendor_id):
                    return JsonResponse(data)
                filters &= Q(tr_vehiclenumber=vehicle.vm_registrationnumber)
            except VehiclemasterInfo.DoesNotExist:
                return JsonResponse(data)
        elif vendor_id:
            vehicle_reg_nos = VehiclemasterInfo.objects.filter(vm_vendor_id=vendor_id, vm_ownership_id=2).values_list('vm_registrationnumber', flat=True)
            filters &= Q(tr_vehiclenumber__in=vehicle_reg_nos)

        # Strict match: ONLY include trips executed as ATTACHED (tr_vehiclesource_id=2), excluding MARKET or OWN
        filters &= Q(tr_vehiclesource_id=2)
        
        if f_dt_obj and t_dt_obj:
            from_date_str = f_dt_obj.isoformat()  # YYYY-MM-DD
            to_date_str   = t_dt_obj.isoformat()
            filters &= (
            Q(tr_departeddate__date__gte=from_date_str) &
            Q(tr_departeddate__date__lte=to_date_str)
        )

        if filters and f_dt_obj and t_dt_obj:
            bill_id = request.GET.get('bill_id')
            billed_trips_query = AttachedBillInfo.objects.all()
            if bill_id:
                billed_trips_query = billed_trips_query.exclude(id=bill_id)
            
            already_billed = []
            for b_trips in billed_trips_query.values_list('ab_selected_trips', flat=True):
                if b_trips:
                    already_billed.extend([t.strip() for t in b_trips.split(',') if t.strip()])

            # ── Compute Total KM BEFORE excluding already-billed trips ──────────────
            # This ensures Total KM always matches the Vehicle Log Report (all trips
            # for the vehicle in the period, regardless of billing status).
            all_period_trips = TripdetailInfo.objects.filter(filters).filter(
                tr_category_id__in=[1, 2, 3],  # Regular + Empty + Business Empty
                tc_financestatus_id__in=[2, 4, 5, 6, 7, 9, 10]
            )
            total_km_run_sum = 0
            for t in all_period_trips:
                s_km = t.tr_reportedkm_pickup if t.tr_reportedkm_pickup else (t.tr_departedkm or 0)
                c_km = t.tr_reportedkm_delivery if t.tr_reportedkm_delivery else (t.tr_reportedkm or 0)
                if c_km and s_km:
                    diff = c_km - s_km
                    if 0 < diff < 15000:
                        total_km_run_sum += diff
            # ────────────────────────────────────────────────────────────────────────

            # NOW apply already_billed exclusion so the trip TABLE only shows
            # trips that are not yet billed in another bill.
            if already_billed:
                filters &= ~Q(tr_tripnumber__in=already_billed)

            trip_dates = set()
            for t in all_period_trips:
                t_start_dt = t.tr_departeddate_pickup or t.tr_departeddate
                t_end_dt = t.tr_reporteddate_pickup or t.tr_reporteddate
                
                if not t_start_dt and not t_end_dt:
                    continue
                
                from django.utils import timezone
                t_start = timezone.localtime(t_start_dt).date() if t_start_dt else f_dt_obj
                t_end = timezone.localtime(t_end_dt).date() if t_end_dt else t_start
                
                temp_date = t_start
                while temp_date <= t_end:
                    trip_dates.add(temp_date)
                    temp_date += timedelta(days=1)

            # Trips table stays category 1 only — this list is what gets billed per-trip,
            # Empty/Business Empty trips aren't individually billable line items.
            # We also filter by financestatus so 'Trip Started' etc. are excluded (matches P&L report).
            trips = TripdetailInfo.objects.filter(filters).filter(
                Q(tr_category_id=1) | Q(tc_financestatus_id=10),
                tc_financestatus_id__in=[2, 4, 5, 6, 7, 9, 10]
            ).order_by('tr_departeddate')

            saved_costs = {}
            if bill_id:
                try:
                    bill_record = AttachedBillInfo.objects.get(id=bill_id)
                    if bill_record.ab_trip_costs:
                        import json
                        saved_costs = json.loads(bill_record.ab_trip_costs)
                except Exception:
                    pass

            for trip in trips:
                # Per-trip KM logic updated to match Vehicle Log Report
                start_km = trip.tr_reportedkm_pickup if trip.tr_reportedkm_pickup else (trip.tr_departedkm or 0)
                closing_km = trip.tr_reportedkm_delivery if trip.tr_reportedkm_delivery else (trip.tr_reportedkm or 0)
                km = 0
                if closing_km and start_km:
                    diff = closing_km - start_km
                    if 0 < diff < 15000:
                        km = diff

                from django.utils import timezone
                trip_dte = timezone.localtime(trip.tr_departeddate).date() if trip.tr_departeddate else None

                if trip_dte and f_dt_obj <= trip_dte <= t_dt_obj:
                    customer_name = trip.tr_enquirynumber.en_customername.cu_name if trip.tr_enquirynumber and trip.tr_enquirynumber.en_customername else "N/A"
                    
                    # Override toll and parking if we have saved values in the bill
                    toll_c = float(trip.tc_tollcost or 0)
                    parking_c = float(trip.tc_parkingcost or 0)
                    
                    trip_id_str = str(trip.id)
                    if trip_id_str in saved_costs:
                        toll_c = float(saved_costs[trip_id_str].get('toll', 0))
                        parking_c = float(saved_costs[trip_id_str].get('parking', 0))
                            
                    data['trips'].append({
                        'id': trip.id,
                        'trip_date': timezone.localtime(trip.tr_departeddate).strftime('%d-%m-%Y') if trip.tr_departeddate else "",
                        'trip_no': trip.tr_tripnumber or "",
                        'cnote': trip.tr_consignmentnumber.co_consignmentnumber if trip.tr_consignmentnumber else "",
                        'customer': customer_name,
                        'from': str(trip.tr_departedlocation) if trip.tr_departedlocation else "",
                        'to': str(trip.tr_reportedlocation) if trip.tr_reportedlocation else "",
                        'trip_km': km,
                        'selling_cost': float(trip.tc_tripcost or 0),
                        'buy_cost': 0.0, # Will be calculated on frontend from header distribution
                        'parking_cost': parking_c,
                        'toll_cost': toll_c,
                        'total_buy_cost': 0.0 # Will be calculated on frontend
                    })

            # Total KM = sum of Used KM for ALL period trips (matches Vehicle Log Report)
            data['total_km_run'] = total_km_run_sum
            data['debug_version'] = 'v2-allcats-fix'
            if f_dt_obj and t_dt_obj:
                # Build the full set of leave dates first
                leave_dates_set = set()
                curr = f_dt_obj
                while curr <= t_dt_obj:
                    if curr not in trip_dates:
                        leave_dates_set.add(curr)
                    curr += timedelta(days=1)

                # Exclude ALL Sundays from Leave Days count
                leave_days_count = sum(1 for d in leave_dates_set if d.weekday() != 6)
                data['leave_days'] = leave_days_count
                
                # Calculate holidays (idle Sundays)
                data['holidays'] = sum(1 for d in leave_dates_set if d.weekday() == 6)
        else:
            data['total_km_run'] = 0
            data['leave_days'] = 0
            data['holidays'] = 0

    except Exception as e:
        data['error'] = str(e)
        import traceback
        data['traceback'] = traceback.format_exc()

    return JsonResponse(data)


@login_required(login_url='login_page')
def attached_bill_export_tally(request):
    """Export Attached Bills in Tally-friendly Excel format.
    Supports optional GET params: from_date and to_date (YYYY-MM-DD).
    """
    from_date = request.GET.get('from_date', '')
    to_date = request.GET.get('to_date', '')
    vendor_id = request.GET.get('vendor_id', '')

    bills = AttachedBillInfo.objects.all().order_by('ab_bill_date')
    if from_date:
        bills = bills.filter(ab_from_date__gte=from_date)
    if to_date:
        bills = bills.filter(ab_to_date__lte=to_date)
    if vendor_id:
        bills = bills.filter(ab_vendor_id=vendor_id)

    wb = Workbook()
    ws = wb.active
    ws.title = "Tally Export"

    headers = [
        "VOUCHER NUMBER", "DATE", "REF NO.", "SUNDRY CREDITORS", "TOTAL AMT",
        "EXPENSES LEDGER", "AMOUNT", "Primary Cost Category", "Job No",
        "VEH. NO.", "Customer", "TDS LEDGER", "TDS AMOUNT", "NARRATION"
    ]
    ws.append(headers)

    header_font = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="B2FFFF")
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    expense_fill = PatternFill("solid", fgColor="FFE5CC")

    for bill in bills:
        selected_trip_numbers = []
        if bill.ab_selected_trips:
            selected_trip_numbers = [t.strip() for t in bill.ab_selected_trips.split(',') if t.strip()]

        trips = TripdetailInfo.objects.filter(tr_tripnumber__in=selected_trip_numbers).select_related('tr_enquirynumber', 'tr_consignmentnumber')

        empty_trips = []
        if bill.ab_vehicle_number and bill.ab_from_date and bill.ab_to_date:
            strict_filters = Q(tr_vehiclenumber=bill.ab_vehicle_number.vm_registrationnumber)
            
            expanded_start = bill.ab_from_date - timedelta(days=1)
            expanded_end = bill.ab_to_date + timedelta(days=1)
            ist_start = dj_timezone.make_aware(dt_datetime(expanded_start.year, expanded_start.month, expanded_start.day, 0, 0, 0))
            ist_end = dj_timezone.make_aware(dt_datetime(expanded_end.year, expanded_end.month, expanded_end.day, 23, 59, 59))
            
            strict_filters &= Q(tr_departeddate__gte=ist_start, tr_departeddate__lte=ist_end)
            empty_trips = TripdetailInfo.objects.filter(strict_filters).filter(tr_category_id__in=[2, 3]).filter(tr_vehiclesource_id__in=[1, 2]).select_related('tr_enquirynumber', 'tr_consignmentnumber')

        all_trips = list(trips) + list(empty_trips)
        unique_trips = []
        seen_trip_ids = set()
        for t in all_trips:
            if t.id not in seen_trip_ids:
                seen_trip_ids.add(t.id)
                unique_trips.append(t)

        # Financial year and month in voucher
        if bill.ab_bill_date:
            year = bill.ab_bill_date.year
            month = bill.ab_bill_date.month
            if month >= 4:
                fy_str = f"{str(year)[-2:]}-{str(year+1)[-2:]}"
            else:
                fy_str = f"{str(year-1)[-2:]}-{str(year)[-2:]}"
            month_str_num = f"{month:02d}"
        else:
            fy_str = "00-00"
            month_str_num = "00"

        voucher_number = f"MAA_ATT_{fy_str}_{month_str_num}_{bill.id:03d}"
        bill_date = bill.ab_bill_date.strftime("%d-%m-%Y") if bill.ab_bill_date else ""
        ref_no = bill.ab_bill_no or ""
        vendor_name = bill.ab_vendor.vend_name if bill.ab_vendor else ""
        # Show payable amount in the TOTAL AMT column; fall back to bill amount if payable not set
        total_amt = float(bill.ab_payable_amount if (bill.ab_payable_amount is not None and bill.ab_payable_amount != 0) else (bill.ab_bill_amount or 0.0))

        tds_amount = float(bill.ab_tds_amount or 0.0)
        # Determine TDS ledger label based on saved TDS type
        tds_ledger = ""
        try:
            tds_type = (bill.ab_tds_type or '').strip()
            if tds_amount > 0:
                if tds_type == 'Company':
                    tds_ledger = "TDS Payable 194C (Company)"
                else:
                    tds_ledger = "TDS Payable 194C (Non Company)"
        except Exception:
            tds_ledger = "TDS Payable 194C (Non Company)" if tds_amount > 0 else ""

        month_short = bill.ab_from_date.strftime('%b%y') if bill.ab_from_date else ""
        rec_date_str = bill.ab_created_at.strftime('%d-%b-%y') if bill.ab_created_at else ""
        narration = f"Being ATT Vehicle expenses for the month of {month_short} (Bill Received on {rec_date_str})"

        is_first_row = True

        if not unique_trips:
            vehicle_disp = ""
            if bill.ab_vehicle_number and getattr(bill.ab_vehicle_number, 'vm_registrationnumber', None):
                vehicle_disp = f"{bill.ab_vehicle_number.vm_registrationnumber}(A)"
            toll_amt = float(bill.ab_toll_cost or 0)
            trans_amt = round(total_amt - toll_amt, 2) if (toll_amt > 0 and total_amt >= toll_amt) else total_amt
            row = [
                voucher_number, bill_date, ref_no, vendor_name, total_amt,
                "Transportation", trans_amt, "Maa-Att", "",
                vehicle_disp, "", (tds_ledger if tds_amount > 0 else ""), (tds_amount if tds_amount > 0 else ""), narration
            ]
            ws.append(row)
            ws.cell(row=ws.max_row, column=6).fill = expense_fill
            if toll_amt > 0:
                toll_row = [
                    voucher_number, bill_date, ref_no, "", "",
                    "Toll", toll_amt, "Maa-Att", "",
                    vehicle_disp, "", "", "", narration
                ]
                ws.append(toll_row)
                ws.cell(row=ws.max_row, column=6).fill = expense_fill
            continue

        # Parse saved per-trip costs from AttachedBillInfo.ab_trip_costs JSON
        saved_costs = {}
        if bill.ab_trip_costs:
            try:
                import json
                saved_costs = json.loads(bill.ab_trip_costs)
            except Exception:
                saved_costs = {}

        def get_trip_toll(t):
            t_id_str = str(t.id)
            if t_id_str in saved_costs:
                return float(saved_costs[t_id_str].get('toll', 0) or 0)
            return float(t.tc_tollcost or 0)

        # Separate regular trips from empty/business empty
        regular_trips = [t for t in unique_trips if getattr(t, 'tr_category_id', None) not in [2, 3]]
        empty_only_trips = [t for t in unique_trips if getattr(t, 'tr_category_id', None) == 2]
        biz_empty_trips = [t for t in unique_trips if getattr(t, 'tr_category_id', None) == 3]

        total_toll = sum(get_trip_toll(t) for t in regular_trips)
        if float(bill.ab_toll_cost or 0) > total_toll:
            total_toll = float(bill.ab_toll_cost or 0)

        bill_buy_cost = float(bill.ab_bill_amount or 0) - total_toll

        def calc_trip_km(trip):
            start_km = trip.tr_reportedkm_pickup if trip.tr_reportedkm_pickup else (trip.tr_departedkm or 0)
            closing_km = trip.tr_reportedkm_delivery if trip.tr_reportedkm_delivery else (trip.tr_reportedkm or 0)
            if closing_km and start_km:
                diff = closing_km - start_km
                if 0 < diff < 15000:
                    return diff
            return 0

        # Calculate total KM by summing all trips included in this export (selected + empty in range)
        bill_total_km = sum(calc_trip_km(t) for t in unique_trips)
        if bill_total_km == 0:
            bill_total_km = float(bill.ab_total_km_run or 0)

        def calc_buy_cost(trip_km):
            if bill_total_km > 0 and trip_km > 0:
                return round((bill_buy_cost / bill_total_km) * trip_km, 2)
            return 0.0

        # Pre-calculate proportional amounts for ALL rows (regular + empty + biz empty)
        # so we can adjust the last row to make the sum exactly equal bill_buy_cost
        all_rows = []  # each entry: (type, trip_or_None, km, amount, job_no, customer_name, vehicle_disp, narration_suffix)

        allocated_toll = 0.0
        for trip in regular_trips:
            cnote = trip.tr_consignmentnumber.co_consignmentnumber if trip.tr_consignmentnumber else ""
            job_no = cnote or (trip.tr_enquirynumber.en_enquirynumber if trip.tr_enquirynumber else (trip.tr_tripnumber or ""))
            customer_name = ""
            if trip.tr_enquirynumber and getattr(trip.tr_enquirynumber, 'en_customername', None):
                try:
                    customer_name = trip.tr_enquirynumber.en_customername.cu_name
                except:
                    customer_name = str(trip.tr_enquirynumber.en_customername)
            trip_km = calc_trip_km(trip)
            transport_cost = calc_buy_cost(trip_km)
            vehicle_disp = f"{trip.tr_vehiclenumber}(A)" if trip.tr_vehiclenumber else ""
            all_rows.append(("Transportation", transport_cost, job_no, vehicle_disp, customer_name, ""))
            trip_toll = get_trip_toll(trip)
            if trip_toll > 0:
                allocated_toll += trip_toll
                all_rows.append(("Toll", trip_toll, job_no, vehicle_disp, customer_name, ""))

        # If header toll cost exists but wasn't individually broken down per trip, assign remainder to last regular trip
        if total_toll > allocated_toll and regular_trips:
            rem_toll = round(total_toll - allocated_toll, 2)
            last_trip = regular_trips[-1]
            cnote = last_trip.tr_consignmentnumber.co_consignmentnumber if last_trip.tr_consignmentnumber else ""
            job_no = cnote or (last_trip.tr_enquirynumber.en_enquirynumber if last_trip.tr_enquirynumber else (last_trip.tr_tripnumber or ""))
            customer_name = ""
            if last_trip.tr_enquirynumber and getattr(last_trip.tr_enquirynumber, 'en_customername', None):
                try:
                    customer_name = last_trip.tr_enquirynumber.en_customername.cu_name
                except:
                    customer_name = str(last_trip.tr_enquirynumber.en_customername)
            vehicle_disp = f"{last_trip.tr_vehiclenumber}(A)" if last_trip.tr_vehiclenumber else ""
            all_rows.append(("Toll", rem_toll, job_no, vehicle_disp, customer_name, ""))

        # Consolidated empty row
        if empty_only_trips:
            total_empty_km = sum(calc_trip_km(t) for t in empty_only_trips)
            total_empty_amount = calc_buy_cost(total_empty_km)
            vehicle_disp = f"{bill.ab_vehicle_number.vm_registrationnumber}(A)" if bill.ab_vehicle_number and getattr(bill.ab_vehicle_number, 'vm_registrationnumber', None) else ""
            all_rows.append(("Transportation", total_empty_amount, "NA(J)", vehicle_disp, "NA(C)", " (Empty)"))

        # Consolidated business empty row
        if biz_empty_trips:
            total_biz_km = sum(calc_trip_km(t) for t in biz_empty_trips)
            total_biz_amount = calc_buy_cost(total_biz_km)
            vehicle_disp = f"{bill.ab_vehicle_number.vm_registrationnumber}(A)" if bill.ab_vehicle_number and getattr(bill.ab_vehicle_number, 'vm_registrationnumber', None) else ""
            all_rows.append(("Transportation", total_biz_amount, "NA(J)", vehicle_disp, "NA(C)", " (Business Empty)"))

        # Adjust last Transportation row so sum of all Transportation amounts = bill_buy_cost exactly
        transport_rows_idx = [i for i, r in enumerate(all_rows) if r[0] == "Transportation"]
        if transport_rows_idx:
            current_transport_sum = sum(all_rows[i][1] for i in transport_rows_idx)
            diff = round(bill_buy_cost - current_transport_sum, 2)
            if diff != 0:
                # Always absorb the difference (regardless of size) into the last Transportation row silently to prevent adjustment rows
                last_idx = transport_rows_idx[-1]
                r = all_rows[last_idx]
                all_rows[last_idx] = (r[0], round(r[1] + diff, 2), r[2], r[3], r[4], r[5])

        # Write all rows to worksheet
        for exp_name, amt, job_no, vehicle_disp, customer_name, narr_suffix in all_rows:
            row = [
                voucher_number, bill_date, ref_no,
                vendor_name if is_first_row else "",
                total_amt if is_first_row else "",
                exp_name, amt,
                "Maa-Att", job_no, vehicle_disp, customer_name,
                tds_ledger if is_first_row else "",
                tds_amount if is_first_row and tds_amount > 0 else "",
                narration + narr_suffix
            ]
            ws.append(row)
            ws.cell(row=ws.max_row, column=6).fill = expense_fill
            is_first_row = False

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Attached_Bill_Tally_Export.xlsx"'
    wb.save(response)
    return response


@login_required(login_url='login_page')
def attached_bill_summary(request, id):
    """Return structured summary data for the bill summary modal."""
    bill = get_object_or_404(AttachedBillInfo, id=id)
    vehicle = bill.ab_vehicle_number
    vendor = bill.ab_vendor

    # --- Period info ---
    from_date = bill.ab_from_date
    to_date = bill.ab_to_date
    days_in_month = 0
    working_days = 0
    if from_date and to_date:
        days_in_month = (to_date - from_date).days + 1
    # --- Use SAVED bill fields for reliable values ---
    contract_amount = float(bill.ab_buy_cost or 0)
    leave_days = bill.ab_leave_days or 0
    leave_amount = float(bill.ab_leave_amount or 0)
    sunday_leave = bill.ab_sunday_leave or 0
    sunday_leave_amount = float(bill.ab_sunday_leave_amount or 0)
    agreed_km      = float(bill.ab_agreed_km or 0)
    total_km_saved = float(bill.ab_total_km_run or 0)   # saved total KM from ADD/EDIT
    extra_km       = float(bill.ab_extra_km_run or 0)
    extra_km_amount = float(bill.ab_extra_km_amount or 0)
    toll_cost      = float(bill.ab_toll_cost or 0)
    actual_amount  = float(bill.ab_bill_amount or 0)
    
    # Recalculate working_days for calculation vs display
    # Denominator for leave_per_day is now all days in the month (100% days rule)
    calc_working_days = days_in_month  
    leave_per_day = (contract_amount / calc_working_days) if calc_working_days > 0 else 0
    
    # Display working days will be calculated from actual vehicle log (trip dates) below

    # Fetch ALL trips for this vehicle in the expanded range to calculate leave days correctly
    all_trip_dates = set()
    actual_empty_km = 0.0
    actual_business_empty_km = 0.0
    if vehicle:
        expanded_start = from_date - timedelta(days=1)
        expanded_end = to_date + timedelta(days=1)
        all_trips_in_period = TripdetailInfo.objects.filter(
            tr_vehiclenumber=vehicle.vm_registrationnumber,
            tr_vehiclesource_id=2,
            tr_departeddate__date__range=[expanded_start, expanded_end]
        )
        for t in all_trips_in_period:
            if t.tr_departeddate:
                sd = t.tr_departeddate.date()
                ed = (t.tr_reporteddate_delivery or t.tr_reporteddate or t.tr_departeddate).date()
                curr_t = sd
                while curr_t <= ed:
                    all_trip_dates.add(curr_t)
                    curr_t += timedelta(days=1)

        # Filter all_trip_dates to only those within the billed period
        billed_trip_dates = {d for d in all_trip_dates if from_date <= d <= to_date}
        display_working_days = len(billed_trip_dates)

        if bill.ab_holidays is not None and bill.ab_holidays > 0:
            holiday_sundays = bill.ab_holidays
        else:
            total_sundays = sum(1 for d in range(days_in_month) if (from_date + timedelta(days=d)).weekday() == 6)
            working_sundays = sum(1 for d in billed_trip_dates if d.weekday() == 6)
            holiday_sundays = max(0, total_sundays - working_sundays)

        # Compute actual empty KM (category 2 or 3) matching Total KM run period (departed date range)
        km_filters = Q(tr_vehiclenumber=vehicle.vm_registrationnumber)
        km_filters &= Q(tr_departeddate__date__range=[from_date, to_date])
        all_km_trips = TripdetailInfo.objects.filter(km_filters).filter(
            tr_vehiclesource_id__in=[1, 2],
            tc_financestatus_id__in=[2, 4, 5, 6, 7, 9, 10]
        )
        for t in all_km_trips:
            if t.tr_category_id in [2, 3]:
                s_km = t.tr_reportedkm_pickup if t.tr_reportedkm_pickup else (t.tr_departedkm or 0)
                c_km = t.tr_reportedkm_delivery if t.tr_reportedkm_delivery else (t.tr_reportedkm or 0)
                if c_km and s_km:
                    diff = c_km - s_km
                    if 0 < diff < 15000:
                        if t.tr_category_id == 2:
                            actual_empty_km += diff
                        elif t.tr_category_id == 3:
                            actual_business_empty_km += diff
    else:
        display_working_days = max(0, days_in_month - leave_days)
        holiday_sundays = 0
        if bill.ab_holidays is not None and bill.ab_holidays > 0:
            holiday_sundays = bill.ab_holidays
        elif from_date and to_date:
            holiday_sundays = sum(1 for d in range(days_in_month) if (from_date + timedelta(days=d)).weekday() == 6)

    non_movement_days = bill.ab_non_movement_days or 0

    # --- Fetch selected trips ONLY ---
    selected_trip_numbers = [t.strip() for t in (bill.ab_selected_trips or '').split(',') if t.strip()]
    total_trips = len(selected_trip_numbers)

    trips = []
    if selected_trip_numbers:
        trip_filters = Q(tr_tripnumber__in=selected_trip_numbers) & Q(tr_vehiclesource_id=2)
        # Optional: verify vehicle and date range for data integrity
        if vehicle:
            trip_filters &= Q(tr_vehiclenumber=vehicle.vm_registrationnumber)
        
        trips = list(TripdetailInfo.objects.filter(trip_filters).select_related(
            'tr_departedlocation', 'tr_reportedlocation', 'tr_enquirynumber'
        ))

    # --- Fetch selected trips ONLY (for KM/Selling) ---
    selected_trip_numbers = [t.strip() for t in (bill.ab_selected_trips or '').split(',') if t.strip()]
    total_trips = len(selected_trip_numbers)
    trips = []
    if selected_trip_numbers:
        trip_filters = Q(tr_tripnumber__in=selected_trip_numbers) & Q(tr_vehiclesource_id=2)
        if vehicle:
            trip_filters &= Q(tr_vehiclenumber=vehicle.vm_registrationnumber)
        trips = list(TripdetailInfo.objects.filter(trip_filters).select_related(
            'tr_departedlocation', 'tr_reportedlocation', 'tr_enquirynumber'
        ))

    per_km_amount = ((actual_amount - toll_cost) / total_km_saved) if total_km_saved > 0 else 0
    # trip_days for display in summary
    summary_billed_trip_dates = set()
    trip_km_run = 0
    loaded_buy_cost = 0.0
    for t in trips:
        start_km = t.tr_reportedkm_pickup if t.tr_reportedkm_pickup else (t.tr_departedkm or 0)
        closing_km = t.tr_reportedkm_delivery if t.tr_reportedkm_delivery else (t.tr_reportedkm or 0)
        if closing_km and start_km:
            diff = closing_km - start_km
            if 0 < diff < 15000:
                trip_km_run += diff
                loaded_buy_cost += round(per_km_amount * diff, 2)
        if t.tr_departeddate:
            d = t.tr_departeddate.date()
            if d.weekday() != 6:  # Exclude Sundays (0=Monday, 6=Sunday)
                summary_billed_trip_dates.add(d)

    # --- Empty KM = from DB trips with category 2 or 3 ---
    empty_km           = actual_empty_km
    business_empty_km  = actual_business_empty_km

    business_km = trip_km_run
    display_total_km = business_km + empty_km + business_empty_km

    days_run   = display_working_days
    trip_ratio = round(total_trips / days_run, 2) if days_run > 0 else 0
    trip_index = f"{total_trips} TRIPS / {days_run} WORKING DAYS = {trip_ratio} TRIPS/DAY" if days_run > 0 else f"{total_trips} TRIPS"

    empty_km_buy_cost  = per_km_amount * empty_km
    business_empty_km_buy_cost = per_km_amount * business_empty_km

    # --- Selling = sum of all trip charges billed to customer ---
    from .transport_reports_view import get_tms_report_transport_charge
    from ..models import TransInvoiceInfo, Vehicle_allotmentInfo
    
    def safe_num(val):
        try:
            return float(val) if val else 0.0
        except (ValueError, TypeError):
            return 0.0

    # Fetch invoices and allotments for the trips in this bill to accurately compute Selling
    trip_ids = [t.id for t in trips]
    invoices = {inv.ti_trip_id: inv for inv in TransInvoiceInfo.objects.filter(ti_trip_id__in=trip_ids)}
    enq_ids = [t.tr_enquirynumber_id for t in trips]
    allotments_qs = Vehicle_allotmentInfo.objects.filter(va_enquirynumber_id__in=enq_ids).select_related('va_vehiclenumber')
    va_map = {}
    for va in allotments_qs:
        eq_id = va.va_enquirynumber_id
        v_no = va.va_vehiclenumber.vm_registrationnumber.replace(" ", "").upper() if va.va_vehiclenumber else ""
        if v_no:
            va_map[(eq_id, v_no)] = va
        if eq_id not in va_map or va.va_vendor:
            va_map[eq_id] = va

    selling = 0.0
    for t in trips:
        inv = invoices.get(t.id)
        clean_veh_no = t.tr_vehiclenumber.replace(" ", "").upper() if t.tr_vehiclenumber else ""
        allotment = va_map.get((t.tr_enquirynumber_id, clean_veh_no)) or va_map.get(t.tr_enquirynumber_id)
        
        selling_trip = get_tms_report_transport_charge(t, inv=inv, allotment=allotment)
        selling_toll = safe_num(inv.ti_toll_charges) if inv else (safe_num(t.tc_tollcost) if getattr(t, 'tc_tollcost_check', True) else 0.0)
        selling_parking = safe_num(inv.ti_parking_charges) if inv else (safe_num(t.tc_parkingcost) if getattr(t, 'tc_parkingcost_check', True) else 0.0)
        selling_loading = safe_num(inv.ti_loading_charges) if inv else (safe_num(t.tc_loadingcost) if getattr(t, 'tc_loadingcost_check', True) else 0.0)
        selling_unloading = safe_num(inv.ti_unloading_charges) if inv else (safe_num(t.tc_unloadingcost) if getattr(t, 'tc_unloadingcost_check', True) else 0.0)
        selling_weighment = safe_num(inv.ti_weighment_charges) if inv else (safe_num(t.tc_weighmentcost) if getattr(t, 'tc_weighmentcost_check', True) else 0.0)
        selling_handling = safe_num(inv.ti_handling_charges) if inv else (safe_num(t.tc_handlingcost) if getattr(t, 'tc_handlingcost_check', True) else 0.0)
        
        halting_days = safe_num(t.tc_no_of_days_halting)
        if inv:
            selling_halting = safe_num(inv.ti_halting_charges)
        elif getattr(t, 'tc_total_halting_cost_check', False) and safe_num(t.tc_total_halting_cost) > 0:
            selling_halting = safe_num(t.tc_total_halting_cost)
        elif getattr(t, 'tc_haltingcost_check', False) and safe_num(t.tc_haltingcost) > 0:
            selling_halting = safe_num(t.tc_haltingcost) * halting_days
        else:
            selling_halting = 0.0
            
        selling_aai = safe_num(inv.ti_docket_charges) if inv else (safe_num(t.tc_supervisorcost) if getattr(t, 'tc_supervisorcost_check', True) else 0.0)
        selling_rto = safe_num(t.tc_rtocost) if getattr(t, 'tc_rtocost_check', True) else 0.0
        selling_beta = safe_num(t.tc_betacost) if getattr(t, 'tc_betacost_check', True) else 0.0
        selling_cancellation = safe_num(inv.ti_cancellation_charges) if inv else (safe_num(t.tc_cancellation) if getattr(t, 'tc_cancellation_check', True) else 0.0)

        selling += (
            selling_trip + selling_toll + selling_parking + selling_loading +
            selling_unloading + selling_weighment + selling_handling +
            selling_halting + selling_aai + selling_rto +
            selling_beta + selling_cancellation
        )

    # --- Buying = actual bill amount paid to vendor ---
    buying = actual_amount

    # --- Profit / % ---
    profit   = selling - buying
    sell_pct = round((profit / selling) * 100, 2) if selling > 0 else 0
    buy_pct  = round((profit / buying)  * 100, 2) if buying  > 0 else 0

    # --- Title ---
    vendor_name  = vendor.vend_name if vendor else "N/A"
    period_label = from_date.strftime("%b %Y").upper() if from_date else ""
    title        = f"{vendor_name} - {period_label}"

    return JsonResponse({
        'title': title,
        'vehicle_no':   vehicle.vm_registrationnumber if vehicle else '',
        'vehicle_type': str(vehicle.vm_vehicletype) if vehicle and vehicle.vm_vehicletype else '',
        'days_in_month': days_in_month,
        'working_days':  display_working_days,
        'holidays':      holiday_sundays,
        'leave_days':    leave_days,
        'non_movement_days': non_movement_days,
        'sunday_leave':        sunday_leave,
        'contract_amount': round(contract_amount, 2),
        'toll_cost':       round(toll_cost, 2),
        'leave_per_day':   round(leave_per_day, 2),
        'leave_amount':    round(leave_amount, 2),
        'sunday_leave_amount': round(sunday_leave_amount, 2),
        'extra_km':        round(extra_km, 2),
        'extra_km_amount': round(extra_km_amount, 2),
        'actual_amount':   round(actual_amount, 2),
        'total_trips': total_trips,
        'trip_index':  trip_index,
        'business_km': round(business_km, 2),
        'total_km':    round(display_total_km, 2),
        'agreed_km':   round(agreed_km, 2),
        'empty_km':              round(empty_km, 2),
        'per_km_amount':         round(per_km_amount, 2),
        'empty_km_buy_cost':     round(empty_km_buy_cost, 2),
        'business_empty_km':          round(business_empty_km, 2),
        'business_empty_km_buy_cost': round(business_empty_km_buy_cost, 2),
        'buy_cost':              round(loaded_buy_cost, 2),
        'selling': round(selling, 2),
        'buying':  round(buying, 2),
        'profit':  round(profit, 2),
        'sell_pct': sell_pct,
        'buy_pct':  buy_pct,
    })


@login_required(login_url='login_page')
def get_vehicles_by_vendor(request):
    vendor_id = request.GET.get('vendor_id')
    if not vendor_id:
        return JsonResponse({'vehicles': []})
    
    # Ownership ID 2 = ATTACHED
    vehicles = VehiclemasterInfo.objects.filter(vm_vendor_id=vendor_id, vm_ownership_id=2).order_by('vm_registrationnumber')
    
    veh_list = []
    for v in vehicles:
        veh_list.append({
            'id': v.id,
            'reg_no': v.vm_registrationnumber
        })
    
    return JsonResponse({'vehicles': veh_list})


@login_required(login_url='login_page')
def attached_bill_summary_excel(request, id):
    import json
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    response = attached_bill_summary(request, id)
    if response.status_code != 200:
        return response
    
    data = json.loads(response.content)
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Bill Summary"

    # Header
    ws.merge_cells('A1:C1')
    header_cell = ws['A1']
    header_cell.value = "BILL SUMMARY - " + data.get('title', '')
    header_cell.font = Font(bold=True, color="FFFFFF")
    header_cell.fill = PatternFill("solid", fgColor="1E293B")
    header_cell.alignment = Alignment(horizontal="center")

    # Column headers
    headers = ["#", "Description", "Value"]
    ws.append(headers)
    for col in ['A', 'B', 'C']:
        ws[col + '2'].font = Font(bold=True)
        ws[col + '2'].fill = PatternFill("solid", fgColor="E2E3E5")

    def format_num(val):
        try:
            return f"{float(val):,.2f}"
        except:
            return str(val)

    rows = [
        [1,  'VEHICLE NO',                    data.get('vehicle_no', '')],
        [2,  'VEHICLE TYPE',                  data.get('vehicle_type', '')],
        [3,  'NO. OF DAYS IN THE MONTH',      data.get('days_in_month', 0)],
        [4,  'NO. OF WORKING DAYS',           data.get('working_days', 0)],
        [5,  'NO. OF HOLIDAYS (SUNDAYS)',     data.get('holidays', 0)],
        [6,  'NO. OF LEAVE',                  data.get('leave_days', 0)],
        [7,  'NON MOVEMENT DAYS',             data.get('non_movement_days', 0)],
        [8,  'NO. OF SUNDAY LEAVE',           data.get('sunday_leave', 0)],
        [9,  'CONTRACT AMOUNT',               format_num(data.get('contract_amount', 0))],
        [10, 'LEAVE PER DAY',                 format_num(data.get('leave_per_day', 0))],
        [11, 'LEAVE AMT',                     format_num(data.get('leave_amount', 0))],
        [12, 'SUNDAY LEAVE AMT',              format_num(data.get('sunday_leave_amount', 0))],
        [13, 'EXTRA KM',                      format_num(data.get('extra_km', 0))],
        [14, 'EXTRA KM AMT',                  format_num(data.get('extra_km_amount', 0))],
        [15, 'TOLL COST',                     format_num(data.get('toll_cost', 0))],
        [16, 'ACTUAL AMT',                    format_num(data.get('actual_amount', 0))],
        [17, 'TOTAL TRIPS',                   str(data.get('total_trips', 0)) + ' TRIPS'],
        [18, 'TRIP INDEX',                    data.get('trip_index', '')],
        [19, 'BUSINESS KM',                   format_num(data.get('business_km', 0))],
        [20, 'TOTAL KM',                      f"{data.get('total_km', 0)} KM / {data.get('agreed_km', 0)} KM"],
        [21, 'EMPTY KM',                      format_num(data.get('empty_km', 0))],
        [22, 'EMPTY KM BUY COST',             format_num(data.get('empty_km_buy_cost', 0))],
        [23, 'BUSINESS EMPTY KM',             format_num(data.get('business_empty_km', 0))],
        [24, 'BUSINESS EMPTY KM BUY COST',    format_num(data.get('business_empty_km_buy_cost', 0))],
        [25, 'BUSINESS COST',                 format_num(data.get('buy_cost', 0))],
        [26, 'SELLING',                       format_num(data.get('selling', 0))],
        [27, 'BUYING',                        format_num(data.get('buying', 0))],
        [28, 'PROFIT',                        format_num(data.get('profit', 0))],
        [29, 'SELLING %',                     f"{data.get('sell_pct', 0)}%"],
        [30, 'BUYING %',                      f"{data.get('buy_pct', 0)}%"],
    ]

    for row_data in rows:
        ws.append(row_data)

    # Style Profit row dynamically based on label
    for idx, r in enumerate(rows, start=3):
        if r[1] == 'PROFIT':
            for col in ['A', 'B', 'C']:
                cell = ws[f'{col}{idx}']
                cell.fill = PatternFill("solid", fgColor="D4EDDA")
                cell.font = Font(bold=True)
            break
    
    for i, row in enumerate(rows, start=3):
        ws['A' + str(i)].font = Font(bold=True)
        ws['A' + str(i)].alignment = Alignment(horizontal="center")
        ws['B' + str(i)].font = Font(bold=True)
        ws['C' + str(i)].alignment = Alignment(horizontal="left")

    thin_border = Border(
        left=Side(style='thin'), 
        right=Side(style='thin'), 
        top=Side(style='thin'), 
        bottom=Side(style='thin')
    )
    for row in ws.iter_rows():
        for cell in row:
            cell.border = thin_border

    ws.column_dimensions['B'].width = 30
    ws.column_dimensions['C'].width = 25

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="Bill_Summary_{data.get("title", "")}.xlsx"'
    wb.save(response)
    return response

