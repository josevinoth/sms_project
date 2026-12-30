import os
from datetime import date, timedelta
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist
from django.contrib import messages
from django.db.models import Q, Sum, Count
from django.http import JsonResponse
from django.utils import timezone

from ..forms import ConsignmentdetailaddForm, EnquirynoteaddForm, EnquirynotevehicleForm
from ..models import Vehicle_allotmentInfo, User_extInfo, TripdetailInfo, ConsignmentdetailInfo, EnquirynoteInfo, \
    Enquirynotevehicle, VehiclemasterInfo, Tripstatusinfo, DeletionLog, Trip_closure_files_Info, TripAttachmentInfo, ConsignmentgoodsInfo
from django.urls import reverse
from ..sub_models.trans_invoice_mod import TransInvoiceInfo
from ..sub_models.invoice_document_mod import InvoiceDocumentInfo
from django.shortcuts import render, redirect
from django.core.paginator import Paginator

from ..sub_models.customer_mod import CustomerInfo
from ..sub_models.location_info_mod import Location_info
from .general_utils import get_financial_year, generate_next_number, get_branch_code, get_session_branch_id, is_tms_manager


def _build_env_delete_flags(enquiry_id, enquirynotevehicle_list):
    """
    Returns a list of (Enquirynotevehicle, can_delete) tuples.
    Rule: Delete is LOCKED only when allotted >= total_requested for that vehicle type
    (i.e., all requested vehicles are fully allotted).
    If even 1 vehicle is un-allotted, delete is allowed.
    No model changes required; all logic is computed here.
    """
    result = []
    for env in enquirynotevehicle_list:
        total_requested = Enquirynotevehicle.objects.filter(
            env_enquirynumber_id=enquiry_id,
            env_vehicletype_id=env.env_vehicletype_id
        ).aggregate(total=Sum('env_quantity'))['total'] or 0

        allotted = Vehicle_allotmentInfo.objects.filter(
            va_enquirynumber_id=enquiry_id,
            va_vehicletype_id=env.env_vehicletype_id
        ).exclude(va_status_id__in=[2, 3, 4, 5]).count()

        # Allow delete only if not fully allotted
        can_delete = allotted < total_requested
        result.append((env, can_delete))
    return result



@login_required(login_url='login_page')
def enquirynote_nav(request, enquirynote_id=0, enquirynotevehicle_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    if enquirynote_id == 0:
        print("I am inside Get add Enquirynote")
        form = EnquirynoteaddForm(initial={'en_assignedto': user_id})
        enquiryvechicle_form = EnquirynotevehicleForm()
        context = {
            'user_id': user_id,
            'form': form,
            'enquiryvechicle_form': enquiryvechicle_form,
            'first_name': first_name,
        }
    else:
        print("I am inside get edit Enuirynote")
        enquirynote = EnquirynoteInfo.objects.get(pk=enquirynote_id)
        form = EnquirynoteaddForm(instance=enquirynote)
        enquiryvechicle_form = EnquirynotevehicleForm()
        enquirynotevehicle_list = Enquirynotevehicle.objects.filter(env_enquirynumber=enquirynote_id)
        enquirynotevehicle_list_with_flags = _build_env_delete_flags(enquirynote_id, enquirynotevehicle_list)
        context = {
            'user_id': user_id,
            'form': form,
            'enquiryvechicle_form': enquiryvechicle_form,
            'first_name': first_name,
            'enquirynotevehicle_list': enquirynotevehicle_list,
            'enquirynotevehicle_list_with_flags': enquirynotevehicle_list_with_flags,
            'enquirynote_id': enquirynote_id,
        }
    return render(request, "asset_mgt_app/enquirynote_add.html", context)


@login_required(login_url='login_page')
def enquirynote_add(request, enquirynote_id=0, enquirynotevehicle_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    if request.method == "GET":
        if enquirynote_id == 0:
            print("I am inside Get add Enquirynote")
            form = EnquirynoteaddForm(initial={'en_assignedto': user_id})

            enquiryvechicle_form = EnquirynotevehicleForm()
            context = {
                'user_id': user_id,
                'form': form,
                'enquiryvechicle_form': enquiryvechicle_form,
                'first_name': first_name,
            }
        else:
            print("I am inside get edit Enuirynote")
            enquirynote = EnquirynoteInfo.objects.get(pk=enquirynote_id)
            enquiry_num_id = enquirynote.id
            request.session['enquiry_num_id'] = enquiry_num_id
            tr_enqiury_id = enquirynote.en_enquirynumber
            request.session['ses_enqiury_id'] = tr_enqiury_id  # Keep for backward compat if needed
            form = EnquirynoteaddForm(instance=enquirynote)

            # enquirynotevehicle = Enquirynotevehicle.objects.get(pk=enquirynotevehicle_id)
            enquiryvechicle_form = EnquirynotevehicleForm()
            enquirynotevehicle_list = Enquirynotevehicle.objects.filter(env_enquirynumber=enquirynote_id)

            # Build (env, can_delete) tuples for the template using inline logic
            enquirynotevehicle_list_with_flags = _build_env_delete_flags(enquiry_num_id, enquirynotevehicle_list)

            # Check if any trip under this enquiry is invoiced
            from ..models import TransInvoiceInfo, TripdetailInfo
            trips = TripdetailInfo.objects.filter(tr_enquirynumber=enquirynote)
            is_invoiced = TransInvoiceInfo.objects.filter(ti_trip__in=trips).exists()
            if not is_invoiced:
                is_invoiced = trips.filter(tc_financestatus_id=10).exists()

            # Fetch user role
            from ..models import User_extInfo
            user_ext = User_extInfo.objects.filter(user_id=user_id).first()
            user_role = user_ext.emp_role.role_name if user_ext and user_ext.emp_role else "User"

            is_brandix = bool(
                enquirynote and (
                    enquirynote.en_agent_name == 'Brandix'
                    or enquirynote.en_plant_code
                    or (enquirynote.en_customername and 'EXPO FREIGHT' in (enquirynote.en_customername.cu_name or '').upper())
                )
            )

            context = {
                'user_id': user_id,
                'form': form,
                'enquiryvechicle_form': enquiryvechicle_form,
                'first_name': first_name,
                'enquirynotevehicle_list': enquirynotevehicle_list,
                'enquirynotevehicle_list_with_flags': enquirynotevehicle_list_with_flags,
                'enquiry_num_id': enquiry_num_id,
                'is_invoiced': is_invoiced,
                'user_role': user_role,
                'is_brandix': is_brandix,
                'brandix_enq': enquirynote,
            }
        return render(request, "asset_mgt_app/enquirynote_add.html", context)
    else:
        if enquirynote_id == 0:
            print("I am inside post add Enuirynote")
            form = EnquirynoteaddForm(request.POST)
            if form.is_valid():
                # Save form but do not commit immediately
                instance = form.save(commit=False)
                instance.save()  # ID is generated after this

                # Determine branch prefix using centralized utility
                branch_id = get_session_branch_id(request)
                branch_code = get_branch_code(branch_id)
                branch_prefix = f"{branch_code}_"

                # Generate enquiry number with financial year and branch prefix
                # Example format: 26-27_MAA_EN_000001
                current_fy = get_financial_year()
                prefix = f"{current_fy}_{branch_prefix}EN_"
                enquiry_num_next = generate_next_number(EnquirynoteInfo, 'en_enquirynumber', prefix, 6)

                # Update the enquiry number and save
                instance.en_enquirynumber = enquiry_num_next
                instance.save(update_fields=['en_enquirynumber'])

                print("Enquiry Main Form Saved")
                messages.success(request, 'Record Updated Successfully')

                return redirect(f'/SMS/enquirynote_update/{instance.id}')
            else:
                print("Enquiry Main Form not Saved")
                messages.error(request, 'Record Not Saved.Please Enter All Required Fields')
                return redirect(request.META.get('HTTP_REFERER', '/SMS/enquirynote_list/'))
        else:
            print("I am inside post edit Enquirynote")
            enquirynote = EnquirynoteInfo.objects.get(pk=enquirynote_id)
            old_from = enquirynote.en_fromlocaion_id
            old_to = enquirynote.en_tolocation_id
            form = EnquirynoteaddForm(request.POST, instance=enquirynote)
            if form.is_valid():
                updated_enquiry = form.save()
                
                # If location changed, update allotments with newly matched rates
                if old_from != updated_enquiry.en_fromlocaion_id or old_to != updated_enquiry.en_tolocation_id:
                    from .vehicle_allotment_view import sync_allotment_rate_to_trips
                    from ..models import RtratemasterInfo
                    
                    allotments = Vehicle_allotmentInfo.objects.filter(va_enquirynumber=updated_enquiry)
                    for allotment in allotments:
                        vt_id = allotment.va_vehicletype_id or allotment.va_vehicletype_placed_id
                        env_obj = Enquirynotevehicle.objects.filter(
                            env_enquirynumber=updated_enquiry,
                            env_vehicletype_id=vt_id
                        ).first() if vt_id else None
                        
                        new_rate = 0.0
                        if env_obj:
                            if env_obj.env_special_sale is not None and float(env_obj.env_special_sale) > 0:
                                new_rate = float(env_obj.env_special_sale)
                            elif env_obj.env_sale is not None and float(env_obj.env_sale) > 0:
                                new_rate = float(env_obj.env_sale)
                        
                        if new_rate <= 0 and vt_id:
                            rm = RtratemasterInfo.objects.filter(
                                ro_customer=updated_enquiry.en_customername,
                                ro_fromlocation=updated_enquiry.en_fromlocaion,
                                ro_tolocation=updated_enquiry.en_tolocation,
                                ro_vehicletype_id=vt_id
                            ).order_by('-id').first()
                            if not rm:
                                rm = RtratemasterInfo.objects.filter(
                                    ro_customer=updated_enquiry.en_customername,
                                    ro_fromlocation=updated_enquiry.en_tolocation,
                                    ro_tolocation=updated_enquiry.en_fromlocaion,
                                    ro_vehicletype_id=vt_id
                                ).order_by('-id').first()
                            if rm and rm.ro_rate:
                                new_rate = float(rm.ro_rate)
                        
                        if new_rate > 0:
                            # Phase 3: Do NOT write to va_sale/va_special_sale (now NULL for new allotments).
                            # sync_allotment_rate_to_trips reads from Enquirynotevehicle directly.
                            sync_allotment_rate_to_trips(allotment)

                print("Enquiry Main Form Saved")
                messages.success(request, 'Record Updated Successfully')
                return redirect(request.META.get('HTTP_REFERER', f'/SMS/enquirynote_update/{enquirynote_id}'))
            else:
                print("Enquiry Main Form not Saved")
                messages.error(request, 'Record Not Saved.Please Enter All Required Fields')
                return redirect(request.META.get('HTTP_REFERER', f'/SMS/enquirynote_update/{enquirynote_id}'))
            # return redirect('/SMS/enquirynote_list')


from django.db.models import Q


@login_required(login_url='login_page')
def enquirynote_list(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    user_ext = User_extInfo.objects.select_related('emp_role').get(user_id=user_id)
    user_role = user_ext.emp_role

    enquiry_number = request.GET.get('enquiry_number', '')
    consignment_number = request.GET.get('consignment_number', '')
    vehicle_number = request.GET.get('vehicle_number', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    select_all = request.GET.get('select_all', '')
    pending_allotment = request.GET.get('pending_allotment', '') == 'true'

    # Use select_related for foreign keys to reduce queries
    # Strict Approval Gate: exclude unapproved Child Factory requests until Logistics approves
    enquirynote_queryset = EnquirynoteInfo.objects.filter(en_is_approved=True).select_related(
        'en_customername', 'en_fromlocaion', 'en_tolocation', 'en_assignedto', 'en_status'
    )

    # Filter by enquiry no.
    if enquiry_number:
        enquirynote_queryset = enquirynote_queryset.filter(
            en_enquirynumber__icontains=enquiry_number
        )

    # Filter by consignment
    if consignment_number:
        enquirynote_queryset = enquirynote_queryset.filter(
            consignmentdetailinfo__co_consignmentnumber__icontains=consignment_number
        ).distinct()

    # Filter by vehicle number
    if vehicle_number:
        enquirynote_queryset = enquirynote_queryset.filter(
            Q(vehicle_allotmentinfo__va_vehiclenumber__vm_registrationnumber__icontains=vehicle_number) |
            Q(vehicle_allotmentinfo__va_vehiclenumber_mkt__icontains=vehicle_number) |
            Q(tripdetailinfo__tr_vehiclenumber__icontains=vehicle_number)
        ).distinct()

    # Date filters
    if date_from:
        enquirynote_queryset = enquirynote_queryset.filter(
            en_created_at__date__gte=date_from
        )
    if date_to:
        enquirynote_queryset = enquirynote_queryset.filter(
            en_created_at__date__lte=date_to
        )

    created_by_filter = request.GET.get('created_by', '')
    user_role_obj = user_role  # This is RoleInfo object

    # Extract actual role name safely
    role_name = str(user_role_obj).lower()
    # Admin, Super User, and TMS Managers (BVM Trans + Manager + User role) see ALL enquiries
    is_admin_or_manager = role_name in ["admin", "super user", "superuser"] or is_tms_manager(user_id)

    # Fetch list of users to populate the dropdown (Only show current user)
    cs_users = User_extInfo.objects.select_related('user').filter(user_id=user_id)


    if first_name and 'naresh' in first_name.lower():
        # Naresh sees only MAA branch details (Branch ID 2)
        maa_user_ids = User_extInfo.objects.filter(
            emp_branch_id=2,
            user__is_active=True
        ).values_list('user_id', flat=True)
        enquirynote_queryset = enquirynote_queryset.filter(en_assignedto_id__in=maa_user_ids)
        
        if created_by_filter and created_by_filter != 'all':
            enquirynote_queryset = enquirynote_queryset.filter(en_assignedto=created_by_filter)
            
    elif not is_admin_or_manager:
        if created_by_filter and created_by_filter != 'all':
            enquirynote_queryset = enquirynote_queryset.filter(en_assignedto=created_by_filter)
        elif created_by_filter == 'all':
            # Filter by branch
            if user_ext.emp_branch_id:
                branch_user_ids = User_extInfo.objects.filter(
                    emp_branch_id=user_ext.emp_branch_id,
                    user__is_active=True
                ).values_list('user_id', flat=True)
                enquirynote_queryset = enquirynote_queryset.filter(en_assignedto_id__in=branch_user_ids)
        else:
            enquirynote_queryset = enquirynote_queryset.filter(en_assignedto=user_id)

    from django.db.models.functions import Coalesce
    enquirynote_queryset = enquirynote_queryset.order_by('-id')

    # Un-allotted, non-cancelled enquiries from Dec 1, 2026 onwards, sorted by earliest pickup date first
    pending_allotment_qs = enquirynote_queryset.filter(
        vehicle_allotmentinfo__isnull=True,
        tripdetailinfo__isnull=True,
    ).exclude(
        en_status_id__in=[5, 8]
    ).annotate(
        effective_pickup=Coalesce('en_pickupdatetime', 'en_requested_arrival_time', 'en_created_at')
    ).filter(
        Q(en_created_at__date__gte=date(2026, 12, 1)) | Q(effective_pickup__date__gte=date(2026, 12, 1))
    ).order_by('effective_pickup', 'id')
    pending_allotment_count = pending_allotment_qs.count()

    has_search_filter = bool(
        enquiry_number or consignment_number or vehicle_number or
        date_from or date_to or select_all == "true"
    )

    if pending_allotment:
        enquirynote_rows = list(pending_allotment_qs)
        paginator = Paginator(enquirynote_rows, max(len(enquirynote_rows), 1))
    elif has_search_filter:
        # When searching/filtering (by date, enquiry no, vehicle, etc.), show ALL matching records without limit
        enquirynote_rows = list(enquirynote_queryset)
        paginator = Paginator(enquirynote_rows, max(len(enquirynote_rows), 1))
    else:
        # Always keep all un-allotted advance bookings visible alongside top 50 recent records
        pending_rows = list(pending_allotment_qs)
        pending_ids = {e.id for e in pending_rows}
        recent_rows = [e for e in enquirynote_queryset[:50] if e.id not in pending_ids]
        enquirynote_rows = pending_rows + recent_rows
        paginator = Paginator(enquirynote_rows, max(len(enquirynote_rows), 1))

    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number if page_number and str(page_number).isdigit() else 1)


    # Build query string for pagination links preserving active search/filters
    get_copy = request.GET.copy()
    if 'page' in get_copy:
        del get_copy['page']
    query_params = get_copy.urlencode()

    # Efficiently get enquiry IDs
    enquiry_ids = [enq.id for enq in page_obj]

    # Fetch related data with precomputed goods counts
    consignment_data = ConsignmentdetailInfo.objects.filter(
        co_enquirynumber_id__in=enquiry_ids
    ).annotate(goods_count=Count('cg_consignmentnumber'))

    vehicle_data = Vehicle_allotmentInfo.objects.filter(
        va_enquirynumber__in=enquiry_ids
    ).values_list('va_enquirynumber', 'va_vehiclenumber__vm_registrationnumber', 'va_vehiclenumber_mkt', 'va_status_id',
                  'id', 'va_replaced_allotment_id')

    trip_data = TripdetailInfo.objects.filter(
        tr_enquirynumber_id__in=enquiry_ids
    ).values_list(
        'id',
        'tr_enquirynumber',
        'tr_consignmentnumber__co_consignmentnumber',
        'tr_tripnumber',
        'tc_financestatus__status',
        'tc_financestatus',
        'tr_category__category',
        'tr_vehiclenumber',
        'tc_cancellation_check',
        'tr_dock_out_time'
    )

    # Find which trips already have a completed invoice (and whether it has a submission date)
    all_page_trip_ids = [row[0] for row in trip_data]
    invoiced_rows = TransInvoiceInfo.objects.filter(
        ti_trip_id__in=all_page_trip_ids,
        is_woh=True
    ).values_list('ti_trip_id', 'ti_inv_no', 'ti_submission_date')

    invoiced_trip_ids = set()
    dispatched_trip_ids = set()
    trip_inv_map = {}
    all_inv_nos = set()
    for t_id, inv_no, sub_date in invoiced_rows:
        invoiced_trip_ids.add(t_id)
        if sub_date:
            dispatched_trip_ids.add(t_id)
        elif inv_no:
            trip_inv_map.setdefault(t_id, set()).add(inv_no)
            all_inv_nos.add(inv_no)

    if all_inv_nos:
        dispatched_inv_nos = set(
            TransInvoiceInfo.objects.filter(
                ti_inv_no__in=all_inv_nos,
                ti_submission_date__isnull=False
            ).values_list('ti_inv_no', flat=True)
        )
        for t_id, inv_nos in trip_inv_map.items():
            if inv_nos & dispatched_inv_nos:
                dispatched_trip_ids.add(t_id)
    
    consignment_dict = {}
    for consignment in consignment_data:
        consignment_dict.setdefault(consignment.co_enquirynumber_id, []).append(consignment)

    # Pre-build consignment count dict for limit checking
    consignment_count_dict = {enq_id: len(cons_list) for enq_id, cons_list in consignment_dict.items()}

    # Identify allotment replacement statuses
    vehicle_replaced_ids = set()
    driver_replaced_ids = set()
    va_status_map = {row[4]: row[3] for row in vehicle_data}  # va_id -> status_id

    for enq_id, reg_num, mkt_num, status_id, va_id, replaced_va_id in vehicle_data:
        if status_id == 2 or (replaced_va_id and va_status_map.get(replaced_va_id) == 2):
            vehicle_replaced_ids.add(replaced_va_id if replaced_va_id else va_id)
        if status_id == 3 or (replaced_va_id and va_status_map.get(replaced_va_id) == 3):
            driver_replaced_ids.add(replaced_va_id if replaced_va_id else va_id)

    # Vehicle dict
    vehicle_dict = {}
    for enq_id, reg_num, mkt_num, status_id, va_id, replaced_va_id in vehicle_data:
        v_num = reg_num if reg_num else mkt_num
        if v_num:
            if va_id in vehicle_replaced_ids or status_id == 2:
                display_num = f"{v_num} (replaced)"
            elif va_id in driver_replaced_ids or status_id == 3:
                display_num = f"{v_num} (driver replaced)"
            elif status_id == 4:
                display_num = f"{v_num} (cancelled)"
            else:
                display_num = v_num

            if enq_id not in vehicle_dict:
                vehicle_dict[enq_id] = []

            # Deduplicate by raw vehicle number so driver replacements for the same vehicle do not create duplicate badges
            existing_entry = next((v for v in vehicle_dict[enq_id] if v['raw_num'] == v_num), None)
            if not existing_entry:
                vehicle_dict[enq_id].append({
                    'id': va_id,
                    'number': display_num,
                    'raw_num': v_num,
                    'status_id': status_id,
                })
            else:
                # Priority: (replaced) > (driver replaced) > plain; active allotment supersedes cancelled
                if "(replaced)" in display_num or ("(driver replaced)" in display_num and "(replaced)" not in existing_entry['number']):
                    existing_entry['number'] = display_num
                    existing_entry['id'] = va_id
                    existing_entry['status_id'] = status_id
                elif existing_entry.get('status_id') == 4 and status_id != 4:
                    existing_entry['number'] = display_num
                    existing_entry['id'] = va_id
                    existing_entry['status_id'] = status_id
        else:
            if enq_id not in vehicle_dict:
                vehicle_dict[enq_id] = []
            vehicle_dict[enq_id].append({
                'id': va_id,
                'number': "None",
                'raw_num': "",
                'status_id': status_id,
            })

    # Pre-fetch POD files for page's trips efficiently (ONLY Business category trips get POD)
    trips_all = TripdetailInfo.objects.filter(
        tr_enquirynumber_id__in=enquiry_ids
    ).select_related('tr_category')

    trip_numbers = [t.tr_tripnumber for t in trips_all if t.tr_tripnumber]
    closures = Trip_closure_files_Info.objects.filter(
        tcf_tripnumber__in=trip_numbers
    ).only('tcf_tripnumber', 'tcf_pod')
    closure_pod_map = {c.tcf_tripnumber: c.tcf_pod for c in closures if c.tcf_pod and c.tcf_pod.name}

    inv_docs = InvoiceDocumentInfo.objects.filter(
        id_tripnumber__in=trip_numbers
    ).only('id_tripnumber', 'id_pod_doc')
    inv_pod_map = {i.id_tripnumber: i.id_pod_doc for i in inv_docs if i.id_pod_doc and i.id_pod_doc.name}

    attachment_trips = set(
        TripAttachmentInfo.objects.filter(
            ta_tripnumber__in=trip_numbers
        ).values_list('ta_tripnumber', flat=True).distinct()
    )

    consignment_pod_map = {}
    trip_pod_map = {}
    pod_dict = {}
    for trip in trips_all:
        cat_name = (trip.tr_category.category if trip.tr_category else "").strip().lower()
        if cat_name not in ["business", "bussiness"]:
            continue  # ONLY Business category trips have PODs

        pod_file = None
        if trip.tr_tripnumber and trip.tr_tripnumber in inv_pod_map:
            pod_file = inv_pod_map[trip.tr_tripnumber]
        elif trip.tr_tripnumber and trip.tr_tripnumber in closure_pod_map:
            pod_file = closure_pod_map[trip.tr_tripnumber]
        elif trip.tr_tripnumber and trip.tr_tripnumber in attachment_trips:
            pod_file = True
        elif trip.tc_pod_attachment and trip.tc_pod_attachment.name:
            pod_file = trip.tc_pod_attachment
        elif trip.td_pod and trip.td_pod.name:
            pod_file = trip.td_pod

        if pod_file:
            try:
                veh_num = trip.tr_vehiclenumber or trip.tr_tripnumber or "POD"
                url = reverse('view_combined_pod', kwargs={'trip_num': trip.tr_tripnumber}) if trip.tr_tripnumber else (pod_file.url if hasattr(pod_file, 'url') else '#')
                pod_info = {
                    'trip_id': trip.id,
                    'trip_num': trip.tr_tripnumber,
                    'veh_number': veh_num,
                    'url': url
                }
                trip_pod_map[trip.id] = pod_info
                if trip.tr_consignmentnumber_id:
                    consignment_pod_map[trip.tr_consignmentnumber_id] = pod_info
                pod_dict.setdefault(trip.tr_enquirynumber_id, []).append(pod_info)
            except Exception:
                pass

    # Vehicle limits
    vehicle_limits = (
        Enquirynotevehicle.objects.filter(env_enquirynumber__in=enquiry_ids)
        .values('env_enquirynumber')
        .annotate(total_allowed=Sum('env_quantity'))
    )
    vehicle_limit_dict = {v['env_enquirynumber']: v['total_allowed'] for v in vehicle_limits}

    vehicle_allotted = (
        Vehicle_allotmentInfo.objects.filter(va_enquirynumber__in=enquiry_ids)
        .exclude(va_status_id__in=[2, 3, 4, 5])
        .values('va_enquirynumber')
        .annotate(total_allotted=Count('id'))
    )
    vehicle_allotted_dict = {v['va_enquirynumber']: v['total_allotted'] for v in vehicle_allotted}

    docked_out_trips = (
        TripdetailInfo.objects.filter(
            tr_enquirynumber_id__in=enquiry_ids
        ).filter(
            Q(tr_dock_out_time__isnull=False) |
            Q(tr_operational_status_id=10) |
            Q(tc_financestatus_id=10)
        )
        .values('tr_enquirynumber_id')
        .annotate(total_docked_out=Count('id'))
    )
    dock_out_count_dict = {d['tr_enquirynumber_id']: d['total_docked_out'] for d in docked_out_trips}

    # Pre-fetch trips with goods info for Booking Note List display
    trips_with_goods = set(
        ConsignmentgoodsInfo.objects.filter(
            cg_consignmentnumber__co_enquirynumber_id__in=enquiry_ids
        ).values_list('cg_consignmentnumber__tripdetailinfo__id', flat=True).distinct()
    )

    # Trip dict
    trip_dict = {}
    for trip_id, enq_id, trip_cons, trip_num, trip_status, trip_status_id, trip_category, trip_veh_num, tc_cancellation_check, tr_dock_out_time in trip_data:
        # Check category safely
        cat_lower = trip_category.strip().lower() if trip_category else ""

        # If category is "Business", show consignment number; otherwise show category name
        # Added "bussiness" to handle potential typos in the database
        if tc_cancellation_check or trip_status_id in [10, 11]:
            display_text = "Cancelled Trip"
        elif cat_lower in ["business", "bussiness"]:
            display_text = trip_cons if trip_cons else "No Consignment"
        else:
            display_text = trip_category if trip_category else "No Category"

        display_veh_num = trip_veh_num if trip_veh_num else (trip_num or "No Trip")
        is_invoiced = trip_id in invoiced_trip_ids
        is_dispatched = trip_id in dispatched_trip_ids
        pod_info = trip_pod_map.get(trip_id, None) if cat_lower in ["business", "bussiness"] else None

        # Display override: If trip status in DB is 8, keep status 8 if goods OR dock-out time exists
        final_status_text = trip_status or ""
        final_status_id = trip_status_id
        if trip_status_id == 8 and trip_id not in trips_with_goods and not tr_dock_out_time:
            final_status_text = "Work In Progress"
            final_status_id = 12

        trip_dict.setdefault(enq_id, []).append(
            (display_text, trip_num or "No Trip", final_status_text, final_status_id, display_veh_num, is_invoiced, pod_info, is_dispatched)
        )

    # Build final data
    enquiry_data = []
    for enquiry in page_obj:
        vehicles = vehicle_dict.get(enquiry.id, [])
        consignments = consignment_dict.get(enquiry.id, [])
        for c in consignments:
            c.pod_info = consignment_pod_map.get(c.id, None)

        total_allowed = vehicle_limit_dict.get(enquiry.id, 0)
        total_allotted = vehicle_allotted_dict.get(enquiry.id, 0)
        limit_reached = total_allotted >= total_allowed if total_allowed > 0 else False

        # Consignment limit logic - use pre-computed count
        consignment_count = consignment_count_dict.get(enquiry.id, 0)
        if vehicles and total_allowed > 0:
            consignment_limit_reached = consignment_count >= total_allowed
        else:
            consignment_limit_reached = True

        dock_out_count = dock_out_count_dict.get(enquiry.id, 0)
        # Show "+ Add New" for Consignment if there are completed Dock-Out or Cancelled-Billable trips without CNote
        can_add_consignment = (dock_out_count > consignment_count)

        today_dt = timezone.localdate()
        pickup_dt = enquiry.en_pickupdatetime or enquiry.en_requested_arrival_time
        pickup_urgency = None
        if pickup_dt and not limit_reached and enquiry.en_status_id not in (5, 8):
            p_date = timezone.localtime(pickup_dt).date() if timezone.is_aware(pickup_dt) else pickup_dt.date()
            if p_date < today_dt:
                pickup_urgency = 'overdue'
            elif p_date == today_dt:
                pickup_urgency = 'today'
            elif p_date == today_dt + timedelta(days=1):
                pickup_urgency = 'tomorrow'
            else:
                pickup_urgency = 'upcoming'

        enq_status_str = str(enquiry.en_status or "").lower()
        is_cancelled = (enquiry.en_status_id in (8, 9, 10)) or ('cancel' in enq_status_str) or ('reject' in enq_status_str)
        has_active_vehicle = any(v.get('status_id') != 4 for v in vehicles)

        enquiry_data.append({
            'enquiry': enquiry,
            'consignments': consignments,
            'trips': trip_dict.get(enquiry.id, []),
            'vehicles': vehicles,
            'pod_list': pod_dict.get(enquiry.id, []),
            'vehicle_limit': total_allowed,
            'vehicle_allotted': total_allotted,
            'limit_reached': limit_reached,
            'consignment_limit_reached': consignment_limit_reached,
            'has_docked_out_trip': can_add_consignment,
            'pickup_dt': pickup_dt,
            'pickup_urgency': pickup_urgency,
            'is_cancelled': is_cancelled,
            'has_active_vehicle': has_active_vehicle,
        })

    # -----------------------------
    # LIVE FLEET SUMMARY CALCULATION
    # -----------------------------
    in_trip_status_ids = list(Tripstatusinfo.objects.filter(
        status__in=['Trip Started', 'Open', 'Started', 'Loading Reported', 'Unloading Reported']
    ).values_list('id', flat=True))

    def normalize_reg(num):
        return num.strip().upper().replace(" ", "").replace("-", "") if num else ""

    active_trips_reg_nums = set(
        normalize_reg(num) for num in TripdetailInfo.objects.filter(
            tc_financestatus_id__in=in_trip_status_ids
        ).values_list('tr_vehiclenumber', flat=True)
    )

    all_v = VehiclemasterInfo.objects.select_related(
        'vm_ownership', 'vm_vehicletype', 'vm_vendor__vend_branch'
    )

    vehicle_summary = {
        'Own': {'total': 0, 'branches': {}},
        'Attached': {'total': 0, 'branches': {}}
    }

    for v in all_v:
        # Categorize: Own vs Attached
        ownership_str = str(v.vm_ownership).lower()
        cat = 'Own' if 'own' in ownership_str else 'Attached'

        # Branch determination logic to match user request:
        # Own -> MAA, BLR
        # Attached -> MAA
        raw_branch = "GENERAL"
        if v.vm_vendor and v.vm_vendor.vend_branch:
            raw_branch = v.vm_vendor.vend_branch.loc_name

        branch = None
        reg = (v.vm_registrationnumber or "").upper().strip()

        if cat == 'Own':
            if 'MAA' in raw_branch:
                branch = 'MAA'
            elif 'BLR' in raw_branch:
                branch = 'BLR'
            elif raw_branch == 'HO':
                branch = 'MAA'
            else:
                # Fallback to registration number prefix for Own vehicles
                if reg.startswith('TN'):
                    branch = 'MAA'
                elif reg.startswith('KA'):
                    branch = 'BLR'
        else:  # Attached
            if 'MAA' in raw_branch:
                branch = 'MAA'
            elif reg.startswith('TN'):  # Fallback for attached too
                branch = 'MAA'

        # If the branch doesn't match the required filters for the category, skip it.
        if not branch:
            continue

        v_type = str(v.vm_vehicletype) or "Unknown"
        reg_norm = normalize_reg(v.vm_registrationnumber)

        # Structure init
        if branch not in vehicle_summary[cat]['branches']:
            # Create a safe slug for HTML IDs
            branch_slug = branch.replace(" ", "_").replace("-", "_").replace(".", "_").replace("/", "_")
            vehicle_summary[cat]['branches'][branch] = {
                'total': 0,
                'types': {},
                'slug': branch_slug
            }

        if v_type not in vehicle_summary[cat]['branches'][branch]['types']:
            vehicle_summary[cat]['branches'][branch]['types'][v_type] = {'total': 0, 'avail': 0, 'trip': 0}

        # Counters
        vehicle_summary[cat]['total'] += 1
        vehicle_summary[cat]['branches'][branch]['total'] += 1
        vehicle_summary[cat]['branches'][branch]['types'][v_type]['total'] += 1

        if reg_norm and reg_norm in active_trips_reg_nums:
            vehicle_summary[cat]['branches'][branch]['types'][v_type]['trip'] += 1
        else:
            vehicle_summary[cat]['branches'][branch]['types'][v_type]['avail'] += 1

    # Sort branches for consistent display
    for cat in ['Own', 'Attached']:
        vehicle_summary[cat]['branches'] = dict(sorted(vehicle_summary[cat]['branches'].items()))

    is_admin_or_superuser = (
        role_name in ["admin", "super user", "superuser"]
        or getattr(request.user, 'is_superuser', False)
    )

    context = {
        'page_obj': page_obj,
        'query_params': query_params,
        'first_name': first_name,
        'role': user_role,
        'is_admin_or_superuser': is_admin_or_superuser,
        'enquiry_data': enquiry_data,
        'enquiry_number': enquiry_number,
        'consignment_number': consignment_number,
        'vehicle_number': vehicle_number,
        'date_from': date_from,
        'date_to': date_to,
        'created_by': created_by_filter,
        'cs_users': cs_users,
        'vehicle_summary': vehicle_summary,
        'pending_allotment': pending_allotment,
        'pending_allotment_count': pending_allotment_count,
    }
    return render(request, "asset_mgt_app/enquirynote_list.html", context)


@login_required(login_url='login_page')
def search_vehicle_numbers(request):
    term = request.GET.get('term', '').strip()
    if len(term) < 2:
        return JsonResponse({'results': []})

    # Search in VehiclemasterInfo (registered vehicles - Active only)
    vm_regs = list(VehiclemasterInfo.objects.filter(
        Q(vm_status_id=1) | Q(vm_status__isnull=True),
        vm_registrationnumber__icontains=term
    ).values_list('vm_registrationnumber', flat=True).distinct()[:200])

    # Search in Vehicle_allotmentInfo (own & market vehicles - Active only)
    own_regs = list(Vehicle_allotmentInfo.objects.filter(
        (Q(va_vehiclenumber__vm_status_id=1) | Q(va_vehiclenumber__vm_status__isnull=True)),
        va_vehiclenumber__vm_registrationnumber__icontains=term
    ).values_list('va_vehiclenumber__vm_registrationnumber', flat=True).distinct()[:200])

    mkt_regs = list(Vehicle_allotmentInfo.objects.filter(
        va_vehiclenumber_mkt__icontains=term
    ).values_list('va_vehiclenumber_mkt', flat=True).distinct()[:200])

    # Search in TripdetailInfo
    trip_regs = list(TripdetailInfo.objects.filter(
        tr_vehiclenumber__icontains=term
    ).values_list('tr_vehiclenumber', flat=True).distinct()[:200])

    combined = []
    seen = set()

    for r in (vm_regs + own_regs + mkt_regs + trip_regs):
        if r and r.strip():
            clean_r = r.strip()
            if clean_r.upper() not in seen:
                seen.add(clean_r.upper())
                combined.append(clean_r)
                if len(combined) >= 200:
                    break

    return JsonResponse({'results': combined})


# Connect to consignemnt Note
@login_required(login_url='login_page')
def consignment_note_connect(request, enquirynote_id):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    enquiry_num = EnquirynoteInfo.objects.get(pk=enquirynote_id).en_enquirynumber
    request.session['ses_enquiry_note'] = enquiry_num
    try:
        consignment_num = ConsignmentdetailInfo.objects.get(co_enquirynumber=enquiry_num).co_consignmentnumber
    except ObjectDoesNotExist:
        consignment_num = None

    if request.method == "GET":
        if consignment_num == None:
            print("I am inside Get add consignmentdetails")
            try:
                enquiry = EnquirynoteInfo.objects.get(pk=enquirynote_id)
                customer = enquiry.en_customername
                customer_obj = CustomerInfo.objects.filter(cu_name=customer).first()
                cust_id = customer_obj.id if customer_obj else None
            except Exception:
                cust_id = None
            con_det_form = ConsignmentdetailaddForm(initial={'co_enquirynumber': enquirynote_id, 'co_customer': cust_id})
        else:
            print("I am inside get edit consignmentdetails")
            try:
                consignmentdetail = ConsignmentdetailInfo.objects.get(co_consignmentnumber=consignment_num)
            except ObjectDoesNotExist:
                consignmentdetail = None
            con_det_form = ConsignmentdetailaddForm(instance=consignmentdetail)
        context = {
            'first_name': first_name,
            'con_det_form': con_det_form,
            'enquiry_num': enquiry_num,
            'user_id': user_id,
            'consignmentdetail_list': ConsignmentdetailInfo.objects.filter(co_enquirynumber=enquiry_num),
        }
        return render(request, "asset_mgt_app/consignmentdetail_add.html", context)
    else:
        if consignment_num == None:
            print("I am inside post add consignmentdetails")
            con_det_form = ConsignmentdetailaddForm(request.POST)
        else:
            print("I am inside post edit consignmentdetails")
            try:
                consignmentdetail = ConsignmentdetailInfo.objects.get(co_consignmentnumber=consignment_num)
            except ObjectDoesNotExist:
                consignmentdetail = None
            con_det_form = ConsignmentdetailaddForm(request.POST, instance=consignmentdetail)
        if con_det_form.is_valid():
            con_det_form.save()
            print("con_det_form Main Form is Valid")
        else:
            print("con_det_form Form is not Valid")

        return redirect('/SMS/enquirynote_list')


# Delete enquirynote
@login_required(login_url='login_page')
def enquirynote_delete(request, enquirynote_id):
    enquirynote = EnquirynoteInfo.objects.get(pk=enquirynote_id)
    enquiry_num = enquirynote.en_enquirynumber
    reason = request.POST.get('deletion_reason', 'No reason provided')

    # Create deletion log
    DeletionLog.objects.create(
        dl_model_name='EnquirynoteInfo',
        dl_record_id=enquirynote_id,
        dl_record_identifier=enquiry_num,
        dl_deleted_by=request.user,
        dl_reason=reason
    )

    # Perform cascading deletes manually as required by the existing logic
    consignment_num_list = list(
        ConsignmentdetailInfo.objects.filter(co_enquirynumber=enquirynote_id).values_list('co_consignmentnumber',
                                                                                          flat=True))
    tripdetails_list = list(
        TripdetailInfo.objects.filter(tr_enquirynumber=enquirynote_id).values_list('tr_tripnumber', flat=True))

    for i in consignment_num_list:
        consignment_note = ConsignmentdetailInfo.objects.get(co_consignmentnumber=i)
        DeletionLog.objects.create(
            dl_model_name='ConsignmentdetailInfo',
            dl_record_id=consignment_note.id,
            dl_record_identifier=i,
            dl_deleted_by=request.user,
            dl_reason=f"Cascaded delete from Enquiry {enquiry_num}. Reason: {reason}"
        )
        consignment_note.delete()

    # Cascade delete Enquirynotevehicle
    env_list = Enquirynotevehicle.objects.filter(env_enquirynumber=enquirynote_id)
    for env in env_list:
        DeletionLog.objects.create(
            dl_model_name='Enquirynotevehicle',
            dl_record_id=env.id,
            dl_record_identifier=str(env.id),
            dl_deleted_by=request.user,
            dl_reason=f"Cascaded delete from Enquiry {enquiry_num}. Reason: {reason}"
        )
        env.delete()

    # Cascade delete Vehicle_allotmentInfo
    va_list = Vehicle_allotmentInfo.objects.filter(va_enquirynumber=enquirynote_id)
    for va in va_list:
        DeletionLog.objects.create(
            dl_model_name='Vehicle_allotmentInfo',
            dl_record_id=va.id,
            dl_record_identifier=str(va.id),
            dl_deleted_by=request.user,
            dl_reason=f"Cascaded delete from Enquiry {enquiry_num}. Reason: {reason}"
        )
        va.delete()

    for j in tripdetails_list:
        tripdetails_note = TripdetailInfo.objects.get(tr_tripnumber=j)
        DeletionLog.objects.create(
            dl_model_name='TripdetailInfo',
            dl_record_id=tripdetails_note.id,
            dl_record_identifier=j,
            dl_deleted_by=request.user,
            dl_reason=f"Cascaded delete from Enquiry {enquiry_num}. Reason: {reason}"
        )
        tripdetails_note.delete()

    enquirynote.delete()
    messages.success(request, f"Enquiry {enquiry_num} deleted and logged successfully.")
    return redirect('/SMS/enquirynote_list')


@login_required(login_url='login_page')
def get_customer_details(request):
    customer_id = request.GET.get('customer_id')
    department_id = request.GET.get('department_id')
    try:
        customer = CustomerInfo.objects.get(id=customer_id)
        
        from ..sub_models.emailmaster_mod import Emailmaster
        qs = Emailmaster.objects.filter(em_Customer_name_id=customer_id)
        if department_id:
            dept_qs = qs.filter(Q(em_customerdepartment_id=department_id) | Q(em_customerdepartment__isnull=True))
            if dept_qs.exists():
                qs = dept_qs

        users = list(qs.exclude(em_user__isnull=True).exclude(em_user='')
                     .values_list('em_user', flat=True).distinct())

        data = {
            'customer_contact': customer.cu_contactno,
            'customer_email': customer.cu_email,
            'customer_businessmodel_id': customer.cu_businessmodel.id if customer.cu_businessmodel else None,
            'customer_businessmodel_name': str(customer.cu_businessmodel) if customer.cu_businessmodel else "",
            'users': users,
        }
        return JsonResponse(data)
    except CustomerInfo.DoesNotExist:
        return JsonResponse({'error': 'Customer not found'}, status=404)


@login_required(login_url='login_page')
def fetch_enquiry_locations(request):
    enquiry_number = request.GET.get('enquiry_number', '').strip()
    if not enquiry_number:
        return JsonResponse({'error': 'Missing enquiry number'}, status=400)

    try:
        enquiry = EnquirynoteInfo.objects.select_related('en_fromlocaion', 'en_tolocation').get(id=enquiry_number)
        data = {
            'from_location_id': enquiry.en_fromlocaion.id if enquiry.en_fromlocaion else None,
            'to_location_id': enquiry.en_tolocation.id if enquiry.en_tolocation else None,
        }
        return JsonResponse(data)
    except EnquirynoteInfo.DoesNotExist:
        return JsonResponse({'error': 'Enquiry not found'}, status=404)
