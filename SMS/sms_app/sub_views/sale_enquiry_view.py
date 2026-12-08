from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import render, redirect

from ..forms import SaleEnquiryForm
from ..models import SaleEnquiry, SaleEnquiryTransportLane, RoleInfo, User_extInfo, SalesmultipleitemInfo, Mc_vehicletype, Places, VehicletypeInfo, VehiclecategoryInfo, Trans_info
from .general_utils import get_financial_year, generate_next_number, get_branch_code, get_session_branch_id
from ..sub_models.customer_mod import CustomerInfo

@login_required(login_url='login_page')
def sale_enquiry_list(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    user_ext = User_extInfo.objects.filter(user=user_id).first()
    role = user_ext.emp_role if user_ext else None
    role_info = RoleInfo.objects.filter(role_name=role).first() if role else None
    role_id = role_info.id if role_info else 1

    sale_enquiry_query = SaleEnquiry.objects.select_related(
        'customer_name', 'enquiry_source', 'branch', 'created_by', 'updated_by'
    )

    if role_id not in [1, 3]:
        from django.db.models import Q
        from django.contrib.auth.models import User
        try:
            user = User.objects.get(pk=user_id)
            current_user_name = f"{user.first_name} {user.last_name}".strip() or user.username
            sale_enquiry_query = sale_enquiry_query.filter(Q(created_by=user_id) | Q(assigned_to=current_user_name))
        except User.DoesNotExist:
            sale_enquiry_query = sale_enquiry_query.filter(created_by=user_id)

    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')

    if from_date:
        sale_enquiry_query = sale_enquiry_query.filter(enquiry_date_time__date__gte=from_date)
    if to_date:
        sale_enquiry_query = sale_enquiry_query.filter(enquiry_date_time__date__lte=to_date)

    enquiry_list = sale_enquiry_query.order_by('-created_at')

    page_number = request.GET.get('page')
    paginator = Paginator(enquiry_list, 50)
    page_obj = paginator.get_page(page_number)

    # Efficient batch quote fetching for the current page only
    enquiry_ids = [e.id for e in page_obj]
    if enquiry_ids:
        from collections import defaultdict
        quotes = SalesmultipleitemInfo.objects.filter(
            sm_enquiry_num_id__in=enquiry_ids
        ).select_related('sm_quote_status').order_by('sm_enquiry_num_id', '-sm_updated_at')

        quotes_by_enquiry = defaultdict(list)
        for q in quotes:
            quotes_by_enquiry[q.sm_enquiry_num_id].append(q)

        for enquiry in page_obj:
            eq_quotes = quotes_by_enquiry.get(enquiry.id, [])
            enquiry.quote_count = len(eq_quotes)
            enquiry.latest_quote_status = eq_quotes[0].sm_quote_status if eq_quotes else '-'
    
    context = {
        'first_name': first_name,
        'role': role,
        'page_obj': page_obj,
    }
    return render(request, "asset_mgt_app/sale_enquiry_list.html", context)


def _save_transport_lanes(enquiry_instance, post_data):
    """Save unified Transport lanes: Row 1 -> SaleEnquiry primary tr_* fields, Rows 2+ -> SaleEnquiryTransportLane."""
    cust_types = post_data.getlist('tr_lane_customer_type[]')
    veh_types = post_data.getlist('tr_lane_veh_type[]')
    veh_cats = post_data.getlist('tr_lane_veh_category[]')
    from_locs = post_data.getlist('tr_lane_from[]')
    to_locs = post_data.getlist('tr_lane_to[]')
    no_vehs = post_data.getlist('tr_lane_no_veh[]')
    avg_trips = post_data.getlist('tr_lane_trips[]')

    row_count = max(
        len(cust_types), len(veh_types), len(veh_cats), len(from_locs), len(to_locs),
        len(no_vehs), len(avg_trips), 0
    )

    parsed_rows = []
    for i in range(row_count):
        ct_raw = (cust_types[i] if i < len(cust_types) else '').strip()
        vt = (veh_types[i] if i < len(veh_types) else '').strip()
        vc = (veh_cats[i] if i < len(veh_cats) else '').strip()
        fl = (from_locs[i] if i < len(from_locs) else '').strip()
        tl = (to_locs[i] if i < len(to_locs) else '').strip()
        nv_raw = (no_vehs[i] if i < len(no_vehs) else '').strip()
        tr_raw = (avg_trips[i] if i < len(avg_trips) else '').strip()

        if not any([ct_raw, vt, vc, fl, tl, nv_raw, tr_raw]):
            continue

        parsed_rows.append({
            'ct_id': int(ct_raw) if ct_raw.isdigit() else None,
            'vt': vt,
            'vc': vc,
            'fl': fl,
            'tl': tl,
            'nv': int(nv_raw) if nv_raw.isdigit() else None,
            'tr': int(tr_raw) if tr_raw.isdigit() else None,
        })

    # Row 1 updates primary SaleEnquiry tr_* fields
    if parsed_rows:
        first = parsed_rows[0]
        enquiry_instance.tr_veh_type_req = first['vt']
        enquiry_instance.tr_veh_category = first['vc']
        enquiry_instance.tr_from = first['fl']
        enquiry_instance.tr_to = first['tl']
        enquiry_instance.tr_no_of_vehicles_req = first['nv']
        enquiry_instance.tr_no_of_avg_trips_per_month = first['tr']
        enquiry_instance.save(update_fields=[
            'tr_veh_type_req', 'tr_veh_category', 'tr_from', 'tr_to',
            'tr_no_of_vehicles_req', 'tr_no_of_avg_trips_per_month',
        ])
    else:
        enquiry_instance.tr_veh_type_req = ''
        enquiry_instance.tr_veh_category = ''
        enquiry_instance.tr_from = ''
        enquiry_instance.tr_to = ''
        enquiry_instance.tr_no_of_vehicles_req = None
        enquiry_instance.tr_no_of_avg_trips_per_month = None
        enquiry_instance.save(update_fields=[
            'tr_veh_type_req', 'tr_veh_category', 'tr_from', 'tr_to',
            'tr_no_of_vehicles_req', 'tr_no_of_avg_trips_per_month',
        ])

    # Rows 2+ saved as SaleEnquiryTransportLane
    SaleEnquiryTransportLane.objects.filter(enquiry=enquiry_instance).delete()
    lanes_to_create = []
    for sr, r in enumerate(parsed_rows[1:], start=1):
        lanes_to_create.append(
            SaleEnquiryTransportLane(
                enquiry=enquiry_instance,
                sr_no=sr,
                customer_type_id=r['ct_id'],
                veh_type=r['vt'],
                veh_category=r['vc'],
                from_location=r['fl'],
                to_location=r['tl'],
                no_of_vehicles=r['nv'],
                avg_trips_per_month=r['tr'],
            )
        )

    if lanes_to_create:
        SaleEnquiryTransportLane.objects.bulk_create(lanes_to_create)


@login_required(login_url='login_page')
def sale_enquiry_add(request, enquiry_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    role = User_extInfo.objects.get(user=user_id).emp_role
    role_id = User_extInfo.objects.get(user=user_id).emp_role.id

    if request.method == "GET":
        if enquiry_id == 0:
            form = SaleEnquiryForm()
        else:
            enquiry = SaleEnquiry.objects.get(pk=enquiry_id)
            form = SaleEnquiryForm(instance=enquiry)
            if not enquiry.rfq_closed_date and enquiry.tr_rfq_closed_date:
                form.initial['rfq_closed_date'] = enquiry.tr_rfq_closed_date
        
        context = {
            'form': form,
            'role': role,
            'role_id': role_id,
            'enquiry_id': enquiry_id,
            'first_name': first_name,
            'mc_vehicle_types': Mc_vehicletype.objects.all().order_by('mc_vehicletype'),
            'places': Places.objects.all().order_by('place_name'),
            'veh_types': VehicletypeInfo.objects.all().order_by('vt_vehicletype'),
            'veh_categories': VehiclecategoryInfo.objects.all().order_by('vc_vehiclecategory'),
            'tr_customer_types': Trans_info.objects.all(),
            'transport_lanes': enquiry.transport_lanes.all() if enquiry_id != 0 else [],
        }
        
        if enquiry_id != 0:

            context['Salesmultipleitem_list'] = SalesmultipleitemInfo.objects.filter(sm_enquiry_num=enquiry_id)
        else:
            context['Salesmultipleitem_list'] = []

        return render(request, "asset_mgt_app/sale_enquiry_add.html", context)
    else:
        if enquiry_id == 0:
            form = SaleEnquiryForm(request.POST, request.FILES)
            if form.is_valid():
                enquiry_instance = form.save(commit=False)
                if enquiry_instance.mc_vehicle_source and 'BVM' in str(enquiry_instance.mc_vehicle_source).upper():
                    dropdown_val = request.POST.get('mc_vehicle_type_select')
                    if dropdown_val:
                        enquiry_instance.mc_vehicle_type = dropdown_val
                
                fy = get_financial_year()
                branch_id = enquiry_instance.branch.id if enquiry_instance.branch else get_session_branch_id(request)
                branch_code = get_branch_code(branch_id)
                prefix = f"{fy}_{branch_code}_ENQ_"
                enquiry_instance.enquiry_id = generate_next_number(SaleEnquiry, 'enquiry_id', prefix, 6)
                
                enquiry_instance.created_by_id = user_id
                enquiry_instance.save()
                _save_transport_lanes(enquiry_instance, request.POST)
                
                messages.success(request, 'Record Saved Successfully')
                return redirect(f'/SMS/sale_enquiry_update/{enquiry_instance.id}')
            else:
                messages.error(request, 'Record Not Saved. Please Enter All Required Fields')
                for field, errors in form.errors.items():
                    for error in errors:
                        messages.error(request, f"Error in {field}: {error}")
                return redirect(request.META.get('HTTP_REFERER', '/SMS/sale_enquiry_list/'))
        else:
            enquiry = SaleEnquiry.objects.get(pk=enquiry_id)
            form = SaleEnquiryForm(request.POST, request.FILES, instance=enquiry)
            if form.is_valid():
                enquiry_instance = form.save(commit=False)
                if enquiry_instance.mc_vehicle_source and 'BVM' in str(enquiry_instance.mc_vehicle_source).upper():
                    dropdown_val = request.POST.get('mc_vehicle_type_select')
                    if dropdown_val:
                        enquiry_instance.mc_vehicle_type = dropdown_val
                enquiry_instance.updated_by_id = user_id
                enquiry_instance.save()
                _save_transport_lanes(enquiry_instance, request.POST)
                messages.success(request, 'Record Updated Successfully')
            else:
                messages.error(request, 'Record Not Saved. Please Enter All Required Fields')
                for field, errors in form.errors.items():
                    for error in errors:
                        messages.error(request, f"Error in {field}: {error}")
            return redirect(request.META.get('HTTP_REFERER', '/SMS/sale_enquiry_list/'))


@login_required(login_url='login_page')
def sale_enquiry_delete(request, enquiry_id):
    enquiry = SaleEnquiry.objects.get(pk=enquiry_id)
    enquiry.delete()
    messages.success(request, 'Record Deleted Successfully')
    return redirect('/SMS/sale_enquiry_list')


def get_customer_code(request):
    customer_id = request.GET.get('customer_id')
    if customer_id:
        try:
            customer = CustomerInfo.objects.get(pk=customer_id)
            
            # Fetch the latest sales record for this customer to get the sales number
            from ..models import SalesInfo
            latest_sale = SalesInfo.objects.filter(s_customer_name=customer).order_by('-s_created_at').first()
            sales_number = latest_sale.s_sale_number if latest_sale else ''
            
            # Prepare data to return
            data = {
                'status': 'success',
                'customer_code': customer.cu_customercode,
                'sales_number': sales_number,
                'contact_person': customer.cu_customerperson,
                'contact_no': customer.cu_contactno,
                'mail': customer.cu_email,
                'service_type': str(customer.cu_type) if customer.cu_type else '',
                'address': customer.cu_address
            }
            return JsonResponse(data)
        except CustomerInfo.DoesNotExist:
            return JsonResponse({'status': 'error', 'message': 'Customer not found'})
    return JsonResponse({'status': 'error', 'message': 'Invalid request'})

def get_sale_details(request):
    sale_number = request.GET.get('sale_number')
    if sale_number:
        try:
            from ..models import SalesInfo
            sale = SalesInfo.objects.filter(s_sale_number=sale_number).first()
            if sale:
                # If s_customer_new_name exists, it's a new customer scenario
                is_new_customer = bool(sale.s_customer_new_name)
                
                data = {
                    'status': 'success',
                    'customer_id': '' if is_new_customer else (sale.s_customer_name.id if sale.s_customer_name else ''),
                    'new_customer_name': sale.s_customer_new_name or '',
                    'customer_code': sale.s_customer_code or (sale.s_customer_name.cu_customercode if sale.s_customer_name else ''),
                    'contact_person': sale.s_Person_name or '',
                    'contact_no': sale.s_contact_no or '',
                    'mail': sale.s_email_id or '',
                    'service_type': str(sale.s_industry_type) if sale.s_industry_type else '',
                    'address': sale.s_customer_name.cu_address if sale.s_customer_name else ''
                }
                return JsonResponse(data)
            else:
                return JsonResponse({'status': 'error', 'message': 'Sale number not found'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    return JsonResponse({'status': 'error', 'message': 'Invalid request'})


@login_required(login_url='login_page')
def mc_tours_calendar_events(request):
    enquiries = SaleEnquiry.objects.filter(mc_customer_type__isnull=False)
    events = []

    STATUS_CONFIG = {
        'business won':  {
            'label': 'Business Won',
            'bg': '#10b981',
            'border': '#059669',
            'icon': 'fa-check-circle',
        },
        'in discussion': {
            'label': 'In Discussion',
            'bg': '#f59e0b',
            'border': '#d97706',
            'icon': 'fa-comments',
        },
    }

    for enq in enquiries:
        if not enq.mc_travel_date:
            continue

        quotes = SalesmultipleitemInfo.objects.filter(sm_enquiry_num=enq)
        latest_quote = quotes.order_by('-sm_updated_at').first()
        if not latest_quote or not latest_quote.sm_quote_status:
            continue

        raw_status = latest_quote.sm_quote_status.quote_status
        status_key = raw_status.strip().lower()

        if status_key not in STATUS_CONFIG:
            won_quote = quotes.filter(sm_quote_status__quote_status__iexact='Business Won').order_by('-sm_updated_at').first()
            if won_quote:
                status_key = 'business won'
            else:
                continue

        cust_name = enq.effective_customer_name
        cfg = STATUS_CONFIG[status_key]

        is_tours = False
        customer_type_name = ''
        if enq.mc_customer_type:
            customer_type_name = str(enq.mc_customer_type.tt_requirement).strip()
            if customer_type_name.lower() == 'tours':
                is_tours = True

        travel_date_str = enq.mc_travel_date.strftime('%d-%m-%Y')
        return_date_str = enq.mc_return_date.strftime('%d-%m-%Y') if enq.mc_return_date else '-'

        vehicle_info = ''
        if not is_tours:
            vehicle_source = str(enq.mc_vehicle_source) if enq.mc_vehicle_source else '-'
            vehicle_type = enq.mc_vehicle_type or '-'
            vehicle_info = f"{vehicle_source} / {vehicle_type}"

        description = (
            f"<b>[{cfg['label']}]</b><br>"
            f"Enquiry No: {enq.enquiry_id or enq.id}<br>"
            f"Customer: {cust_name}<br>"
            f"Travel Date: {travel_date_str}<br>"
            f"Return Date: {return_date_str}<br>"
            f"From: {enq.mc_from or '-'}<br>"
            f"To: {enq.mc_to or '-'}"
        )
        if vehicle_info:
            description += f"<br>Vehicle: {vehicle_info}"

        start_date = enq.mc_travel_date
        return_date = enq.mc_return_date

        status_slug = 'business-won' if status_key == 'business won' else 'in-discussion'

        duration_days = 1
        if return_date and return_date >= start_date:
            duration_days = (return_date - start_date).days + 1

        vehicle_src = str(enq.mc_vehicle_source.ow_ownership) if enq.mc_vehicle_source else ''
        vehicle_tp = str(enq.mc_vehicle_type or '')

        event_data = {
            'id': str(enq.id),
            'title': str(enq.enquiry_id or f"Enquiry #{enq.id}"),
            'start': start_date.isoformat(),
            'description': description,
            'url': f"/SMS/sale_enquiry_update/{enq.id}",
            'backgroundColor': cfg['bg'],
            'borderColor': cfg['border'],
            'textColor': '#ffffff',
            'allDay': True,
            'classNames': [f"fc-event-status-{status_slug}"],
            'extendedProps': {
                'status': status_key,
                'statusLabel': cfg['label'],
                'customer': cust_name,
                'customerType': customer_type_name,
                'isTours': is_tours,
                'from': enq.mc_from or '-',
                'to': enq.mc_to or '-',
                'travelDate': travel_date_str,
                'returnDate': return_date_str,
                'durationDays': duration_days,
                'vehicle': vehicle_info,
                'vehicleSource': vehicle_src,
                'vehicleType': vehicle_tp,
                'passengers': enq.mc_no_of_passengers or '-',
                'hotelReq': str(enq.mc_hotel_req or '-'),
                'packageReq': str(enq.mc_package_req or '-'),
                'remarks': str(enq.mc_remarks or ''),
                'enquiryId': enq.enquiry_id or str(enq.id),
                'icon': cfg['icon'],
            }
        }

        # FullCalendar end date is exclusive for all-day events.
        # Adding 1 day ensures the return date is visually included in the span.
        if return_date and return_date >= start_date:
            event_data['end'] = (return_date + timedelta(days=1)).isoformat()
        else:
            event_data['end'] = (start_date + timedelta(days=1)).isoformat()

        events.append(event_data)

    return JsonResponse(events, safe=False)
