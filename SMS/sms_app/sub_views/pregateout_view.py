from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from ..models import Loadingbay_Info
from django.http import JsonResponse
from ..models import (
    Pregateout_info, PregateoutTruck, PregateoutStock,
    CustomerInfo, CustomerdepartmentInfo, Stock_type, VehicletypeInfo,
    Warehouse_goods_info, MyUser
)


def _generate_pregateout_id():
    last = Pregateout_info.objects.order_by('-id').first()
    next_num = (last.id + 1) if last else 1
    return f"26-27_MAA_PGO_{next_num:06d}"


@login_required(login_url='login_page')
def pregateout_list(request):
    first_name = request.session.get('first_name')
    pregateouts = Pregateout_info.objects.select_related(
        'pregateout_customer', 'pregateout_customer_dept', 'pregateout_commodity'
    ).prefetch_related('trucks', 'stocks').order_by('-id')
    return render(request, 'asset_mgt_app/pregateout_list.html', {
        'first_name': first_name,
        'pregateouts': pregateouts,
    })


@login_required(login_url='login_page')
def pregateout_add(request, pregateout_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('user_id')
    instance = get_object_or_404(Pregateout_info, pk=pregateout_id) if pregateout_id else None

    if request.method == 'POST':
        customer_id = request.POST.get('pregateout_customer')
        if not customer_id:
            messages.error(request, 'Please select a Customer Name.')
            return redirect(request.META.get('HTTP_REFERER', 'pregateout_insert'))

        pgo = instance or Pregateout_info()
        if not pgo.pregateout_id:
            pgo.pregateout_id = request.POST.get('pregateout_id') or _generate_pregateout_id()
        pgo.pregateout_customer_id = customer_id
        pgo.pregateout_customer_model = request.POST.get('pregateout_customer_model') or ''
        dept_id = request.POST.get('pregateout_customer_dept')
        pgo.pregateout_customer_dept_id = dept_id if dept_id else None
        pgo.pregateout_shipper = request.POST.get('pregateout_shipper') or ''
        pgo.pregateout_no_of_pcs = float(request.POST.get('pregateout_no_of_pcs') or 0)
        pgo.pregateout_weight = float(request.POST.get('pregateout_weight') or 0)
        comm_id = request.POST.get('pregateout_commodity')
        pgo.pregateout_commodity_id = comm_id if comm_id else None
        pgo.pregateout_transporter = request.POST.get('pregateout_transporter') or 'BVM'
        pgo.pregateout_transporter_name = (request.POST.get('pregateout_transporter_name') or '') if pgo.pregateout_transporter == 'Customer' else ''
        pgo.pregateout_no_of_trucks = int(request.POST.get('pregateout_no_of_trucks') or 1)
        pgo.pregateout_dispatch_date = request.POST.get('pregateout_dispatch_date') or None
        pgo.pregateout_mail_recd_date = request.POST.get('pregateout_mail_recd_date') or None
        if request.FILES.get('pregateout_attachment'):
            pgo.pregateout_attachment = request.FILES.get('pregateout_attachment')
        if user_id:
            pgo.pregateout_updated_by = MyUser.objects.filter(pk=user_id).first()
        pgo.save()

        # Save trucks (only when Transporter is Customer)
        if instance:
            pgo.trucks.all().delete()
        if pgo.pregateout_transporter == 'Customer':
            truck_numbers = request.POST.getlist('truck_number[]')
            truck_types = request.POST.getlist('truck_type[]')
            for idx, t_num in enumerate(truck_numbers):
                t_num = (t_num or '').strip()
                if t_num:
                    t_type_id = truck_types[idx] if idx < len(truck_types) and truck_types[idx] else None
                    PregateoutTruck.objects.create(
                        pregateout=pgo,
                        truck_number=t_num,
                        truck_type_id=t_type_id,
                    )

        # Save selected stocks with status 'Ready for Dispatch'
        selected_stock_ids = request.POST.getlist('selected_stock_ids')
        if instance:
            pgo.stocks.all().delete()
        for gid in selected_stock_ids:
            if gid:
                pq = request.POST.get(f'partial_qty_{gid}')
                pw = request.POST.get(f'partial_wt_{gid}')
                PregateoutStock.objects.create(
                    pregateout=pgo,
                    goods_id=int(gid),
                    status='Ready for Dispatch',
                    dispatch_qty=float(pq) if pq not in (None, '') else None,
                    dispatch_weight=float(pw) if pw not in (None, '') else None,
                )

        messages.success(request, f'Pre-Gateout {pgo.pregateout_id} saved with {len(selected_stock_ids)} stock(s) Ready for Dispatch.')
        return redirect('pregateout_update', pregateout_id=pgo.id)

    customers = CustomerInfo.objects.filter(cu_name__icontains='(W)').order_by('cu_name')
    depts = CustomerdepartmentInfo.objects.all()
    commodities = Stock_type.objects.all()
    vehicle_types = VehicletypeInfo.objects.all()
    existing_trucks = list(instance.trucks.all()) if instance else []
    existing_stock_ids = list(instance.stocks.values_list('goods_id', flat=True)) if instance else []

    return render(request, 'asset_mgt_app/pregateout_add.html', {
        'first_name': first_name,
        'instance': instance,
        'next_pregateout_id': instance.pregateout_id if instance else _generate_pregateout_id(),
        'customers': customers,
        'depts': depts,
        'commodities': commodities,
        'vehicle_types': vehicle_types,
        'existing_trucks': existing_trucks,
        'existing_stock_ids': existing_stock_ids,
    })


@login_required(login_url='login_page')
def ajax_customer_checkedin_stocks(request):
    customer_id = request.GET.get('customer_id')
    if not customer_id:
        return JsonResponse({'customer_model': '', 'stocks': []})

    customer = CustomerInfo.objects.select_related('cu_businessmodel').filter(pk=customer_id).first()
    customer_model = str(customer.cu_businessmodel) if customer and customer.cu_businessmodel else ''

    pgo_id = request.GET.get('pregateout_id') or request.GET.get('pgo_id')
    partial_map = {}
    if pgo_id:
        for ps in PregateoutStock.objects.filter(pregateout_id=pgo_id):
            partial_map[ps.goods_id] = (ps.dispatch_qty, ps.dispatch_weight)

    # All Checked-In / Partially Check-Out stocks (wh_check_in_out_id in [1, 4]) plus any stocks already saved on this Pregateout
    from django.db.models import Q
    qs = Warehouse_goods_info.objects.filter(
        Q(wh_customer_name_id=customer_id, wh_check_in_out_id__in=[1, 4]) | Q(id__in=list(partial_map.keys()))
    ).distinct().order_by('-id')

    stocks = []
    for g in qs:
        pq, pw = partial_map.get(g.id, (None, None))
        stocks.append({
            'id': g.id,
            'stock_no': g.wh_qr_rand_num or f'Stock_{g.id}',
            'job_no': g.wh_job_no or '',
            'invoice_no': g.wh_goods_invoice or '',
            'shipper': g.wh_consigner or '',
            'pcs': pq if pq is not None else (g.wh_goods_pieces or 0),
            'weight': pw if pw is not None else (g.wh_goods_weight or 0),
            'total_pcs': g.wh_goods_pieces or 0,
            'total_wt': g.wh_goods_weight or 0,
            'partial_qty': pq if pq is not None else '',
            'partial_wt': pw if pw is not None else '',
            'bay': str(g.wh_bay) if g.wh_bay else '—',
            'customer_name': str(g.wh_customer_name) if g.wh_customer_name else '',
            'shipper': Loadingbay_Info.objects.filter(lb_job_no=g.wh_job_no).values_list('lb_shipper', flat=True).first() or '',
            'hawb': Loadingbay_Info.objects.filter(lb_job_no=g.wh_job_no).values_list('lb_hawb', flat=True).first() or '',
            'consignee': Loadingbay_Info.objects.filter(lb_job_no=g.wh_job_no).values_list('lb_consignee', flat=True).first() or '',
            'customer_type': customer_model or '',
            'branch': str(g.wh_branch) if g.wh_branch else '',
            'unit': str(g.wh_unit) if g.wh_unit else '',
            'stack': str(getattr(g, 'wh_stack_layer', '') or ''),
        })

    return JsonResponse({
        'customer_model': customer_model,
        'stocks': stocks,
    })


@login_required(login_url='login_page')
def ajax_customer_pregateouts(request):
    customer_id = request.GET.get('customer_id')
    if not customer_id:
        return JsonResponse({'pregateouts': []})
    qs = Pregateout_info.objects.filter(pregateout_customer_id=customer_id).order_by('-id')
    return JsonResponse({
        'pregateouts': [
            {'id': p.id, 'pregateout_id': p.pregateout_id, 'status': p.pregateout_status}
            for p in qs
        ]
    })


@login_required(login_url='login_page')
def ajax_pregateout_details(request):
    pregateout_id = request.GET.get('pregateout_id')
    if not pregateout_id:
        return JsonResponse({'trucks': [], 'stocks': []})
    pgo = Pregateout_info.objects.filter(pk=pregateout_id).first()
    if not pgo:
        return JsonResponse({'trucks': [], 'stocks': []})
    trucks = []
    if pgo.pregateout_transporter == 'Customer':
        trucks = [
            {
                'id': t.id,
                'truck_number': t.truck_number,
                'truck_type_id': t.truck_type_id or '',
                'truck_type_name': str(t.truck_type) if t.truck_type else '',
                'is_dispatched': t.is_dispatched,
            }
            for t in pgo.trucks.select_related('truck_type').all()
        ]
    stocks = []
    stock_qs = pgo.stocks.filter(status='Ready for Dispatch').select_related('goods')
    if not stock_qs.exists():
        stock_qs = pgo.stocks.all().select_related('goods')
    for ps in stock_qs:
        g = ps.goods
        stocks.append({
            'ps_id': ps.id,
            'goods_id': g.id,
            'stock_no': g.wh_qr_rand_num or f'Stock_{g.id}',
            'job_no': g.wh_job_no or '',
            'invoice_no': g.wh_goods_invoice or '',
            'pcs': ps.dispatch_qty if ps.dispatch_qty is not None else (g.wh_goods_pieces or 0),
            'weight': ps.dispatch_weight if ps.dispatch_weight is not None else (g.wh_goods_weight or 0),
            'status': ps.status,
            'customer_name': str(g.wh_customer_name) if g.wh_customer_name else '',
            'hawb': Loadingbay_Info.objects.filter(lb_job_no=g.wh_job_no).values_list('lb_hawb', flat=True).first() or '',
            'consigner': Loadingbay_Info.objects.filter(lb_job_no=g.wh_job_no).values_list('lb_shipper', flat=True).first() or '',
            'consignee': Loadingbay_Info.objects.filter(lb_job_no=g.wh_job_no).values_list('lb_consignee', flat=True).first() or '',
            'customer_type': str(g.wh_customer_name.cu_businessmodel) if g.wh_customer_name and getattr(g.wh_customer_name, 'cu_businessmodel', None) else '',
            'branch': str(g.wh_branch) if g.wh_branch else '',
            'unit': str(g.wh_unit) if g.wh_unit else '',
            'bay': str(g.wh_bay) if g.wh_bay else '',
            'stack': str(getattr(g, 'wh_stack_layer', '') or ''),
            'checkout_time': timezone.localtime(g.wh_checkout_time).strftime('%b %d, %Y, %I:%M %p') if g.wh_checkout_time else '',
            'goods_status': str(g.wh_check_in_out) if g.wh_check_in_out else ps.status,
        })
    return JsonResponse({'trucks': trucks, 'stocks': stocks, 'transporter': pgo.pregateout_transporter_name or ''})


@login_required(login_url='login_page')
def ajax_email_master_alert(request):
    from ..sub_models.emailmaster_mod import Emailmaster
    customer_id = request.GET.get('customer_id')
    if not customer_id:
        return JsonResponse({'to': '', 'cc': ''})
    em = Emailmaster.objects.filter(em_Customer_name_id=customer_id).order_by('-id').first()
    return JsonResponse({
        'to': em.em_to_names or '' if em else '',
        'cc': em.em_cc_names or '' if em else '',
    })
