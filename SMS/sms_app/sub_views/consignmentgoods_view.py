import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages

from django.db.models import Q
from ..forms import ConsignmentgoodsaddForm, ConsignmentdetailaddForm
from ..models import EnquirynoteInfo, ConsignmentgoodsInfo, ConsignmentdetailInfo, Stock_type, ConsigneeInfo, \
    ConsignerInfo, TripdetailInfo, CustomerInfo


@login_required(login_url='login_page')
def consigner_select2_search(request):
    q = request.GET.get('q', '').strip()
    consigners = ConsignerInfo.objects.all()
    if q:
        consigners = consigners.filter(consigner_name__icontains=q)
    results = [{'id': c.id, 'text': c.consigner_name} for c in consigners[:30]]
    return JsonResponse({'results': results})


@login_required(login_url='login_page')
def consignee_select2_search(request):
    q = request.GET.get('q', '').strip()
    consignees = ConsigneeInfo.objects.all()
    if q:
        consignees = consignees.filter(consignee_name__icontains=q)
    results = [{'id': c.id, 'text': c.consignee_name} for c in consignees[:30]]
    return JsonResponse({'results': results})


@login_required(login_url='login_page')
def consignmentgoods_add(request, consignmentgoods_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    
    # Prioritize explicit parameters over global session to prevent cross-tab bleed
    consignment_detail_id = request.GET.get('c_id')
    if not consignment_detail_id and request.method == "POST":
        consignment_detail_id = request.POST.get('cg_consignmentnumber')
        
    if not consignment_detail_id:
        consignment_detail_id = request.session.get('ses_consignment_detail_id')
    else:
        try:
            consignment_detail_id = int(consignment_detail_id)
            request.session['ses_consignment_detail_id'] = consignment_detail_id
        except (ValueError, TypeError):
            consignment_detail_id = request.session.get('ses_consignment_detail_id')

    print('consignment_detail_id', consignment_detail_id)
    
    if not consignment_detail_id or str(consignment_detail_id) == '0':
        messages.error(request, "Please save the Consignment Details first before adding Consignment Goods.")
        return redirect(request.META.get('HTTP_REFERER', '/'))

    if request.method == "GET":
        existing_invoices = (
            ConsignmentgoodsInfo.objects
            .filter(cg_consignmentnumber=consignment_detail_id)
            .values_list('cg_consignerinvoice', flat=True)
            .exclude(cg_consignerinvoice__isnull=True)
            .exclude(cg_consignerinvoice__exact='')
            .distinct()
        )

        consignmentdetail = ConsignmentdetailInfo.objects.get(pk=consignment_detail_id)
        enquiry_num_id = consignmentdetail.co_enquirynumber_id
        enquiry_num = consignmentdetail.co_enquirynumber.en_enquirynumber

        customer = consignmentdetail.co_enquirynumber.en_customername
        customer_obj = CustomerInfo.objects.filter(cu_name=customer).first()
        customer_id = customer_obj.id if customer_obj else None
        customer_code = customer_obj.cu_customercode if customer_obj else ""

        linked_trip = TripdetailInfo.objects.filter(tr_consignmentnumber_id=consignment_detail_id).first()
        selected_trip_id = linked_trip.id if linked_trip else None

        eligible_trips = TripdetailInfo.objects.filter(
            tr_enquirynumber=enquiry_num_id,
            tr_category_id=1
        ).filter(
            Q(tr_consignmentnumber_id=consignment_detail_id) |
            Q(tr_consignmentnumber__isnull=True)
        ).distinct()

        has_invoice_or_ewaybill = ConsignmentgoodsInfo.objects.filter(
            cg_consignmentnumber=consignment_detail_id
        ).filter(
            Q(cg_consignerinvoice__isnull=False, cg_consignerinvoice__gt='') |
            Q(cg_ebillno__isnull=False, cg_ebillno__gt='')
        ).exists()

        if consignmentgoods_id == 0:
            cg_initial = {'cg_consignmentnumber': consignment_detail_id}
            enq_obj = consignmentdetail.co_enquirynumber
            if enq_obj:
                if enq_obj.en_no_of_pcs:
                    cg_initial['cg_qty'] = enq_obj.en_no_of_pcs
                if enq_obj.en_weight:
                    try:
                        cg_initial['cg_weight'] = float(enq_obj.en_weight)
                    except (ValueError, TypeError):
                        pass
                if enq_obj.en_cbm:
                    try:
                        cg_initial['cg_cbm'] = float(enq_obj.en_cbm)
                    except (ValueError, TypeError):
                        pass
            inv_no = consignmentdetail.co_client_invoice_no or (linked_trip.tr_client_invoice_no if linked_trip else None)
            inv_dt = consignmentdetail.co_client_invoice_date or (linked_trip.tr_client_invoice_date if linked_trip else None)
            if inv_no:
                cg_initial['cg_consignerinvoice'] = inv_no
            if inv_dt:
                cg_initial['cg_consignerinvoice_date'] = inv_dt
            if not consignmentdetail.co_smart_lock_number and consignmentdetail.co_eseal_number:
                consignmentdetail.co_smart_lock_number = consignmentdetail.co_eseal_number
            form = ConsignmentgoodsaddForm(initial=cg_initial)
            con_det_form = ConsignmentdetailaddForm(instance=consignmentdetail)
        else:
            consignmentgoods = ConsignmentgoodsInfo.objects.get(pk=consignmentgoods_id)
            con_det_form = ConsignmentdetailaddForm(instance=consignmentdetail)
            form = ConsignmentgoodsaddForm(instance=consignmentgoods)
            form.fields['cg_description'].queryset = Stock_type.objects.all()

        # Check if linked trip is invoiced
        is_invoiced = False
        
        # Import dynamically using full module path to avoid UnboundLocalError
        from ..models import TransInvoiceInfo as TInvoiceInfo
        from ..models import TripdetailInfo as TDetailInfo
        
        if selected_trip_id:
            is_invoiced = TInvoiceInfo.objects.filter(ti_trip_id=selected_trip_id).exists() or TDetailInfo.objects.filter(id=selected_trip_id, tc_financestatus_id=10).exists()
        elif consignment_detail_id != 0:
            linked_trip = TDetailInfo.objects.filter(tr_consignmentnumber_id=consignment_detail_id).first()
            if linked_trip:
                is_invoiced = TInvoiceInfo.objects.filter(ti_trip=linked_trip).exists() or (linked_trip.tc_financestatus_id == 10)
            
        from ..models import User_extInfo as UExtInfo
        user_ext = UExtInfo.objects.filter(user_id=user_id).first()
        user_role = user_ext.emp_role.role_name if user_ext and user_ext.emp_role else "User"

        context = {
            'form': form,
            'con_det_form': con_det_form,
            'first_name': first_name,
            'user_id': user_id,
            'existing_invoices': existing_invoices,
            'consignmentdetail_id': consignment_detail_id,
            'consignmentgoods_list': ConsignmentgoodsInfo.objects.filter(cg_consignmentnumber=consignment_detail_id),
            'enquiry_num': enquiry_num,
            'enquiry_num_id': enquiry_num_id,
            'customer_id': customer_id,
            'customer_code': customer_code,
            'has_invoice_or_ewaybill': has_invoice_or_ewaybill,
            
            'is_invoiced': is_invoiced,
            'user_role': user_role,
            
            'eligible_trips': eligible_trips,
            'selected_trip_id': selected_trip_id,
            'vehicle_type': consignmentdetail.co_vehicletype,
        }
        return render(request, "asset_mgt_app/consignmentdetail_add.html", context)

    else:
        if consignmentgoods_id == 0:
            form = ConsignmentgoodsaddForm(request.POST, request.FILES)
        else:
            consignmentgoods = ConsignmentgoodsInfo.objects.get(pk=consignmentgoods_id)
            form = ConsignmentgoodsaddForm(request.POST, request.FILES, instance=consignmentgoods)

        form.fields['cg_description'].queryset = Stock_type.objects.all()
        if form.is_valid():
            goods_obj = form.save(commit=False)
            if not goods_obj.cg_consignmentnumber_id and consignment_detail_id:
                goods_obj.cg_consignmentnumber_id = consignment_detail_id
            goods_obj.save()
            form.save_m2m()
            
            # ✅ Auto-advance linked trip status to Awaiting Trip Approval (8) when goods are created/updated
            # NEVER touch trips in Trip Closed (ID 2), Cancelled (ID 3, 10, 11), or closed for replacement
            if goods_obj and goods_obj.cg_consignmentnumber_id:
                linked_trips = TripdetailInfo.objects.filter(tr_consignmentnumber_id=goods_obj.cg_consignmentnumber_id)
                for trip in linked_trips:
                    if trip.tc_financestatus_id in [1, 12]:  # Open (1=Trip Started, 12=Work In Progress)
                        trip.tc_financestatus_id = 8  # Awaiting Trip Approval
                        trip.tr_operational_status_id = 8
                        trip.save(update_fields=['tc_financestatus', 'tr_operational_status'])
            
            messages.success(request, 'Record Updated Successfully')
            print("Consignment Goods form is valid", form.errors)
            return redirect(request.META['HTTP_REFERER'])
        else:
            print("Consignment Goods form is not valid", form.errors)
            error_messages = []
            for field in form:
                for error in field.errors:
                    error_messages.append(f"{field.label}: {error}")
            for error in form.non_field_errors():
                error_messages.append(error)

            if error_messages:
                error_text = " | ".join(error_messages)
                messages.error(request, f'Record Not Updated Successfully. Reason: {error_text}')
            else:
                messages.error(request, 'Record Not Updated Successfully')

            return redirect(request.META['HTTP_REFERER'])


# List consignmentgoods
@login_required(login_url='login_page')
def consignmentgoods_list(request):
    first_name = request.session.get('first_name')
    consignmentgoods_id_val = request.session.get('ses_consignment_id')
    consignmentgoods_list = ConsignmentgoodsInfo.objects.filter(cg_consignmentnumber=consignmentgoods_id_val)
    context = {
        'consignmentgoods_list': consignmentgoods_list,
        'first_name': first_name,
    }
    return render(request, "asset_mgt_app/consignmentgoods_list.html", context)


# Delete consignmentgoods
@login_required(login_url='login_page')
def consignmentgoods_delete(request, consignmentgoods_id):
    consignmentgoods = ConsignmentgoodsInfo.objects.get(pk=consignmentgoods_id)
    consignmentgoods.delete()
    # return redirect('/SMS/consignmentgoods_list')
    return redirect(request.META['HTTP_REFERER'])


@login_required(login_url='login_page')
def consignmentgoods_nav(request, consignmentdetails_id):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    consignmentgoods_id = ConsignmentdetailInfo.objects.get(pk=consignmentdetails_id).id
    request.session['ses_consignment_id'] = consignmentgoods_id
    form = ConsignmentgoodsaddForm(request.POST)
    context = {
        'first_name': first_name,
        'user_id': user_id,
        'form': form,
        'consignmentgoods_id': consignmentgoods_id,
        'consignmentgoods_list': ConsignmentgoodsInfo.objects.filter(cg_consignmentnumber=consignmentgoods_id),
    }
    return render(request, "asset_mgt_app/consignmentgoods_nav.html", context)


@login_required(login_url='login_page')
def consignmentgoods_cancel(request):
    consignmentgoods_id_val = request.session.get('ses_consignment_id')
    enquirynote_num = ConsignmentdetailInfo.objects.get(id=consignmentgoods_id_val).co_enquirynumber
    enquirynote_id = EnquirynoteInfo.objects.get(en_enquirynumber=enquirynote_num).id
    # return redirect('/SMS/consignmentdetail_nav/' + str(enquirynote_id))
    return redirect('/SMS/consignmentgoods_nav/' + str(consignmentgoods_id_val))


@login_required(login_url='login_page')
def consignmentgoods_back(request):
    consignmentgoods_id_val = request.session.get('ses_consignment_id')
    enquirynote_num = ConsignmentdetailInfo.objects.get(id=consignmentgoods_id_val).co_enquirynumber
    enquirynote_id = EnquirynoteInfo.objects.get(en_enquirynumber=enquirynote_num).id
    return redirect('/SMS/consignmentdetail_nav/' + str(enquirynote_id))
    # return redirect('/SMS/consignmentgoods_nav/' + str(consignmentgoods_id_val))


def add_description(request):
    if request.method == 'POST':
        name = request.POST.get('cg_description')
        if name:
            existing = Stock_type.objects.filter(stock_type__iexact=name).first()
            if existing:
                return JsonResponse({'id': existing.id, 'stock_type': existing.stock_type})
            new_desc = Stock_type.objects.create(stock_type=name)
            return JsonResponse({'id': new_desc.id, 'stock_type': new_desc.stock_type})
    return JsonResponse({'error': 'Invalid request'}, status=400)


@csrf_exempt
def add_consigner(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            return JsonResponse({"success": False, "error": "Consigner name cannot be empty."})

        existing = ConsignerInfo.objects.filter(consigner_name__iexact=name).first()
        if existing:
            return JsonResponse({"success": True, "id": existing.id, "name": existing.consigner_name})

        new = ConsignerInfo.objects.create(consigner_name=name)
        return JsonResponse({"success": True, "id": new.id, "name": new.consigner_name})

    return JsonResponse({"success": False, "error": "Invalid request."})


@csrf_exempt
def add_consignee(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        address = request.POST.get("address", "").strip()
        country_code = request.POST.get("country_code", "").strip()

        if not name:
            return JsonResponse({"success": False, "error": "Consignee name cannot be empty."})

        existing = ConsigneeInfo.objects.filter(consignee_name__iexact=name).first()
        if existing:
            return JsonResponse({
                "success": False,
                "id": existing.id,
                "name": existing.consignee_name,
                "error": "This consignee already exists."
            })

        new = ConsigneeInfo.objects.create(
            consignee_name=name,
            consignee_address=address if address else None,
            consignee_country_code=country_code if country_code else None
        )
        return JsonResponse({"success": True, "id": new.id, "name": new.consignee_name})

    return JsonResponse({"success": False, "error": "Invalid request"})


@csrf_exempt
@login_required(login_url='login_page')
def consignmentgoods_upload_attachment(request, pk, att_type):
    if request.method == 'POST' and request.FILES.get('attachment'):
        instance = get_object_or_404(ConsignmentgoodsInfo, pk=pk)
        uploaded_file = request.FILES['attachment']

        if att_type == 'eway':
            instance.cg_ewaybill_att = uploaded_file
        elif att_type == 'invoice':
            instance.cg_invoice_att = uploaded_file
        elif att_type == 'otl':
            instance.cg_otl_att = uploaded_file

        instance.save()
        messages.success(request, 'Attachment uploaded successfully.')
    else:
        messages.error(request, 'Attachment upload failed. Please try again.')

    return redirect(request.META.get('HTTP_REFERER', 'consignmentgoods_list'))


@csrf_exempt
def consignmentgoods_delete_attachment(request, pk, att_type):
    if request.method == 'POST':
        instance = get_object_or_404(ConsignmentgoodsInfo, pk=pk)

        if att_type == 'eway':
            instance.cg_ewaybill_att.delete(save=False)
            instance.cg_ewaybill_att = None
        elif att_type == 'invoice':
            instance.cg_invoice_att.delete(save=False)
            instance.cg_invoice_att = None
        elif att_type == 'otl':
            instance.cg_otl_att.delete(save=False)
            instance.cg_otl_att = None

        instance.save()
    return redirect(request.META.get('HTTP_REFERER', 'consignmentgoods_list'))
