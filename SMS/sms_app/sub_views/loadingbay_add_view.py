from django.contrib import messages
from django.shortcuts import render, redirect
from ..forms import LoadingbayddForm,LoadingbayImagesForm
from django.contrib.auth.decorators import login_required
from ..models import WhratemasterInfo,CustomerInfo,Gatein_info,Loadingbay_Info,DamagereportInfo,Warehouse_goods_info,Loadingbayimages_Info,Currency_type
from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpResponse
import json

# Add WH Job
@login_required(login_url='login_page')
def loadingbay_add(request, loadingbay_id=0):
    first_name = request.session.get('first_name')
    if loadingbay_id and loadingbay_id != 0:
        _lb_param = Loadingbay_Info.objects.filter(pk=loadingbay_id).first()
        if _lb_param and _lb_param.lb_job_no:
            request.session['ses_gatein_id_nam'] = _lb_param.lb_job_no
    ses_gatein_id_nam = request.session.get('ses_gatein_id_nam')
    wh_job_id = request.session.get('ses_gatein_id_nam')
    _gi = Gatein_info.objects.filter(gatein_job_no=wh_job_id).first() if wh_job_id else None
    shipper_invoice = _gi.gatein_invoice if _gi else ''
    currency_EUR=Currency_type.objects.get(currency_type="EUR").converision_value
    currency_INR=Currency_type.objects.get(currency_type="INR").converision_value
    currency_USD=Currency_type.objects.get(currency_type="USD").converision_value
    # Gate In Status Check
    try:
        gatein_status = Gatein_info.objects.get(gatein_job_no=wh_job_id).gatein_status  # fetch gatein status
    except ObjectDoesNotExist:
        gatein_status = "No Status"
    # Loading Bay Status Check
    try:
        _lb = Loadingbay_Info.objects.filter(lb_job_no=wh_job_id).first()
        loadingbay_status = _lb.lb_status if _lb else "No Status"
    except Exception:
        loadingbay_status = "No Status"
    # Damage/Before Status Check
    try:
        damage_before_status = DamagereportInfo.objects.get(dam_wh_job_num=wh_job_id).dam_status  # fetch damage report status
    except ObjectDoesNotExist:
        damage_before_status = "No Status"
    # Damage/After Status Check
    try:
        goods_status = Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id).values_list('wh_goods_status',flat=True)  # count records

        goods_status_list = list(goods_status)
        if goods_status_list == []:
            damage_after_status = "Empty"
        elif all(element == None for element in (goods_status_list)):
            damage_after_status = "None"
        elif all(element == 5 for element in (goods_status_list)):
            damage_after_status = "Completed"  # get goods status
        else:
            damage_after_status = "No Status"  # get goods status
    except ObjectDoesNotExist:
        damage_after_status = "No Status"

    # Warehousein Status Check
    try:
        warehousein_stack_layer = Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id).values_list(
            'wh_stack_layer', flat=True)  # count records
        warehousein_stack_layer_list = list(warehousein_stack_layer)
        if warehousein_stack_layer_list == []:
            warehousein_status = "Empty"
        elif all(element == None for element in (warehousein_stack_layer_list)):
            warehousein_status = "None"
        elif None not in warehousein_stack_layer_list:
            warehousein_status = "Completed"  # get goods status
        else:
            warehousein_status = "No Status"  # get goods status
    except ObjectDoesNotExist:
        warehousein_status = "No Status"

    ses_gatein_id_nam = request.session.get('ses_gatein_id_nam')

    # //Calculate Crane and Forklift cost
    wh_job_id = request.session.get('ses_gatein_id_nam')
    customer_name = _gi.gatein_customer if _gi else ''
    customer_info = CustomerInfo.objects.filter(cu_name=customer_name).first()
    customer_id = customer_info.id if customer_info else None
    crane_1st_2hr_obj = WhratemasterInfo.objects.filter(whrm_customer_name=customer_id, whrm_charge_type=5).first()
    crane_1st_2hr = crane_1st_2hr_obj.whrm_rate if crane_1st_2hr_obj else None
    crane_nxt_2hr_obj = WhratemasterInfo.objects.filter(whrm_customer_name=customer_id, whrm_charge_type=6).first()
    crane_nxt_2hr = crane_nxt_2hr_obj.whrm_rate if crane_nxt_2hr_obj else None
    forklift_1st_2hr_obj = WhratemasterInfo.objects.filter(whrm_customer_name=customer_id, whrm_charge_type=4).first()
    forklift_1st_2hr = forklift_1st_2hr_obj.whrm_rate if forklift_1st_2hr_obj else None
    forklift_nxt_2hr_obj = WhratemasterInfo.objects.filter(whrm_customer_name=customer_id, whrm_charge_type=7).first()
    forklift_nxt_2hr = forklift_nxt_2hr_obj.whrm_rate if forklift_nxt_2hr_obj else None

    if request.method == "GET":
        if loadingbay_id == 0:
            print("I am inside Get add Loading bay")
            loadingbay_form = LoadingbayddForm()
            loadingbayimg_form=LoadingbayImagesForm()
            context = {
                'currency_EUR':currency_EUR,
                'currency_INR':currency_INR,
                'currency_USD':currency_USD,
                'first_name': first_name,
                'loadingbay_form': loadingbay_form,
                'loadingbayimg_form':loadingbayimg_form,
                'wh_job_id': wh_job_id,
                'gatein_list': Gatein_info.objects.filter(gatein_job_no=wh_job_id),
                'damagereport_list': DamagereportInfo.objects.filter(dam_wh_job_num=wh_job_id),
                'goods_list': Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id),
                'gatein_status': gatein_status,
                'loadingbay_status': loadingbay_status,
                'damage_before_status': damage_before_status,
                'damage_after_status': damage_after_status,
                'warehousein_status': warehousein_status,
                'crane_1st_2hr': crane_1st_2hr,
                'crane_nxt_2hr': crane_nxt_2hr,
                'forklift_1st_2hr': forklift_1st_2hr,
                'forklift_nxt_2hr': forklift_nxt_2hr,
                'shipper_invoice': shipper_invoice,
                'gatein_so_number': _gi.gatein_so_number if _gi and _gi.gatein_so_number else '',
                'gatein_no_of_pcs': _gi.gatein_no_of_pcs if _gi and _gi.gatein_no_of_pcs is not None else '',
                'gatein_customer_name': str(_gi.gatein_customer) if _gi and _gi.gatein_customer else '',
                'gatein_eway_bill': _gi.gatein_eway_bill if _gi and _gi.gatein_eway_bill else '',
                'gatein_eway_validity': _gi.gatein_eway_validity.strftime('%Y-%m-%dT%H:%M') if _gi and _gi.gatein_eway_validity else '',
            }
        else:
            print("I am inside get edit loading bay")
            loadingbay_info = Loadingbay_Info.objects.filter(lb_job_no=wh_job_id).first()
            loadingbay_form = LoadingbayddForm(instance=loadingbay_info)
            loadingbayimg_info = Loadingbayimages_Info.objects.filter(lbimg_job_no=wh_job_id).first()
            loadingbayimg_form = LoadingbayImagesForm(request.FILES, instance=loadingbayimg_info)
            forkift_status = Loadingbay_Info.objects.get(pk=loadingbay_id).lb_mh_forklift
            crane_status = Loadingbay_Info.objects.get(pk=loadingbay_id).lb_mh_crane
            gatein_obj = Gatein_info.objects.filter(gatein_job_no=wh_job_id).first()
            job_id = gatein_obj.id if gatein_obj else None
            from ..models import HighvalueInfo
            high_list = HighvalueInfo.objects.filter(hc_pregatein_number_id=gatein_obj.gatein_pre_id_id) if (gatein_obj and gatein_obj.gatein_pre_id_id) else HighvalueInfo.objects.none()

            try:
                damage_status = Warehouse_goods_info.objects.filter(wh_gate_injob_no_id=job_id).exclude(wh_damages_id=6).values_list('wh_damages_id', flat=True).first()
                # If no non-6 values are found, default to 6
                damage_status = damage_status if damage_status is not None else 6
            except ObjectDoesNotExist:
                damage_status = 6
            context = {
                'currency_EUR': currency_EUR,
                'currency_INR': currency_INR,
                'currency_USD': currency_USD,
                'loadingbay_form': loadingbay_form,
                'loadingbayimg_form':loadingbayimg_form,
                'first_name': first_name,
                'loadingbay_list': Loadingbay_Info.objects.filter(lb_job_no=wh_job_id),
                'gatein_list': Gatein_info.objects.filter(gatein_job_no=wh_job_id),
                'damagereport_list': DamagereportInfo.objects.filter(dam_wh_job_num=wh_job_id),
                'wh_job_id':wh_job_id,
                'goods_list': Warehouse_goods_info.objects.filter(wh_job_no=wh_job_id),
                'gatein_status': gatein_status,
                'loadingbay_status': loadingbay_status,
                'damage_before_status': damage_before_status,
                'damage_after_status': damage_after_status,
                'warehousein_status': warehousein_status,
                'crane_1st_2hr': crane_1st_2hr,
                'crane_nxt_2hr': crane_nxt_2hr,
                'forklift_1st_2hr': forklift_1st_2hr,
                'forklift_nxt_2hr': forklift_nxt_2hr,
                'shipper_invoice': shipper_invoice,
                'gatein_so_number': _gi.gatein_so_number if _gi and _gi.gatein_so_number else '',
                'gatein_no_of_pcs': _gi.gatein_no_of_pcs if _gi and _gi.gatein_no_of_pcs is not None else '',
                'gatein_customer_name': str(_gi.gatein_customer) if _gi and _gi.gatein_customer else '',
                'gatein_eway_bill': _gi.gatein_eway_bill if _gi and _gi.gatein_eway_bill else '',
                'gatein_eway_validity': _gi.gatein_eway_validity.strftime('%Y-%m-%dT%H:%M') if _gi and _gi.gatein_eway_validity else '',
                'can_add_same_truck_invoice': (
                    bool(_gi and _gi.gatein_truck_number_n_id and (_gi.gatein_invoice_count or 0) > 1 and Gatein_info.objects.filter(gatein_truck_number_n_id=_gi.gatein_truck_number_n_id).count() < (_gi.gatein_invoice_count or 0))
                ),
                'damage_status': damage_status,
                'high_list': high_list,
            }
        return render(request, "asset_mgt_app/loadingbay_add.html", context)
    else:
        if loadingbay_id == 0:
            print("I am inside post add Loading bay")
            target_job_no = request.POST.get('lb_job_no') or wh_job_id
            if target_job_no and ('lb_so_number' in request.POST or 'lb_no_of_pcs' in request.POST or 'lb_eway_bill' in request.POST or 'lb_eway_validity' in request.POST):
                gi_updates = {}
                if 'lb_so_number' in request.POST:
                    gi_updates['gatein_so_number'] = request.POST.get('lb_so_number') or None
                if 'lb_no_of_pcs' in request.POST:
                    pcs_raw = request.POST.get('lb_no_of_pcs', '').strip()
                    gi_updates['gatein_no_of_pcs'] = int(float(pcs_raw)) if pcs_raw else None
                if 'lb_eway_bill' in request.POST:
                    gi_updates['gatein_eway_bill'] = request.POST.get('lb_eway_bill') or None
                if 'lb_eway_validity' in request.POST:
                    val_raw = request.POST.get('lb_eway_validity', '').strip()
                    gi_updates['gatein_eway_validity'] = val_raw or None
                if gi_updates:
                    Gatein_info.objects.filter(gatein_job_no=target_job_no).update(**gi_updates)
            # Prevent duplicate records: update existing if already present
            job_num = request.POST.get('lb_job_no')
            existing_lb = Loadingbay_Info.objects.filter(lb_job_no=job_num).first()
            if existing_lb:
                loadingbay_form = LoadingbayddForm(request.POST, instance=existing_lb)
            else:
                loadingbay_form = LoadingbayddForm(request.POST)
            loadingbayimg_form = LoadingbayImagesForm(request.POST, request.FILES)
            if loadingbay_form.is_valid():
                forkift_status=request.POST.get('lb_mh_forklift')
                crane_status=request.POST.get('lb_mh_crane')
                if forkift_status==1:
                    if forklift_1st_2hr == None or forklift_nxt_2hr == None:
                        messages.error(request,'Forklift Charges not available in master for selected Job/Stock Number!')
                        return redirect(request.META['HTTP_REFERER'])
                    else:
                        print("Loadingbay Main Form Saved")
                        loadingbay_form.save()
                        messages.success(request, 'Record Updated Successfully')
                elif crane_status==1:
                    if crane_1st_2hr == None or crane_nxt_2hr == None:
                        messages.error(request,'Crane Charges not available in master for selected Job/Stock Number!')
                        return redirect(request.META['HTTP_REFERER'])
                    else:
                        print("Loadingbay Main Form Saved")
                        loadingbay_form.save()
                        messages.success(request, 'Record Updated Successfully')
                else:
                    print("Loadingbay Main Form Saved")
                    instance = loadingbay_form.save()
                    messages.success(request, 'Record Updated Successfully')
                    return redirect('loadingbay_update', loadingbay_id=instance.id)
            else:
                print("Loadingbay Main Form Not saved")
                messages.error(request, f'Record Not Saved: {loadingbay_form.errors.as_text()}')

            if loadingbayimg_form.is_valid():
                if crane_1st_2hr == None or crane_nxt_2hr == None or forklift_1st_2hr == None or forklift_nxt_2hr == None:
                    messages.error(request,'Crane or Forklift Charges not available in master for selected Job/Stock Number!')
                    return redirect(request.META['HTTP_REFERER'])
                else:
                    print("Loadingbay SubForm Saved")
                    saved_img = loadingbayimg_form.save()
                    if 'lbimg_inward_pod' in request.FILES and saved_img.lbimg_inward_pod:
                        Gatein_info.objects.filter(id=wh_job_id).update(gatein_invoice_att=saved_img.lbimg_inward_pod)
            else:
                print("Loadingbay Sub Form Not saved")

            # Use filter().first() to safely get the saved record's ID
            saved_lb = Loadingbay_Info.objects.filter(lb_job_no=job_num).first()
            if saved_lb:
                url = 'loadingbay_update/' + str(saved_lb.id)
                return redirect(url)
            return redirect(request.META['HTTP_REFERER'])
        else:
            print("I am inside post edit Loading bay")
            target_job_no = request.POST.get('lb_job_no') or wh_job_id
            if target_job_no and ('lb_so_number' in request.POST or 'lb_no_of_pcs' in request.POST or 'lb_eway_bill' in request.POST or 'lb_eway_validity' in request.POST):
                gi_updates = {}
                if 'lb_so_number' in request.POST:
                    gi_updates['gatein_so_number'] = request.POST.get('lb_so_number') or None
                if 'lb_no_of_pcs' in request.POST:
                    pcs_raw = request.POST.get('lb_no_of_pcs', '').strip()
                    gi_updates['gatein_no_of_pcs'] = int(float(pcs_raw)) if pcs_raw else None
                if 'lb_eway_bill' in request.POST:
                    gi_updates['gatein_eway_bill'] = request.POST.get('lb_eway_bill') or None
                if 'lb_eway_validity' in request.POST:
                    val_raw = request.POST.get('lb_eway_validity', '').strip()
                    gi_updates['gatein_eway_validity'] = val_raw or None
                if gi_updates:
                    Gatein_info.objects.filter(gatein_job_no=target_job_no).update(**gi_updates)
            loadingbay_info = Loadingbay_Info.objects.get(pk=loadingbay_id)
            loadingbay_form = LoadingbayddForm(request.POST, instance=loadingbay_info)
            loadingbayimg_info = Loadingbayimages_Info.objects.filter(lbimg_job_no=wh_job_id).first()
            loadingbayimg_form=LoadingbayImagesForm(request.POST,request.FILES,instance=loadingbayimg_info)
            forkift_status = Loadingbay_Info.objects.get(pk=loadingbay_id).lb_mh_forklift
            crane_status = Loadingbay_Info.objects.get(pk=loadingbay_id).lb_mh_crane
            if forkift_status == 1:
                if forklift_1st_2hr == None or forklift_nxt_2hr == None:
                    messages.error(request, 'Forklift Charges not available in master for selected Job/Stock Number!')
                    return redirect(request.META['HTTP_REFERER'])
                else:
                    print("Loadingbay Main Form Saved")
                    instance = loadingbay_form.save()
                    messages.success(request, 'Record Updated Successfully')
                    return redirect('loadingbay_update', loadingbay_id=instance.id)
            elif crane_status == 1:
                if crane_1st_2hr == None or crane_nxt_2hr == None:
                    messages.error(request, 'Crane Charges not available in master for selected Job/Stock Number!')
                    return redirect(request.META['HTTP_REFERER'])
                else:
                    print("Loadingbay Main Form Saved")
                    instance = loadingbay_form.save()
                    messages.success(request, 'Record Updated Successfully')
                    return redirect('loadingbay_update', loadingbay_id=instance.id)
            else:
                print("Loadingbay Main Form Saved")
                loadingbay_form.save()
                messages.success(request, 'Record Updated Successfully')

            if loadingbayimg_form.is_valid():
                if crane_1st_2hr == None or crane_nxt_2hr == None or forklift_1st_2hr == None or forklift_nxt_2hr == None:
                    messages.error(request,'Crane or Forklift Charges not available in master for selected Job/Stock Number!')
                    return redirect(request.META['HTTP_REFERER'])
                else:
                    print("Loadingbay SubForm Saved")
                    saved_img = loadingbayimg_form.save()
                    if 'lbimg_inward_pod' in request.FILES and saved_img.lbimg_inward_pod:
                        Gatein_info.objects.filter(id=wh_job_id).update(gatein_invoice_att=saved_img.lbimg_inward_pod)
            else:
                print("Loadingbay Sub Form Not saved")
            return redirect(request.META['HTTP_REFERER'])
            # return redirect('/SMS/gatein_list')

@login_required(login_url='login_page')
def load_currency_value(request):
    import urllib.request
    currency_type = request.GET.get('currency_type')
    curr_obj = Currency_type.objects.filter(id=currency_type).first()
    currency_value = curr_obj.converision_value if curr_obj else 1.0
    code = (curr_obj.currency_type or '').strip().upper() if curr_obj else ''
    if code == 'INR':
        currency_value = 1.0
    elif code:
        try:
            url = f'https://open.er-api.com/v6/latest/{code}'
            with urllib.request.urlopen(url, timeout=3) as resp:
                payload = json.loads(resp.read().decode('utf-8'))
                inr_rate = payload.get('rates', {}).get('INR')
                if inr_rate:
                    currency_value = round(float(inr_rate), 4)
        except Exception:
            pass
    data = {
        'currency_value': currency_value,
    }
    return HttpResponse(json.dumps(data), content_type='application/json')


@login_required(login_url='login_page')
def loadingbay_new_job_same_truck(request):
    from .general_utils import get_financial_year, generate_next_number, get_branch_code, get_session_branch_id
    wh_job_id = request.session.get('ses_gatein_id_nam')
    src_gi = Gatein_info.objects.filter(gatein_job_no=wh_job_id).first() if wh_job_id else None
    if not src_gi:
        messages.error(request, 'No active Gate-In job found to clone.')
        return redirect('loadingbay_insert')
    inv_count = src_gi.gatein_invoice_count or 0
    if src_gi.gatein_truck_number_n_id:
        truck_job_count = Gatein_info.objects.filter(gatein_truck_number_n_id=src_gi.gatein_truck_number_n_id).count()
        if inv_count <= 1 or truck_job_count >= inv_count:
            messages.error(request, f'Invoice count limit ({inv_count}) reached for this truck.')
            return redirect(request.META.get('HTTP_REFERER') or 'loadingbay_insert')
    fy = get_financial_year()
    branch_id = get_session_branch_id(request)
    branch_code = get_branch_code(branch_id)
    prefix = f"{fy}_{branch_code}_WH_"
    wh_job_num_next = generate_next_number(Gatein_info, 'gatein_job_no', prefix, 6)
    src_gi.pk = None
    src_gi.id = None
    src_gi.gatein_job_no = wh_job_num_next
    src_gi.gatein_invoice = None
    src_gi.gatein_eway_bill = None
    src_gi.gatein_eway_validity = None
    src_gi.save()
    request.session['ses_gatein_id_nam'] = wh_job_num_next
    request.session['ses_wh_gatein_id'] = src_gi.id
    messages.success(request, f'New Warehouse Job {wh_job_num_next} created for the same truck.')
    return redirect('loadingbay_insert')

