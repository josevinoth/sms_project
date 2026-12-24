import time
from ..models import CustomerInfo
from datetime import datetime
from itertools import groupby
from operator import attrgetter

from django.db.models.aggregates import Sum
from django.http import JsonResponse, HttpResponse
from django.template.loader import get_template
import datetime
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.timezone import now
from django.views.decorators.csrf import csrf_exempt
from xhtml2pdf import pisa
from django.db.models import CharField, Value
from django.db.models.functions import Concat

from .send_department_email import send_department_email
from ..forms import DispatchaddForm
from django.contrib.auth.decorators import login_required
from ..models import Check_in_out, Warehouse_goods_info, Dispatch_info, GoodsPartialDispatchInfo, VehicletypeInfo


def _sync_dispatch_truck_type(dispatch):
    """Ensure dispatch_truck_type is populated from dispatch_truck_type_placed when hidden."""
    if getattr(dispatch, 'dispatch_truck_type_placed', None):
        matched_vt = VehicletypeInfo.objects.filter(vt_vehicletype=dispatch.dispatch_truck_type_placed).first()
        if matched_vt:
            dispatch.dispatch_truck_type = matched_vt
    if not getattr(dispatch, 'dispatch_truck_type_id', None):
        dispatch.dispatch_truck_type = VehicletypeInfo.objects.first()


def _get_dispatch_checkout_dt(dispatch_info):
    """Return dispatch_depature_date (timezone-aware), or now() if not set."""
    dt = getattr(dispatch_info, 'dispatch_depature_date', None) if dispatch_info else None
    if dt is None:
        return now()
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def _calc_storage_days(check_in_dt, check_out_dt):
    """Compute inclusive storage days (>= 1) between check-in and check-out datetimes."""
    if not check_in_dt or not check_out_dt:
        return 1
    in_date = timezone.localtime(check_in_dt).date() if timezone.is_aware(check_in_dt) else check_in_dt.date()
    out_date = timezone.localtime(check_out_dt).date() if timezone.is_aware(check_out_dt) else check_out_dt.date()
    return max((out_date - in_date).days + 1, 1)


def _sync_attached_goods_checkout_time(dispatch_info):
    """Sync wh_checkout_time and wh_storage_time on attached goods to dispatch_depature_date."""
    if not dispatch_info or not dispatch_info.dispatch_depature_date:
        return
    checkout_dt = _get_dispatch_checkout_dt(dispatch_info)
    attached_goods = list(Warehouse_goods_info.objects.filter(wh_dispatch_id=dispatch_info))
    for g in attached_goods:
        g.wh_checkout_time = checkout_dt
        g.wh_storage_time = _calc_storage_days(g.wh_checkin_time, checkout_dt)
    if attached_goods:
        Warehouse_goods_info.objects.bulk_update(attached_goods, ['wh_checkout_time', 'wh_storage_time'])


def _sync_dispatch_billing_type_from_goods(dispatch_info, goods_list):
    """Default dispatch_billing_truck_type from attached stock's Pre-GateIn Truck billing type."""
    if not dispatch_info or dispatch_info.dispatch_billing_truck_type_id not in (None, 3):
        return
    for g in goods_list:
        gatein = getattr(g, 'wh_gate_injob_no_id', None)
        truck = getattr(gatein, 'gatein_truck_number_n', None) if gatein else None
        billing_type = getattr(truck, 'pregatein_billing_type', None) if truck else None
        if billing_type and billing_type.id != 3:
            dispatch_info.dispatch_billing_truck_type = billing_type
            dispatch_info.save(update_fields=['dispatch_billing_truck_type'])
            break
from .general_utils import get_financial_year, generate_next_number, get_branch_code, get_session_branch_id, \
    get_base64_image
from django.contrib import messages
import cv2
import numpy as np

# from pyzbar.pyzbar import decode
qr_detector = cv2.QRCodeDetector()

from ..sub_models.loadingbay_mod import Loadingbay_Info
from .locationmaster_add_view import warehousevolme_area_calc
from io import BytesIO
from django.views.decorators.http import require_POST
from django.db.models import F, ExpressionWrapper, IntegerField
import base64
from django.core.files.base import ContentFile


# Add Dispatch Job
@transaction.atomic
@login_required(login_url='login_page')
def dispatch_add(request, dispatch_id=0):
    first_name = request.session.get('first_name')
    ses_gatein_id_nam = request.session.get('ses_gatein_id_nam')
    tot_package = request.POST.get('gatein_no_of_pkg')
    wh_job_id = ses_gatein_id_nam
    user_id = request.session.get('ses_userID')
    dispatch_list = Dispatch_info.objects.all()
    if request.method == "GET":
        if dispatch_id == 0:
            print("I am inside Get add dispatch")
            dispatch_form = DispatchaddForm()
            dispatch_form.fields['dispatch_customer'].queryset = CustomerInfo.objects.filter(cu_name__icontains='(W)').order_by('cu_name')
            context = {
                'first_name': first_name,
                'dispatch_form': dispatch_form,
                'wh_job_id': wh_job_id,
                'goods_list': Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id),
                'dispatch_list': dispatch_list,
                'user_id': user_id,
                'dispatch_id': dispatch_id,
            }
        else:
            print("I am inside get edit Dispatch")
            dispatch_info = Dispatch_info.objects.get(pk=dispatch_id)
            dispatch_form = DispatchaddForm(instance=dispatch_info)
            dispatch_form.fields['dispatch_customer'].queryset = CustomerInfo.objects.filter(cu_name__icontains='(W)').order_by('cu_name')
            dispatch_list = Dispatch_info.objects.all()
            dispatch_num_val = Dispatch_info.objects.get(pk=dispatch_id).dispatch_num
            partial_goods_ids = GoodsPartialDispatchInfo.objects.filter(
                pd_dispatch_info=dispatch_info
            ).values_list('pd_goods_id', flat=True)
            dispatch_goods_list = Warehouse_goods_info.objects.filter(
                Q(wh_dispatch_num=dispatch_num_val) | Q(wh_dispatch_id=dispatch_info) | Q(id__in=partial_goods_ids)
            ).distinct()
            request.session['ses_dispatch_id'] = dispatch_info.id
            gate_out_email_count = Dispatch_info.objects.get(pk=dispatch_id).dispatch_email_count
            context = {
                'dispatch_form': dispatch_form,
                'first_name': first_name,
                'dispatch_list': dispatch_list,
                'user_id': user_id,
                'dispatch_goods_list': dispatch_goods_list,
                'dispatch_id': dispatch_id,
                'gate_out_email_count': gate_out_email_count,
            }
        return render(request, "asset_mgt_app/dispatch_add.html", context)
    else:
        if dispatch_id == 0:
            print("I am inside post add dispatch")
            dispatch_form = DispatchaddForm(request.POST)
            dispatch_form.fields['dispatch_customer'].queryset = CustomerInfo.objects.filter(cu_name__icontains='(W)').order_by('cu_name')

            if dispatch_form.is_valid():
                # Generate Dispatch number based on financial year (Branch specific)
                fy = get_financial_year()
                branch_id = get_session_branch_id(request)
                branch_code = get_branch_code(branch_id)
                prefix = f"{fy}_{branch_code}_DSP_"
                dispatch_num_next = generate_next_number(Dispatch_info, 'dispatch_num', prefix, 6)
                instance = dispatch_form.save(commit=False)
                instance.dispatch_num = dispatch_num_next
                _sync_dispatch_truck_type(instance)
                pgo_id = request.POST.get('dispatch_pregateout_id')
                pgo_truck_id = request.POST.get('dispatch_pregateout_truck_id')
                if pgo_id:
                    instance.dispatch_pregateout_id = pgo_id
                if pgo_truck_id:
                    instance.dispatch_pregateout_truck_id = pgo_truck_id
                if request.FILES.get('dispatch_truck_mismatch_att'):
                    instance.dispatch_truck_mismatch_att = request.FILES.get('dispatch_truck_mismatch_att')
                pgo_stock_ids = request.POST.getlist('pregateout_stock_ids')
                if pgo_stock_ids:
                    from ..models import PregateoutStock
                    pgo_qs = PregateoutStock.objects.filter(pk__in=pgo_stock_ids).select_related('goods')
                    inv_list = [ps.goods.wh_goods_invoice for ps in pgo_qs if ps.goods and ps.goods.wh_goods_invoice]
                    job_list = [ps.goods.wh_job_no for ps in pgo_qs if ps.goods and ps.goods.wh_job_no]
                    instance.dispatch_invoice_list = str(list(dict.fromkeys(inv_list)))
                    instance.dispatch_job_num_list = str(list(dict.fromkeys(job_list)))
                    instance.save()
                    for ps in pgo_qs:
                        pcs_val = request.POST.get(f'disp_pcs_{ps.id}')
                        wt_val = request.POST.get(f'disp_wt_{ps.id}')
                        if pcs_val not in (None, ''):
                            ps.dispatch_qty = float(pcs_val)
                        if wt_val not in (None, ''):
                            ps.dispatch_weight = float(wt_val)
                        if pgo_truck_id:
                            ps.truck_id = pgo_truck_id
                        ps.status = 'Dispatched'
                        ps.save()
                        GoodsPartialDispatchInfo.objects.filter(
                            pd_dispatch_info=instance, pd_goods_id=ps.goods_id
                        ).update(
                            pd_dispatch_qty=ps.dispatch_qty if ps.dispatch_qty is not None else (ps.goods.wh_goods_pieces or 0),
                            pd_goods_weight=ps.dispatch_weight if ps.dispatch_weight is not None else (ps.goods.wh_goods_weight or 0),
                        )
                        if ps.goods:
                            Warehouse_goods_info.objects.filter(pk=ps.goods_id).update(
                                wh_check_in_out_id=2,
                                wh_dispatch_id=instance,
                                wh_dispatch_num=instance.dispatch_num,
                                wh_checkout_time=getattr(instance, 'dispatch_gate_out_time', None) or getattr(instance, 'dispatch_gateout_time', None) or instance.dispatch_depature_date or timezone.now(),
                            )
                else:
                    instance.save()
                if pgo_truck_id:
                    from ..models import PregateoutTruck
                    PregateoutTruck.objects.filter(pk=pgo_truck_id).update(is_dispatched=True)
                print("Form Saved")
                Dispatch_info.objects.filter(id=instance.id).update(dispatch_num=dispatch_num_next)
                messages.success(request, 'Record Updated Successfully')
                # sales_num = request.POST.get('s_sale_number')
                return redirect('/SMS/dispatch_update/' + str(instance.id))
                # return redirect(request.META['HTTP_REFERER'])
            else:
                print("Form Not Saved")
                messages.error(request, 'Record Not Updated Successfully')
                return redirect(request.META['HTTP_REFERER'])
        else:
            print("I am inside post edit dispatch")
            dispatch_info = Dispatch_info.objects.get(pk=dispatch_id)
            dispatch_form = DispatchaddForm(request.POST, instance=dispatch_info)
            dispatch_form.fields['dispatch_customer'].queryset = CustomerInfo.objects.filter(cu_name__icontains='(W)').order_by('cu_name')

            if dispatch_form.is_valid():
                dispatch = dispatch_form.save(commit=False)
                pgo_id = request.POST.get('dispatch_pregateout_id')
                pgo_truck_id = request.POST.get('dispatch_pregateout_truck_id')
                if pgo_id:
                    dispatch.dispatch_pregateout_id = pgo_id
                if pgo_truck_id:
                    dispatch.dispatch_pregateout_truck_id = pgo_truck_id
                if request.FILES.get('dispatch_truck_mismatch_att'):
                    dispatch.dispatch_truck_mismatch_att = request.FILES.get('dispatch_truck_mismatch_att')
                pgo_stock_ids = request.POST.getlist('pregateout_stock_ids')
                if pgo_stock_ids:
                    from ..models import PregateoutStock
                    pgo_qs = PregateoutStock.objects.filter(pk__in=pgo_stock_ids).select_related('goods')
                    inv_list = [ps.goods.wh_goods_invoice for ps in pgo_qs if ps.goods and ps.goods.wh_goods_invoice]
                    job_list = [ps.goods.wh_job_no for ps in pgo_qs if ps.goods and ps.goods.wh_job_no]
                    dispatch.dispatch_invoice_list = str(list(dict.fromkeys(inv_list)))
                    dispatch.dispatch_job_num_list = str(list(dict.fromkeys(job_list)))
                    for ps in pgo_qs:
                        pcs_val = request.POST.get(f'disp_pcs_{ps.id}')
                        wt_val = request.POST.get(f'disp_wt_{ps.id}')
                        if pcs_val not in (None, ''):
                            ps.dispatch_qty = float(pcs_val)
                        if wt_val not in (None, ''):
                            ps.dispatch_weight = float(wt_val)
                        if pgo_truck_id:
                            ps.truck_id = pgo_truck_id
                        ps.status = 'Dispatched'
                        ps.save()
                        GoodsPartialDispatchInfo.objects.filter(
                            pd_dispatch_info=dispatch, pd_goods_id=ps.goods_id
                        ).update(
                            pd_dispatch_qty=ps.dispatch_qty if ps.dispatch_qty is not None else (ps.goods.wh_goods_pieces or 0),
                            pd_goods_weight=ps.dispatch_weight if ps.dispatch_weight is not None else (ps.goods.wh_goods_weight or 0),
                        )
                        if ps.goods:
                            Warehouse_goods_info.objects.filter(pk=ps.goods_id).update(
                                wh_check_in_out_id=2,
                                wh_dispatch_id=dispatch,
                                wh_dispatch_num=dispatch.dispatch_num,
                                wh_checkout_time=getattr(dispatch, 'dispatch_gate_out_time', None) or getattr(dispatch, 'dispatch_gateout_time', None) or dispatch.dispatch_depature_date or timezone.now(),
                            )
                # Process driver signature
                driver_data = request.POST.get('driver_signature_data')
                if driver_data:
                    dispatch.driver_sign_b64 = driver_data
                    try:
                        if ';base64,' in driver_data:
                            format, imgstr = driver_data.split(';base64,')
                            ext = format.split('/')[-1]
                            data = ContentFile(base64.b64decode(imgstr), name=f'driver_signature.{ext}')
                            dispatch.dispatch_driver_signature = data
                    except Exception as e:
                        print(f"Error saving driver signature file: {e}")

                # Process supervisor signature
                supervisor_data = request.POST.get('supervisor_signature_data')
                if supervisor_data:
                    dispatch.supervisor_sign_b64 = supervisor_data
                    try:
                        if ';base64,' in supervisor_data:
                            format, imgstr = supervisor_data.split(';base64,')
                            ext = format.split('/')[-1]
                            data = ContentFile(base64.b64decode(imgstr), name=f'supervisor_signature.{ext}')
                            dispatch.dispatch_supervisor_signature = data
                    except Exception as e:
                        print(f"Error saving supervisor signature file: {e}")

                _sync_dispatch_truck_type(dispatch)
                dispatch.save()
                _sync_attached_goods_checkout_time(dispatch)
                print("Form Saved")
                messages.success(request, 'Record Updated Successfully')

                # Automatic Email Logic
                try:
                    if dispatch.dispatch_status_id == 5:  # Completed
                        customer = dispatch.dispatch_customer
                        if customer.cu_automatic_email == 'YES':
                            from ..sub_models.emailmaster_mod import Emailmaster
                            recipient_list = [customer.cu_email]
                            cc_list = []
                            try:
                                email_master = Emailmaster.objects.filter(
                                    em_Customer_name=customer,
                                    em_emailtype__email_type__icontains='Alert'
                                ).first()
                                if email_master and email_master.em_to_names:
                                    recipient_list = [e.strip() for e in email_master.em_to_names.split(',') if
                                                      e.strip()]
                                    if email_master.em_cc_names:
                                        cc_list = [e.strip() for e in email_master.em_cc_names.split(',') if e.strip()]
                            except Exception as em_err:
                                print(f"Error fetching Email Master for Dispatch: {em_err}")
                            message = "Dear Customer,\n\nPlease find the Gate-Out Gate Pass attached.\n\nRegards,\nBVM Warehouse Team"
                            send_gate_out_email_logic(dispatch.id, recipient_list, message, request, cc_list=cc_list)
                except Exception as e:
                    print(f"Auto-Email Error (Dispatch): {e}")

                return redirect(request.META['HTTP_REFERER'])
            else:
                print("Form Not Saved")
                messages.error(request, 'Record Not Updated Successfully')
                return redirect(request.META['HTTP_REFERER'])
    # return redirect('/SMS/dispatch_list')


# List Dispatch Job
@login_required(login_url='login_page')
def dispatch_list(request):
    first_name = request.session.get('first_name')
    dispatch_list = (Dispatch_info.objects.all()).order_by('-dispatch_created_at')
    page_number = request.GET.get('page')
    paginator = Paginator(dispatch_list, 100)
    page_obj = paginator.get_page(page_number)
    context = {
        'dispatch_list': dispatch_list,
        'first_name': first_name,
        'page_obj': page_obj,
    }
    return render(request, "asset_mgt_app/dispatch_list.html", context)


# Delete Dispatch Job
@login_required(login_url='login_page')
def dispatch_delete(request, dispatch_id):
    dispatch_del = get_object_or_404(Dispatch_info, pk=dispatch_id)
    dispatch_num = dispatch_del.dispatch_num

    GoodsPartialDispatchInfo.objects.filter(pd_dispatch_info=dispatch_del).delete()

    # Detach and reset goods BEFORE deleting Dispatch_info so on_delete=CASCADE doesn't delete stock rows
    Warehouse_goods_info.objects.filter(
        Q(wh_dispatch_id=dispatch_del) | Q(wh_dispatch_num=dispatch_num)
    ).update(
        wh_dispatch_num=None,
        wh_dispatch_id=None,
        wh_dispatch_qty=0,
        wh_check_in_out=1,
        wh_storage_time=0,
        wh_checkout_time=None,
        wh_truck_type=None,
        wh_storage_cost_total=0,
        wh_storage_cost_per_day=0,
    )

    dispatch_del.delete()
    warehousevolme_area_calc(request)
    return redirect(request.META.get('HTTP_REFERER', '/SMS/dispatch_list/'))


@login_required(login_url='login_page')
def dispatch_goods_list(request):
    first_name = request.session.get('first_name')
    dispatch_id = request.session.get('ses_dispatch_id')
    dispatch_info = Dispatch_info.objects.get(pk=dispatch_id)

    dispatch_num_val = dispatch_info.dispatch_num
    dispatch_customer = dispatch_info.dispatch_customer

    request.session['ses_dispatch_num_val'] = dispatch_num_val
    request.session['ses_dispatch_id_val'] = dispatch_id
    dispatch_master_list = list(Warehouse_goods_info.objects.filter(
        wh_customer_name=dispatch_customer,
        wh_check_in_out__in=[1, 4]
    ).select_related('wh_customer_name'))

    goods_ids = [g.id for g in dispatch_master_list]
    dispatch_aggregates = GoodsPartialDispatchInfo.objects.filter(
        pd_goods_id__in=goods_ids
    ).values('pd_goods_id').annotate(
        total=Sum('pd_dispatch_qty'),
        total_wt=Sum('pd_goods_weight')
    )
    dispatch_dict = {item['pd_goods_id']: item for item in dispatch_aggregates}

    partial_goods = GoodsPartialDispatchInfo.objects.filter(
        pd_dispatch_info=dispatch_info
    ).select_related('pd_goods')

    all_job_nos = set([g.wh_job_no for g in dispatch_master_list if g.wh_job_no])
    all_job_nos.update([entry.pd_goods.wh_job_no for entry in partial_goods if entry.pd_goods.wh_job_no])
    loadingbay_dict = {lb.lb_job_no: lb for lb in Loadingbay_Info.objects.filter(lb_job_no__in=all_job_nos)}

    filtered_master_list = []
    today_date = timezone.now().date()
    for goods in dispatch_master_list:
        aggs = dispatch_dict.get(goods.id, {'total': 0, 'total_wt': 0})
        total_dispatched = aggs['total'] or 0
        total_dispatched_weight = aggs['total_wt'] or 0

        goods.dispatched_total = total_dispatched
        goods.remaining_qty = goods.wh_goods_pieces - total_dispatched
        goods.dispatched_total_weight = total_dispatched_weight
        goods.remaining_weight = goods.wh_goods_weight - total_dispatched_weight
        goods.loadingbay = loadingbay_dict.get(goods.wh_job_no) or goods.wh_lb_job_no_id
        if not goods.loadingbay and goods.wh_gate_injob_no_id:
            goods.loadingbay = Loadingbay_Info.objects.filter(lb_job_no_id=goods.wh_gate_injob_no_id).first()

        validity_dt = goods.loadingbay.lb_validity_date if goods.loadingbay else None
        if validity_dt and timezone.localtime(validity_dt).date() < today_date:
            goods.is_expired = True
        else:
            goods.is_expired = False

        if goods.remaining_qty > 0:
            filtered_master_list.append(goods)

    dispatch_master_list = filtered_master_list

    goods_list = []
    for entry in partial_goods:
        goods = entry.pd_goods
        goods.dispatched_total = entry.pd_dispatch_qty
        goods.all_dispatch_nums = dispatch_num_val
        goods.loadingbay = loadingbay_dict.get(goods.wh_job_no) or goods.wh_lb_job_no_id
        goods_list.append(goods)

    context = {
        'goods_list': goods_list,
        'dispatch_master_list': dispatch_master_list,
        'first_name': first_name,
        'dispatch_num_val': dispatch_num_val,
        "now": timezone.now().date()
    }

    return render(request, "asset_mgt_app/dispatch_goods_list_woh.html", context)


@csrf_exempt
@login_required(login_url='login_page')
def dispatch_remove_goods(request):
    selected_stocks = request.POST.getlist('myList[]') or request.GET.getlist('myList[]')
    print('selected_stocks', selected_stocks)
    dispatch_id_val = request.session.get('ses_dispatch_id_val')
    current_dispatch = Dispatch_info.objects.get(pk=dispatch_id_val)

    if selected_stocks:
        check_in_out_1 = Check_in_out.objects.get(pk=1)

        GoodsPartialDispatchInfo.objects.filter(
            pd_goods__wh_qr_rand_num__in=selected_stocks,
            pd_dispatch_info=current_dispatch
        ).delete()

        goods_to_update = []
        goods_queryset = Warehouse_goods_info.objects.filter(wh_qr_rand_num__in=selected_stocks)
        for goods in goods_queryset:
            if goods.wh_dispatch_id == current_dispatch:
                goods.wh_dispatch_num = None
                goods.wh_dispatch_id = None
                goods.wh_dispatch_qty = 0
                goods.wh_check_in_out = check_in_out_1
                goods.wh_storage_time = 0
                goods.wh_checkout_time = None
                goods.wh_truck_type = None
                goods.wh_storage_cost_total = 0
                goods.wh_storage_cost_per_day = 0
                goods_to_update.append(goods)

        if goods_to_update:
            Warehouse_goods_info.objects.bulk_update(
                goods_to_update,
                ['wh_dispatch_num', 'wh_dispatch_id', 'wh_dispatch_qty', 'wh_check_in_out', 'wh_storage_time',
                 'wh_checkout_time', 'wh_truck_type', 'wh_storage_cost_total', 'wh_storage_cost_per_day']
            )

    dispatch_num_val = request.session.get('ses_dispatch_num_val')
    first_name = request.session.get('first_name')

    dispatch_invoice_job_update(dispatch_num_val)
    warehousevolme_area_calc(request)

    return JsonResponse({'status': 'success'})


@csrf_exempt
def dispatch_stock_list(request):
    myList = request.POST.getlist('myList[]') or request.GET.getlist('myList[]')
    # Return a response, for example, a JSON response
    response_data = {
        'result': 'success',
        'data': myList,
    }
    return JsonResponse(response_data)


@csrf_exempt
@login_required(login_url='login_page')
def dispatch_add_goods(request):
    dispatch_num_val = request.session.get('ses_dispatch_num_val')
    dispatch_id_val = request.session.get('ses_dispatch_id_val')
    raw_stocks = request.POST.getlist('myList[]') or request.GET.getlist('myList[]')
    selected_stocks = [str(s).strip() for s in raw_stocks if s and str(s).strip()]
    current_date = now()
    print('selected', selected_stocks)

    dispatch_info = None
    if dispatch_id_val:
        dispatch_info = Dispatch_info.objects.filter(id=dispatch_id_val).first()
    if not dispatch_info and dispatch_num_val:
        dispatch_info = Dispatch_info.objects.filter(dispatch_num=dispatch_num_val).first()

    if not dispatch_info:
        messages.error(request, 'Dispatch information not found.')
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.is_ajax():
            return JsonResponse({'status': 'error', 'message': 'Dispatch information not found.'}, status=400)
        return redirect(request.META.get('HTTP_REFERER', '/'))

    dispatch_num_val = dispatch_info.dispatch_num
    vehicle_type = dispatch_info.dispatch_truck_type

    try:
        check_in_out_instance = Check_in_out.objects.get(id=2)
    except Check_in_out.DoesNotExist:
        messages.error(request, 'Check_in_out instance with id=2 not found.')
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.is_ajax():
            return JsonResponse({'status': 'error', 'message': 'Check_in_out instance with id=2 not found.'}, status=400)
        return redirect(request.META.get('HTTP_REFERER', '/'))

    # Bulk fetch all goods in one go
    goods_queryset = list(Warehouse_goods_info.objects.filter(wh_qr_rand_num__in=selected_stocks))
    goods_ids = [g.id for g in goods_queryset]

    # Bulk fetch aggregates
    dispatch_aggregates = GoodsPartialDispatchInfo.objects.filter(
        pd_goods_id__in=goods_ids
    ).values('pd_goods_id').annotate(
        total=Sum('pd_dispatch_qty'),
        total_wt=Sum('pd_goods_weight')
    )
    dispatch_dict = {item['pd_goods_id']: item for item in dispatch_aggregates}

    goods_to_update = []

    for goods_info in goods_queryset:
        fumigation_action = goods_info.wh_fumigation_action
        fumigation_date = goods_info.wh_fumigation_date

        if str(fumigation_action) == 'BVM' and not fumigation_date:
            messages.error(request, f'Fumigation Date not entered for stock {goods_info.wh_qr_rand_num}.')
            continue  # Instead of redirecting entirely, just skip this one

        aggs = dispatch_dict.get(goods_info.id, {'total': 0, 'total_wt': 0})
        total_dispatched = aggs['total'] or 0
        total_dispatched_weight = aggs['total_wt'] or 0

        remaining_weight = goods_info.wh_goods_weight - total_dispatched_weight
        remaining_qty = goods_info.wh_goods_pieces - total_dispatched

        if remaining_qty < 0 or remaining_weight < 0:
            continue

        # Create dispatch entry with remaining quantity
        if remaining_qty > 0:
            GoodsPartialDispatchInfo.objects.update_or_create(
                pd_goods=goods_info,
                pd_dispatch_info=dispatch_info,
                defaults={
                    'pd_dispatch_qty': remaining_qty,
                    'pd_updated_by': request.user,
                    'pd_goods_weight': remaining_weight,
                }
            )

        # Update goods_info fields
        checkout_dt = _get_dispatch_checkout_dt(dispatch_info)
        goods_info.wh_dispatch_qty = total_dispatched + remaining_qty
        goods_info.wh_dispatch_num = dispatch_num_val
        goods_info.wh_dispatch_id = dispatch_info
        goods_info.wh_check_in_out = check_in_out_instance
        goods_info.wh_checkout_time = checkout_dt
        goods_info.wh_truck_type = vehicle_type

        goods_info.wh_storage_time = _calc_storage_days(goods_info.wh_checkin_time, checkout_dt)

        goods_to_update.append(goods_info)

    # Bulk update all modified goods
    Warehouse_goods_info.objects.bulk_update(
        goods_to_update,
        ['wh_check_in_out', 'wh_dispatch_num', 'wh_dispatch_id', 'wh_checkout_time', 'wh_truck_type', 'wh_storage_time',
         'wh_dispatch_qty']
    )

    Warehouse_goods_info.objects.filter(wh_dispatch_num=dispatch_num_val).update(wh_dispatch_id=dispatch_info.id)

    # Additional tasks
    dispatch_invoice_job_update(dispatch_num_val)
    warehousevolme_area_calc(request)

    print("Inside dispatch_add_goods end")
    return JsonResponse({'status': 'success'})


def dispatch_invoice_job_update(dispatch_num_val):
    print("Inside dispatch_invoice_job_update")
    dispatch_invoice_list = list(
        Warehouse_goods_info.objects.filter(wh_dispatch_num=dispatch_num_val).values_list('wh_goods_invoice',
                                                                                          flat=True).distinct())
    dispatch_job_num_list = list(
        Warehouse_goods_info.objects.filter(wh_dispatch_num=dispatch_num_val).values_list('wh_job_no',
                                                                                          flat=True).distinct())
    Dispatch_info.objects.filter(dispatch_num=dispatch_num_val).update(dispatch_invoice_list=dispatch_invoice_list)
    Dispatch_info.objects.filter(dispatch_num=dispatch_num_val).update(dispatch_job_num_list=dispatch_job_num_list)
    total_weight = \
        Warehouse_goods_info.objects.filter(wh_dispatch_num=dispatch_num_val).aggregate(Sum('wh_goods_weight'))[
            'wh_goods_weight__sum']
    total_goods = \
        Warehouse_goods_info.objects.filter(wh_dispatch_num=dispatch_num_val).aggregate(Sum('wh_goods_pieces'))[
            'wh_goods_pieces__sum']
    Dispatch_info.objects.filter(dispatch_num=dispatch_num_val).update(dispatch_total_weight=total_weight)
    Dispatch_info.objects.filter(dispatch_num=dispatch_num_val).update(dispatch_total_goods=total_goods)
    return ()


@login_required(login_url='login_page')
def qr_dispatch_decoder(request, dispatch_id):
    # Scanning QR Code from Camera Feed (OpenCV only)
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 740)

    dispatch_num_val = request.session.get('ses_dispatch_num_val')
    stock_num_val = Warehouse_goods_info.objects.get(pk=dispatch_id).wh_qr_rand_num

    while True:
        success, img = cap.read()
        if not success:
            break

        # ✅ OpenCV QR Decode
        data, points, _ = qr_detector.detectAndDecode(img)

        if data:
            text = data.strip()

            # sanitize text (same as your logic)
            t1 = text.replace("{", "")
            t2 = t1.replace("}", "")
            t3 = t2.replace("'", "")

            if points is not None:
                # QRCodeDetector returns shape (1, 4, 2)
                pts = points[0].astype(int)  # shape → (4, 2)

                # ✅ Draw QR bounding box
                cv2.polylines(img, [pts], True, (255, 255, 0), 5)

                # ✅ Text position (top-left corner)
                text_x, text_y = pts[0][0], pts[0][1] - 10
                if text_y < 10:
                    text_y = pts[0][1] + 20

                cv2.putText(
                    img,
                    text,
                    (int(text_x), int(text_y)),
                    cv2.FONT_HERSHEY_DUPLEX,
                    0.8,
                    (255, 255, 0),
                    2
                )

            # ✅ MATCHED STOCK
            if t3 == stock_num_val:
                cap.release()
                cv2.destroyAllWindows()

                dispatch_obj = Dispatch_info.objects.filter(dispatch_num=dispatch_num_val).first()
                checkout_dt = _get_dispatch_checkout_dt(dispatch_obj)
                Warehouse_goods_info.objects.filter(pk=dispatch_id).update(
                    wh_check_in_out=2,
                    wh_dispatch_num=dispatch_num_val,
                    wh_checkout_time=checkout_dt
                )

                messages.success(request, 'Stock Matching. Approved for Dispatch')

                goods = Warehouse_goods_info.objects.get(pk=dispatch_id)
                date_diff_days = _calc_storage_days(goods.wh_checkin_time, goods.wh_checkout_time)

                Warehouse_goods_info.objects.filter(pk=dispatch_id).update(
                    wh_storage_time=date_diff_days
                )

                return redirect(request.META['HTTP_REFERER'])

            # ❌ NOT MATCHED
            else:
                cap.release()
                cv2.destroyAllWindows()
                messages.error(request, 'Stock Not Matching')
                return redirect(request.META['HTTP_REFERER'])

        cv2.imshow("QR Scanner", img)

        # ESC to exit
        if cv2.waitKey(1) & 0xFF == 27:
            break

    cap.release()
    cv2.destroyAllWindows()
    return redirect(request.META['HTTP_REFERER'])


@login_required(login_url='login_page')
def dispatch_search(request):
    first_name = request.session.get('first_name')
    dispatch_number = request.GET.get('dispatch_number', '')
    job_number = request.GET.get('job_number', '')

    dispatch_list = Dispatch_info.objects.filter(
        (Q(dispatch_num__icontains=dispatch_number) | Q(dispatch_num__isnull=True)) &
        (Q(dispatch_job_num_list__icontains=job_number) | Q(dispatch_job_num_list__isnull=True))
    ).order_by('-dispatch_created_at')

    # Convert signatures to base64
    for d in dispatch_list:
        d.driver_signature_base64 = d.driver_sign_b64
        d.supervisor_signature_base64 = d.supervisor_sign_b64

    # Pagination
    page_number = request.GET.get('page')
    paginator = Paginator(dispatch_list, 50)
    page_obj = paginator.get_page(page_number)

    context = {
        'first_name': first_name,
        'page_obj': page_obj,
        'dispatch_number': dispatch_number,
        'job_number': job_number,
    }
    return render(request, "asset_mgt_app/dispatch_list.html", context)


@login_required(login_url='login_page')
def dispatch_gatepass_pdf(request, dispatch_id=0, download=False):
    dispatch_num = Dispatch_info.objects.get(id=dispatch_id).dispatch_num
    # Fetch data from the database
    wh_dispatch_details = Warehouse_goods_info.objects.filter(
        wh_dispatch_num=dispatch_num
    ).order_by('wh_goods_invoice', 'id')

    dispatch_obj = Dispatch_info.objects.filter(id=dispatch_id).select_related('dispatch_pregateout').first()
    grouped_details = []
    if dispatch_obj and dispatch_obj.dispatch_pregateout and dispatch_obj.dispatch_pregateout.stocks.exists():
        for ps in dispatch_obj.dispatch_pregateout.stocks.select_related('goods__wh_gate_injob_no_id').all():
            g = ps.goods
            pcs = ps.dispatch_qty if ps.dispatch_qty is not None else (g.wh_goods_pieces or 0)
            wt = ps.dispatch_weight if ps.dispatch_weight is not None else (g.wh_goods_weight or 0)
            tot_pcs = g.wh_goods_pieces or 0
            tot_wt = g.wh_goods_weight or 0
            grouped_details.append({
                'wh_consigner': g.wh_consigner or '',
                'wh_goods_invoice': g.wh_goods_invoice or '',
                'pieces_str': f"{pcs}",
                'weight_str': f"{wt}",
                'total_weight': wt,
                'gatein_destination': g.wh_gate_injob_no_id.gatein_destination if g.wh_gate_injob_no_id else '',
                'gatein_hawb': g.wh_gate_injob_no_id.gatein_hawb if g.wh_gate_injob_no_id else '',
                'pd_dispatch_qty': pcs,
                'pd_goods__wh_goods_pieces': tot_pcs,
                'pd_goods_weight': wt,
                'pd_goods__wh_goods_weight': tot_wt,
            })
    else:
        grouped_details = list(GoodsPartialDispatchInfo.objects.filter(
        pd_dispatch_info__dispatch_num=dispatch_num
    ).annotate(
        wh_consigner=F('pd_goods__wh_consigner'),
        wh_goods_invoice=F('pd_goods__wh_goods_invoice'),
        pieces_str=Concat(
            F('pd_dispatch_qty'),
            Value('/'),
            F('pd_goods__wh_goods_pieces'),
            output_field=CharField()
        ),
        weight_str=Concat(
            F('pd_goods_weight'),
            Value('/'),
            F('pd_goods__wh_goods_weight'),
            output_field=CharField()
        ),
        total_weight=F('pd_goods__wh_goods_weight'),
        gatein_destination=F('pd_goods__wh_gate_injob_no_id__gatein_destination'),
        gatein_hawb=F('pd_goods__wh_gate_injob_no_id__gatein_hawb')
    ).values(
        'wh_consigner',
        'wh_goods_invoice',
        'pieces_str',
        'weight_str',
        'total_weight',
        'gatein_destination',
        'gatein_hawb',
        'pd_dispatch_qty',
        'pd_goods__wh_goods_pieces',
        'pd_goods_weight',
        'pd_goods__wh_goods_weight'
    ))

    for d in grouped_details:
        if d.get('wh_goods_invoice'):
            d['wh_goods_invoice'] = str(d['wh_goods_invoice']).replace('/', '/<br>')
    if not grouped_details:
        goods_qs = Warehouse_goods_info.objects.filter(Q(wh_dispatch_num=dispatch_num) | Q(wh_dispatch_id=dispatch_id)).select_related('wh_gate_injob_no_id').order_by('wh_goods_invoice', 'id')
        if goods_qs.exists():
            for g in goods_qs:
                pcs = g.wh_goods_pieces or 0
                wt = g.wh_goods_weight or 0
                grouped_details.append({
                    'wh_consigner': g.wh_consigner or '',
                    'wh_goods_invoice': g.wh_goods_invoice or '',
                    'pieces_str': f"{pcs}/{pcs}",
                    'weight_str': f"{wt}/{wt}",
                    'total_weight': wt,
                    'gatein_destination': g.wh_gate_injob_no_id.gatein_destination if g.wh_gate_injob_no_id else '',
                    'gatein_hawb': g.wh_gate_injob_no_id.gatein_hawb if g.wh_gate_injob_no_id else '',
                    'pd_dispatch_qty': pcs,
                    'pd_goods__wh_goods_pieces': pcs,
                    'pd_goods_weight': wt,
                    'pd_goods__wh_goods_weight': wt,
                })
        else:
            dispatch_obj = Dispatch_info.objects.filter(id=dispatch_id).select_related('dispatch_pregateout').first()
            if dispatch_obj and dispatch_obj.dispatch_pregateout:
                for ps in dispatch_obj.dispatch_pregateout.stocks.select_related('goods__wh_gate_injob_no_id').all():
                    g = ps.goods
                    pcs = ps.dispatch_qty if ps.dispatch_qty is not None else (g.wh_goods_pieces or 0)
                    wt = ps.dispatch_weight if ps.dispatch_weight is not None else (g.wh_goods_weight or 0)
                    tot_pcs = g.wh_goods_pieces or 0
                    tot_wt = g.wh_goods_weight or 0
                    grouped_details.append({
                        'wh_consigner': g.wh_consigner or '',
                        'wh_goods_invoice': g.wh_goods_invoice or '',
                        'pieces_str': f"{pcs}",
                        'weight_str': f"{wt}",
                        'total_weight': tot_wt,
                        'gatein_destination': g.wh_gate_injob_no_id.gatein_destination if g.wh_gate_injob_no_id else '',
                        'gatein_hawb': g.wh_gate_injob_no_id.gatein_hawb if g.wh_gate_injob_no_id else '',
                        'pd_dispatch_qty': pcs,
                        'pd_goods__wh_goods_pieces': tot_pcs,
                        'pd_goods_weight': wt,
                        'pd_goods__wh_goods_weight': tot_wt,
                    })

    total_dispatch_qty = sum(d['pd_dispatch_qty'] for d in grouped_details)
    total_pieces_sum = sum(d['pd_goods__wh_goods_pieces'] for d in grouped_details)

    total_dispatch_weight = sum(d['pd_goods_weight'] for d in grouped_details)
    total_weight_sum = sum(d['pd_goods__wh_goods_weight'] for d in grouped_details)

    if dispatch_obj and dispatch_obj.dispatch_total_goods is not None:
        total_dispatch_qty = dispatch_obj.dispatch_total_goods
    if dispatch_obj and dispatch_obj.dispatch_total_weight is not None:
        total_dispatch_weight = dispatch_obj.dispatch_total_weight

    total_packages_str = f"{int(total_dispatch_qty)}/{int(total_pieces_sum)}"
    total_weight_str = f"{total_dispatch_weight}/{total_weight_sum}"

    dispatch_details = Dispatch_info.objects.filter(dispatch_num=dispatch_num).order_by('-id')
    wh_location = Warehouse_goods_info.objects.filter(wh_dispatch_num=dispatch_num).values_list('wh_branch__loc_name',
                                                                                                flat=True).order_by(
        'id').first()
    for d in dispatch_details:
        d.driver_signature_base64 = d.driver_sign_b64 or get_base64_image(d.dispatch_driver_signature)
        d.supervisor_signature_base64 = d.supervisor_sign_b64 or get_base64_image(d.dispatch_supervisor_signature)
    context = {
        'dispatch_details': dispatch_details,
        'grouped_dispatch_details': grouped_details,
        'wh_dispatch_details': wh_dispatch_details,
        'wh_location': wh_location,
        'total_packages_str': total_packages_str,
        'total_weight_str': total_weight_str,
    }

    for d in grouped_details:
        if d.get('wh_goods_invoice'):
            d['wh_goods_invoice'] = str(d['wh_goods_invoice']).replace('/', '/<br>')

    if not (dispatch_obj and dispatch_obj.dispatch_pregateout):
        dispatch_invoice_job_update(dispatch_num)
    template_path = 'asset_mgt_app/wh_gate_pass.html'

    # Render HTML
    template = get_template(template_path)
    html = template.render(context)

    # Generate PDF in memory
    pdf_buffer = BytesIO()
    pisa_status = pisa.CreatePDF(html, dest=pdf_buffer)

    if pisa_status.err:
        raise ValueError('Error generating PDF')

    # Get the PDF data as bytes
    pdf_buffer.seek(0)  # Move the pointer to the beginning
    pdf_data = pdf_buffer.read()
    pdf_buffer.close()

    if download:
        # Return the PDF as a downloadable file in the HTTP response
        response = HttpResponse(pdf_data, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="WH_Gate_Pass_{dispatch_num}.pdf"'
        return response

    return pdf_data  # Return raw PDF data for use in email attachment


@login_required(login_url='login_page')
def dispatch_gatepass_pdf_download(request, dispatch_id):
    return dispatch_gatepass_pdf(request, dispatch_id, download=True)


@login_required(login_url='login_page')
def dispatch_goods_back(request):
    dispatch_id = request.session.get('ses_dispatch_id')

    return redirect('/SMS/dispatch_update/' + str(dispatch_id))


def send_gate_out_email_logic(dispatch_id, recipient_list, message, request=None, cc_list=None):
    dispatch = Dispatch_info.objects.get(pk=dispatch_id)
    dispatch_number = dispatch.dispatch_num
    subject = f"{dispatch_number}_Gate-Out Alert"

    # Generate PDF (using existing function)
    pdf_data = dispatch_gatepass_pdf(request, dispatch_id)
    file_name = f"WH_Gate_Pass_{dispatch_number}.pdf"

    formatted_message = message.replace('\n', '<br>')

    send_department_email('warehouse', subject, formatted_message, recipient_list, pdf_data, 'application/pdf',
                          file_name, cc_list=cc_list)

    # Update email count
    Dispatch_info.objects.filter(pk=dispatch_id).update(dispatch_email_count=F('dispatch_email_count') + 1)


@login_required(login_url='login_page')
def gate_out_email(request, dispatch_id=0):
    if request.method == 'POST':
        recipient = request.POST.get('recipient')
        message = request.POST.get('message', '')
        recipient_list = [email.strip() for email in recipient.split(',') if email.strip()]
        dispatch_id = request.session.get('ses_dispatch_id')

        send_gate_out_email_logic(dispatch_id, recipient_list, message, request)

        messages.success(request, "Gate-Out E-mail sent successfully.")
        return redirect(request.META['HTTP_REFERER'])
    else:
        messages.error(request, 'Invalid input in the email form.')
    return redirect(request.META['HTTP_REFERER'])


@require_POST
@login_required(login_url='login_page')
def dispatch_partial_goods(request):
    goods_id = request.POST.get('goods_id')
    dispatch_qty = float(request.POST.get('dispatch_qty'))
    dispatch_weight = float(request.POST.get('dispatch_weight') or 0)

    goods = Warehouse_goods_info.objects.get(id=goods_id)
    dispatch_num_val = request.session.get('ses_dispatch_num_val')
    dispatch_info = Dispatch_info.objects.get(dispatch_num=dispatch_num_val)

    total_dispatched = GoodsPartialDispatchInfo.objects.filter(pd_goods=goods).aggregate(
        total=Sum('pd_dispatch_qty')
    )['total'] or 0

    remaining_qty = goods.wh_goods_pieces - total_dispatched

    if dispatch_qty > remaining_qty:
        return JsonResponse({'error': 'Cannot dispatch more than remaining quantity'}, status=400)

    # Create a dispatch log record
    GoodsPartialDispatchInfo.objects.create(
        pd_goods=goods,
        pd_dispatch_qty=dispatch_qty,
        pd_dispatch_info=dispatch_info,
        pd_updated_by=request.user,
        pd_goods_weight=dispatch_weight
    )
    goods.wh_dispatch_num = dispatch_info.dispatch_num
    goods.wh_dispatch_id = dispatch_info
    current_checkout = _get_dispatch_checkout_dt(dispatch_info)
    goods.wh_checkout_time = current_checkout
    if goods.wh_checkin_time:
        goods.wh_storage_time = _calc_storage_days(goods.wh_checkin_time, current_checkout)

    new_total_dispatched = total_dispatched + dispatch_qty
    if new_total_dispatched >= goods.wh_goods_pieces:
        goods.wh_dispatch_qty = goods.wh_goods_pieces
        goods.wh_check_in_out = Check_in_out.objects.get(id=2)
    else:
        goods.wh_dispatch_qty = new_total_dispatched
        goods.wh_check_in_out = Check_in_out.objects.get(id=4)

    goods.save()
    return JsonResponse({'message': f'{dispatch_qty} units dispatched successfully.'})


@csrf_exempt
@login_required(login_url='login_page')
def dispatch_upload_attachment(request, pk, att_type):
    if request.method == 'POST' and request.FILES.get('attachment'):
        instance = get_object_or_404(Dispatch_info, pk=pk)
        uploaded_file = request.FILES['attachment']

        if att_type == 'gatepass':
            instance.dispatch_gatepass_att = uploaded_file

        instance.save()
        messages.success(request, 'Attachment uploaded successfully.')
    else:
        messages.error(request, 'Attachment upload failed. Please try again.')

    return redirect(request.META.get('HTTP_REFERER', 'gatein_list'))


@csrf_exempt
@login_required(login_url='login_page')
def dispatch_delete_attachment(request, pk, att_type):
    if request.method == 'POST':
        instance = get_object_or_404(Dispatch_info, pk=pk)

        if att_type == 'gatepass' and instance.dispatch_gatepass_att:
            instance.dispatch_gatepass_att.delete(save=False)
            instance.dispatch_gatepass_att = None

        instance.save()
        messages.success(request, 'Attachment deleted successfully.')

    return redirect(request.META.get('HTTP_REFERER', 'gatein_list'))


from django.http import JsonResponse
from django.urls import reverse
from django.db.models import Q


@login_required(login_url='login_page')
def dispatch_list_ajax(request):
    draw = int(request.GET.get('draw', 1))
    start = int(request.GET.get('start', 0))
    length = int(request.GET.get('length', 10))
    search_value = request.GET.get('search[value]', '')
    dispatch_number = request.GET.get('dispatch_number', '')
    job_number = request.GET.get('job_number', '')

    queryset = Dispatch_info.objects.select_related(
        'dispatch_customer', 'dispatch_status', 'dispatch_updated_by'
    ).all()

    if dispatch_number:
        queryset = queryset.filter(dispatch_num__icontains=dispatch_number)

    if job_number:
        queryset = queryset.filter(dispatch_job_num_list__icontains=job_number)

    if search_value:
        queryset = queryset.filter(
            Q(dispatch_num__icontains=search_value) |
            Q(dispatch_pregateout__pregateout_id__icontains=search_value) |
            Q(dispatch_customer__cu_name__icontains=search_value) |
            Q(dispatch_transporter__icontains=search_value) |
            Q(dispatch_truck_number__icontains=search_value) |
            Q(dispatch_invoice_list__icontains=search_value) |
            Q(dispatch_job_num_list__icontains=search_value)
        )

    total_records = Dispatch_info.objects.count()
    filtered_records = queryset.count()

    # Ordering
    order_column_index = request.GET.get('order[0][column]', 0)
    order_dir = request.GET.get('order[0][dir]', 'desc')

    columns = [
        'id', 'dispatch_created_at', 'dispatch_num', 'dispatch_pregateout__pregateout_id', 'id', 'dispatch_customer__cu_name',
        'dispatch_transporter', 'dispatch_truck_number', 'dispatch_truck_type',
        'dispatch_cargo_picked', 'dispatch_sticker_pasted_bvm', 'dispatch_invoice_list',
        'dispatch_job_num_list', 'dispatch_status__status_title', 'dispatch_updated_by__username',
        'dispatch_updated_at', 'id'
    ]
    if int(order_column_index) < len(columns):
        order_by = columns[int(order_column_index)]
        if order_dir == 'desc':
            order_by = f"-{order_by}"
        queryset = queryset.order_by(order_by)

    data = []
    for item in queryset[start:start + length]:
        update_url = reverse('dispatch_update', args=[item.id])
        delete_url = reverse('dispatch_delete', args=[item.id])
        gatepass_url = reverse('dispatch_gatepass_pdf_download', args=[item.id])
        csrf_token = request.COOKIES.get('csrftoken', '')

        edit_btn = f'''<div class="d-flex justify-content-center gap-1">
            <a class="btn btn-submit" style="background: linear-gradient(135deg, #fbbf24, #f59e0b); border: none; color: white; width: 34px; height: 34px; display: inline-flex; align-items: center; justify-content: center; border-radius: 8px;" href="{update_url}" >
                <i class="far fa-edit"></i>
            </a>
        </div>'''

        delete_btn = f'''<form action="{delete_url}" method="post" onclick="return confirm('Are you sure you want to delete this Dispatch record?');" style="margin:0; display:inline;">
            <input type="hidden" name="csrfmiddlewaretoken" value="{csrf_token}">
            <button type="submit" class="btn btn-outline-danger" style="border-radius: 8px; width: 34px; height: 34px; display: inline-flex; align-items: center; justify-content: center; padding: 0;">
                <i class="fas fa-trash-alt"></i>
            </button>
        </form>'''

        has_driver_sign = bool(item.dispatch_driver_signature or (item.driver_sign_b64 and str(item.driver_sign_b64).strip()))
        has_supervisor_sign = bool(item.dispatch_supervisor_signature or (item.supervisor_sign_b64 and str(item.supervisor_sign_b64).strip()))

        if has_driver_sign and has_supervisor_sign:
            gatepass = f'''<div class="d-flex justify-content-center gap-1">
                <a class="btn" style="background: #fbbf24; color: white; width: 34px; height: 34px; display: inline-flex; align-items: center; justify-content: center; border-radius: 8px;" href="{gatepass_url}" target="_blank" title="Download Gate Pass">
                    <i class="fas fa-luggage-cart"></i>
                </a>
            </div>'''
        else:
            gatepass = f'''<div class="d-flex justify-content-center gap-1">
                <button class="btn" style="background: #d1d5db; color: white; width: 34px; height: 34px; display: inline-flex; align-items: center; justify-content: center; border-radius: 8px; border: none;" disabled title="Both Driver and Supervisor signatures required">
                    <i class="fas fa-luggage-cart"></i>
                </button>
            </div>'''

        data.append({
            'edit': edit_btn,
            'dispatch_created_at': timezone.localtime(item.dispatch_created_at).strftime(
                '%Y-%m-%d %H:%M:%S') if item.dispatch_created_at else '',
            'dispatch_num': item.dispatch_num or '',
            'dispatch_pregateout': item.dispatch_pregateout.pregateout_id if getattr(item, 'dispatch_pregateout', None) else '',
            'gatepass': gatepass,
            'dispatch_customer': str(item.dispatch_customer.cu_name) if hasattr(item,
                                                                                'dispatch_customer') and item.dispatch_customer else 'None',
            'dispatch_transporter': str(item.dispatch_transporter) if item.dispatch_transporter else 'None',
            'dispatch_truck_number': item.dispatch_truck_number or '',
            'dispatch_truck_type': str(item.dispatch_truck_type) if item.dispatch_truck_type else '',
            'dispatch_cargo_picked': str(item.dispatch_cargo_picked) if item.dispatch_cargo_picked else '',
            'dispatch_sticker_pasted_bvm': str(
                item.dispatch_sticker_pasted_bvm) if item.dispatch_sticker_pasted_bvm else '',
            'dispatch_invoice_list': f'<div class="scrollable-cell">{(str(list(dict.fromkeys(ps.goods.wh_goods_invoice for ps in item.dispatch_pregateout.stocks.select_related("goods").all() if ps.goods and ps.goods.wh_goods_invoice))) if (not item.dispatch_invoice_list or item.dispatch_invoice_list == "[]") and getattr(item, "dispatch_pregateout", None) else (item.dispatch_invoice_list or ""))}</div>',
            'dispatch_job_num_list': f'<div class="scrollable-cell">{(str(list(dict.fromkeys(ps.goods.wh_job_no for ps in item.dispatch_pregateout.stocks.select_related("goods").all() if ps.goods and ps.goods.wh_job_no))) if (not item.dispatch_job_num_list or item.dispatch_job_num_list == "[]") and getattr(item, "dispatch_pregateout", None) else (item.dispatch_job_num_list or ""))}</div>',
            'dispatch_status': str(item.dispatch_status.status_title) if hasattr(item,
                                                                                 'dispatch_status') and item.dispatch_status else 'None',
            'dispatch_updated_by': str(item.dispatch_updated_by) if item.dispatch_updated_by else 'None',
            'dispatch_updated_at': timezone.localtime(item.dispatch_updated_at).strftime(
                '%b %d, %Y') if item.dispatch_updated_at else '',
            'delete': delete_btn
        })

    return JsonResponse({
        'draw': draw,
        'recordsTotal': total_records,
        'recordsFiltered': filtered_records,
        'data': data
    })
