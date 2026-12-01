import datetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from ..models import TripdetailInfo, Trip_closure_files_Info, Vehicle_allotmentInfo
from ..forms import TripSettlementForm, TripclosurefilesForm
from ..sub_models.trip_status_mod import Tripstatusinfo
from django.core.paginator import Paginator
from django.utils import timezone
from django.db.models import Q, Exists, OuterRef
from .invoice_documents_view import sync_closure_files_to_invoice
from .general_utils import is_admin_user, get_allowed_next_statuses
from ..models import TransInvoiceInfo, User_extInfo

EDITABLE_SETTLEMENT_FIELDS = frozenset([
    'tc_financestatus', 'tr_iou', 'tc_parkingcost',
    'tc_tollcost', 'tc_loadingcost', 'tc_unloadingcost',
    'tc_weighmentcost', 'tc_handlingcost', 'tc_supervisorcost',
    'tc_haltingcost', 'tc_no_of_days_halting', 'tc_total_halting_cost', 'tc_rtocost', 'tc_betacost',
    'tc_cancellation', 'tc_parkingcost_check', 'tc_tollcost_check',
    'tc_loadingcost_check', 'tc_unloadingcost_check', 'tc_weighmentcost_check',
    'tc_supervisorcost_check', 'tc_handlingcost_check', 'tc_haltingcost_check',
    'tc_total_halting_cost_check', 'tc_rtocost_check', 'tc_betacost_check',
    'tc_cancellation_check',
])


@login_required
def trip_settlement_view(request):
    veh_no = request.GET.get('veh_no', '').strip()
    date_from = request.GET.get('date_from', '').strip() or '2026-05-01'
    date_to = request.GET.get('date_to', '').strip()

    return render(request, "asset_mgt_app/trip_settlement.html", {
        'veh_no': veh_no,
        'date_from': date_from[:10],
        'date_to': date_to[:10] if date_to else '',
    })


@login_required
def trip_settlement_list_ajax_view(request):
    try:
        draw = int(request.GET.get('draw', 1))
        start = int(request.GET.get('start', 0))
        length = int(request.GET.get('length', 10))

        veh_no = request.GET.get('veh_no', '').strip()
        date_from = request.GET.get('date_from', '').strip() or '2026-05-01'
        date_to = request.GET.get('date_to', '').strip()
        search_value = request.GET.get('search[value]', '').strip()

        base_qs = TripdetailInfo.objects.filter(
            # Path 1: Cancellation with Billing — any category (including Empty and Business Empty), with or without consignment
            # Check BOTH tr_operational_status (permanent) and tc_financestatus (fallback)
            Q(tr_operational_status_id=10) |
            (Q(tr_operational_status_id__isnull=True) & Q(tc_financestatus_id=10)) |
            # Path 2: Normal Trip Closed (status 4) — ONLY Business category (1)
            (
                Q(tc_financestatus_id=4) & Q(tr_category_id=1)
            )
        )

        if veh_no:
            base_qs = base_qs.filter(tr_vehiclenumber__icontains=veh_no)

        if date_from:
            try:
                dt_from = datetime.datetime.strptime(date_from[:10], "%Y-%m-%d")
                aware_from = timezone.make_aware(dt_from)
                # Include trips with no pickup date (e.g. cancelled) by falling back to tr_departeddate
                base_qs = base_qs.filter(
                    Q(tr_departeddate_pickup__gte=aware_from) |
                    (Q(tr_departeddate_pickup__isnull=True) & Q(tr_departeddate__gte=aware_from))
                )
            except ValueError:
                base_qs = base_qs.filter(
                    Q(tr_departeddate_pickup__gte=date_from) |
                    (Q(tr_departeddate_pickup__isnull=True) & Q(tr_departeddate__gte=date_from))
                )
        if date_to:
            try:
                dt_to = datetime.datetime.strptime(f"{date_to[:10]} 23:59:59", "%Y-%m-%d %H:%M:%S")
                aware_to = timezone.make_aware(dt_to)
                base_qs = base_qs.filter(
                    Q(tr_departeddate_pickup__lte=aware_to) |
                    (Q(tr_departeddate_pickup__isnull=True) & Q(tr_departeddate__lte=aware_to))
                )
            except ValueError:
                base_qs = base_qs.filter(
                    Q(tr_departeddate_pickup__lte=f"{date_to} 23:59:59") |
                    (Q(tr_departeddate_pickup__isnull=True) & Q(tr_departeddate__lte=f"{date_to} 23:59:59"))
                )

        # Count before search filter for recordsTotal
        records_total = base_qs.count()

        if search_value:
            filtered_qs = base_qs.filter(
                Q(tr_tripnumber__icontains=search_value) |
                Q(tr_consignmentnumber__co_consignmentnumber__icontains=search_value) |
                Q(tr_enquirynumber__en_enquirynumber__icontains=search_value) |
                Q(tr_enquirynumber__en_customername__cu_name__icontains=search_value) |
                Q(tr_vehiclenumber__icontains=search_value)
            )
            records_filtered = filtered_qs.count()
        else:
            filtered_qs = base_qs
            records_filtered = records_total

        # Ordering
        order_col = int(request.GET.get('order[0][column]', 2))
        order_dir = request.GET.get('order[0][dir]', 'desc')

        col_map = {
            0: 'tr_enquirynumber__en_enquirynumber',
            1: 'tr_consignmentnumber__co_consignmentnumber',
            2: 'tr_tripnumber',
            3: 'tr_category__category',
            4: 'tr_enquirynumber__en_customername__cu_name',
            5: 'tr_vehiclenumber',
            6: 'tr_departedlocation__place_name',
            7: 'tr_reportedlocation__place_name',
            8: 'tr_departeddate_pickup',
            9: 'tc_tripcost',
            10: 'tc_parkingcost',
            11: 'tc_tollcost',
            12: 'tc_loadingcost',
            13: 'tc_unloadingcost',
            14: 'tc_weighmentcost',
            15: 'tc_handlingcost',
            16: 'tc_total_halting_cost',
        }

        order_field = col_map.get(order_col, '-tr_tripnumber')
        if order_dir == 'desc' and not order_field.startswith('-'):
            order_field = '-' + order_field

        trip_list = filtered_qs.select_related(
            'tr_enquirynumber',
            'tr_enquirynumber__en_customername',
            'tr_enquirynumber__en_fromlocaion',
            'tr_enquirynumber__en_tolocation',
            'tr_consignmentnumber',
            'tr_category',
            'tr_departedlocation',
            'tr_reportedlocation',
            'tc_financestatus',
        ).only(
            'id',
            'tr_tripnumber',
            'tr_vehiclenumber',
            'tr_departeddate_pickup',
            'tr_operational_status_id',
            'tc_financestatus_id',
            'tc_tripcost',
            'tc_parkingcost',
            'tc_tollcost',
            'tc_loadingcost',
            'tc_unloadingcost',
            'tc_weighmentcost',
            'tc_handlingcost',
            'tc_total_halting_cost',
            'tc_haltingcost',
            'tr_enquirynumber__id',
            'tr_enquirynumber__en_enquirynumber',
            'tr_enquirynumber__en_customername__id',
            'tr_enquirynumber__en_customername__cu_name',
            'tr_enquirynumber__en_fromlocaion__id',
            'tr_enquirynumber__en_fromlocaion__place_name',
            'tr_enquirynumber__en_tolocation__id',
            'tr_enquirynumber__en_tolocation__place_name',
            'tr_consignmentnumber__id',
            'tr_consignmentnumber__co_consignmentnumber',
            'tr_category__id',
            'tr_category__category',
            'tr_departedlocation__id',
            'tr_departedlocation__place_name',
            'tr_reportedlocation__id',
            'tr_reportedlocation__place_name',
            'tc_financestatus__id',
            'tc_financestatus__status',
        ).order_by(order_field)

        # Pagination
        if length != -1:
            trip_list = trip_list[start:start + length]

        edit_url_prefix = reverse('trip_settlement_edit', args=[0]).rsplit('0/', 1)[0]
        data = []
        for trip in trip_list:
            edit_btn = f'<a class="btn btn-primary" href="{edit_url_prefix}{trip.id}/"><i class="far fa-edit"></i></a>'

            is_cancelled = (
                trip.tr_operational_status_id == 10 or
                (not trip.tr_operational_status_id and trip.tc_financestatus_id == 10)
            )

            enq = trip.tr_enquirynumber
            if is_cancelled and enq:
                from_loc = enq.en_fromlocaion.place_name if enq.en_fromlocaion else ''
                to_loc = enq.en_tolocation.place_name if enq.en_tolocation else ''
            else:
                from_loc = trip.tr_departedlocation.place_name if trip.tr_departedlocation else ''
                to_loc = trip.tr_reportedlocation.place_name if trip.tr_reportedlocation else ''

            data.append([
                str(enq) if enq else '',
                str(trip.tr_consignmentnumber) if trip.tr_consignmentnumber else '',
                str(trip.tr_tripnumber) if trip.tr_tripnumber else '',
                trip.tr_category.category if trip.tr_category else '',
                enq.en_customername.cu_name if enq and enq.en_customername else '',
                str(trip.tr_vehiclenumber) if trip.tr_vehiclenumber else '',
                from_loc,
                to_loc,
                timezone.localtime(trip.tr_departeddate_pickup).strftime("%d-%m-%Y") if trip.tr_departeddate_pickup else '',
                '' if trip.tc_tripcost is None else str(trip.tc_tripcost),
                '' if trip.tc_parkingcost is None else str(trip.tc_parkingcost),
                '' if trip.tc_tollcost is None else str(trip.tc_tollcost),
                '' if trip.tc_loadingcost is None else str(trip.tc_loadingcost),
                '' if trip.tc_unloadingcost is None else str(trip.tc_unloadingcost),
                '' if trip.tc_weighmentcost is None else str(trip.tc_weighmentcost),
                '' if trip.tc_handlingcost is None else str(trip.tc_handlingcost),
                '' if (trip.tc_total_halting_cost is None and trip.tc_haltingcost is None) else str(trip.tc_total_halting_cost or trip.tc_haltingcost or 0),
                trip.tc_financestatus.status if trip.tc_financestatus else '',
                edit_btn
            ])

        return JsonResponse({
            'draw': draw,
            'recordsTotal': records_total,
            'recordsFiltered': records_filtered,
            'data': data
        })
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        return JsonResponse({'error': str(e)})

def _configure_settlement_form(form, files_form, trip, request):
    """Configure allowed statuses and lock non-editable fields without loading full FK tables."""
    allowed_ids = get_allowed_next_statuses(trip.tc_financestatus_id, is_admin=is_admin_user(request))
    if allowed_ids is not None:
        valid_settlement_ids = [i for i in (4, 7, 9, 10, 11) if i in allowed_ids]
    else:
        valid_settlement_ids = [4, 7, 9, 10, 11]
    form.fields['tc_financestatus'].queryset = Tripstatusinfo.objects.filter(id__in=valid_settlement_ids)

    for field_name, field_obj in form.fields.items():
        if field_name not in EDITABLE_SETTLEMENT_FIELDS:
            field_obj.disabled = True
            field_obj.required = False
            # Restrict disabled FK dropdowns to the single selected row instead of loading entire tables
            if hasattr(field_obj, 'queryset'):
                current_id = getattr(trip, f"{field_name}_id", None)
                if current_id:
                    field_obj.queryset = field_obj.queryset.model.objects.filter(pk=current_id)
                else:
                    field_obj.queryset = field_obj.queryset.none()

    for field_obj in files_form.fields.values():
        field_obj.required = False

    return allowed_ids


@login_required
def trip_settlement_edit(request, trip_id):
    trip = get_object_or_404(
        TripdetailInfo.objects.select_related(
            'tr_enquirynumber',
            'tr_enquirynumber__en_customername',
            'tr_enquirynumber__en_fromlocaion',
            'tr_enquirynumber__en_tolocation',
            'tr_departedlocation',
            'tr_reportedlocation',
            'tc_financestatus',
        ),
        pk=trip_id,
    )

    # Load last file record
    files_instance = Trip_closure_files_Info.objects.filter(
        tcf_tripnumber=trip.tr_tripnumber
    ).order_by('-id').first()

    if not files_instance:
        files_instance = Trip_closure_files_Info(tcf_tripnumber=trip.tr_tripnumber)

    if request.method == "POST":
        form = TripSettlementForm(request.POST, request.FILES, instance=trip)
        files_form = TripclosurefilesForm(request.POST, request.FILES, instance=files_instance)

        allowed_ids = _configure_settlement_form(form, files_form, trip, request)

        # Validate POST transition for non-admin users
        posted_status_id = request.POST.get('tc_financestatus')
        if posted_status_id and allowed_ids is not None:
            try:
                if int(posted_status_id) not in allowed_ids:
                    messages.error(request, "Permission Denied: Non-admin users can only move trip status forward.")
                    return redirect(request.META.get('HTTP_REFERER', 'trip_settlement_view'))
            except (ValueError, TypeError):
                pass

        if form.is_valid() and files_form.is_valid():
            trip_obj = form.save(commit=False)
            if float(trip_obj.tc_haltingcost or 0) > 0:
                days = float(trip_obj.tc_no_of_days_halting or 0)
                if days <= 0:
                    days = 1.0
                trip_obj.tc_total_halting_cost = float(trip_obj.tc_haltingcost) * days
            trip_obj.tr_updated_by = request.user
            if trip_obj.tc_financestatus_id:
                trip_obj.tr_operational_status_id = trip_obj.tc_financestatus_id
            trip_obj.save()

            files_obj = files_form.save(commit=False)
            files_obj.tcf_tripnumber = trip.tr_tripnumber
            # Pre-populate POD from TripdetailInfo if still missing on save
            if not files_obj.tcf_pod and trip.tc_pod_attachment:
                from django.core.files.base import ContentFile
                try:
                    trip.tc_pod_attachment.open('rb')
                    files_obj.tcf_pod.save(
                        trip.tc_pod_attachment.name.split('/')[-1],
                        ContentFile(trip.tc_pod_attachment.read()),
                        save=False,
                    )
                except Exception as e:
                    print(f"Error copying POD: {e}")
                finally:
                    trip.tc_pod_attachment.close()
            files_obj.save()

            if trip:
                sync_closure_files_to_invoice(request, trip, files_obj)

            from .trans_invoice_view import sync_trip_charges_to_invoice
            sync_trip_charges_to_invoice(trip_obj)

            messages.success(request, "Trip settlement updated.")
            return redirect('trip_settlement_view')

    else:
        form = TripSettlementForm(instance=trip)

        # Populate Customer Name and Trip Date
        if trip.tr_enquirynumber:
            form.fields['customer_name'].initial = str(trip.tr_enquirynumber.en_customername)
        if trip.tr_departeddate_pickup:
            form.fields['trip_date'].initial = timezone.localtime(trip.tr_departeddate_pickup).strftime('%d-%m-%Y')

        files_form = TripclosurefilesForm(instance=files_instance)
        _configure_settlement_form(form, files_form, trip, request)

    # Fetch Sell value robustly from allotment
    from .tripclosure_add_view import get_allotment_sale_rate
    va_sale = get_allotment_sale_rate(trip)

    # Determine if this is a Cancellation with Billing trip
    is_cancellation_billing = (
        trip.tr_operational_status_id == 10 or
        (not trip.tr_operational_status_id and trip.tc_financestatus_id == 10)
    )

    # Use enquiry locations for cancelled trips, otherwise use trip locations
    if is_cancellation_billing and trip.tr_enquirynumber:
        from_location = str(trip.tr_enquirynumber.en_fromlocaion) if trip.tr_enquirynumber.en_fromlocaion else ''
        to_location = str(trip.tr_enquirynumber.en_tolocation) if trip.tr_enquirynumber.en_tolocation else ''
    else:
        from_location = str(trip.tr_departedlocation) if trip.tr_departedlocation else ''
        to_location = str(trip.tr_reportedlocation) if trip.tr_reportedlocation else ''

    # Check if invoiced
    from .invoice_documents_view import check_trip_is_invoiced
    is_invoiced = check_trip_is_invoiced(trip)

    user_ext = User_extInfo.objects.select_related('emp_role').only('id', 'emp_role__role_name').filter(
        user_id=request.session.get('ses_userID') or request.user.id
    ).first()
    user_role = user_ext.emp_role.role_name if user_ext and user_ext.emp_role else "User"

    return render(request, "asset_mgt_app/trip_settlement_edit.html", {
        'trip': trip,
        'tripclosure_form': form,
        'tripclosurefiles_form': files_form,
        'status_selected': trip.tc_financestatus.id if trip.tc_financestatus else None,
        'user_id': request.user.id,
        'enquiry_num': trip.tr_enquirynumber.en_enquirynumber if trip.tr_enquirynumber else '',
        'is_edit': True,
        'va_sale': va_sale,
        'is_cancellation_billing': is_cancellation_billing,
        'from_location': from_location,
        'to_location': to_location,
        'is_invoiced': is_invoiced,
        'user_role': user_role,
    })
