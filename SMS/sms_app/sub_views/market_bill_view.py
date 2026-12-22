from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.db.models import Q
from django.contrib import messages
from django.utils import timezone

from ..sub_forms.market_bill_form import MarketBillForm
from ..sub_models.market_bill_mod import MarketBillInfo
from ..sub_models.vehiclemaster_mod import VehiclemasterInfo
from ..sub_models.tripdetail_mod import TripdetailInfo
from ..sub_models.vehicle_allotment_mod import Vehicle_allotmentInfo
from ..sub_models.haltingcharges_mod import Haltingcharges
from ..sub_models.vendorratemaster1_mod import VendorratemasterInfo1

from django.core.files.storage import default_storage
import os

# ==================================================
# HELPER: CHECK CANCELLATION WITH BILLING STATUS
# ==================================================
def is_cancellation_with_billing(trip):
    if not trip:
        return False
    if getattr(trip, 'tc_financestatus_id', None) == 10:
        return True
    if getattr(trip, 'tr_operational_status_id', None) == 10:
        return True
    fin_status = getattr(trip, 'tc_financestatus', None)
    if fin_status and 'cancellation with billing' in str(getattr(fin_status, 'status', '')).lower():
        return True
    op_status = getattr(trip, 'tr_operational_status', None)
    if op_status and 'cancellation with billing' in str(getattr(op_status, 'status', '')).lower():
        return True
    return False


# ==================================================
# HELPER: BUILD SELECTED TRIPS DATA FOR FORM/EDIT
# ==================================================
def build_selected_trips_data(trip_ids, trip_details_dict=None, trip_mail_attachments=None, post_data=None):
    selected_trips_data = []
    if not trip_ids:
        return selected_trips_data

    selected_trips = TripdetailInfo.objects.filter(
        id__in=trip_ids
    ).select_related('tr_enquirynumber', 'tr_consignmentnumber')

    for trip in selected_trips:
        from_location = ''
        to_location = ''
        if trip.tr_enquirynumber:
            if trip.tr_enquirynumber.en_fromlocaion:
                from_location = str(trip.tr_enquirynumber.en_fromlocaion)
            if trip.tr_enquirynumber.en_tolocation:
                to_location = str(trip.tr_enquirynumber.en_tolocation)

        trip_date = ''
        if trip.tr_departeddate:
            trip_date = timezone.localtime(trip.tr_departeddate).strftime('%d-%m-%Y')
        elif trip.tr_created_at:
            trip_date = timezone.localtime(trip.tr_created_at).strftime('%d-%m-%Y')

        v_master = VehiclemasterInfo.objects.filter(vm_registrationnumber__iexact=trip.tr_vehiclenumber).first()
        if v_master and v_master.vm_vehicletype:
            vehicle_type = str(v_master.vm_vehicletype)
        elif trip.tr_vehicletype:
            vehicle_type = str(trip.tr_vehicletype)
        else:
            vehicle_type = ''

        consignment_number = ''
        trip_no = ''
        if trip.tr_consignmentnumber and getattr(trip.tr_consignmentnumber, 'co_consignmentnumber', None):
            consignment_number = trip.tr_consignmentnumber.co_consignmentnumber
        if trip.tr_tripnumber:
            trip_no = trip.tr_tripnumber

        customer_name = ''
        if trip.tr_enquirynumber and getattr(trip.tr_enquirynumber, 'en_customername', None):
            customer_name = str(trip.tr_enquirynumber.en_customername)

        closure_loading = float(trip.tc_loadingcost or 0)
        closure_unloading = float(trip.tc_unloadingcost or 0)
        closure_parking = float(trip.tc_parkingcost or 0)
        closure_weighment = float(trip.tc_weighmentcost or 0)
        closure_halting_days = int(trip.tc_no_of_days_halting or 0)
        closure_halting_cost = float(trip.tc_total_halting_cost or 0) or float(trip.tc_haltingcost or 0)
        closure_cancellation = float(getattr(trip, 'tc_cancellation', 0) or 0)
        closure_handling = float(getattr(trip, 'tc_handlingcost', 0) or 0)

        saved_detail = (trip_details_dict or {}).get(str(trip.id))

        if post_data:
            loading_cost = post_data.get(f'loading_cost_{trip.id}', '')
            unloading_cost = post_data.get(f'unloading_cost_{trip.id}', '')
            parking_cost = post_data.get(f'parking_cost_{trip.id}', '')
            weighment_cost = post_data.get(f'weighment_cost_{trip.id}', '')
            halting_days = post_data.get(f'halting_days_{trip.id}', '')
            halting_cost = post_data.get(f'halting_cost_{trip.id}', '')
            special_cost = float(post_data.get(f'trip_cost_{trip.id}') or 0)
            cancellation_cost = post_data.get(f'cancellation_cost_{trip.id}', '')
            handling_cost = post_data.get(f'handling_cost_{trip.id}', '')
        elif saved_detail:
            special_cost = float(saved_detail.get('trip_cost', 0))
            loading_cost = saved_detail.get('loading_cost')
            unloading_cost = saved_detail.get('unloading_cost')
            parking_cost = saved_detail.get('parking_cost')
            weighment_cost = saved_detail.get('weighment_cost')
            halting_days = saved_detail.get('halting_days')
            halting_cost = saved_detail.get('halting_cost')
            cancellation_cost = saved_detail.get('cancellation_cost', '')
            handling_cost = saved_detail.get('handling_cost', '')
        else:
            loading_cost = ''
            unloading_cost = ''
            parking_cost = ''
            weighment_cost = ''
            halting_days = ''
            halting_cost = ''
            special_cost = 0
            cancellation_cost = ''
            handling_cost = ''

        standard_cost = special_cost
        allotment = Vehicle_allotmentInfo.objects.filter(
            Q(va_enquirynumber=trip.tr_enquirynumber),
            Q(va_vehiclenumber__vm_registrationnumber__iexact=trip.tr_vehiclenumber) | Q(va_vehiclenumber_mkt__iexact=trip.tr_vehiclenumber)
        ).first()
        if not allotment and trip.tr_enquirynumber:
            allotment = Vehicle_allotmentInfo.objects.filter(va_enquirynumber=trip.tr_enquirynumber).order_by('-id').first()
        if allotment:
            standard_cost = float(allotment.va_standardbuy or special_cost or 0)
            if not saved_detail and not post_data:
                special_cost = float(allotment.va_specialbuy or 0)
                if special_cost == 0 and trip.tr_consignmentnumber and allotment.va_vendor:
                    cnote = trip.tr_consignmentnumber
                    v_type_id = trip.tr_vehicletype_id or trip.tr_vehicletype_placed_id
                    if v_type_id:
                        from_loc = cnote.co_fromlocaion or trip.tr_enquirynumber.en_fromlocaion
                        to_loc = cnote.co_tolocation or trip.tr_enquirynumber.en_tolocation
                        rate_obj = VendorratemasterInfo1.objects.filter(
                            vr1_vendor=allotment.va_vendor,
                            vr1_fromlocation=from_loc,
                            vr1_tolocation=to_loc,
                            vr1_vehicletype_id=v_type_id
                        ).first()
                        if rate_obj:
                            special_cost = float(rate_obj.vr1_rate)
                            if standard_cost == 0:
                                standard_cost = special_cost

        # If trip is cancelled with billing, vendor tripcost must be 0 in market bill
        if is_cancellation_with_billing(trip):
            standard_cost = 0.0
            special_cost = 0.0

        halting_rate = 0.0
        if trip.tr_enquirynumber:
            enquiry = trip.tr_enquirynumber
            try:
                halting_obj = Haltingcharges.objects.filter(
                    hc_Customer_name=enquiry.en_customername,
                    hc_trip_type=enquiry.en_trip_type
                ).first()
                if halting_obj:
                    halting_rate = float(halting_obj.hc_charges)
            except Exception:
                pass

        if halting_rate == 0.0:
            h_days = int(halting_days) if halting_days else 0
            h_cost = float(halting_cost) if halting_cost else 0.0
            if h_days > 0:
                halting_rate = h_cost / h_days
            else:
                halting_rate = h_cost

        mail_attachment_url = (trip_mail_attachments or {}).get(str(trip.id), '')

        is_cancelled_with_billing = is_cancellation_with_billing(trip)
        display_cnote = consignment_number or (trip_no if is_cancelled_with_billing else '')

        selected_trips_data.append({
            'id': trip.id,
            'consignment_number': consignment_number,
            'trip_number': trip_no,
            'display_cnote': display_cnote,
            'vehicle_number': trip.tr_vehiclenumber or '',
            'vehicle_type': vehicle_type,
            'customer': customer_name,
            'from_location': from_location,
            'to_location': to_location,
            'trip_date': trip_date,
            'standard_cost': standard_cost,
            'special_cost': special_cost,
            'loading_cost': loading_cost if loading_cost is not None else '',
            'unloading_cost': unloading_cost if unloading_cost is not None else '',
            'parking_cost': parking_cost if parking_cost is not None else '',
            'weighment_cost': weighment_cost if weighment_cost is not None else '',
            'closure_loading_cost': closure_loading,
            'closure_unloading_cost': closure_unloading,
            'closure_parking_cost': closure_parking,
            'closure_weighment_cost': closure_weighment,
            'halting_days': halting_days if halting_days is not None else '',
            'closure_halting_days': closure_halting_days,
            'halting_cost': halting_cost if halting_cost is not None else '',
            'closure_halting_cost': closure_halting_cost,
            'halting_rate': float(halting_rate),
            'mail_attachment_url': mail_attachment_url,
            'cancellation_cost': cancellation_cost if cancellation_cost is not None else '',
            'handling_cost': handling_cost if handling_cost is not None else '',
            'closure_cancellation_cost': closure_cancellation,
            'closure_handling_cost': closure_handling,
            'tc_tripcost_vendor_check': getattr(trip, 'tc_tripcost_vendor_check', True),
            'tc_parkingcost_vendor_check': getattr(trip, 'tc_parkingcost_vendor_check', False),
            'tc_tollcost_vendor_check': getattr(trip, 'tc_tollcost_vendor_check', False),
            'tc_loadingcost_vendor_check': getattr(trip, 'tc_loadingcost_vendor_check', False),
            'tc_unloadingcost_vendor_check': getattr(trip, 'tc_unloadingcost_vendor_check', False),
            'tc_weighmentcost_vendor_check': getattr(trip, 'tc_weighmentcost_vendor_check', False),
            'tc_supervisorcost_vendor_check': getattr(trip, 'tc_supervisorcost_vendor_check', False),
            'tc_handlingcost_vendor_check': getattr(trip, 'tc_handlingcost_vendor_check', False),
            'tc_haltingcost_vendor_check': getattr(trip, 'tc_haltingcost_vendor_check', False),
            'tc_cancellation_vendor_check': getattr(trip, 'tc_cancellation_vendor_check', False),
            'is_cancellation_with_billing': is_cancellation_with_billing(trip),
        })

    return selected_trips_data


# ==================================================
# ADD MARKET BILL
# ==================================================
@login_required(login_url='login_page')
def market_bill_add(request):
    selected_trips_data = []
    if request.method == "POST":
        form = MarketBillForm(request.POST, request.FILES)
        selected_trips = request.POST.get('mb_selected_trips', '')
        if selected_trips:
            try:
                trip_ids = [int(tid.strip()) for tid in selected_trips.split(',') if tid.strip()]
                selected_trips_data = build_selected_trips_data(trip_ids, post_data=request.POST)
            except Exception:
                selected_trips_data = []

        if form.is_valid():
            trip_details_dict = {}
            if selected_trips:
                trip_ids = [tid for tid in selected_trips.split(',') if tid.strip()]
                trips_dict = {str(t.id): t for t in TripdetailInfo.objects.filter(id__in=trip_ids)}

                # Validation: only enforce explicit entry if the cost was > 0 in Trip Closure
                missing_msg = None
                for tid in trip_ids:
                    t_obj = trips_dict.get(str(tid))
                    closure_l = float(getattr(t_obj, 'tc_loadingcost', 0) or 0) if t_obj else 0.0
                    closure_u = float(getattr(t_obj, 'tc_unloadingcost', 0) or 0) if t_obj else 0.0
                    closure_p = float(getattr(t_obj, 'tc_parkingcost', 0) or 0) if t_obj else 0.0
                    closure_w = float(getattr(t_obj, 'tc_weighmentcost', 0) or 0) if t_obj else 0.0
                    closure_h_days = int(getattr(t_obj, 'tc_no_of_days_halting', 0) or 0) if t_obj else 0
                    closure_h_cost = (float(getattr(t_obj, 'tc_total_halting_cost', 0) or 0) or float(getattr(t_obj, 'tc_haltingcost', 0) or 0)) if t_obj else 0.0
                    closure_c = float(getattr(t_obj, 'tc_cancellation', 0) or 0) if t_obj else 0.0
                    closure_hand = float(getattr(t_obj, 'tc_handlingcost', 0) or 0) if t_obj else 0.0

                    l_raw = (request.POST.get(f'loading_cost_{tid}') or '').strip()
                    u_raw = (request.POST.get(f'unloading_cost_{tid}') or '').strip()
                    p_raw = (request.POST.get(f'parking_cost_{tid}') or '').strip()
                    w_raw = (request.POST.get(f'weighment_cost_{tid}') or '').strip()
                    h_days_raw = (request.POST.get(f'halting_days_{tid}') or '').strip()
                    h_cost_raw = (request.POST.get(f'halting_cost_{tid}') or '').strip()
                    c_raw = (request.POST.get(f'cancellation_cost_{tid}') or '').strip()
                    hand_raw = (request.POST.get(f'handling_cost_{tid}') or '').strip()

                    trip_no = getattr(t_obj, 'tr_tripnumber', '') or (t_obj.tr_consignmentnumber.co_consignmentnumber if t_obj and getattr(t_obj, 'tr_consignmentnumber', None) else f"ID {tid}")

                    if closure_l > 0 and l_raw == '':
                        missing_msg = f"Please enter Loading Cost for Trip {trip_no} (recorded as ₹{closure_l:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_u > 0 and u_raw == '':
                        missing_msg = f"Please enter Unloading Cost for Trip {trip_no} (recorded as ₹{closure_u:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_p > 0 and p_raw == '':
                        missing_msg = f"Please enter Parking Cost for Trip {trip_no} (recorded as ₹{closure_p:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_w > 0 and w_raw == '':
                        missing_msg = f"Please enter Weighment Cost for Trip {trip_no} (recorded as ₹{closure_w:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_h_days > 0 and h_days_raw == '':
                        missing_msg = f"Please enter Halting Days for Trip {trip_no} (recorded as {closure_h_days} days in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_h_cost > 0 and h_cost_raw == '':
                        missing_msg = f"Please enter Halting Cost for Trip {trip_no} (recorded as ₹{closure_h_cost:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_c > 0 and c_raw == '':
                        missing_msg = f"Please enter Cancellation Cost for Trip {trip_no} (recorded as ₹{closure_c:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_hand > 0 and hand_raw == '':
                        missing_msg = f"Please enter Handling Cost for Trip {trip_no} (recorded as ₹{closure_hand:.2f} in Trip Closure; enter 0 if none/waived)."
                        break

                if missing_msg:
                    messages.error(request, missing_msg)
                    return render(
                        request,
                        "asset_mgt_app/market_bill.html",
                        {
                            "form": form,
                            "selected_trips_data": selected_trips_data,
                        }
                    )

                for tid in trip_ids:
                    t_obj = trips_dict.get(str(tid))
                    l_cost = (request.POST.get(f'loading_cost_{tid}') or '').strip()
                    u_cost = (request.POST.get(f'unloading_cost_{tid}') or '').strip()
                    p_cost = (request.POST.get(f'parking_cost_{tid}') or '').strip()
                    w_cost = (request.POST.get(f'weighment_cost_{tid}') or '').strip()
                    h_days = (request.POST.get(f'halting_days_{tid}') or '').strip()
                    h_cost = (request.POST.get(f'halting_cost_{tid}') or '').strip()
                    t_cost = (request.POST.get(f'trip_cost_{tid}') or '').strip()
                    c_cost = (request.POST.get(f'cancellation_cost_{tid}') or '').strip()
                    hand_cost = (request.POST.get(f'handling_cost_{tid}') or '').strip()

                    l_cost_val = float(l_cost) if l_cost else 0.0
                    u_cost_val = float(u_cost) if u_cost else 0.0
                    p_cost_val = float(p_cost) if p_cost else 0.0
                    w_cost_val = float(w_cost) if w_cost else 0.0
                    h_days_val = int(h_days) if h_days else 0
                    h_cost_val = float(h_cost) if h_cost else 0.0
                    t_cost_val = float(t_cost) if t_cost else 0.0
                    c_cost_val = float(c_cost) if c_cost else 0.0
                    hand_cost_val = float(hand_cost) if hand_cost else 0.0

                    if t_obj and is_cancellation_with_billing(t_obj):
                        t_cost_val = 0.0

                    trip_details_dict[str(tid)] = {
                        'trip_cost': t_cost_val,
                        'loading_cost': l_cost_val,
                        'unloading_cost': u_cost_val,
                        'parking_cost': p_cost_val,
                        'weighment_cost': w_cost_val,
                        'halting_days': h_days_val,
                        'halting_cost': h_cost_val,
                        'cancellation_cost': c_cost_val,
                        'handling_cost': hand_cost_val,
                    }

            obj = form.save(commit=False)
            obj.mb_created_by = request.user
            obj.mb_trip_details = trip_details_dict
            if trips_dict:
                obj.mb_cancellation_cost = sum(d['cancellation_cost'] for d in trip_details_dict.values())
                obj.mb_handling_cost = sum(d['handling_cost'] for d in trip_details_dict.values())
            # Ensure mb_total_cost, mb_tds_amount, and mb_payable_amount include cancellation and handling costs
            total_calc = (
                (obj.mb_trip_cost or 0.0) +
                (obj.mb_loading_cost or 0.0) +
                (obj.mb_unloading_cost or 0.0) +
                (obj.mb_parking_cost or 0.0) +
                (obj.mb_weighment_cost or 0.0) +
                (obj.mb_halting_cost or 0.0) +
                (obj.mb_cancellation_cost or 0.0) +
                (obj.mb_handling_cost or 0.0)
            )
            obj.mb_total_cost = total_calc
            tds_p = obj.mb_tds_percent or 0.0
            obj.mb_tds_amount = round((total_calc * tds_p) / 100, 2)
            obj.mb_payable_amount = round(total_calc - obj.mb_tds_amount, 2)
            obj.save()

            messages.success(request, "Market Bill saved successfully.")
            return redirect('market_bill_list')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
            return render(
                request,
                "asset_mgt_app/market_bill.html",
                {
                    "form": form,
                    "selected_trips_data": selected_trips_data,
                }
            )
    else:
        form = MarketBillForm()

    return render(
        request,
        "asset_mgt_app/market_bill.html",
        {
            "form": form,
            "selected_trips_data": selected_trips_data,
        }
    )


# ==================================================
# LIST MARKET BILLS
# ==================================================
@login_required(login_url='login_page')
def market_bill_list(request):
    from_date = request.GET.get('from_date', '')
    to_date = request.GET.get('to_date', '')

    # Base queryset
    bills_qs = MarketBillInfo.objects.all().order_by('-mb_created_at', '-id')

    # If no date filters provided, return bills as usual
    if not from_date and not to_date:
        bills = bills_qs
    else:
        # The user wants to filter Market Bills by the dates of the trips INSIDE the bill
        # Collect Trip IDs that fall inside the provided date range
        trip_filter = TripdetailInfo.objects.all()
        # Use departed date when available, otherwise created_at as a fallback
        if from_date:
            trip_filter = trip_filter.filter(
                Q(tr_departeddate__date__gte=from_date) | Q(tr_departeddate__isnull=True, tr_created_at__date__gte=from_date)
            )
        if to_date:
            trip_filter = trip_filter.filter(
                Q(tr_departeddate__date__lte=to_date) | Q(tr_departeddate__isnull=True, tr_created_at__date__lte=to_date)
            )

        trip_ids = set(trip_filter.values_list('id', flat=True))

        # Evaluate bills and keep those that reference at least one matching trip id
        bills = []
        for bill in bills_qs:
            if not bill.mb_selected_trips:
                continue
            try:
                bill_trip_ids = [int(tid.strip()) for tid in bill.mb_selected_trips.split(',') if tid.strip()]
            except ValueError:
                # If non-integer values are present, skip this bill for safety
                continue
            # If any trip id in the bill matches the filtered trip ids, include the bill
            if any(tid in trip_ids for tid in bill_trip_ids):
                bills.append(bill)

    # Ensure any trips marked as 'Cancellation with Billing' in Trip Detail have vendor tripcost as 0 in Market Bill
    cancelled_trips = set(TripdetailInfo.objects.filter(
        Q(tc_financestatus_id=10) | Q(tr_operational_status_id=10)
    ).values_list('id', flat=True))
    if cancelled_trips:
        for bill in bills:
            if not bill.mb_selected_trips:
                continue
            try:
                tids = [int(tid.strip()) for tid in bill.mb_selected_trips.split(',') if tid.strip()]
            except ValueError:
                continue
            matching = [tid for tid in tids if tid in cancelled_trips]
            if matching:
                updated = False
                details = bill.mb_trip_details or {}
                for tid in matching:
                    t_str = str(tid)
                    if t_str in details and float(details[t_str].get('trip_cost', 0) or 0) != 0.0:
                        details[t_str]['trip_cost'] = 0.0
                        updated = True
                new_trip_cost = sum(float(v.get('trip_cost', 0) or 0) for v in details.values())
                if bill.mb_trip_cost != new_trip_cost:
                    bill.mb_trip_cost = new_trip_cost
                    updated = True
                grand_total = (
                    (bill.mb_trip_cost or 0) +
                    (bill.mb_loading_cost or 0) +
                    (bill.mb_unloading_cost or 0) +
                    (bill.mb_parking_cost or 0) +
                    (bill.mb_weighment_cost or 0) +
                    (bill.mb_halting_cost or 0) +
                    (bill.mb_cancellation_cost or 0) +
                    (bill.mb_handling_cost or 0)
                )
                if bill.mb_total_cost != grand_total:
                    bill.mb_total_cost = grand_total
                    updated = True
                if updated:
                    tds_pct = bill.mb_tds_percent or 0.0
                    bill.mb_tds_amount = round((bill.mb_total_cost * tds_pct) / 100, 2)
                    bill.mb_payable_amount = round(bill.mb_total_cost - bill.mb_tds_amount, 2)
                    bill.mb_trip_details = details
                    bill.save()

    return render(
        request,
        "asset_mgt_app/market_bill_list.html",
        {
            "bills": bills,
            "from_date": from_date,
            "to_date": to_date,
        }
    )


# ==================================================
# EDIT MARKET BILL
# ==================================================
@login_required(login_url='login_page')
def market_bill_edit(request, id):
    record = get_object_or_404(MarketBillInfo, id=id)

    if request.method == "POST":
        form = MarketBillForm(request.POST, request.FILES, instance=record)
        form.fields['mb_vendor'].disabled = True

        if form.is_valid():
            # Save per-trip costs and halting data to TripdetailInfo and mb_trip_details
            selected_trips = request.POST.get('mb_selected_trips', '')
            trip_details_dict = {}
            if selected_trips:
                trip_ids = [tid for tid in selected_trips.split(',') if tid.strip()]
                trips_dict = {str(t.id): t for t in TripdetailInfo.objects.filter(id__in=trip_ids)}

                missing_msg = None
                for tid in trip_ids:
                    t_obj = trips_dict.get(str(tid))
                    closure_l = float(getattr(t_obj, 'tc_loadingcost', 0) or 0) if t_obj else 0.0
                    closure_u = float(getattr(t_obj, 'tc_unloadingcost', 0) or 0) if t_obj else 0.0
                    closure_p = float(getattr(t_obj, 'tc_parkingcost', 0) or 0) if t_obj else 0.0
                    closure_w = float(getattr(t_obj, 'tc_weighmentcost', 0) or 0) if t_obj else 0.0
                    closure_h_days = int(getattr(t_obj, 'tc_no_of_days_halting', 0) or 0) if t_obj else 0
                    closure_h_cost = (float(getattr(t_obj, 'tc_total_halting_cost', 0) or 0) or float(getattr(t_obj, 'tc_haltingcost', 0) or 0)) if t_obj else 0.0
                    closure_c = float(getattr(t_obj, 'tc_cancellation', 0) or 0) if t_obj else 0.0
                    closure_hand = float(getattr(t_obj, 'tc_handlingcost', 0) or 0) if t_obj else 0.0

                    l_raw = (request.POST.get(f'loading_cost_{tid}') or '').strip()
                    u_raw = (request.POST.get(f'unloading_cost_{tid}') or '').strip()
                    p_raw = (request.POST.get(f'parking_cost_{tid}') or '').strip()
                    w_raw = (request.POST.get(f'weighment_cost_{tid}') or '').strip()
                    h_days_raw = (request.POST.get(f'halting_days_{tid}') or '').strip()
                    h_cost_raw = (request.POST.get(f'halting_cost_{tid}') or '').strip()
                    c_raw = (request.POST.get(f'cancellation_cost_{tid}') or '').strip()
                    hand_raw = (request.POST.get(f'handling_cost_{tid}') or '').strip()

                    trip_no = getattr(t_obj, 'tr_tripnumber', '') or (t_obj.tr_consignmentnumber.co_consignmentnumber if t_obj and getattr(t_obj, 'tr_consignmentnumber', None) else f"ID {tid}")

                    if closure_l > 0 and l_raw == '':
                        missing_msg = f"Please enter Loading Cost for Trip {trip_no} (recorded as ₹{closure_l:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_u > 0 and u_raw == '':
                        missing_msg = f"Please enter Unloading Cost for Trip {trip_no} (recorded as ₹{closure_u:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_p > 0 and p_raw == '':
                        missing_msg = f"Please enter Parking Cost for Trip {trip_no} (recorded as ₹{closure_p:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_w > 0 and w_raw == '':
                        missing_msg = f"Please enter Weighment Cost for Trip {trip_no} (recorded as ₹{closure_w:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_h_days > 0 and h_days_raw == '':
                        missing_msg = f"Please enter Halting Days for Trip {trip_no} (recorded as {closure_h_days} days in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_h_cost > 0 and h_cost_raw == '':
                        missing_msg = f"Please enter Halting Cost for Trip {trip_no} (recorded as ₹{closure_h_cost:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_c > 0 and c_raw == '':
                        missing_msg = f"Please enter Cancellation Cost for Trip {trip_no} (recorded as ₹{closure_c:.2f} in Trip Closure; enter 0 if none/waived)."
                        break
                    if closure_hand > 0 and hand_raw == '':
                        missing_msg = f"Please enter Handling Cost for Trip {trip_no} (recorded as ₹{closure_hand:.2f} in Trip Closure; enter 0 if none/waived)."
                        break

                if missing_msg:
                    messages.error(request, missing_msg)
                else:
                    for tid in trip_ids:
                        t_obj = trips_dict.get(str(tid))
                        l_cost = (request.POST.get(f'loading_cost_{tid}') or '').strip()
                        u_cost = (request.POST.get(f'unloading_cost_{tid}') or '').strip()
                        p_cost = (request.POST.get(f'parking_cost_{tid}') or '').strip()
                        w_cost = (request.POST.get(f'weighment_cost_{tid}') or '').strip()
                        h_days = (request.POST.get(f'halting_days_{tid}') or '').strip()
                        h_cost = (request.POST.get(f'halting_cost_{tid}') or '').strip()
                        t_cost = (request.POST.get(f'trip_cost_{tid}') or '').strip()
                        c_cost = (request.POST.get(f'cancellation_cost_{tid}') or '').strip()
                        hand_cost = (request.POST.get(f'handling_cost_{tid}') or '').strip()

                        l_cost_val = float(l_cost) if l_cost else 0.0
                        u_cost_val = float(u_cost) if u_cost else 0.0
                        p_cost_val = float(p_cost) if p_cost else 0.0
                        w_cost_val = float(w_cost) if w_cost else 0.0
                        h_days_val = int(h_days) if h_days else 0
                        h_cost_val = float(h_cost) if h_cost else 0.0
                        t_cost_val = float(t_cost) if t_cost else 0.0
                        c_cost_val = float(c_cost) if c_cost else 0.0
                        hand_cost_val = float(hand_cost) if hand_cost else 0.0

                        if t_obj and is_cancellation_with_billing(t_obj):
                            t_cost_val = 0.0

                        trip_details_dict[str(tid)] = {
                            'trip_cost': t_cost_val,
                            'loading_cost': l_cost_val,
                            'unloading_cost': u_cost_val,
                            'parking_cost': p_cost_val,
                            'weighment_cost': w_cost_val,
                            'halting_days': h_days_val,
                            'halting_cost': h_cost_val,
                            'cancellation_cost': c_cost_val,
                            'handling_cost': hand_cost_val,
                        }

                    obj = form.save(commit=False)
                    obj.mb_updated_by = request.user
                    obj.mb_trip_details = trip_details_dict
                    if trips_dict:
                        obj.mb_cancellation_cost = sum(d['cancellation_cost'] for d in trip_details_dict.values())
                        obj.mb_handling_cost = sum(d['handling_cost'] for d in trip_details_dict.values())
                    # Ensure mb_total_cost, mb_tds_amount, and mb_payable_amount include cancellation and handling costs
                    total_calc = (
                        (obj.mb_trip_cost or 0.0) +
                        (obj.mb_loading_cost or 0.0) +
                        (obj.mb_unloading_cost or 0.0) +
                        (obj.mb_parking_cost or 0.0) +
                        (obj.mb_weighment_cost or 0.0) +
                        (obj.mb_halting_cost or 0.0) +
                        (obj.mb_cancellation_cost or 0.0) +
                        (obj.mb_handling_cost or 0.0)
                    )
                    obj.mb_total_cost = total_calc
                    tds_p = obj.mb_tds_percent or 0.0
                    obj.mb_tds_amount = round((total_calc * tds_p) / 100, 2)
                    obj.mb_payable_amount = round(total_calc - obj.mb_tds_amount, 2)
                    obj.save()

                    messages.success(request, "Market Bill updated successfully.")
                    return redirect('market_bill_list')
            else:
                obj = form.save(commit=False)
                obj.mb_updated_by = request.user
                obj.mb_trip_details = trip_details_dict
                obj.save()

                messages.success(request, "Market Bill updated successfully.")
                return redirect('market_bill_list')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    else:
        form = MarketBillForm(instance=record)
        form.fields['mb_vendor'].disabled = True

    # Fetch selected trips data for the edit page table
    selected_trips_data = []
    if record.mb_selected_trips:
        trip_ids = [int(tid) for tid in record.mb_selected_trips.split(',') if tid.strip()]
        selected_trips_data = build_selected_trips_data(
            trip_ids,
            trip_details_dict=record.mb_trip_details,
            trip_mail_attachments=record.mb_trip_mail_attachments,
            post_data=request.POST if request.method == "POST" else None
        )

    return render(
        request,
        "asset_mgt_app/market_bill.html",
        {
            "form": form,
            "record": record,
            "selected_trips_data": selected_trips_data,
        }
    )


# ==================================================
# DELETE MARKET BILL
# ==================================================
@login_required(login_url='login_page')
def market_bill_delete(request, id):
    if request.session.get('ses_role') not in ['Admin', 'Super User']:
        messages.error(request, "You do not have permission to delete this record.")
        return redirect('market_bill_list')

    record = get_object_or_404(MarketBillInfo, id=id)

    if request.method == "POST":
        record.delete()
        messages.success(request, "Market Bill deleted successfully.")
        return redirect('market_bill_list')

    return redirect('market_bill_list')


import os
from django.core.files.storage import default_storage

# ==================================================
# AJAX: GET TRIPS BY VENDOR
# ==================================================
@login_required(login_url='login_page')
def get_trips_by_vendor(request):
    vendor_id = request.GET.get('vendor_id')

    if not vendor_id:
        return JsonResponse({'trips': []})

    # Include trips in 'Trip Settled' (id=7), 'Ready for Invoice' (id=9), 'Cancellation with Billing' (id=10), or 'Invoice Completed' financial status
    eligible_status_ids = [7, 9, 10]
    from ..sub_models.trans_invoice_mod import TransInvoiceInfo
    invoiced_trip_ids_from_db = set(TransInvoiceInfo.objects.filter(ti_trip_id__isnull=False).values_list('ti_trip_id', flat=True))
    market_ownership_id = 3

    # Option 1: Get vehicles from master (if any are assigned to this vendor)
    vendor_master_vehicles = VehiclemasterInfo.objects.filter(
        vm_vendor_id=vendor_id,
        vm_ownership_id=market_ownership_id
    ).values_list('vm_registrationnumber', flat=True)

    # Option 2: Get enquiries and vehicles allotted to this vendor
    vendor_allotments = Vehicle_allotmentInfo.objects.filter(
        va_vendor_id=vendor_id,
        va_vehiclesource_id=market_ownership_id
    ).select_related('va_vehiclenumber', 'va_enquirynumber')

    allotment_filters = Q()
    has_allotments = False
    for allotment in vendor_allotments:
        enq_id = allotment.va_enquirynumber_id

        # Collect vehicle numbers allotted to THIS vendor on this enquiry (including replacement chain for this vendor)
        all_enq_market_vas = Vehicle_allotmentInfo.objects.filter(
            va_enquirynumber_id=enq_id,
            va_vehiclesource_id=market_ownership_id
        )
        veh_numbers = set()
        for v_item in all_enq_market_vas.filter(va_vendor_id=vendor_id):
            reg = v_item.va_vehiclenumber.vm_registrationnumber if v_item.va_vehiclenumber else v_item.va_vehiclenumber_mkt
            if reg:
                veh_numbers.add(reg.strip())
            curr = v_item
            while curr.va_replaced_allotment and curr.va_replaced_allotment.va_vendor_id == int(vendor_id):
                curr = curr.va_replaced_allotment
                r = curr.va_vehiclenumber.vm_registrationnumber if curr.va_vehiclenumber else curr.va_vehiclenumber_mkt
                if r:
                    veh_numbers.add(r.strip())

        if veh_numbers:
            for vn in veh_numbers:
                allotment_filters |= Q(tr_enquirynumber_id=enq_id, tr_vehiclenumber__iexact=vn)
            has_allotments = True
        else:
            allotment_filters |= Q(tr_enquirynumber_id=enq_id)
            has_allotments = True

    if not has_allotments:
        allotment_filters = Q(pk__in=[])

    # Get all already billed trip IDs from all MarketBillInfo records
    billed_trip_ids = set()
    all_bills = MarketBillInfo.objects.exclude(mb_selected_trips__isnull=True).exclude(mb_selected_trips='')
    for bill in all_bills:
        # Normalize to ints for robust filtering
        try:
            ids = [int(tid.strip()) for tid in bill.mb_selected_trips.split(',') if tid.strip()]
            billed_trip_ids.update(ids)
        except ValueError:
            # If any non-integer values slip in, fallback to string-based set
            billed_trip_ids.update([tid.strip() for tid in bill.mb_selected_trips.split(',') if tid.strip()])

    # Filter trips for ANY vehicle or allotment of this vendor that are not billed
    # Show trips in 'Trip Settled' (ID 7), 'Ready for Invoice' (ID 9), or 'Invoice Completed' financial status
    # Plus double check that the trip record itself is marked as 'Market' source
    master_filter = Q(tr_vehiclenumber__in=list(vendor_master_vehicles)) if vendor_master_vehicles else Q(pk__in=[])
    trips = TripdetailInfo.objects.filter(
        (master_filter | allotment_filters),
        # Use timezone-aware datetime strings to prevent RuntimeWarning
        Q(tr_departeddate__gte='2026-05-01T00:00:00+05:30') | Q(tr_departeddate__isnull=True, tr_created_at__gte='2026-05-01T00:00:00+05:30'),
        tr_vehiclesource_id=market_ownership_id
    ).filter(
        Q(tc_financestatus_id__in=eligible_status_ids) |
        Q(tr_operational_status_id=10) |
        Q(id__in=invoiced_trip_ids_from_db)
    )
    # Exclude already billed trip ids (if any)
    if billed_trip_ids:
        trips = trips.exclude(id__in=list(billed_trip_ids))
    trips = trips.select_related('tr_enquirynumber', 'tr_consignmentnumber')

    trip_list = []
    for trip in trips:
        # Get from/to locations from enquiry
        from_location = ''
        to_location = ''
        if trip.tr_enquirynumber:
            if trip.tr_enquirynumber.en_fromlocaion:
                from_location = str(trip.tr_enquirynumber.en_fromlocaion)
            if trip.tr_enquirynumber.en_tolocation:
                to_location = str(trip.tr_enquirynumber.en_tolocation)

        # Get trip date
        trip_date = ''
        if trip.tr_departeddate:
            trip_date = timezone.localtime(trip.tr_departeddate).strftime('%d-%m-%Y')
        elif trip.tr_created_at:
            trip_date = timezone.localtime(trip.tr_created_at).strftime('%d-%m-%Y')

        # --- Cost Logic ---
        # If the trip is cancelled with billing, the vendor tripcost is changed to 0
        standard_cost = 0.0
        special_cost = 0.0
        if not is_cancellation_with_billing(trip):
            # Fetch standard and special costs from allotment.
            # In a replacement case the trip's vehicle number is updated to the NEW vehicle,
            # so we MUST prefer the active (plain) allotment and NEVER pick the replaced one
            # (va_status_id=2).  We order by -id so the most-recent (replacement) record wins.
            allotment = Vehicle_allotmentInfo.objects.filter(
                Q(va_enquirynumber=trip.tr_enquirynumber),
                Q(va_vehiclenumber__vm_registrationnumber__iexact=trip.tr_vehiclenumber) | Q(va_vehiclenumber_mkt__iexact=trip.tr_vehiclenumber)
            ).exclude(va_status_id=2).order_by('-id').first()
            if not allotment:
                # Fallback: try including any status but still exclude replaced
                allotment = Vehicle_allotmentInfo.objects.filter(
                    va_enquirynumber=trip.tr_enquirynumber
                ).exclude(va_status_id=2).order_by('-id').first()
            if not allotment:
                # Last resort: take the latest allotment regardless of status
                allotment = Vehicle_allotmentInfo.objects.filter(
                    va_enquirynumber=trip.tr_enquirynumber
                ).order_by('-id').first()
            if allotment:
                standard_cost = float(allotment.va_standardbuy or 0)
                special_cost = float(allotment.va_specialbuy or 0)

                # Refinement: Only use vendor rate master as a FALLBACK when va_specialbuy is not set
                if special_cost == 0 and trip.tr_consignmentnumber and allotment.va_vendor:
                    cnote = trip.tr_consignmentnumber
                    v_type_id = trip.tr_vehicletype_id or trip.tr_vehicletype_placed_id
                    if v_type_id:
                        # Use Cnote locations if available, otherwise fallback to Enquiry locations
                        from_loc = cnote.co_fromlocaion or trip.tr_enquirynumber.en_fromlocaion
                        to_loc = cnote.co_tolocation or trip.tr_enquirynumber.en_tolocation

                        rate_obj = VendorratemasterInfo1.objects.filter(
                            vr1_vendor=allotment.va_vendor,
                            vr1_fromlocation=from_loc,
                            vr1_tolocation=to_loc,
                            vr1_vehicletype_id=v_type_id
                        ).first()
                        if rate_obj:
                            special_cost = float(rate_obj.vr1_rate)
                            if standard_cost == 0:
                                standard_cost = special_cost

        # --- Halting Cost Logic (Fetched from Trip Closure / Settlement only) ---
        halting_days = int(trip.tc_no_of_days_halting or 0)
        halting_cost = float(trip.tc_total_halting_cost or 0) or float(trip.tc_haltingcost or 0)
        halting_rate = 0.0

        # Fetch vehicle type for this trip
        vehicle_type = ''
        if trip.tr_vehicletype:
             vehicle_type = str(trip.tr_vehicletype)
        else:
            vehicle = VehiclemasterInfo.objects.filter(vm_registrationnumber=trip.tr_vehiclenumber).first()
            vehicle_type = str(vehicle.vm_vehicletype) if vehicle and vehicle.vm_vehicletype else ''

        # Determine consignment and trip numbers separately
        consignment_number = ''
        trip_no = ''
        if trip.tr_consignmentnumber and getattr(trip.tr_consignmentnumber, 'co_consignmentnumber', None):
            consignment_number = trip.tr_consignmentnumber.co_consignmentnumber
        if trip.tr_tripnumber:
            trip_no = trip.tr_tripnumber

        # Determine customer
        customer_name = ''
        if trip.tr_enquirynumber and getattr(trip.tr_enquirynumber, 'en_customername', None):
            customer_name = str(trip.tr_enquirynumber.en_customername)

        is_cancelled_with_billing = is_cancellation_with_billing(trip)
        trip_number_display = consignment_number or (trip_no if is_cancelled_with_billing else '')

        trip_list.append({
            'id': trip.id,
            'consignment_number': consignment_number,
            'trip_number': trip_no,
            # Use consignment in Cnote column; fall back to trip number for Cancellation with Billing
            'trip_number_display': trip_number_display,
            'vehicle_number': trip.tr_vehiclenumber or '',
            'vehicle_type': vehicle_type,
            'customer': customer_name,
            'from_location': from_location,
            'to_location': to_location,
            'trip_date': trip_date,
            'standard_cost': float(standard_cost),
            'special_cost': float(special_cost),
            'loading_cost': float(trip.tc_loadingcost or 0),
            'unloading_cost': float(trip.tc_unloadingcost or 0),
            'parking_cost': float(trip.tc_parkingcost or 0),
            'weighment_cost': float(trip.tc_weighmentcost or 0),
            'halting_days': halting_days,
            'halting_cost': float(halting_cost),
            'halting_rate': float(halting_rate),
            'cancellation_cost': float(getattr(trip, 'tc_cancellation', 0) or 0),
            'handling_cost': float(getattr(trip, 'tc_handlingcost', 0) or 0),
            'tc_tripcost_vendor_check': getattr(trip, 'tc_tripcost_vendor_check', True),
            'tc_parkingcost_vendor_check': getattr(trip, 'tc_parkingcost_vendor_check', False),
            'tc_tollcost_vendor_check': getattr(trip, 'tc_tollcost_vendor_check', False),
            'tc_loadingcost_vendor_check': getattr(trip, 'tc_loadingcost_vendor_check', False),
            'tc_unloadingcost_vendor_check': getattr(trip, 'tc_unloadingcost_vendor_check', False),
            'tc_weighmentcost_vendor_check': getattr(trip, 'tc_weighmentcost_vendor_check', False),
            'tc_supervisorcost_vendor_check': getattr(trip, 'tc_supervisorcost_vendor_check', False),
            'tc_handlingcost_vendor_check': getattr(trip, 'tc_handlingcost_vendor_check', False),
            'tc_haltingcost_vendor_check': getattr(trip, 'tc_haltingcost_vendor_check', False),
            'tc_cancellation_vendor_check': getattr(trip, 'tc_cancellation_vendor_check', False),
            'is_cancellation_with_billing': is_cancellation_with_billing(trip),
            'mail_attachment_url': '', # New trips won't have attachments yet
        })

    return JsonResponse({'trips': trip_list})


# ==================================================
# AJAX: GET VENDOR PAN (for auto TDS type detection)
# ==================================================
@login_required(login_url='login_page')
def get_vendor_pan(request):
    vendor_id = request.GET.get('vendor_id')
    if not vendor_id:
        return JsonResponse({'pan': '', 'tds_type': ''})

    try:
        from ..sub_models.vendor_info_mod import Vendor_info
        vendor = Vendor_info.objects.get(pk=vendor_id)
        pan = (vendor.vend_pan or '').strip().upper()

        # PAN format: AAAAA1234A — 4th character (index 3) identifies entity type
        # 'C' = Company, 'F' = Firm → treat both as "Company"
        # everything else → "Non company"
        if len(pan) >= 4 and pan[3] in ('C', 'F'):
            tds_type = 'Company'
        else:
            tds_type = 'Non company'

        return JsonResponse({'pan': pan, 'tds_type': tds_type})
    except Exception:
        return JsonResponse({'pan': '', 'tds_type': ''})


# ==================================================
# UPLOAD BILL ATTACHMENT
# ==================================================
@login_required(login_url='login_page')
def market_bill_upload(request, id):
    record = get_object_or_404(MarketBillInfo, id=id)

    if request.method == "POST" and request.FILES.get('mb_attachment'):
        record.mb_attachment = request.FILES['mb_attachment']
        record.save()
        messages.success(request, "Attachment uploaded successfully")
    else:
        messages.error(request, "Failed to upload attachment. Please select a file.")

    return redirect('market_bill_list')

# ==================================================
# UPLOAD MAIL ATTACHMENT
# ==================================================
@login_required(login_url='login_page')
def market_mail_upload(request, id, trip_id):
    record = get_object_or_404(MarketBillInfo, id=id)

    if request.method == "POST" and request.FILES.get('mb_mail_attachment'):
        uploaded_file = request.FILES['mb_mail_attachment']
        
        # Determine path: MarketMailAttachments/bill_id/trip_id/filename
        file_name = uploaded_file.name
        safe_file_name = "".join([c for c in file_name if c.isalnum() or c in ('.', '_')]).strip()
        relative_path = os.path.join('MarketMailAttachments', str(record.id), str(trip_id), safe_file_name)
        
        # Save file using default_storage
        path = default_storage.save(relative_path, uploaded_file)
        file_url = default_storage.url(path)

        # Update JSON field
        if not record.mb_trip_mail_attachments:
            record.mb_trip_mail_attachments = {}
        
        record.mb_trip_mail_attachments[str(trip_id)] = file_url
        record.save()
        
        messages.success(request, "Attachment uploaded successfully")
    else:
        messages.error(request, "Failed to upload mail attachment. Please select a file.")
    return redirect('market_bill_edit', id=id)
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from django.http import HttpResponse

@login_required(login_url='login_page')
def market_bill_export_tally(request):
    from_date = request.GET.get('from_date', '')
    to_date = request.GET.get('to_date', '')

    bills_qs = MarketBillInfo.objects.all().order_by('mb_bill_date')
    matching_trip_ids = None
    if not from_date and not to_date:
        bills = bills_qs
    else:
        trip_filter = TripdetailInfo.objects.all()
        if from_date:
            trip_filter = trip_filter.filter(tr_departeddate_pickup__date__gte=from_date)
        if to_date:
            trip_filter = trip_filter.filter(tr_departeddate_pickup__date__lte=to_date)
        matching_trip_ids = set(trip_filter.values_list('id', flat=True))

        bills = []
        for bill in bills_qs:
            if not bill.mb_selected_trips:
                continue
            try:
                bill_trip_ids = [int(tid.strip()) for tid in bill.mb_selected_trips.split(',') if tid.strip()]
            except ValueError:
                continue
            if any(tid in matching_trip_ids for tid in bill_trip_ids):
                bills.append(bill)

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
        trip_ids = []
        if bill.mb_selected_trips:
            try:
                trip_ids = [int(tid) for tid in bill.mb_selected_trips.split(',') if tid.strip()]
            except ValueError:
                pass
        
        if matching_trip_ids is not None:
            trip_ids = [tid for tid in trip_ids if tid in matching_trip_ids]

        trips = TripdetailInfo.objects.filter(id__in=trip_ids).select_related('tr_enquirynumber')
        
        # Calculate Financial Year and Month for Voucher Number
        if bill.mb_bill_date:
            year = bill.mb_bill_date.year
            month = bill.mb_bill_date.month
            if month >= 4:
                fy_str = f"{str(year)[-2:]}-{str(year+1)[-2:]}"
            else:
                fy_str = f"{str(year-1)[-2:]}-{str(year)[-2:]}"
            month_str = f"{month:02d}"
        else:
            fy_str = "00-00"
            month_str = "00"
            
        voucher_number = f"MAA_MKT_{fy_str}_{month_str}_{bill.id:03d}"
        bill_date = bill.mb_bill_date.strftime("%d-%m-%Y") if bill.mb_bill_date else ""
        ref_no = bill.mb_bill_no or ""
        vendor_name = bill.mb_vendor.vend_name if bill.mb_vendor else ""
        total_amt = bill.mb_payable_amount if bill.mb_payable_amount else bill.mb_total_cost
        
        tds_amount = bill.mb_tds_amount or 0.0
        # Set TDS ledger text based on TDS type selection on the bill
        tds_ledger = ""
        try:
            tds_type = (bill.mb_tds_type or '').strip()
            if tds_amount > 0:
                if tds_type == 'Company':
                    tds_ledger = "TDS Payable 194C (Company)"
                else:
                    # Default/Non company
                    tds_ledger = "TDS Payable 194C (Non Company)"
        except Exception:
            tds_ledger = "TDS Payable 194C (Non Company)" if tds_amount > 0 else ""
        
        month_str = bill.mb_bill_date.strftime('%b%y') if bill.mb_bill_date else ""
        rec_date_str = bill.mb_created_at.strftime('%d-%b-%y') if bill.mb_created_at else ""
        narration = f"Being oncall Vehicle hire charges for the month of {month_str} (Bill Received on {rec_date_str})"
        
        is_first_row = True
        
        if not trips:
            row = [
                voucher_number, bill_date, ref_no, vendor_name, total_amt,
                "Transportation", total_amt, "Maa-Mkt", "",
                # Per requirement: do not include actual vehicle number in export; show 'mkt' instead
                "mkt", "", tds_ledger, tds_amount if tds_amount else "", narration
            ]
            ws.append(row)
            continue

        bill_expenses = []
        for trip in trips:
            # Use Consignment number (Cnote) as Job No; fall back to trip number for Cancellation with Billing
            job_no = ""
            try:
                if getattr(trip, 'tr_consignmentnumber', None) and getattr(trip.tr_consignmentnumber, 'co_consignmentnumber', None):
                    job_no = trip.tr_consignmentnumber.co_consignmentnumber
                elif is_cancellation_with_billing(trip) and getattr(trip, 'tr_tripnumber', None):
                    job_no = trip.tr_tripnumber
                else:
                    job_no = ""
            except Exception:
                job_no = ""
            customer_name = ""
            if trip.tr_enquirynumber and trip.tr_enquirynumber.en_customername:
                customer_name = trip.tr_enquirynumber.en_customername.customer_name if hasattr(trip.tr_enquirynumber.en_customername, 'customer_name') else str(trip.tr_enquirynumber.en_customername)
            
            trip_detail = bill.mb_trip_details.get(str(trip.id)) if bill.mb_trip_details else None
            if trip_detail:
                transport_cost = float(trip_detail.get('trip_cost', 0))
                loading_cost = float(trip_detail.get('loading_cost', 0))
                unloading_cost = float(trip_detail.get('unloading_cost', 0))
                parking_cost = float(trip_detail.get('parking_cost', 0))
                weighment_cost = float(trip_detail.get('weighment_cost', 0))
                halting_cost = float(trip_detail.get('halting_cost', 0))
                if 'cancellation_cost' in trip_detail and trip_detail.get('cancellation_cost') is not None:
                    cancellation_charge = float(trip_detail.get('cancellation_cost') or 0)
                else:
                    cancellation_charge = float(getattr(trip, 'tc_cancellation', 0) or 0)
            else:
                transport_cost = 0.0
                allotment = Vehicle_allotmentInfo.objects.filter(
                    Q(va_enquirynumber=trip.tr_enquirynumber),
                    Q(va_vehiclenumber__vm_registrationnumber__iexact=trip.tr_vehiclenumber) | Q(va_vehiclenumber_mkt__iexact=trip.tr_vehiclenumber)
                ).first()
                if not allotment:
                    allotment = Vehicle_allotmentInfo.objects.filter(
                        va_enquirynumber=trip.tr_enquirynumber
                    ).order_by('-id').first()
                if allotment and allotment.va_specialbuy:
                    transport_cost = float(allotment.va_specialbuy)
                loading_cost = float(trip.tc_loadingcost or 0)
                unloading_cost = float(trip.tc_unloadingcost or 0)
                parking_cost = float(trip.tc_parkingcost or 0)
                weighment_cost = float(trip.tc_weighmentcost or 0)
                halting_cost = float(trip.tc_haltingcost or 0)
                cancellation_charge = float(getattr(trip, 'tc_cancellation', 0) or 0)

            # In tally export format need this cancellation charges value in trip cost
            if is_cancellation_with_billing(trip) or (cancellation_charge > 0 and transport_cost == 0):
                transport_cost = cancellation_charge
                
            expenses = []
            if transport_cost > 0: expenses.append(("Transportation", transport_cost))
            if loading_cost > 0: expenses.append(("Loading", loading_cost))
            if unloading_cost > 0: expenses.append(("Unloading", unloading_cost))
            if parking_cost > 0: expenses.append(("Parking", parking_cost))
            if weighment_cost > 0: expenses.append(("Weighment", weighment_cost))
            if halting_cost > 0: expenses.append(("Halting", halting_cost))

            bill_expenses.append({
                'job_no': job_no,
                'customer_name': customer_name,
                'expenses': expenses
            })

        total_expenses_sum = sum(amt for item in bill_expenses for _, amt in item['expenses'])
        if total_expenses_sum > 0 and (not bill.mb_total_cost or abs(bill.mb_total_cost - total_expenses_sum) > 0.01):
            tds_pct = bill.mb_tds_percent or 0.0
            tds_amount = round((total_expenses_sum * tds_pct) / 100, 2)
            total_amt = round(total_expenses_sum - tds_amount, 2)

        for item in bill_expenses:
            job_no = item['job_no']
            customer_name = item['customer_name']
            expenses = item['expenses']
            for exp_name, amt in expenses:
                row = [
                    voucher_number, bill_date, ref_no,
                    vendor_name if is_first_row else "",
                    total_amt if is_first_row else "",
                    exp_name, amt,
                    "Maa-Mkt", job_no,
                    # Replace actual vehicle number with constant 'mkt' per spec
                    "mkt", customer_name,
                    tds_ledger if is_first_row else "",
                    tds_amount if is_first_row and tds_amount > 0 else "",
                    narration
                ]
                ws.append(row)
                ws.cell(row=ws.max_row, column=6).fill = expense_fill
                is_first_row = False

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="Market_Bill_Tally_Export.xlsx"'
    wb.save(response)
    return response
