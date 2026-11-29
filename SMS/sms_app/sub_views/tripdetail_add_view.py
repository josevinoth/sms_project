import base64
from datetime import datetime

from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_exempt
from django.core.exceptions import ObjectDoesNotExist
from django.contrib import messages
from django.core.files.base import ContentFile
from django.db.models import Q
from django.utils.timezone import make_aware
from django.utils import timezone

from .send_department_email import send_department_email
from ..forms import TripclosurefilesForm, TripdetailaddForm
from ..models import Vehicle_allotmentInfo, ConsignmentdetailInfo, ConsignmentgoodsInfo, Tripstatusinfo, \
    Trip_closure_files_Info, TripAttachmentInfo, \
    EnquirynoteInfo, TripdetailInfo, VehiclemasterInfo, TripHighvalueInfo, Emailmaster, Email_type, User_extInfo, \
    TransInvoiceInfo, DeletionLog
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
import json
from .general_utils import get_financial_year, get_branch_code, generate_next_number, get_session_branch_id, \
    is_admin_user, get_allowed_next_statuses


def format_email_date(dt):
    if not dt:
        return ""

    try:
        # Convert to local timezone (IST)
        local_dt = timezone.localtime(dt)
        return local_dt.strftime("%d-%m-%Y %H:%M")
    except Exception:
        return str(dt)


def is_trip_closed_for_replacement(trip):
    if not trip:
        return False
    remarks = getattr(trip, 'tr_remarks', '') or ''
    if "Closed for replacement" in remarks or "[AUTO-NOTE] Journey ended" in remarks:
        return True
    if getattr(trip, 'tc_financestatus_id', None) == 2 and getattr(trip, 'tr_enquirynumber_id', None):
        veh_num = (getattr(trip, 'tr_vehiclenumber', '') or '').strip()
        if veh_num:
            return Vehicle_allotmentInfo.objects.filter(
                va_enquirynumber_id=trip.tr_enquirynumber_id,
                va_status_id=2
            ).filter(
                Q(va_vehiclenumber__vm_registrationnumber__iexact=veh_num) |
                Q(va_vehiclenumber_mkt__iexact=veh_num)
            ).exists()
    return False


def tripdetail_enquiry(request, enquiry_id, trip_num):
    # Fetch the enquiry object (optional - only needed if you want to verify or log it)
    enquiry = get_object_or_404(EnquirynoteInfo, pk=enquiry_id)

    # If no trip is associated, store enquiry ID in session and redirect to insert
    if trip_num == 'none' or trip_num == '':
        request.session['enquiry_num_id'] = enquiry_id
        return redirect(f"{reverse('tripdetail_insert')}?enq_id={enquiry_id}")
    else:
        trip = TripdetailInfo.objects.filter(
            tr_enquirynumber=enquiry,
            tr_tripnumber=trip_num,
        ).order_by('-tr_consignmentnumber_id', '-id').first()
        if not trip:
            request.session['enquiry_num_id'] = enquiry_id
            messages.warning(request,
                             "Trip number was not found for this enquiry. Please create or select the trip again.")
            return redirect(f"{reverse('tripdetail_insert')}?enq_id={enquiry_id}")

        trip_id = trip.id
        print('trip_id:', trip_id)
        # If trip_id is provided, redirect to update
        return redirect('tripdetail_update', tripdetail_id=trip_id)  # tripdetail_id is a keyword argument in the URL


@login_required(login_url='login_page')
def tripdetail_nav(request, tripdetail_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    print("I am inside Get add tripetails")
    trip_det_form = TripdetailaddForm()
    tripclosurefiles_form = TripclosurefilesForm()
    enquiry_num_id = tripdetail_id
    request.session['enquiry_num_id'] = enquiry_num_id
    tripdetail_list = TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_num_id)
    status_list = Tripstatusinfo.objects.filter(id__in=[1, 2, 8])
    consignment_list = ConsignmentdetailInfo.objects.filter(co_enquirynumber=enquiry_num_id)
    context = {
        'first_name': first_name,
        'user_id': user_id,
        'trip_det_form': trip_det_form,
        'tripclosurefiles_form': tripclosurefiles_form,
        'enquiry_num_id': enquiry_num_id,
        'tripdetail_list': tripdetail_list,
        'status_list': status_list,
        'consignment_list': consignment_list,
    }
    return render(request, "asset_mgt_app/tripdetail_add.html", context)


@login_required(login_url='login_page')
def tripdetail_add(request, tripdetail_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID') or (request.user.id if request.user.is_authenticated else '')
    enquiry_num_id = None

    if tripdetail_id != 0:
        try:
            trip_obj = TripdetailInfo.objects.select_related('tr_enquirynumber').get(pk=tripdetail_id)
            if trip_obj.tr_enquirynumber_id:
                enquiry_num_id = trip_obj.tr_enquirynumber_id
        except TripdetailInfo.DoesNotExist:
            pass

    enq_id_param = request.GET.get('enq_id') or request.GET.get('enquiry_num_id')
    if not enquiry_num_id and enq_id_param:
        try:
            enquiry_num_id = int(enq_id_param)
        except (ValueError, TypeError):
            enquiry_num_id = None

    if not enquiry_num_id and request.method == "POST":
        posted_enq = request.POST.get('tr_enquirynumber')
        if posted_enq:
            try:
                enquiry_num_id = int(posted_enq)
            except (ValueError, TypeError):
                pass

    if not enquiry_num_id:
        enquiry_num_id = request.session.get('enquiry_num_id')

    if not enquiry_num_id:
        string_enq_num = request.session.get('ses_enqiury_id')
        if string_enq_num:
            enq_obj = EnquirynoteInfo.objects.filter(en_enquirynumber=string_enq_num).first()
            if enq_obj:
                enquiry_num_id = enq_obj.id

    # ✅ Always refresh session with current enquiry_num_id for consistency
    if enquiry_num_id:
        request.session['enquiry_num_id'] = enquiry_num_id
        request.session['ses_enqiury_id'] = enquiry_num_id
        try:
            enquiry = EnquirynoteInfo.objects.get(pk=enquiry_num_id)
            request.session['ses_enqiury_num'] = enquiry.en_enquirynumber
        except ObjectDoesNotExist:
            pass
    else:
        messages.warning(request, "No enquiry number found in session. Please select an enquiry from the list first.")
        return redirect('enquirynote_list')

    if request.method == "GET":
        if tripdetail_id == 0:
            print("I am inside Get add tripdetails")
            vehicle_allotment_id = request.GET.get('vehicle_allotment_id')

            selected_vehicle_number = None
            initial_data = {'tr_high_value': 2}
            if vehicle_allotment_id:
                try:
                    va = Vehicle_allotmentInfo.objects.get(pk=vehicle_allotment_id)
                    # Choose correct vehicle registration string
                    selected_vehicle_number = va.va_vehiclenumber_mkt if va.va_vehiclesource_id == 3 else (
                        va.va_vehiclenumber.vm_registrationnumber if va.va_vehiclenumber else '')

                    initial_data.update({
                        'tr_vehiclenumber': selected_vehicle_number,
                        'tr_drivername': va.va_drivername,
                        'tr_driver_master_id': va.va_driver_master_id,
                        'tr_vehicletype': va.va_vehicletype,
                        'tr_vehiclesource': va.va_vehiclesource,
                        'tr_vehicletype_placed': va.va_vehicletype_placed,
                        'tr_drivernumber': va.va_drivernumber,
                        'tr_driver_lic': va.va_driver_lic,
                        'tr_category': 1 if va.va_vehiclesource_id == 3 else 2,
                    })
                except Vehicle_allotmentInfo.DoesNotExist:
                    pass

            # Fetch latest reported KM for this vehicle from its last completed trip (only for Own / Attached, skip Market)
            search_vehicle_num = selected_vehicle_number
            is_market_vehicle = False
            if vehicle_allotment_id:
                try:
                    is_market_vehicle = (va.va_vehiclesource_id == 3)
                except Exception:
                    pass

            last_trip_km = None
            if search_vehicle_num and not is_market_vehicle:
                last_trip_km = TripdetailInfo.objects.filter(
                    tr_vehiclenumber=search_vehicle_num
                ).filter(
                    Q(tr_reportedkm__isnull=False) | Q(tr_reportedkm_delivery__isnull=False)
                ).order_by('-id').first()

            if last_trip_km and not is_market_vehicle:
                latest_km = last_trip_km.tr_reportedkm or last_trip_km.tr_reportedkm_delivery
                if latest_km:
                    initial_data['tr_reportedkm_pickup'] = latest_km
                    initial_data['tr_departedkm'] = latest_km

            trip_det_form = TripdetailaddForm(initial=initial_data)
            if vehicle_allotment_id and va.va_vehiclesource_id != 3:
                trip_det_form.fields['tr_category'].widget.attrs['readonly'] = True

            # Ensure departed location matches the vehicle's last reported location
            location_locked = False
            if vehicle_allotment_id and selected_vehicle_number and va.va_vehiclesource_id != 3:
                rep_place = None
                if getattr(va, 'va_replaced_allotment_id', None) and va.va_replaced_allotment:
                    rep_place = va.va_replaced_allotment.va_replacement_place

                last_trip_loc = TripdetailInfo.objects.filter(
                    tr_vehiclenumber=search_vehicle_num
                ).exclude(tr_reportedlocation__isnull=True).order_by('-tr_created_at', '-id').first()

                if last_trip_loc:
                    trip_det_form.fields['tr_departedlocation'].initial = last_trip_loc.tr_reportedlocation
                    if rep_place:
                        if initial_data.get('tr_category') == 1:
                            trip_det_form.fields['tr_departedlocation'].initial = rep_place
                        elif initial_data.get('tr_category') in [2, 3]:
                            trip_det_form.fields['tr_reportedlocation'].initial = rep_place

                    # Only lock location if NOT a replacement allotment (allow dispatcher flexibility to choose handover place)
                    if not getattr(va, 'va_replaced_allotment_id', None):
                        trip_det_form.fields['tr_departedlocation'].widget.attrs.update({
                            'style': 'pointer-events: none; background-color: #e9ecef;',
                            'onmousedown': 'return false;',
                            'onkeydown': 'return false;',
                            'readonly': 'readonly'
                        })
                        location_locked = True
                else:
                    if rep_place and initial_data.get('tr_category') == 1:
                        trip_det_form.fields['tr_departedlocation'].initial = rep_place
                    elif rep_place and initial_data.get('tr_category') in [2, 3]:
                        trip_det_form.fields['tr_reportedlocation'].initial = rep_place
                    elif enquiry and enquiry.en_fromlocaion:
                        trip_det_form.fields['tr_departedlocation'].initial = enquiry.en_fromlocaion

                    if enquiry and enquiry.en_tolocation:
                        trip_det_form.fields['tr_reportedlocation'].initial = enquiry.en_tolocation
            else:
                # Market vehicle or vehicle without allotment: Default directly to Enquiry locations
                if enquiry and enquiry.en_fromlocaion:
                    trip_det_form.fields['tr_departedlocation'].initial = enquiry.en_fromlocaion
                if enquiry and enquiry.en_tolocation:
                    trip_det_form.fields['tr_reportedlocation'].initial = enquiry.en_tolocation

            tripclosurefiles_form = TripclosurefilesForm()
            trip_list = TripdetailInfo.objects.select_related(
                'tr_approval', 'tr_approval__ta_approval_status'
            ).filter(tr_enquirynumber=enquiry_num_id)
            status_list = Tripstatusinfo.objects.filter(id__in=[1, 2, 8, 10, 11, 12])

            # ✅ Exclude already-used consignments, EXCEPT those whose trips were closed for vehicle replacement
            used_consignments = TripdetailInfo.objects.filter(
                tr_enquirynumber=enquiry_num_id
            ).exclude(tr_consignmentnumber__isnull=True).exclude(
                Q(tr_remarks__icontains="Closed for replacement") |
                Q(tc_financestatus__status__icontains="Replaced")
            ).values_list('tr_consignmentnumber_id', flat=True)

            consignment_list = ConsignmentdetailInfo.objects.filter(
                co_enquirynumber=enquiry_num_id
            ).exclude(id__in=used_consignments)

            # Auto-assign consignment for replacement vehicles on Business trip creation
            if vehicle_allotment_id and getattr(va, 'va_replaced_allotment_id', None) and initial_data.get('tr_category') == 1:
                rep_cnote = ConsignmentdetailInfo.objects.filter(
                    co_enquirynumber=enquiry_num_id
                ).filter(
                    Q(id__in=TripdetailInfo.objects.filter(
                        tr_enquirynumber=enquiry_num_id,
                        tr_consignmentnumber__isnull=False
                    ).filter(
                        Q(tr_remarks__icontains="Closed for replacement") |
                        Q(tc_financestatus__status__icontains="Replaced")
                    ).values_list('tr_consignmentnumber_id', flat=True)) |
                    Q(co_vehicelnumber=selected_vehicle_number)
                ).last()
                if rep_cnote:
                    trip_det_form.initial['tr_consignmentnumber'] = rep_cnote.id

            trip_det_form.fields['tr_enquirynumber'].queryset = EnquirynoteInfo.objects.filter(id=enquiry_num_id)
            trip_det_form.fields['tr_consignmentnumber'].queryset = consignment_list

            # Build allotted vehicle list for Enquiry
            allotted_vas = Vehicle_allotmentInfo.objects.filter(
                va_enquirynumber=enquiry_num_id,
                va_status_id__in=[1, 3]
            ).select_related('va_vehiclenumber', 'va_vehiclesource', 'va_vehicletype', 'va_vehicletype_placed')

            # Find vehicles that have a cancelled trip for this enquiry so they cannot create another trip
            cancelled_vehicles = set(
                TripdetailInfo.objects.filter(
                    tr_enquirynumber=enquiry_num_id
                ).filter(
                    Q(tc_cancellation_check=True) | Q(tc_financestatus_id__in=[10, 11]) | Q(
                        tr_operational_status_id__in=[10, 11])
                ).values_list('tr_vehiclenumber', flat=True)
            )

            # Find vehicles that ALREADY have an active/existing Business trip for this enquiry
            # Category 1 = Business trip
            assigned_business_vehicles = set(
                TripdetailInfo.objects.filter(
                    tr_enquirynumber=enquiry_num_id,
                    tr_category_id=1
                ).exclude(
                    tc_cancellation_check=True
                ).exclude(
                    tc_financestatus_id__in=[10, 11]
                ).values_list('tr_vehiclenumber', flat=True)
            )

            allotted_vehicle_list = []
            allotted_vehicle_map = {}
            for va_item in allotted_vas:
                reg_num = va_item.va_vehiclenumber_mkt if va_item.va_vehiclesource_id == 3 else (
                    va_item.va_vehiclenumber.vm_registrationnumber if va_item.va_vehiclenumber else '')
                # Exclude vehicle if it was cancelled or already has an active Business trip
                if reg_num and reg_num not in allotted_vehicle_map:
                    if reg_num in cancelled_vehicles and reg_num != selected_vehicle_number:
                        continue
                    if reg_num in assigned_business_vehicles and reg_num != selected_vehicle_number:
                        continue

                    item_info = {
                        'reg_number': reg_num,
                        'is_mkt': va_item.va_vehiclesource_id == 3,
                        'vehiclesource_id': va_item.va_vehiclesource_id,
                        'vehiclesource_name': str(va_item.va_vehiclesource) if va_item.va_vehiclesource else '',
                        'vehicletype_id': va_item.va_vehicletype_id if va_item.va_vehicletype else None,
                        'vehicletype_placed_id': va_item.va_vehicletype_placed_id if va_item.va_vehicletype_placed else None,
                        'driver_name': va_item.va_drivername or '',
                        'driver_number': va_item.va_drivernumber or '',
                        'driver_lic': va_item.va_driver_lic or '',
                        'driver_master_id': va_item.va_driver_master_id
                    }
                    allotted_vehicle_list.append(item_info)
                    allotted_vehicle_map[reg_num] = item_info

            import json
            allotted_vehicle_map_json = json.dumps(allotted_vehicle_map)

            context = {
                'first_name': first_name,
                'user_id': user_id,
                'trip_det_form': trip_det_form,
                'tripclosurefiles_form': tripclosurefiles_form,
                'enquiry_num_id': enquiry_num_id,
                'trip_list': trip_list,
                'status_list': status_list,
                'consignment_list': consignment_list,
                'tripdetail_list': TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_num_id),
                'status_selected': 1 if initial_data.get('tr_category') in [2, 3] else 12,
                'location_locked': location_locked,
                'allotted_vehicle_list': allotted_vehicle_list,
                'allotted_vehicle_map_json': allotted_vehicle_map_json,
                'selected_vehicle_number': selected_vehicle_number,
                'vehicle_allotment_id': vehicle_allotment_id,
            }

        else:
            trip_num = TripdetailInfo.objects.get(pk=tripdetail_id).tr_tripnumber
            enquiry_num = TripdetailInfo.objects.get(pk=tripdetail_id).tr_enquirynumber
            enquiry_num_id = EnquirynoteInfo.objects.get(en_enquirynumber=enquiry_num).id
            tripdetail = TripdetailInfo.objects.get(pk=tripdetail_id)

            # ✅ Sync session keys to the trip's actual parent enquiry to prevent session drift
            request.session['enquiry_num_id'] = enquiry_num_id
            request.session['ses_enqiury_id'] = enquiry_num_id
            request.session['ses_enqiury_num'] = enquiry_num.en_enquirynumber

            # ✅ Sync Driver/Vehicle info with LATEST Allotment if trip is not closed
            # (Statuses: 1: Open/Started, 8: Awaiting Approval)
            if tripdetail.tc_financestatus_id in [1, 8] and tripdetail.tr_consignmentnumber:
                truck_number = tripdetail.tr_consignmentnumber.co_vehicelnumber
                if truck_number:
                    latest_allotment = Vehicle_allotmentInfo.objects.filter(
                        va_enquirynumber=enquiry_num_id
                    ).filter(
                        Q(va_vehiclenumber__vm_registrationnumber=truck_number.strip()) | Q(
                            va_vehiclenumber_mkt=truck_number.strip())
                    ).last()

                    if latest_allotment:
                        needs_save = False
                        if tripdetail.tr_drivername != latest_allotment.va_drivername:
                            tripdetail.tr_drivername = latest_allotment.va_drivername
                            needs_save = True
                        if tripdetail.tr_drivernumber != latest_allotment.va_drivernumber:
                            tripdetail.tr_drivernumber = latest_allotment.va_drivernumber
                            needs_save = True
                        if tripdetail.tr_driver_lic != latest_allotment.va_driver_lic:
                            tripdetail.tr_driver_lic = latest_allotment.va_driver_lic
                            needs_save = True
                        if tripdetail.tr_vehiclenumber != truck_number:
                            tripdetail.tr_vehiclenumber = truck_number
                            needs_save = True
                        if tripdetail.tr_vehiclesource != latest_allotment.va_vehiclesource:
                            tripdetail.tr_vehiclesource = latest_allotment.va_vehiclesource
                            needs_save = True
                        if tripdetail.tr_vehicletype != latest_allotment.va_vehicletype:
                            tripdetail.tr_vehicletype = latest_allotment.va_vehicletype
                            needs_save = True
                        if tripdetail.tr_vehicletype_placed != latest_allotment.va_vehicletype_placed:
                            tripdetail.tr_vehicletype_placed = latest_allotment.va_vehicletype_placed
                            needs_save = True

                        if needs_save:
                            tripdetail.save()
                            en_user = request.user if (request.user and request.user.is_authenticated) else None
                            EnquirynoteInfo.objects.filter(id=tripdetail.tr_enquirynumber_id).update(
                                en_updatedon=timezone.now(),
                                en_updated_by=en_user
                            )

            request.session['ses_tripdetail_id'] = tripdetail_id

            trip_det_form = TripdetailaddForm(instance=tripdetail)
            tripclosure_files = Trip_closure_files_Info.objects.filter(tcf_tripnumber=trip_num).first()
            tripclosurefiles_form = TripclosurefilesForm(instance=tripclosure_files)
            trip_list = TripdetailInfo.objects.select_related(
                'tr_approval', 'tr_approval__ta_approval_status'
            ).filter(tr_enquirynumber=enquiry_num_id)
            trip_instance = TripdetailInfo.objects.get(pk=tripdetail_id)
            try:
                has_consignment_goods = False
                if trip_instance.tr_consignmentnumber_id:
                    has_consignment_goods = ConsignmentgoodsInfo.objects.filter(
                        cg_consignmentnumber=trip_instance.tr_consignmentnumber_id
                    ).exists()

                # Determine status_selected from database
                if trip_instance.tc_financestatus and trip_instance.tc_financestatus.id in [10, 11]:
                    status_selected = trip_instance.tc_financestatus.id
                elif trip_instance.tr_operational_status:
                    status_selected = trip_instance.tr_operational_status.id
                else:
                    status_selected = trip_instance.tc_financestatus.id if trip_instance.tc_financestatus else 12
                    if status_selected in [4, 5, 6, 7, 9]:
                        status_selected = 12

                # ✅ Status is Awaiting Trip Approval (8) if dock-out time is recorded or consignment goods exist
                has_dock_out = bool(trip_instance.tr_dock_out_time)
                if not has_consignment_goods and not has_dock_out and status_selected == 8:
                    status_selected = 12

                print('status_selected (auto)', status_selected)
            except ObjectDoesNotExist:
                status_selected = None
            is_replaced_closed = is_trip_closed_for_replacement(trip_instance)
            if is_replaced_closed:
                status_selected = 2
                allowed_statuses = [2]
            else:
                allowed_next = get_allowed_next_statuses(status_selected or trip_instance.tc_financestatus_id,
                                                         is_admin=is_admin_user(request))
                if allowed_next is not None:
                    allowed_statuses = allowed_next
                else:
                    if status_selected == 8:
                        allowed_statuses = [8, 10, 11]
                    else:
                        allowed_statuses = [1, 2, 8, 10, 11]
                if status_selected and status_selected not in allowed_statuses:
                    allowed_statuses.append(status_selected)

            status_list = Tripstatusinfo.objects.filter(id__in=allowed_statuses)

            # Auto-link consignment for replacement vehicle trip if not yet set
            if not trip_instance.tr_consignmentnumber and trip_instance.tr_category_id == 1:
                allotment_obj_check = Vehicle_allotmentInfo.objects.filter(
                    va_enquirynumber=enquiry_num_id
                ).filter(
                    Q(va_vehiclenumber__vm_registrationnumber=trip_instance.tr_vehiclenumber) |
                    Q(va_vehiclenumber_mkt=trip_instance.tr_vehiclenumber)
                ).first()
                if allotment_obj_check and getattr(allotment_obj_check, 'va_replaced_allotment_id', None):
                    rep_cnote = ConsignmentdetailInfo.objects.filter(
                        co_enquirynumber=enquiry_num_id
                    ).filter(
                        Q(id__in=TripdetailInfo.objects.filter(
                            tr_enquirynumber=enquiry_num_id,
                            tr_consignmentnumber__isnull=False
                        ).filter(
                            Q(tr_remarks__icontains="Closed for replacement") |
                            Q(tc_financestatus__status__icontains="Replaced")
                        ).values_list('tr_consignmentnumber_id', flat=True)) |
                        Q(co_vehicelnumber=trip_instance.tr_vehiclenumber)
                    ).last()
                    if rep_cnote:
                        trip_instance.tr_consignmentnumber = rep_cnote
                        trip_instance.save(update_fields=['tr_consignmentnumber'])
                        trip_det_form.initial['tr_consignmentnumber'] = rep_cnote.id

            consignment_selected = trip_instance.tr_consignmentnumber.id if trip_instance.tr_consignmentnumber else None

            # ✅ Exclude already-used consignments, but keep current one and any closed-for-replacement consignments visible
            used_consignments = TripdetailInfo.objects.filter(
                tr_enquirynumber=enquiry_num_id
            ).exclude(tr_consignmentnumber__isnull=True).exclude(
                tr_consignmentnumber=trip_instance.tr_consignmentnumber
            ).exclude(
                Q(tr_remarks__icontains="Closed for replacement") |
                Q(tc_financestatus__status__icontains="Replaced")
            ).values_list('tr_consignmentnumber_id', flat=True)

            consignment_list = ConsignmentdetailInfo.objects.filter(
                co_enquirynumber=enquiry_num_id
            ).exclude(id__in=used_consignments)

            trip_det_form.fields['tr_enquirynumber'].queryset = EnquirynoteInfo.objects.filter(id=enquiry_num_id)
            trip_det_form.fields['tr_consignmentnumber'].queryset = consignment_list

            # ⚠️ Fixed missing newline before this line
            checklist = TripHighvalueInfo.objects.filter(
                thc_tripnumber=trip_instance.id,
                thc_enquirynumber=enquiry_num_id
            ).order_by('-id').first()

            trip_approvallist = (
                    trip_instance.tr_approval and trip_instance.tr_approval.ta_approval_status_id == 1
            )

            # Check user role and invoice status
            user_ext = User_extInfo.objects.filter(user_id=user_id).first()
            user_role = user_ext.emp_role.role_name if user_ext and user_ext.emp_role else "User"
            is_invoiced = TransInvoiceInfo.objects.filter(ti_trip=trip_instance).exists()
            if not is_invoiced and trip_instance.tc_financestatus_id == 10:
                is_invoiced = True

            # Gating flags for workflow controls
            has_dock_out = bool(trip_instance.tr_dock_out_time)
            has_consignment = bool(trip_instance.tr_consignmentnumber)
            has_consignment_goods = False
            if trip_instance.tr_consignmentnumber:
                has_consignment_goods = ConsignmentgoodsInfo.objects.filter(
                    cg_consignmentnumber=trip_instance.tr_consignmentnumber_id
                ).exists()
            if not has_consignment_goods and trip_instance.tr_tripnumber:
                has_consignment_goods = TripAttachmentInfo.objects.filter(
                    ta_tripnumber=trip_instance.tr_tripnumber
                ).exists()
            has_vehicle_started = bool(trip_instance.tr_departeddate)

            # Build allotted vehicle list for Enquiry
            allotted_vas = Vehicle_allotmentInfo.objects.filter(
                va_enquirynumber=enquiry_num_id,
                va_status_id__in=[1, 3]
            ).select_related('va_vehiclenumber', 'va_vehiclesource', 'va_vehicletype', 'va_vehicletype_placed')

            allotted_vehicle_list = []
            allotted_vehicle_map = {}
            for va in allotted_vas:
                reg_num = va.va_vehiclenumber_mkt if va.va_vehiclesource_id == 3 else (
                    va.va_vehiclenumber.vm_registrationnumber if va.va_vehiclenumber else '')
                if reg_num and reg_num not in allotted_vehicle_map:
                    item_info = {
                        'reg_number': reg_num,
                        'is_mkt': va.va_vehiclesource_id == 3,
                        'vehiclesource_id': va.va_vehiclesource_id,
                        'vehiclesource_name': str(va.va_vehiclesource) if va.va_vehiclesource else '',
                        'vehicletype_id': va.va_vehicletype_id if va.va_vehicletype else None,
                        'vehicletype_placed_id': va.va_vehicletype_placed_id if va.va_vehicletype_placed else None,
                        'driver_name': va.va_drivername or '',
                        'driver_number': va.va_drivernumber or '',
                        'driver_lic': va.va_driver_lic or '',
                        'driver_master_id': va.va_driver_master_id
                    }
                    allotted_vehicle_list.append(item_info)
                    allotted_vehicle_map[reg_num] = item_info

            import json
            allotted_vehicle_map_json = json.dumps(allotted_vehicle_map)

            # If existing trip has a vehicle not in allotted_vehicle_map (e.g. replaced vehicle), keep it in list
            if trip_instance.tr_vehiclenumber and trip_instance.tr_vehiclenumber not in allotted_vehicle_map:
                hist_item = {
                    'reg_number': trip_instance.tr_vehiclenumber,
                    'is_mkt': trip_instance.tr_vehiclesource_id == 3,
                    'vehiclesource_id': trip_instance.tr_vehiclesource_id,
                    'vehiclesource_name': str(trip_instance.tr_vehiclesource) if trip_instance.tr_vehiclesource else '',
                    'vehicletype_id': trip_instance.tr_vehicletype_id if trip_instance.tr_vehicletype else None,
                    'vehicletype_placed_id': trip_instance.tr_vehicletype_placed_id if trip_instance.tr_vehicletype_placed else None,
                    'driver_name': trip_instance.tr_drivername or '',
                    'driver_number': trip_instance.tr_drivernumber or '',
                    'driver_lic': trip_instance.tr_driver_lic or '',
                    'driver_master_id': None
                }
                allotted_vehicle_list.insert(0, hist_item)
                allotted_vehicle_map[trip_instance.tr_vehiclenumber] = hist_item
                allotted_vehicle_map_json = json.dumps(allotted_vehicle_map)

            # Check if current trip belongs to a replacement vehicle
            is_replacement_trip = False
            allotment_obj = Vehicle_allotmentInfo.objects.filter(
                va_enquirynumber=enquiry_num_id,
                va_vehiclenumber__vm_registrationnumber=trip_instance.tr_vehiclenumber
            ).first() or Vehicle_allotmentInfo.objects.filter(
                va_enquirynumber=enquiry_num_id,
                va_vehiclenumber_mkt=trip_instance.tr_vehiclenumber
            ).first()

            if allotment_obj and getattr(allotment_obj, 'va_replaced_allotment_id', None):
                is_replacement_trip = True

            context = {
                'first_name': first_name,
                'user_id': user_id,
                'user_role': user_role,
                'is_invoiced': is_invoiced,
                'trip_det_form': trip_det_form,
                'tripclosurefiles_form': tripclosurefiles_form,
                'enquiry_num_id': enquiry_num_id,
                'trip_list': trip_list,
                'status_list': status_list,
                'status_selected': status_selected,
                'consignment_selected': consignment_selected,
                'consignment_list': consignment_list,
                'tripdetail_list': TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_num_id),
                'checklist': checklist,
                'trip_approvallist': trip_approvallist,
                'trip_instance': trip_instance,
                'location_locked': False,
                'has_dock_out': has_dock_out,
                'has_consignment': has_consignment,
                'has_consignment_goods': has_consignment_goods,
                'has_vehicle_started': has_vehicle_started,
                'is_replacement_trip': is_replacement_trip,
                'allotted_vehicle_list': allotted_vehicle_list,
                'allotted_vehicle_map_json': allotted_vehicle_map_json,
            }

            # Auto-sync legacy single-file tc_pod_attachment into TripAttachmentInfo if not yet linked
            if trip_instance and trip_instance.tc_pod_attachment and trip_instance.tr_tripnumber:
                if not TripAttachmentInfo.objects.filter(ta_tripnumber=trip_instance.tr_tripnumber, ta_category='POD').exists():
                    try:
                        import os
                        filename = os.path.basename(trip_instance.tc_pod_attachment.name)
                        TripAttachmentInfo.objects.create(
                            ta_tripnumber=trip_instance.tr_tripnumber,
                            ta_file=trip_instance.tc_pod_attachment,
                            ta_filename=filename,
                            ta_category='POD'
                        )
                        if not trip_instance.tc_no_of_pods or trip_instance.tc_no_of_pods == 0:
                            trip_instance.tc_no_of_pods = 1
                            trip_instance.save(update_fields=['tc_no_of_pods'])
                    except Exception as e:
                        print(f"Error auto-syncing POD attachment: {e}")

            context['trip_attachments'] = TripAttachmentInfo.objects.filter(
                ta_tripnumber=trip_instance.tr_tripnumber).order_by('-ta_uploaded_at')
            context['is_trip_frozen_closed'] = is_replaced_closed

        brandix_enq = (trip_det_form.instance.tr_enquirynumber if tripdetail_id != 0 else None) or EnquirynoteInfo.objects.select_related('en_customername').filter(pk=enquiry_num_id).first()
        is_brandix = bool(
            brandix_enq and (
                brandix_enq.en_agent_name == 'Brandix'
                or brandix_enq.en_plant_code
                or (brandix_enq.en_customername and 'EXPO FREIGHT' in (brandix_enq.en_customername.cu_name or '').upper())
            )
        )
        context['is_brandix'] = is_brandix
        context['brandix_enq'] = brandix_enq

        return render(request, "asset_mgt_app/tripdetail_add.html", context)

    else:
        if tripdetail_id == 0:
            print("I am inside post add tripdetails")
            post_data = request.POST.copy()
            if not post_data.get('tr_high_value'):
                post_data['tr_high_value'] = '2'
            fk_fields = [
                'tr_enquirynumber', 'tr_consignmentnumber', 'tr_vehiclesource',
                'tr_vehicletype', 'tr_vehicletype_placed', 'tr_departedlocation',
                'tr_reportedlocation', 'tc_financestatus', 'tr_updated_by', 'tr_category'
            ]
            for fk in fk_fields:
                val = post_data.get(fk)
                if val is not None and val != '' and not str(val).isdigit():
                    if fk == 'tr_updated_by' and request.user.is_authenticated:
                        post_data['tr_updated_by'] = str(request.user.id)
                    else:
                        post_data.pop(fk, None)

            trip_det_form = TripdetailaddForm(post_data, request.FILES)
            vehicle_allotment_id = post_data.get('vehicle_allotment_id')
            tripclosurefiles_form = TripclosurefilesForm(post_data, request.FILES)
            enquiry_num = enquiry_num_id
            cosnignment_number = post_data.get('tr_consignmentnumber')
            vehicle_number = post_data.get('tr_vehiclenumber')
            status_list = Tripstatusinfo.objects.filter(id__in=[1, 2, 8, 10, 11])
            consignment_list = ConsignmentdetailInfo.objects.filter(co_enquirynumber=enquiry_num_id)
            trip_det_form.fields['tr_enquirynumber'].queryset = EnquirynoteInfo.objects.filter(id=enquiry_num_id)
            trip_det_form.fields['tr_consignmentnumber'].queryset = consignment_list

            # ✅ Prevent using same consignment again, UNLESS previous trip was closed for vehicle replacement
            if cosnignment_number:
                existing_c_trip = TripdetailInfo.objects.filter(
                    tr_consignmentnumber=cosnignment_number
                ).first()
                if existing_c_trip:
                    is_rep_closed = (
                        (existing_c_trip.tr_remarks and "Closed for replacement" in existing_c_trip.tr_remarks) or
                        (existing_c_trip.tc_financestatus and "Replaced" in existing_c_trip.tc_financestatus.status)
                    )
                    if not is_rep_closed:
                        messages.error(request, 'This consignment number is already used in another trip.')
                        return render(request, "asset_mgt_app/tripdetail_add.html", {
                            'first_name': first_name,
                            'user_id': user_id,
                            'trip_det_form': trip_det_form,
                            'tripclosurefiles_form': tripclosurefiles_form,
                            'enquiry_num_id': enquiry_num_id,
                            'status_list': status_list,
                            'consignment_list': consignment_list,
                            'tripdetail_list': TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_num_id),
                            'status_selected': request.POST.get('tc_financestatus') or 12,
                        })

            # o. Prevent multiple active business trips for the same vehicle (backend check)
            trip_category_id = post_data.get('tr_category')
            if str(trip_category_id) == '1' and vehicle_number:
                existing_business_trip = TripdetailInfo.objects.filter(
                    tr_enquirynumber=enquiry_num_id,
                    tr_vehiclenumber=vehicle_number,
                    tr_category_id=1
                ).exclude(tc_cancellation_check=True).exists()

                if existing_business_trip:
                    messages.error(request, 'This vehicle already has an active Business trip for this enquiry.')
                    return render(request, "asset_mgt_app/tripdetail_add.html", {
                        'first_name': first_name,
                        'user_id': user_id,
                        'trip_det_form': trip_det_form,
                        'tripclosurefiles_form': tripclosurefiles_form,
                        'enquiry_num_id': enquiry_num_id,
                        'status_list': status_list,
                        'consignment_list': consignment_list,
                        'tripdetail_list': TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_num_id),
                        'status_selected': request.POST.get('tc_financestatus') or 12,
                    })

            if vehicle_allotment_id:
                va = Vehicle_allotmentInfo.objects.get(pk=vehicle_allotment_id)

            if trip_det_form.is_valid():
                # ✅ FIX 1: Open trip check is now GLOBAL across ALL enquiries for this vehicle
                # Prevents users from creating a new trip for a vehicle that is already open in a different enquiry
                open_trip_global = TripdetailInfo.objects.filter(
                    tr_vehiclenumber=vehicle_number,
                    tc_financestatus_id=1  # Open / Started
                ).first()
                if open_trip_global:
                    messages.error(
                        request,
                        f'Vehicle {vehicle_number} already has an open trip '
                        f'(Trip No: {open_trip_global.tr_tripnumber}). '
                        f'Please close it before creating a new one.'
                    )
                    return redirect(request.META['HTTP_REFERER'])

                # ✅ NEW LOCATION MATCHING VALIDATION HERE
                # Skip for Market Vehicles (Source 3)
                v_source_id = request.POST.get('tr_vehiclesource')
                if vehicle_number and str(v_source_id) != "3":
                    last_trip_for_loc = TripdetailInfo.objects.filter(
                        tr_vehiclenumber=vehicle_number
                    ).exclude(tr_reportedlocation__isnull=True).order_by('-tr_created_at', '-id').first()

                    if last_trip_for_loc:
                        departed_loc_id = request.POST.get('tr_departedlocation')
                        last_loc_name = last_trip_for_loc.tr_reportedlocation.place_name if hasattr(
                            last_trip_for_loc.tr_reportedlocation, 'place_name') else str(
                            last_trip_for_loc.tr_reportedlocation)

                        # ✅ FIX 2: Block if departed location is EMPTY or does NOT match last reported location
                        if not departed_loc_id:
                            messages.error(
                                request,
                                f"Departed location is required. Vehicle's last destination was '{last_loc_name}'."
                            )
                            return redirect(request.META.get('HTTP_REFERER', 'tripdetail_list'))

                        is_replacement_continuation = False
                        if vehicle_allotment_id:
                            try:
                                va_check = Vehicle_allotmentInfo.objects.get(pk=vehicle_allotment_id)
                                if va_check.va_replaced_allotment:
                                    rep_p_id = va_check.va_replaced_allotment.va_replacement_place_id
                                    if rep_p_id and str(departed_loc_id) == str(rep_p_id):
                                        is_replacement_continuation = True
                            except Exception:
                                pass

                        if not is_replacement_continuation and str(departed_loc_id) != str(last_trip_for_loc.tr_reportedlocation.id):
                            messages.error(
                                request,
                                f"Warning: Vehicle's last destination was '{last_loc_name}'. Please create an 'Empty Trip' or 'Business Empty Trip' from '{last_loc_name}' first."
                            )
                            return redirect(request.META.get('HTTP_REFERER', 'tripdetail_list'))

                # Generate trip number with financial year (Branch specific)
                # Example format: 26-27_MAA_TN_0000001
                current_fy = get_financial_year()
                branch_id = get_session_branch_id(request)
                branch_code = get_branch_code(branch_id)
                prefix = f"{current_fy}_{branch_code}_TN_"
                trip_num_next = generate_next_number(TripdetailInfo, 'tr_tripnumber', prefix, 7)

                trip = trip_det_form.save(commit=False)
                trip.tr_tripnumber = trip_num_next

                # ✅ Synchronize KM fields for reports
                # tr_departedkm is the 'canonical' Starting KM used in reports.
                if trip.tr_reportedkm_pickup is not None:
                    trip.tr_departedkm = trip.tr_reportedkm_pickup
                elif trip.tr_departedkm is not None:
                    trip.tr_reportedkm_pickup = trip.tr_departedkm

                # tr_reportedkm is the 'canonical' Ending KM used in reports.
                if trip.tr_reportedkm is not None:
                    trip.tr_reportedkm_delivery = trip.tr_reportedkm
                elif trip.tr_reportedkm_delivery is not None:
                    trip.tr_reportedkm = trip.tr_reportedkm_delivery

                # KM Validation: Ensure closing KM >= opening KM
                closing_km = trip.tr_reportedkm or 0
                opening_km = trip.tr_reportedkm_pickup or 0
                if closing_km > 0 and closing_km < opening_km:
                    messages.error(request,
                                   f"Error: Closing KM ({closing_km}) cannot be less than Opening KM ({opening_km})")
                    return redirect(request.META.get('HTTP_REFERER', 'tripdetail_list'))

                # ✅ Robust Status Matching
                status_open = Tripstatusinfo.objects.filter(
                    Q(status__iexact='Open') | Q(status__iexact='Started')).first()
                status_closed = Tripstatusinfo.objects.filter(
                    Q(status__iexact='Closed') | Q(status__iexact='Trip Closed')).first()
                status_pending = Tripstatusinfo.objects.filter(status__iexact='Pending Approval').first()

                # Check if consignment goods exist
                has_goods = False
                if trip.tr_consignmentnumber_id:
                    has_goods = ConsignmentgoodsInfo.objects.filter(
                        cg_consignmentnumber=trip.tr_consignmentnumber_id).exists()

                # Manual capture of status from POST
                if is_trip_closed_for_replacement(trip):
                    trip.tc_financestatus_id = 2
                    trip.tr_operational_status_id = 2
                else:
                    manual_status_id = request.POST.get('tc_financestatus')
                    if manual_status_id:
                        status_id_val = int(manual_status_id)
                        if status_id_val == 8 and not has_goods:
                            status_id_val = 12  # Work In Progress
                        trip.tc_financestatus_id = status_id_val
                        trip.tr_operational_status_id = status_id_val  # Keep both fields in sync
                    else:
                        if trip.tr_category_id in [2, 3]:
                            if status_open:
                                trip.tc_financestatus_id = status_open.id
                                trip.tr_operational_status_id = status_open.id  # Keep both fields in sync
                        else:
                            target_status = 8 if has_goods else 12
                            trip.tc_financestatus_id = target_status
                            trip.tr_operational_status_id = target_status  # Keep both fields in sync

                if vehicle_allotment_id:
                    trip.tr_driver_master_id = va.va_driver_master_id

                pod_data = request.POST.get('pod_signature_data')
                if pod_data:
                    format, imgstr = pod_data.split(';base64,')
                    ext = format.split('/')[-1]
                    data = ContentFile(base64.b64decode(imgstr), name=f'pod_signature.{ext}')
                    trip.td_pod = data

                # Populate trip charges on creation from matched allotment / enquiry note rate
                if not trip.tc_tripcost or float(trip.tc_tripcost) == 0.0:
                    from .tripclosure_add_view import get_allotment_sale_rate
                    initial_rate = get_allotment_sale_rate(trip)
                    if initial_rate and initial_rate > 0:
                        trip.tc_tripcost = initial_rate

                trip.save()
                en_user = request.user if (request.user and request.user.is_authenticated) else None
                EnquirynoteInfo.objects.filter(id=trip.tr_enquirynumber_id).update(
                    en_updatedon=timezone.now(),
                    en_updated_by=en_user
                )

                # Removed auto-advance logic to strictly require trip approval

                # ✅ AUTOMATED EMAIL TRIGGERS
                def trigger_alert(alert_func, label):
                    try:
                        import json
                        request.session['ses_tripdetail_id'] = trip.id

                        # Fetch recipients
                        recipients = get_auto_recipients(trip)

                        if not recipients:
                            display_label = "starting trip" if label == "Loading Reported" else label
                            messages.warning(request,
                                             f"Customer email not configured: skipped sending '{label}' alert.")
                            return

                        response = alert_func(request)
                        rec_str = ", ".join(recipients)

                        # Inspect JsonResponse
                        try:
                            data = json.loads(response.content.decode('utf-8'))
                            if data.get('success'):
                                messages.info(request, f"Automated Alert Sent: {label} (To: {rec_str})")
                            else:
                                messages.warning(request, f"Alert skipped: {label} ({data.get('msg')})")
                        except:
                            messages.info(request, f"Automated Alert Sent: {label} (To: {rec_str})")
                    except Exception as e:
                        print(f"Alert trigger error ({label}): {e}")
                        messages.error(request, f"Alert Failed: {label} (Email Server Error)")
                        # Even if SMTP fails, mark flag as True so fields unlock
                        flag_map = {
                            "Loading Reported": "tr_loading_report_mail_sent",
                            "Trip Started": "tr_trip_started_mail_sent",
                            "Unloading Reported": "tr_unloading_report_mail_sent",
                            "Trip Closed": "tr_trip_closed_mail_sent",
                        }
                        flag_field = flag_map.get(label)
                        if flag_field and not getattr(trip, flag_field, True):
                            setattr(trip, flag_field, True)
                            trip.save(update_fields=[flag_field])

                is_open = status_open and trip.tc_financestatus_id == status_open.id
                is_closed = status_closed and trip.tc_financestatus_id == status_closed.id

                # ✅ Send email alerts ONLY for Business Trips (Category 1)
                is_business_trip = (trip.tr_category_id == 1) or (
                            trip.tr_category and trip.tr_category.category.strip().lower() == 'business')
                if is_business_trip:
                    # 1. Loading Reported
                    if trip.tr_departedlocation and trip.tr_departeddate_pickup and not trip.tr_loading_report_mail_sent:
                        trigger_alert(trip_send_loading_report_mail, "Loading Reported")

                    # 2. Trip Started (Triggers after Vehicle Started Date & Time is filled)
                    if is_open and trip.tr_departeddate and not trip.tr_trip_started_mail_sent:
                        trigger_alert(trip_send_trip_started_mail, "Trip Started")

                    # 3. Unloading Reported
                    if trip.tr_reportedlocation and trip.tr_reporteddate and not trip.tr_unloading_report_mail_sent:
                        trigger_alert(trip_send_unloading_report_mail, "Unloading Reported")

                    # 4. Trip Closed
                    if is_closed and not trip.tr_trip_closed_mail_sent:
                        trigger_alert(trip_send_trip_closed_mail, "Trip Closed")

                if request.POST.get('brandix_gate_present') == '1':
                    if 'tr_seal_number' in request.POST:
                        trip.tr_seal_number = request.POST.get('tr_seal_number', '').strip() or None
                    if 'tr_eseal_number' in request.POST:
                        trip.tr_eseal_number = request.POST.get('tr_eseal_number', '').strip() or None
                    if 'tr_dan_aod_no' in request.POST:
                        trip.tr_dan_aod_no = request.POST.get('tr_dan_aod_no', '').strip() or None
                    if 'tr_client_invoice_no' in request.POST:
                        trip.tr_client_invoice_no = request.POST.get('tr_client_invoice_no', '').strip() or None
                    inv_dt = request.POST.get('tr_client_invoice_date') or None
                    if inv_dt:
                        trip.tr_client_invoice_date = inv_dt
                    if 'tr_demurrage_reason' in request.POST:
                        trip.tr_demurrage_reason = request.POST.get('tr_demurrage_reason', '').strip() or None
                    trip.save()
                    if trip.tr_consignmentnumber:
                        cn_obj = trip.tr_consignmentnumber
                        cn_obj.co_seal_number = trip.tr_seal_number or cn_obj.co_seal_number
                        cn_obj.co_eseal_number = trip.tr_eseal_number or cn_obj.co_eseal_number
                        cn_obj.co_dan_aod_no = trip.tr_dan_aod_no or cn_obj.co_dan_aod_no
                        cn_obj.co_client_invoice_no = trip.tr_client_invoice_no or cn_obj.co_client_invoice_no
                        if trip.tr_client_invoice_date:
                            cn_obj.co_client_invoice_date = trip.tr_client_invoice_date
                        cn_obj.save()

                print("Main Form is Valid")
                last_id = TripdetailInfo.objects.latest('id').id
                last_id_files = Trip_closure_files_Info.objects.latest('id').id
                TripdetailInfo.objects.filter(id=last_id).update(tr_tripnumber=trip_num_next)
                Trip_closure_files_Info.objects.filter(id=last_id_files).update(tcf_tripnumber=trip_num_next)

                tripdetail_list = TripdetailInfo.objects.filter(
                    tr_enquirynumber=enquiry_num
                ).values_list('tr_tripnumber', flat=True)
                EnquirynoteInfo.objects.filter(
                    pk=enquiry_num
                ).update(en_tripdetails=list(tripdetail_list))
                messages.success(request, "Record Updated Successfully")

                return redirect('tripdetail_update', tripdetail_id=trip.id)

            else:
                print("Main Form is not Valid")
                for field, errors in trip_det_form.errors.items():
                    field_label = trip_det_form.fields[field].label if field in trip_det_form.fields else field
                    for error in errors:
                        print(f"Error in {field}: {error}")
                        messages.error(request, f"{field_label}: {error}")
                messages.error(request, 'Record Not Saved. Please Enter All Required Fields')
                status_list = Tripstatusinfo.objects.filter(id__in=[1, 2, 8, 10, 11])
                consignment_list = ConsignmentdetailInfo.objects.filter(co_enquirynumber=enquiry_num_id)
                trip_det_form.fields['tr_enquirynumber'].queryset = EnquirynoteInfo.objects.filter(id=enquiry_num_id)
                trip_det_form.fields['tr_consignmentnumber'].queryset = consignment_list
                return render(request, "asset_mgt_app/tripdetail_add.html", {
                    'first_name': first_name,
                    'user_id': user_id,
                    'trip_det_form': trip_det_form,
                    'tripclosurefiles_form': tripclosurefiles_form,
                    'enquiry_num_id': enquiry_num_id,
                    'status_list': status_list,
                    'consignment_list': consignment_list,
                    'tripdetail_list': TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_num_id),
                    'status_selected': request.POST.get('tc_financestatus') or 12,
                })

        else:
            print("I am inside post edit tripdetails")
            trip_num = TripdetailInfo.objects.get(pk=tripdetail_id).tr_tripnumber
            tripdetail = TripdetailInfo.objects.get(pk=tripdetail_id)

            post_data = request.POST.copy()
            fk_fields = [
                'tr_enquirynumber', 'tr_consignmentnumber', 'tr_vehiclesource',
                'tr_vehicletype', 'tr_vehicletype_placed', 'tr_departedlocation',
                'tr_reportedlocation', 'tc_financestatus', 'tr_updated_by', 'tr_category'
            ]
            for fk in fk_fields:
                val = post_data.get(fk)
                if val is not None and val != '' and not str(val).isdigit():
                    if fk == 'tr_updated_by' and request.user.is_authenticated:
                        post_data['tr_updated_by'] = str(request.user.id)
                    else:
                        post_data.pop(fk, None)

            trip_det_form = TripdetailaddForm(post_data, request.FILES, instance=tripdetail)
            tripclosure_files = Trip_closure_files_Info.objects.filter(tcf_tripnumber=trip_num).first()
            tripclosurefiles_form = TripclosurefilesForm(post_data, request.FILES, instance=tripclosure_files)
            enquiry_num = tripdetail.tr_enquirynumber.id

            # o. Prevent multiple active business trips for the same vehicle (backend check)
            trip_category_id = post_data.get('tr_category')
            vehicle_number = post_data.get('tr_vehiclenumber') or tripdetail.tr_vehiclenumber
            if str(trip_category_id) == '1' and vehicle_number:
                existing_business_trip = TripdetailInfo.objects.filter(
                    tr_enquirynumber=enquiry_num,
                    tr_vehiclenumber=vehicle_number,
                    tr_category_id=1
                ).exclude(pk=tripdetail.id).exclude(tc_cancellation_check=True).exists()

                if existing_business_trip:
                    messages.error(request, 'This vehicle already has an active Business trip for this enquiry.')
                    return redirect('tripdetail_update', tripdetail_id=tripdetail.id)

            if trip_det_form.is_valid():
                trip = trip_det_form.save(commit=False)

                # ✅ PROTECT already-saved fields from being wiped by disabled HTML inputs or fields absent from POST.
                # Disabled fields or fields not rendered on tripdetail_add.html (like settlement costs/checkboxes/ref no)
                # are not submitted in POST, so Django would overwrite the DB value with 0/blank/False.
                # We restore from the DB instance instead.
                protected_fields = [
                    'tr_reportedkm', 'tr_reporteddate', 'tr_unloading_time',
                    'tr_reporteddate_pickup', 'tr_reportedkm_delivery',
                    'tr_departeddate_delivery', 'tr_reportedkm_pickup',
                    'tr_departeddate', 'tr_departedkm',
                    'tr_loading_time', 'tr_dock_in_time', 'tr_dock_out_time',
                    'tr_customerref',
                    'tc_tripcost', 'tc_parkingcost', 'tc_tollcost', 'tc_loadingcost',
                    'tc_unloadingcost', 'tc_weighmentcost', 'tc_handlingcost',
                    'tc_handlingcost_reason', 'tc_haltingcost', 'tc_total_halting_cost',
                    'tc_supervisorcost', 'tc_rtocost', 'tc_betacost', 'tc_cancellation',
                    'tc_no_of_days_halting', 'tc_pod', 'tc_pod_attachment', 'tc_no_of_pods',
                    'tc_tripcost_check', 'tc_parkingcost_check', 'tc_tollcost_check',
                    'tc_loadingcost_check', 'tc_unloadingcost_check', 'tc_weighmentcost_check',
                    'tc_supervisorcost_check', 'tc_handlingcost_check', 'tc_haltingcost_check',
                    'tc_total_halting_cost_check', 'tc_rtocost_check', 'tc_betacost_check', 'tc_cancellation_check',
                    'tc_tripcost_vendor_check', 'tc_parkingcost_vendor_check', 'tc_tollcost_vendor_check',
                    'tc_loadingcost_vendor_check', 'tc_unloadingcost_vendor_check', 'tc_weighmentcost_vendor_check',
                    'tc_supervisorcost_vendor_check', 'tc_handlingcost_vendor_check', 'tc_haltingcost_vendor_check',
                    'tc_total_halting_cost_vendor_check', 'tc_rtocost_vendor_check', 'tc_betacost_vendor_check',
                    'tc_cancellation_vendor_check',
                ]
                for field in protected_fields:
                    if field not in post_data:
                        old_val = getattr(tripdetail, field, None)
                        if old_val is not None:
                            setattr(trip, field, old_val)
                    else:
                        new_val = getattr(trip, field, None)
                        old_val = getattr(tripdetail, field, None)
                        if (new_val is None or new_val == '') and (old_val is not None and old_val != ''):
                            setattr(trip, field, old_val)

                # ✅ Synchronize KM fields for reports
                # tr_departedkm is the 'canonical' Starting KM used in reports.
                if trip.tr_reportedkm_pickup is not None:
                    trip.tr_departedkm = trip.tr_reportedkm_pickup
                elif trip.tr_departedkm is not None:
                    trip.tr_reportedkm_pickup = trip.tr_departedkm

                # tr_reportedkm is the 'canonical' Ending KM used in reports.
                if trip.tr_reportedkm is not None:
                    trip.tr_reportedkm_delivery = trip.tr_reportedkm
                elif trip.tr_reportedkm_delivery is not None:
                    trip.tr_reportedkm = trip.tr_reportedkm_delivery

                # KM Validation: Ensure closing KM >= opening KM
                closing_km = trip.tr_reportedkm or 0
                opening_km = trip.tr_reportedkm_pickup or 0
                if closing_km > 0 and closing_km < opening_km:
                    messages.error(request,
                                   f"Error: Closing KM ({closing_km}) cannot be less than Opening KM ({opening_km})")
                    return redirect(request.META.get('HTTP_REFERER', 'tripdetail_list'))

                # ✅ Robust Status Matching Lookups
                status_open = Tripstatusinfo.objects.filter(
                    Q(status__iexact='Open') | Q(status__iexact='Started')).first()
                status_closed = Tripstatusinfo.objects.filter(
                    Q(status__iexact='Closed') | Q(status__iexact='Trip Closed')).first()

                # Manual capture since it's a raw select tag in HTML
                manual_status_id = request.POST.get('tc_financestatus')
                if manual_status_id:
                    manual_status_id = int(manual_status_id)

                    # Enforce Forward-Only Status Transition for Regular Users
                    current_status_id = tripdetail.tc_financestatus_id or tripdetail.tr_operational_status_id
                    allowed_statuses = get_allowed_next_statuses(current_status_id, is_admin=is_admin_user(request))
                    if allowed_statuses is not None and manual_status_id not in allowed_statuses:
                        curr_status_name = str(tripdetail.tc_financestatus) if tripdetail.tc_financestatus else str(
                            current_status_id)
                        target_status = Tripstatusinfo.objects.filter(id=manual_status_id).first()
                        target_status_name = str(target_status) if target_status else str(manual_status_id)
                        messages.error(request,
                                       f"Permission Denied: Non-admin users cannot revert trip status backward from '{curr_status_name}' to '{target_status_name}'.")
                        return redirect(request.META.get('HTTP_REFERER', 'tripdetail_list'))

                    trip.tr_operational_status_id = manual_status_id
                    # Prevent reverting advanced finance statuses back to Trip Closed (2)
                    if manual_status_id == 2 and trip.tc_financestatus_id in [4, 5, 6, 7, 9]:
                        pass  # keep the advanced status
                    else:
                        trip.tc_financestatus_id = manual_status_id

                # Auto-advance Business trips to Awaiting Trip Approval (8) when Dock-Out Time is saved
                is_business = (trip.tr_category_id == 1) or (
                            trip.tr_category and trip.tr_category.category.strip().lower() == 'business')
                if is_business and trip.tr_dock_out_time and trip.tc_financestatus_id in [12, None]:
                    trip.tc_financestatus_id = 8
                    trip.tr_operational_status_id = 8

                # Fallback: Sync operational status if missing or if manual_status_id was disabled in UI
                if not trip.tr_operational_status_id and trip.tc_financestatus_id:
                    trip.tr_operational_status_id = trip.tc_financestatus_id
                # Special case: Awaiting Trip Approval (8) should always be synced
                elif trip.tc_financestatus_id == 8 and trip.tr_operational_status_id != 8:
                    trip.tr_operational_status_id = 8

                pod_data = request.POST.get("pod_signature_data", None)
                if pod_data:
                    format, imgstr = pod_data.split(';base64,')
                    ext = format.split('/')[-1]
                    data = ContentFile(base64.b64decode(imgstr), name=f"{trip_num}_pod_signature.{ext}")
                    trip.td_pod = data

                trip.save()
                en_user = request.user if (request.user and request.user.is_authenticated) else None
                EnquirynoteInfo.objects.filter(id=trip.tr_enquirynumber_id).update(
                    en_updatedon=timezone.now(),
                    en_updated_by=en_user
                )
                if tripclosurefiles_form.is_valid():
                    tripclosurefiles_form.save()
                else:
                    for field, errors in tripclosurefiles_form.errors.items():
                        for error in errors:
                            messages.warning(request, f"Attachment not saved - {field}: {error}")

                # Save Multiple Attachments if provided
                pod_files = request.FILES.getlist('tc_pod_attachments') or request.FILES.getlist('tcf_pod')
                for f in pod_files:
                    TripAttachmentInfo.objects.create(
                        ta_tripnumber=trip.tr_tripnumber,
                        ta_file=f,
                        ta_filename=f.name,
                        ta_category='POD'
                    )

                try:
                    from .invoice_documents_view import sync_closure_files_to_invoice
                    sync_closure_files_to_invoice(request, trip, tripclosurefiles_form.instance)
                except Exception as e:
                    print(f"Error syncing closure files to invoice: {e}")

                # ✅ AUTOMATED EMAIL TRIGGERS
                def trigger_alert(alert_func, label):
                    try:
                        import json
                        request.session['ses_tripdetail_id'] = trip.id

                        # Fetch recipients
                        recipients = get_auto_recipients(trip)

                        if not recipients:
                            display_label = "starting trip" if label == "Loading Reported" else label
                            messages.warning(request,
                                             f"Customer email not configured: skipped sending '{label}' alert.")
                            return

                        response = alert_func(request)
                        rec_str = ", ".join(recipients)

                        # Inspect JsonResponse
                        try:
                            data = json.loads(response.content.decode('utf-8'))
                            if data.get('success'):
                                messages.info(request, f"Automated Alert Sent: {label} (To: {rec_str})")
                            else:
                                messages.warning(request, f"Alert skipped: {label} ({data.get('msg')})")
                        except:
                            messages.info(request, f"Automated Alert Sent: {label} (To: {rec_str})")
                    except Exception as e:
                        print(f"Alert trigger error ({label}): {e}")
                        messages.error(request, f"Alert Failed: {label} (Email Server Error)")
                        # Even if SMTP fails, mark flag as True so fields unlock
                        flag_map = {
                            "Loading Reported": "tr_loading_report_mail_sent",
                            "Trip Started": "tr_trip_started_mail_sent",
                            "Unloading Reported": "tr_unloading_report_mail_sent",
                            "Trip Closed": "tr_trip_closed_mail_sent",
                        }
                        flag_field = flag_map.get(label)
                        if flag_field and not getattr(trip, flag_field, True):
                            setattr(trip, flag_field, True)
                            trip.save(update_fields=[flag_field])

                # Boolean checks for status
                # Fallback to IDs 1/2 if name lookup fails, but prioritize names
                is_open = (status_open and trip.tc_financestatus_id == status_open.id) or (
                        not status_open and trip.tc_financestatus_id == 1)
                is_closed = ((status_closed and trip.tc_financestatus_id == status_closed.id) or (
                        not status_closed and trip.tc_financestatus_id == 2)) and bool(
                    trip.tr_reporteddate or trip.tr_reportedlocation)

                # ✅ Send email alerts ONLY for Business Trips (Category 1)
                is_business_trip = (trip.tr_category_id == 1) or (
                            trip.tr_category and trip.tr_category.category.strip().lower() == 'business')
                if is_business_trip:
                    # 1. Loading Reported
                    if trip.tr_departedlocation and trip.tr_departeddate_pickup and not trip.tr_loading_report_mail_sent:
                        trigger_alert(trip_send_loading_report_mail, "Loading Reported")

                    # 2. Trip Started (Triggers after Vehicle Started Date & Time is filled)
                    if is_open and trip.tr_departeddate and not trip.tr_trip_started_mail_sent:
                        trigger_alert(trip_send_trip_started_mail, "Trip Started")

                    # 3. Unloading Reported
                    if trip.tr_reportedlocation and trip.tr_reporteddate and not trip.tr_unloading_report_mail_sent:
                        trigger_alert(trip_send_unloading_report_mail, "Unloading Reported")

                    # 4. Trip Closed - requires both status 2 AND actual unloading details
                    if is_closed and not trip.tr_trip_closed_mail_sent:
                        trigger_alert(trip_send_trip_closed_mail, "Trip Closed")

                if request.POST.get('brandix_gate_present') == '1':
                    if 'tr_seal_number' in request.POST:
                        trip.tr_seal_number = request.POST.get('tr_seal_number', '').strip() or None
                    if 'tr_eseal_number' in request.POST:
                        trip.tr_eseal_number = request.POST.get('tr_eseal_number', '').strip() or None
                    if 'tr_dan_aod_no' in request.POST:
                        trip.tr_dan_aod_no = request.POST.get('tr_dan_aod_no', '').strip() or None
                    if 'tr_client_invoice_no' in request.POST:
                        trip.tr_client_invoice_no = request.POST.get('tr_client_invoice_no', '').strip() or None
                    inv_dt = request.POST.get('tr_client_invoice_date') or None
                    if inv_dt:
                        trip.tr_client_invoice_date = inv_dt
                    if 'tr_demurrage_reason' in request.POST:
                        trip.tr_demurrage_reason = request.POST.get('tr_demurrage_reason', '').strip() or None
                    trip.save()
                    if trip.tr_consignmentnumber:
                        cn_obj = trip.tr_consignmentnumber
                        cn_obj.co_seal_number = trip.tr_seal_number or cn_obj.co_seal_number
                        cn_obj.co_eseal_number = trip.tr_eseal_number or cn_obj.co_eseal_number
                        cn_obj.co_dan_aod_no = trip.tr_dan_aod_no or cn_obj.co_dan_aod_no
                        cn_obj.co_client_invoice_no = trip.tr_client_invoice_no or cn_obj.co_client_invoice_no
                        if trip.tr_client_invoice_date:
                            cn_obj.co_client_invoice_date = trip.tr_client_invoice_date
                        cn_obj.save()

                print("Main Form is Valid")
                tripdetail_list = TripdetailInfo.objects.filter(
                    tr_enquirynumber=enquiry_num
                ).values_list('tr_tripnumber', flat=True)
                EnquirynoteInfo.objects.filter(pk=enquiry_num).update(en_tripdetails=list(tripdetail_list))
                messages.success(request, 'Record Updated Successfully')

                return redirect('tripdetail_update', tripdetail_id=tripdetail_id)


            else:
                for field, errors in trip_det_form.errors.items():
                    for error in errors:
                        print(f"Error in {field}: {error}")
                        messages.error(request, f"Error in {field}: {error}")
                print("Trip Details Main Form is not Valid")
                messages.error(request, 'Record Not Saved. Please Enter All Required Fields')

    return redirect('tripdetail_insert')


# List tripdetail
@login_required(login_url='login_page')
def tripdetail_list(request):
    first_name = request.session.get('first_name')
    branch = request.GET.get('branch', '').strip()
    selected_status_id = request.GET.get('trip_status', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    status_list = Tripstatusinfo.objects.filter(id__in=[1, 2, 8])

    context = {
        'first_name': first_name,
        'branch': branch,
        'status_list': status_list,
        'selected_status': int(selected_status_id) if selected_status_id else None,
        'date_from': date_from,
        'date_to': date_to,
    }

    return render(request, "asset_mgt_app/tripdetail_list.html", context)


@login_required(login_url='login_page')
def tripdetail_list_ajax(request):
    """Server-side DataTables AJAX endpoint for Trip Detail List."""
    from django.db.models import Q

    draw = int(request.GET.get('draw', 1))
    start = int(request.GET.get('start', 0))
    length = int(request.GET.get('length', 50))
    search_value = request.GET.get('search[value]', '').strip()

    # Filters from query params
    branch = request.GET.get('branch', '').strip()
    selected_status_id = request.GET.get('trip_status', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    qs = TripdetailInfo.objects.select_related(
        'tr_enquirynumber', 'tr_consignmentnumber',
        'tr_departedlocation', 'tr_reportedlocation',
        'tc_financestatus'
    ).all()

    # Branch filter
    if branch == 'MAA':
        qs = qs.filter(tr_consignmentnumber__co_consignmentnumber__icontains='MAA')
    elif branch == 'BLR':
        qs = qs.filter(tr_consignmentnumber__co_consignmentnumber__icontains='BLR')

    # Status filter
    if selected_status_id:
        qs = qs.filter(tc_financestatus_id=selected_status_id)

    # Date filters
    if date_from:
        qs = qs.filter(tr_created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(tr_created_at__date__lte=date_to)

    records_total = qs.count()

    # Global search
    if search_value:
        qs = qs.filter(
            Q(tr_tripnumber__icontains=search_value) |
            Q(tr_vehiclenumber__icontains=search_value) |
            Q(tr_enquirynumber__en_enquirynumber__icontains=search_value) |
            Q(tr_consignmentnumber__co_consignmentnumber__icontains=search_value) |
            Q(tr_departedlocation__place_name__icontains=search_value) |
            Q(tr_reportedlocation__place_name__icontains=search_value) |
            Q(tc_financestatus__status__icontains=search_value) |
            Q(tr_updated_by__first_name__icontains=search_value) |
            Q(tr_updated_by__username__icontains=search_value)
        )

    records_filtered = qs.count()

    # Ordering
    order_col = int(request.GET.get('order[0][column]', 0))
    order_dir = request.GET.get('order[0][dir]', 'desc')
    col_map = {
        0: 'tr_created_at',
        1: 'tr_enquirynumber__en_enquirynumber',
        2: 'tr_consignmentnumber__co_consignmentnumber',
        3: 'tr_tripnumber',
        4: 'tr_vehiclenumber',
        5: 'tr_departedlocation__place_name',
        6: 'tr_departedkm',
        7: 'tr_departeddate',
        8: 'tr_reportedlocation__place_name',
        9: 'tr_reportedkm',
        10: 'tr_reporteddate',
        11: 'id',  # Placeholder for Track
        12: 'tc_financestatus__status',
        13: 'tr_updated_by__first_name',
        14: 'tr_updated_at',
    }
    order_field = col_map.get(order_col, 'tr_created_at')
    if order_dir == 'desc':
        order_field = '-' + order_field
    qs = qs.order_by(order_field)

    # Slice for pagination
    if length != -1:
        qs = qs[start:start + length]
    else:
        qs = qs[start:]

    data = []
    for t in qs:
        # Format Dates (remove seconds and +00:00)
        departed_dt = timezone.localtime(t.tr_departeddate).strftime('%Y-%m-%d %H:%M') if t.tr_departeddate else ''
        reported_dt = timezone.localtime(t.tr_reporteddate).strftime('%Y-%m-%d %H:%M') if t.tr_reporteddate else ''
        updated_at = timezone.localtime(t.tr_updated_at).strftime('%Y-%m-%d %H:%M') if t.tr_updated_at else ''

        data.append([
            timezone.localtime(t.tr_created_at).strftime('%Y-%m-%d') if t.tr_created_at else '',
            str(t.tr_enquirynumber) if t.tr_enquirynumber else '',
            str(t.tr_consignmentnumber) if t.tr_consignmentnumber else '',
            t.tr_tripnumber or '',
            t.tr_vehiclenumber or '',
            str(t.tr_departedlocation) if t.tr_departedlocation else '',
            str(t.tr_reportedkm_pickup if t.tr_reportedkm_pickup is not None else (
                t.tr_departedkm if t.tr_departedkm is not None else '0')),
            departed_dt,
            str(t.tr_reportedlocation) if t.tr_reportedlocation else '',
            str(t.tr_reportedkm if t.tr_reportedkm is not None else (
                t.tr_reportedkm_delivery if t.tr_reportedkm_delivery is not None else '0')),
            reported_dt,
            t.tr_track_link or '',
            str(t.tc_financestatus) if t.tc_financestatus else '',
            str(t.tr_updated_by) if t.tr_updated_by else '',
            updated_at,
            t.id,  # for edit URL (index 15)
            t.id,  # for delete URL (index 16)
        ])

    return JsonResponse({
        'draw': draw,
        'recordsTotal': records_total,
        'recordsFiltered': records_filtered,
        'data': data,
    })


# Delete tripdetail
@login_required(login_url='login_page')
def tripdetail_delete(request, tripdetail_id):
    tripdetail = TripdetailInfo.objects.get(pk=tripdetail_id)
    enquiry_num = tripdetail.tr_enquirynumber
    trip_num = tripdetail.tr_tripnumber

    reason = request.POST.get('deletion_reason', 'No reason provided')
    identifier = trip_num

    DeletionLog.objects.create(
        dl_model_name='TripdetailInfo',
        dl_record_id=tripdetail_id,
        dl_record_identifier=identifier,
        dl_deleted_by=request.user,
        dl_reason=reason
    )

    tripdetail.delete()
    try:
        tripdetail_list = TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_num).values_list('tr_tripnumber',
                                                                                                  flat=True)
        EnquirynoteInfo.objects.filter(en_enquirynumber=enquiry_num).update(en_tripdetails=list(tripdetail_list))
    except ObjectDoesNotExist:
        tripdetail_list = []
        EnquirynoteInfo.objects.filter(en_enquirynumber=enquiry_num).update(en_tripdetails=list(tripdetail_list))
    trip_closure_files = Trip_closure_files_Info.objects.filter(tcf_tripnumber=trip_num)
    for trip_file in trip_closure_files:
        trip_file.delete()
    return redirect(request.META.get('HTTP_REFERER', '/SMS/tripdetail_list'))


@login_required(login_url='login_page')
def load_vehicle_details(request):
    enquiry_number = request.GET.get('enquiry_number')
    consignment_number = request.GET.get('consignment_number')
    count = 0
    trip_number = list(
        TripdetailInfo.objects.filter(tr_enquirynumber=enquiry_number, tr_consignmentnumber=consignment_number,
                                      tc_financestatus=1).values_list('tr_tripnumber', flat=True))
    if len(trip_number) > 0:
        count = count + 1
    if count < 1:
        vehicle_type_requested = list(Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number,
                                                                           va_consignmentnumber=consignment_number).values_list(
            'va_vehicletype', flat=True))
        vehicle_type_placed = list(Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number,
                                                                        va_consignmentnumber=consignment_number).values_list(
            'va_vehicletype_placed', flat=True))
        vehicletype_source = list(Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number,
                                                                       va_consignmentnumber=consignment_number).values_list(
            'va_vehiclesource', flat=True))
        vehicletype_number = list(Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number,
                                                                       va_consignmentnumber=consignment_number).values_list(
            'va_vehiclenumber', flat=True))
        driver_name = list(Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number,
                                                                va_consignmentnumber=consignment_number).values_list(
            'va_drivername', flat=True))
        driver_number = list(Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number,
                                                                  va_consignmentnumber=consignment_number).values_list(
            'va_driver_lic', flat=True))
        driver_license = list(Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number,
                                                                   va_consignmentnumber=consignment_number).values_list(
            'va_drivernumber', flat=True))
        count_val = count
        data = {
            'vehicle_type_requested': vehicle_type_requested,
            'vehicle_type_placed': vehicle_type_placed,
            'vehicletype_source': vehicletype_source,
            'vehicletype_number': vehicletype_number,
            'driver_name': driver_name,
            'driver_number': driver_number,
            'driver_license': driver_license,
            'count_val': count_val,
        }
    else:
        count_val = count
        data = {
            'count_val': count_val,
        }
    return HttpResponse(json.dumps(data))


@login_required(login_url='login_page')
def trip_email(request):
    if request.method != "POST":
        return JsonResponse({"success": False, "msg": "Invalid request method"})

    recipient = request.POST.get('recipient')
    message_from_user = request.POST.get('message', '')
    alert_type = request.POST.get('alert_type', '')
    tripdetail_id = request.session.get('ses_tripdetail_id')

    # Save manual recipient to session
    request.session["trip_manual_recipient"] = recipient

    if not tripdetail_id:
        return JsonResponse({"success": False, "msg": "Trip detail ID is missing."})

    trip = TripdetailInfo.objects.get(pk=tripdetail_id)

    # ---- Helper function: parse and format date ----
    def parse_dt(value):
        if not value:
            return None
        try:
            if isinstance(value, datetime):
                return value
            return make_aware(datetime.strptime(str(value).split('+')[0].strip(), "%Y-%m-%d %H:%M:%S"))
        except Exception:
            return None

    try:
        enquiry = EnquirynoteInfo.objects.select_related('en_customername', 'en_customerdepartment').get(
            en_enquirynumber=trip.tr_enquirynumber)
    except EnquirynoteInfo.DoesNotExist:
        enquiry = None

    customer_name = enquiry.en_customername.cu_name if enquiry and enquiry.en_customername else "N/A"

    # Common Data Points
    from_location = trip.tr_departedlocation.place_name if trip.tr_departedlocation else "N/A"
    reported_dt = format_email_date(trip.tr_departeddate_pickup)
    consignment = trip.tr_consignmentnumber.co_consignmentnumber if trip.tr_consignmentnumber else "N/A"
    val = str(trip.tr_consignmentnumber.co_smart_lock_number).strip() if (trip.tr_consignmentnumber and trip.tr_consignmentnumber.co_smart_lock_number) else ""
    smart_lock_no = "" if val.lower() in ("", "none", "null") else val
    smart_lock_row = f'<tr><td style="padding: 8px; border: 1px solid #ddd;"><b>SMART LOCK NO.</b></td><td style="padding: 8px; border: 1px solid #ddd;">{smart_lock_no}</td></tr>' if smart_lock_no else ""
    started_dt = format_email_date(trip.tr_departeddate)
    to_location = trip.tr_reportedlocation.place_name if trip.tr_reportedlocation else "N/A"
    unloading_reported_dt = format_email_date(trip.tr_reporteddate)
    unloading_started_dt = format_email_date(trip.tr_reporteddate_pickup or trip.tr_reporteddate)

    # New Fields Requested
    vehicle_number = trip.tr_vehiclenumber or "N/A"
    driver_name = trip.tr_drivername or "N/A"
    driver_number = trip.tr_drivernumber or "N/A"

    subject = f"{alert_type if alert_type else 'Trip Update'} - {trip.tr_tripnumber}"
    recipient_list = [email.strip() for email in recipient.split(',') if email.strip()]

    email_content = ""

    # Mail 1: Loading Reported
    if "Loading Reported" in alert_type:
        email_content = f"""
        <table style="border-collapse: collapse; width: 100%; border: 1px solid #ddd; font-family: Arial, sans-serif;">
            <thead>
                <tr style="background-color: #007bff; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Loading Reported Details</th>
                </tr>
            </thead>
            <tbody>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>vehicle number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>driver name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>mobile number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>From Location</b></td><td style="padding: 8px; border: 1px solid #ddd;">{from_location}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Reported Date & Time</b></td><td style="padding: 8px; border: 1px solid #ddd;">{reported_dt}</td></tr>
            </tbody>
        </table>
        """

    # Mail 2: Trip Started
    elif "Trip Started" in alert_type:
        email_content = f"""
        <table style="border-collapse: collapse; width: 100%; border: 1px solid #ddd; font-family: Arial, sans-serif;">
            <thead>
                <tr style="background-color: #007bff; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Trip Started Details</th>
                </tr>
            </thead>
            <tbody>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>vehicle number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>driver name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>mobile number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>From Location</b></td><td style="padding: 8px; border: 1px solid #ddd;">{from_location}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Reported Date & Time</b></td><td style="padding: 8px; border: 1px solid #ddd;">{reported_dt}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Consignment Number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{consignment}</td></tr>
                {smart_lock_row}
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Started Date & Time</b></td><td style="padding: 8px; border: 1px solid #ddd;">{started_dt}</td></tr>
            </tbody>
        </table>
        """

    # Mail 3: Unloading Reported
    elif "Unloading Reported" in alert_type:
        email_content = f"""
         <table style="border-collapse: collapse; width: 100%; border: 1px solid #ddd; font-family: Arial, sans-serif;">
            <thead>
                <tr style="background-color: #007bff; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Unloading Reported Details</th>
                </tr>
            </thead>
            <tbody>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>vehicle number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>driver name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>mobile number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>From Location</b></td><td style="padding: 8px; border: 1px solid #ddd;">{from_location}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Reported Date (Loading)</b></td><td style="padding: 8px; border: 1px solid #ddd;">{reported_dt}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Consignment #</b></td><td style="padding: 8px; border: 1px solid #ddd;">{consignment}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Started Date</b></td><td style="padding: 8px; border: 1px solid #ddd;">{started_dt}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>To Location</b></td><td style="padding: 8px; border: 1px solid #ddd;">{to_location}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Reported Date (Unloading)</b></td><td style="padding: 8px; border: 1px solid #ddd;">{unloading_reported_dt}</td></tr>
            </tbody>
        </table>
        """

    # Mail 4: Trip Closed
    elif "Trip Closed" in alert_type:
        email_content = f"""
        <table style="border-collapse: collapse; width: 100%; border: 1px solid #ddd; font-family: Arial, sans-serif;">
            <thead>
                <tr style="background-color: #007bff; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Trip Closed Details</th>
                </tr>
            </thead>
            <tbody>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Trip Number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{trip.tr_tripnumber}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>vehicle number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>driver name</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_name}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>mobile number</b></td><td style="padding: 8px; border: 1px solid #ddd;">{driver_number}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Reported Date (Loading)</b></td><td style="padding: 8px; border: 1px solid #ddd;">{reported_dt}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Consignment #</b></td><td style="padding: 8px; border: 1px solid #ddd;">{consignment}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Started Date</b></td><td style="padding: 8px; border: 1px solid #ddd;">{started_dt}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>To Location</b></td><td style="padding: 8px; border: 1px solid #ddd;">{to_location}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Closed Date & Time</b></td><td style="padding: 8px; border: 1px solid #ddd;">{unloading_started_dt}</td></tr>
                <tr><td style="padding: 8px; border: 1px solid #ddd;"><b>Status</b></td><td style="padding: 8px; border: 1px solid #ddd;">Trip Closed</td></tr>
            </tbody>
        </table>
        """

    # Fallback / Default Format
    else:
        email_content = f"""
        <p>Please find below the trip details.</p>
        <p><b>Customer:</b> {customer_name}</p>
        <p><b>Vehicle Number:</b> {vehicle_number}</p>
        <p><b>Driver Name:</b> {driver_name}</p>
        <p><b>Driver Mobile Number:</b> {driver_number}</p>
        <p><b>Trip:</b> {trip.tr_tripnumber}</p>
        """

    full_email_body = f"""
    <html>
    <body>
        <p>Dear Customer,</p>
        <p>Status Update: {alert_type if alert_type else 'General Update'}.</p>
        {email_content}
        <br>
        {"<p><b>Message:</b> " + message_from_user + "</p>" if message_from_user else ""}
        <p>Regards,<br>BVM Warehouse Team</p>
    </body>
    </html>
    """

    # ---- Handle Flags ----
    if "Loading Reported" in alert_type:
        trip.tr_loading_report_mail_sent = True
        trip.save(update_fields=["tr_loading_report_mail_sent"])
    elif "Trip Started" in alert_type:
        trip.tr_trip_started_mail_sent = True
        trip.save(update_fields=["tr_trip_started_mail_sent"])
    elif "Unloading Reported" in alert_type:
        trip.tr_unloading_report_mail_sent = True
        trip.save(update_fields=["tr_unloading_report_mail_sent"])
    elif "Trip Closed" in alert_type:
        trip.tr_trip_closed_mail_sent = True
        trip.save(update_fields=["tr_trip_closed_mail_sent"])

    # ---- Attachment Handling ----
    attachment_path = trip.tc_pod_attachment.path if trip.tc_pod_attachment else None
    attachment_file = open(attachment_path, 'rb') if attachment_path else None
    file_name = trip.tc_pod_attachment.name.split("/")[-1] if trip.tc_pod_attachment else None

    # ---- Send Email ----
    try:
        send_department_email(
            department='itadmin',
            subject=subject,
            message=full_email_body,
            recipient_list=recipient_list,
            attachment=attachment_file,
            attachment_type="application/octet-stream" if attachment_file else None,
            file_name=file_name,
            email_type=1
        )
        return JsonResponse({"success": True, "msg": "Email sent successfully."})
    except Exception as e:
        return JsonResponse({"success": False, "msg": f"Error sending email: {str(e)}"})


@login_required(login_url='login_page')
def load_truck_details(request):
    consignment_number = request.GET.get("consignment_number")
    enquiry_number = request.GET.get("enquiry_number")
    filtered_records = Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquiry_number)

    try:
        # Fetch truck number from ConsignmentdetailInfo
        consignment_obj = ConsignmentdetailInfo.objects.get(pk=consignment_number)
        truck_number = consignment_obj.co_vehicelnumber.strip() if consignment_obj.co_vehicelnumber else ""

        # Fetch vehicle details from Vehicle_allotmentInfo (search in both fields)
        vehicle_info = filtered_records.filter(
            Q(va_vehiclenumber__vm_registrationnumber=truck_number) | Q(va_vehiclenumber_mkt=truck_number)
        ).last()  # Fix: Get LATEST matching record (for replacements)

        if vehicle_info:
            data = {
                "truck_number": truck_number,
                "va_drivername": vehicle_info.va_drivername,
                "va_drivernumber": vehicle_info.va_drivernumber,
                "va_vehiclesource": vehicle_info.va_vehiclesource.id if vehicle_info.va_vehiclesource else None,
                "va_vehicletype_placed": vehicle_info.va_vehicletype_placed.id if vehicle_info.va_vehicletype_placed else None,
                "va_vehicletype": vehicle_info.va_vehicletype.id if vehicle_info.va_vehicletype else None,
                "va_driver_lic": vehicle_info.va_driver_lic,
                "va_sale": vehicle_info.va_sale,
            }
        else:
            data = {"error": "No vehicle allotment details found for vehicle: " + truck_number}

    except ObjectDoesNotExist:
        data = {"error": "Consignment number not found"}

    return JsonResponse(data)


def fleet_management_view(request):
    vehicles = VehiclemasterInfo.objects.all().select_related('vm_vehicletype', 'vm_vehiclemanufacturer',
                                                              'vm_vehiclemodel', 'vm_ownership')
    vehicle_status_list = []

    COMPLETED_STATUS_IDS = [2, 3, 4, 5, 6, 7, 9, 10]  # Settled, Closed, Cancelled, etc.

    total_count = 0
    in_trip_count = 0
    available_count = 0

    for vehicle in vehicles:
        reg_num = vehicle.vm_registrationnumber

        trip = TripdetailInfo.objects.filter(
            tr_vehiclenumber=reg_num
        ).select_related(
            'tr_enquirynumber__en_customername',
            'tr_departedlocation',
            'tr_reportedlocation',
            'tr_vehicletype_placed',
            'tr_vehicletype',
            'tr_vehiclesource',
            'tc_financestatus'
        ).order_by('-tr_created_at', '-id').first()

        master_vtype = vehicle.vm_vehicletype.vt_vehicletype if vehicle.vm_vehicletype else ''
        master_vsrc = vehicle.vm_ownership.ow_ownership if vehicle.vm_ownership else ''

        if trip:
            enquiry = trip.tr_enquirynumber
            customer = enquiry.en_customername if enquiry else None

            from_loc = getattr(trip, 'tr_departedlocation', None)
            to_loc = getattr(trip, 'tr_reportedlocation', None)
            v_placed = getattr(trip, 'tr_vehicletype_placed', None)
            v_req = getattr(trip, 'tr_vehicletype', None)
            v_src = getattr(trip, 'tr_vehiclesource', None)
            fin_status = getattr(trip, 'tc_financestatus', None)

            status_id = fin_status.id if fin_status else None
            is_active_trip = status_id not in COMPLETED_STATUS_IDS if status_id else False

            if is_active_trip:
                operational_status = 'In Trip'
                in_trip_count += 1
            else:
                operational_status = 'Available'
                available_count += 1

            consignment_obj = getattr(trip, 'tr_consignmentnumber', None)

            status = {
                'registration_number': reg_num,
                'customer_name': customer.cu_name if customer else '',
                'driver_name': trip.tr_drivername or '',
                'from_location': from_loc.place_name if from_loc else '',
                'to_location': to_loc.place_name if to_loc else '',
                'vehicle_type': v_placed.vt_vehicletype if v_placed else (
                    v_req.vt_vehicletype if v_req else master_vtype),
                'vehicle_source': v_src.ow_ownership if v_src else master_vsrc,
                'departed_date': trip.tr_departeddate,
                'reported_date': trip.tr_reporteddate,
                'trip_status': fin_status.status if fin_status else 'Unknown',
                'trip_number': trip.tr_tripnumber or '',
                'consignment_number': consignment_obj.co_consignmentnumber if consignment_obj else '',
                'status': operational_status
            }
        else:
            available_count += 1
            status = {
                'registration_number': reg_num,
                'customer_name': '',
                'driver_name': '',
                'from_location': '',
                'to_location': '',
                'trip_status': 'No Trip Data',
                'trip_number': '',
                'consignment_number': '',
                'vehicle_type': master_vtype,
                'vehicle_source': master_vsrc,
                'departed_date': '',
                'reported_date': '',
                'status': 'Available'
            }

        total_count += 1
        vehicle_status_list.append(status)

    context = {
        'vehicle_status_list': vehicle_status_list,
        'total_count': total_count,
        'in_trip_count': in_trip_count,
        'available_count': available_count,
    }

    return render(request, "asset_mgt_app/fleet_management.html", context)


@login_required(login_url='login_page')
def get_sim_tracking_data(request):
    trip_details = TripdetailInfo.objects.filter(tr_vehiclesource=3, tc_financestatus=1).values(
        'tr_vehiclenumber', 'tr_drivername', 'tr_drivernumber', 'tr_track_link', 'tc_financestatus'
    )

    sim_data = []
    for trip in trip_details:
        sim_data.append({
            'sim_number': trip['tr_drivernumber'] or 'NA',
            'imei': trip['tr_vehiclenumber'],
            'status': trip['tc_financestatus'],
            'track_url': trip['tr_track_link'],
            'driver_name': trip['tr_drivername'] or 'NA'
        })

    return JsonResponse(sim_data, safe=False)


@login_required(login_url='login_page')
def get_customer_ref(request):
    consignment_id = request.GET.get('consignment_id')
    try:
        consignment = ConsignmentdetailInfo.objects.get(id=consignment_id)
        data = {'customer_ref': consignment.co_cusrefnum}
    except ConsignmentdetailInfo.DoesNotExist:
        data = {'customer_ref': ''}
    return JsonResponse(data)


@login_required(login_url='login_page')
def get_last_reported_km(request):
    vehicle = request.GET.get("vehicle")
    enquiry_id = request.GET.get("enquiry_id")

    # Check if vehicle is Market vehicle
    if vehicle:
        v_obj = VehiclemasterInfo.objects.filter(vm_registrationnumber=vehicle).first()
        if not v_obj:
            # If vehicle registration is not found in master, check allotment for Market vehicle (vehiclesource_id == 3)
            va_obj = Vehicle_allotmentInfo.objects.filter(
                Q(va_vehiclenumber_mkt=vehicle) | Q(va_vehiclesource_id=3)
            ).filter(va_vehiclenumber_mkt=vehicle).first()
            if va_obj or not v_obj:
                # Market vehicle -> do not auto-populate
                return JsonResponse({
                    "reported_km": None,
                    "reported_date": None
                })
        elif v_obj and getattr(v_obj, 'vm_ownership_id', None) == 3:
            return JsonResponse({
                "reported_km": None,
                "reported_date": None
            })

    last_trip = None
    last_trip_loc = None
    if vehicle:
        last_trip = (
            TripdetailInfo.objects
            .filter(tr_vehiclenumber=vehicle)
            .filter(Q(tr_reportedkm__isnull=False) | Q(tr_reportedkm_delivery__isnull=False))
            .order_by('-id')
            .first()
        )
        last_trip_loc = (
            TripdetailInfo.objects
            .filter(tr_vehiclenumber=vehicle)
            .exclude(tr_reportedlocation__isnull=True)
            .order_by('-tr_created_at', '-id')
            .first()
        )

    reported_dt_str = None
    if last_trip and last_trip.tr_reporteddate:
        local_dt = timezone.localtime(last_trip.tr_reporteddate)
        reported_dt_str = local_dt.strftime('%Y-%m-%dT%H:%M')

    latest_km = (last_trip.tr_reportedkm or last_trip.tr_reportedkm_delivery) if last_trip else None

    last_loc_id = None
    last_loc_name = None
    if last_trip_loc and last_trip_loc.tr_reportedlocation:
        last_loc_id = last_trip_loc.tr_reportedlocation_id
        last_loc_name = str(last_trip_loc.tr_reportedlocation)

    # If vehicle has a replacement breakdown place recorded, prioritize it if no post-replacement trip exists
    if not last_loc_id:
        va_rec = Vehicle_allotmentInfo.objects.filter(
            Q(va_vehiclenumber__vm_registrationnumber=vehicle) | Q(va_vehiclenumber_mkt=vehicle)
        ).order_by('-id').first()
        if va_rec and getattr(va_rec, 'va_replaced_allotment_id', None) and va_rec.va_replaced_allotment:
            if va_rec.va_replaced_allotment.va_replacement_place:
                last_loc_id = va_rec.va_replaced_allotment.va_replacement_place_id
                last_loc_name = str(va_rec.va_replaced_allotment.va_replacement_place)

    return JsonResponse({
        "reported_km": latest_km,
        "reported_date": reported_dt_str,
        "last_location_id": last_loc_id,
        "last_location_name": last_loc_name,
    })


def get_auto_recipients(trip):
    """
    Automatically fetches recipients from Emailmaster.
    Prioritizes Email Type 2 or 'For alert'.
    """
    try:
        # Refresh trip to ensure relationships are up to date
        trip.refresh_from_db()
        enquiry = EnquirynoteInfo.objects.select_related('en_customername', 'en_customerdepartment').get(
            id=trip.tr_enquirynumber_id)

        customer = enquiry.en_customername
        department = enquiry.en_customerdepartment

        # 1. Filtered Search: Type 2 (Alerts) or 'For alert' by name
        type_obj = Email_type.objects.filter(Q(id=2) | Q(email_type__iexact='For alert')).first()
        tid = type_obj.id if type_obj else 2

        email_qs = Emailmaster.objects.filter(
            Q(em_Customer_name_id=customer.id) &
            (Q(em_emailtype_id=tid) | Q(em_emailtype__email_type__iexact='For alert'))
        )

        if enquiry.en_requestor:
            req_qs = email_qs.filter(em_user__iexact=enquiry.en_requestor)
            if req_qs.exists():
                email_qs = req_qs

        if department:
            dept_qs = email_qs.filter(em_customerdepartment_id=department.id)
            if dept_qs.exists():
                email_obj = dept_qs.first()
            else:
                email_obj = email_qs.first()
        else:
            email_obj = email_qs.first()

        if email_obj:
            to = email_obj.em_to_names or ""
            cc = email_obj.em_cc_names or ""
            recipients = [x.strip() for x in to.split(",") if x.strip()]
            if cc:
                recipients.extend([x.strip() for x in cc.split(",") if x.strip()])

            return recipients

    except Exception as e:
        print(f"Error fetching auto recipients: {e}")

    return None


def get_trip_recipients(request, trip):
    recipients = get_auto_recipients(trip)
    return recipients or []


def get_manual_recipients_backup(request):
    recipient = request.session.get("trip_manual_recipient")
    if not recipient:
        return ["itadmin@bvm.com"]
    return [x.strip() for x in recipient.split(",") if x.strip()]


@login_required(login_url='login_page')
def trip_send_loading_report_mail(request):
    trip_id = request.session.get("ses_tripdetail_id")

    if not trip_id:
        return JsonResponse({"success": False, "msg": "Trip ID missing"})

    trip = TripdetailInfo.objects.select_related("tr_enquirynumber").get(id=trip_id)

    if trip.tr_loading_report_mail_sent:
        return JsonResponse({"success": False, "msg": "Loading report mail already sent"})

    recipients = get_trip_recipients(request, trip)

    enquiry = EnquirynoteInfo.objects.select_related("en_customername").get(id=trip.tr_enquirynumber_id)

    customer_name = enquiry.en_customername.cu_name if enquiry.en_customername else "N/A"
    from_location = trip.tr_departedlocation.place_name if trip.tr_departedlocation else "N/A"
    reported_dt = format_email_date(trip.tr_departeddate_pickup)
    vehicle_number = trip.tr_vehiclenumber or "N/A"

    subject = f"Trip Loading Reported - {vehicle_number}"

    email_body = f"""
    <html>
    <body>
        <p>Dear Customer,</p>
        <p>Status Update: Loading Reported Alert.</p>
        <table style="border-collapse: collapse; width: 70%; border: 1px solid #ddd; font-family: Arial, sans-serif; margin-left: auto; margin-right: auto;">
            <thead>
                <tr style="background-color: #003366; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Loading Reported Details</th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Number</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>From Location</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{from_location}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Reported Date & Time</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{reported_dt}</td>
                </tr>
            </tbody>
        </table>
        <p>Regards,<br>BVM Transport Team</p>
    </body>
    </html>
    """

    send_department_email(
        department="itadmin",
        subject=subject,
        message=email_body,
        recipient_list=recipients,
        email_type=1
    )

    trip.tr_loading_report_mail_sent = True
    trip.save(update_fields=["tr_loading_report_mail_sent"])

    return JsonResponse({"success": True})


@login_required(login_url='login_page')
def trip_send_trip_started_mail(request):
    trip_id = request.session.get("ses_tripdetail_id")

    if not trip_id:
        return JsonResponse({"success": False, "msg": "Trip ID missing"})

    trip = TripdetailInfo.objects.select_related("tr_enquirynumber").get(id=trip_id)

    if trip.tr_trip_started_mail_sent:
        return JsonResponse({"success": False, "msg": "Trip started mail already sent"})

    recipients = get_trip_recipients(request, trip)

    enquiry = EnquirynoteInfo.objects.select_related("en_customername").get(id=trip.tr_enquirynumber_id)

    customer_name = enquiry.en_customername.cu_name if enquiry.en_customername else "N/A"
    from_location = trip.tr_departedlocation.place_name if trip.tr_departedlocation else "N/A"
    reported_dt = format_email_date(trip.tr_departeddate_pickup)
    consignment = trip.tr_consignmentnumber.co_consignmentnumber if trip.tr_consignmentnumber else "N/A"
    val = str(trip.tr_consignmentnumber.co_smart_lock_number).strip() if (trip.tr_consignmentnumber and trip.tr_consignmentnumber.co_smart_lock_number) else ""
    smart_lock_no = "" if val.lower() in ("", "none", "null") else val
    smart_lock_row = f"""                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>SMART LOCK NO.</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{smart_lock_no}</td>
                </tr>
""" if smart_lock_no else ""
    started_dt = format_email_date(trip.tr_departeddate)
    vehicle_number = trip.tr_vehiclenumber or "N/A"

    subject = f"Trip Started - {vehicle_number}"

    email_body = f"""
    <html>
    <body>
        <p>Dear Customer,</p>
        <p>Status Update: Trip Started Alert.</p>
        <table style="border-collapse: collapse; width: 70%; border: 1px solid #ddd; font-family: Arial, sans-serif; margin-left: auto; margin-right: auto;">
            <thead>
                <tr style="background-color: #003366; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Trip Started Details</th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Number</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>From Location</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{from_location}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Reported Date & Time</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{reported_dt}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Consignment Number</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{consignment}</td>
                </tr>
{smart_lock_row}                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Started Date & Time</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{started_dt}</td>
                </tr>
            </tbody>
        </table>
        <p>Regards,<br>BVM Transport Team</p>
    </body>
    </html>
    """

    send_department_email(
        department="itadmin",
        subject=subject,
        message=email_body,
        recipient_list=recipients,
        email_type=1
    )

    # --- ADD WHATSAPP TRIGGER ---
    try:
        from ..utils.whatsapp_utils import send_whatsapp_consignment_details
        send_whatsapp_consignment_details(trip)
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"WhatsApp Error: {e}")

    trip.tr_trip_started_mail_sent = True
    trip.save(update_fields=["tr_trip_started_mail_sent"])

    return JsonResponse({"success": True})


@login_required(login_url='login_page')
def trip_send_unloading_report_mail(request):
    trip_id = request.session.get("ses_tripdetail_id")

    if not trip_id:
        return JsonResponse({"success": False, "msg": "Trip ID missing"})

    trip = TripdetailInfo.objects.select_related("tr_enquirynumber").get(id=trip_id)

    if trip.tr_unloading_report_mail_sent:
        return JsonResponse({"success": False, "msg": "Unloading report mail already sent"})

    recipients = get_trip_recipients(request, trip)

    enquiry = EnquirynoteInfo.objects.select_related("en_customername").get(id=trip.tr_enquirynumber_id)

    customer_name = enquiry.en_customername.cu_name if enquiry.en_customername else "N/A"
    from_location = trip.tr_departedlocation.place_name if trip.tr_departedlocation else "N/A"
    loading_reported_dt = format_email_date(trip.tr_departeddate_pickup)
    consignment = trip.tr_consignmentnumber.co_consignmentnumber if trip.tr_consignmentnumber else "N/A"
    started_dt = format_email_date(trip.tr_departeddate)
    to_location = trip.tr_reportedlocation.place_name if trip.tr_reportedlocation else "N/A"
    unloading_reported_dt = format_email_date(trip.tr_reporteddate)
    vehicle_number = trip.tr_vehiclenumber or "N/A"

    subject = f"Trip Unloading Reported - {vehicle_number}"

    email_body = f"""
    <html>
    <body>
        <p>Dear Customer,</p>
        <p>Status Update: Unloading Reported Alert.</p>
        <table style="border-collapse: collapse; width: 70%; border: 1px solid #ddd; font-family: Arial, sans-serif; margin-left: auto; margin-right: auto;">
            <thead>
                <tr style="background-color: #003366; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Unloading Reported Details</th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Number</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Consignment Number</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{consignment}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>To Location</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{to_location}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Reported Date & Time (Unloading)</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{unloading_reported_dt}</td>
                </tr>
            </tbody>
        </table>
        <p>Regards,<br>BVM Transport Team</p>
    </body>
    </html>
    """

    send_department_email(
        department="itadmin",
        subject=subject,
        message=email_body,
        recipient_list=recipients,
        email_type=1
    )

    trip.tr_unloading_report_mail_sent = True
    trip.save(update_fields=["tr_unloading_report_mail_sent"])

    return JsonResponse({"success": True})


@login_required(login_url='login_page')
def trip_send_trip_closed_mail(request):
    trip_id = request.session.get("ses_tripdetail_id")

    if not trip_id:
        return JsonResponse({"success": False, "msg": "Trip ID missing"})

    trip = TripdetailInfo.objects.select_related("tr_enquirynumber").get(id=trip_id)

    if trip.tr_trip_closed_mail_sent:
        return JsonResponse({"success": False, "msg": "Trip closed mail already sent"})

    recipients = get_trip_recipients(request, trip)

    enquiry = EnquirynoteInfo.objects.select_related("en_customername").get(id=trip.tr_enquirynumber_id)

    customer_name = enquiry.en_customername.cu_name if enquiry.en_customername else "N/A"
    vehicle_number = trip.tr_vehiclenumber or "N/A"
    from_location = trip.tr_departedlocation.place_name if trip.tr_departedlocation else "N/A"
    to_location = trip.tr_reportedlocation.place_name if trip.tr_reportedlocation else "N/A"
    consignment = trip.tr_consignmentnumber.co_consignmentnumber if trip.tr_consignmentnumber else "N/A"
    started_dt = format_email_date(trip.tr_departeddate) or "N/A"
    closed_dt = format_email_date(trip.tr_reporteddate_pickup or trip.tr_reporteddate) or "N/A"

    # POD Status Logic - Check both file attachment and signature
    pod_status = "POD Received" if (trip.tc_pod_attachment or trip.td_pod) else "POD Not Received"

    subject = f"Trip Closed - {vehicle_number}"

    email_body = f"""
    <html>
    <body>
        <p>Dear Customer,</p>
        <p>Status Update: Trip Closed Alert.</p>
        <table style="border-collapse: collapse; width: 70%; border: 1px solid #ddd; font-family: Arial, sans-serif; margin-left: auto; margin-right: auto;">
            <thead>
                <tr style="background-color: #003366; color: white;">
                    <th colspan="2" style="padding: 10px; text-align: center;">Trip Closed Details</th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Customer Name</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{customer_name}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Number</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{vehicle_number}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>From Location</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{from_location}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Consignment Number</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{consignment}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Started Date & Time</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{started_dt}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>To Location</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{to_location}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>Vehicle Closed Date & Time</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;">{closed_dt}</td>
                </tr>
                <tr>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>POD Status</b></td>
                    <td style="padding: 8px; border: 1px solid #ddd;"><b>{pod_status}</b></td>
                </tr>
            </tbody>
        </table>
        <p>Regards,<br>BVM Transport Team</p>
    </body>
    </html>
    """

    send_department_email(
        department="itadmin",
        subject=subject,
        message=email_body,
        recipient_list=recipients,
        email_type=1
    )

    # --- ADD WHATSAPP TRIGGER ---
    try:
        from ..utils.whatsapp_utils import send_whatsapp_consignment_details
        send_whatsapp_consignment_details(trip)
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"WhatsApp Error: {e}")

    trip.tr_trip_closed_mail_sent = True
    trip.save(update_fields=["tr_trip_closed_mail_sent"])

    return JsonResponse({"success": True})


@login_required(login_url='login_page')
def get_trip_email_recipients(request):
    enquiry_id = request.GET.get("enquiry_id")
    if not enquiry_id:
        return JsonResponse({"success": False, "msg": "Enquiry ID missing"})

    try:
        enquiry = EnquirynoteInfo.objects.select_related("en_customername", "en_customerdepartment").get(id=enquiry_id)
        customer = enquiry.en_customername
        department = enquiry.en_customerdepartment

        # ✅ Optimized lookup using the same logic as automated triggers
        email_type_obj = Email_type.objects.filter(Q(id=2) | Q(email_type__iexact='For alert')).first()
        tid = email_type_obj.id if email_type_obj else 2

        email_qs = Emailmaster.objects.filter(em_Customer_name=customer, em_emailtype_id=tid)

        if enquiry.en_requestor:
            req_qs = email_qs.filter(em_user__iexact=enquiry.en_requestor)
            if req_qs.exists():
                email_qs = req_qs

        if department:
            dept_qs = email_qs.filter(em_customerdepartment=department)
            if dept_qs.exists():
                email_obj = dept_qs.first()
            else:
                email_obj = email_qs.first()
        else:
            email_obj = email_qs.first()

        if email_obj:
            to = email_obj.em_to_names or ""

            cc = email_obj.em_cc_names or ""
            recipients = to
            if cc:
                if recipients:
                    recipients += ", " + cc
                else:
                    recipients = cc
            return JsonResponse({"success": True, "recipients": recipients})
        else:
            # Fallback for UI consistency
            return JsonResponse(
                {"success": True, "recipients": "itadmin@bvm.com", "msg": f"No alert contact found for {customer}"})

    except Exception as e:
        return JsonResponse({"success": False, "msg": str(e)})


@csrf_exempt
@login_required(login_url='login_page')
def delete_trip_attachment(request, attachment_id):
    if request.method == "POST":
        attachment = get_object_or_404(TripAttachmentInfo, pk=attachment_id)
        attachment.delete()
        messages.success(request, "Attachment deleted successfully.")
        return JsonResponse({"status": "success", "message": "Attachment deleted successfully"})
    return JsonResponse({"status": "error", "message": "Invalid request method"}, status=400)


def generate_combined_pod_pdf(trip_num):
    """
    Finds all attachment files for a given trip (from TripAttachmentInfo, Trip_closure_files_Info,
    and TripdetailInfo) and merges them into a single multi-page PDF buffer.
    """
    import io
    import os
    from PIL import Image
    import pypdf
    from django.conf import settings
    from sms_app.models import TripAttachmentInfo, Trip_closure_files_Info, TripdetailInfo, InvoiceDocumentInfo

    file_paths = []

    # 1. Gather files from TripAttachmentInfo
    attachments = TripAttachmentInfo.objects.filter(ta_tripnumber=trip_num).order_by('ta_uploaded_at')
    for att in attachments:
        if att.ta_file:
            fp = os.path.join(settings.MEDIA_ROOT, str(att.ta_file))
            if os.path.exists(fp) and fp not in file_paths:
                file_paths.append(fp)

    # 2. Gather from Trip_closure_files_Info
    closure = Trip_closure_files_Info.objects.filter(tcf_tripnumber=trip_num).first()
    if closure and closure.tcf_pod:
        fp = os.path.join(settings.MEDIA_ROOT, str(closure.tcf_pod))
        if os.path.exists(fp) and fp not in file_paths:
            file_paths.append(fp)

    # 3. Gather from TripdetailInfo
    trip = TripdetailInfo.objects.filter(tr_tripnumber=trip_num).first()
    if trip:
        if trip.tc_pod_attachment:
            fp = os.path.join(settings.MEDIA_ROOT, str(trip.tc_pod_attachment))
            if os.path.exists(fp) and fp not in file_paths:
                file_paths.append(fp)
        if trip.td_pod:
            fp = os.path.join(settings.MEDIA_ROOT, str(trip.td_pod))
            if os.path.exists(fp) and fp not in file_paths:
                file_paths.append(fp)

    # 4. Gather from InvoiceDocumentInfo
    inv_doc = InvoiceDocumentInfo.objects.filter(id_tripnumber=trip_num).first()
    if inv_doc and inv_doc.id_pod_doc:
        fp = os.path.join(settings.MEDIA_ROOT, str(inv_doc.id_pod_doc))
        if os.path.exists(fp) and fp not in file_paths:
            file_paths.append(fp)

    if not file_paths:
        return None

    writer = pypdf.PdfWriter()
    IMAGE_EXTS = ['.jpg', '.jpeg', '.png', '.webp', '.bmp', '.jfif', '.tif', '.tiff', '.gif']

    for fp in file_paths:
        ext = os.path.splitext(fp)[1].lower()
        if ext in IMAGE_EXTS:
            try:
                img = Image.open(fp)
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                pdf_buf = io.BytesIO()
                img.save(pdf_buf, format='PDF')
                pdf_buf.seek(0)
                reader = pypdf.PdfReader(pdf_buf)
                writer.append(reader)
            except Exception as e:
                print(f"Error converting image {fp} to PDF: {e}")
        elif ext == '.pdf':
            try:
                reader = pypdf.PdfReader(fp)
                writer.append(reader)
            except Exception as e:
                print(f"Error appending PDF {fp}: {e}")

    if len(writer.pages) == 0:
        return None

    output_buf = io.BytesIO()
    writer.write(output_buf)
    writer.close()
    output_buf.seek(0)
    return output_buf


@login_required(login_url='login_page')
def view_combined_pod(request, trip_num):
    """
    Generates and returns an inline combined multi-page PDF of all uploaded POD attachments for a trip.
    The filename is set to the Consignment Number if available, otherwise trip_num.
    """
    pdf_buf = generate_combined_pod_pdf(trip_num)
    if not pdf_buf:
        messages.error(request, f"No POD attachments found for trip '{trip_num}'.")
        return redirect(request.META.get('HTTP_REFERER', 'tripdetail_list'))

    filename = str(trip_num)
    trip = TripdetailInfo.objects.filter(tr_tripnumber=trip_num).first()
    if trip and trip.tr_consignmentnumber:
        filename = str(trip.tr_consignmentnumber.co_consignmentnumber)

    filename = filename.replace(" ", "_").replace("/", "_")

    response = HttpResponse(pdf_buf.read(), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}.pdf"'
    return response