from datetime import datetime
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist
from django.shortcuts import get_object_or_404
from django.template.loader import get_template
from xhtml2pdf import pisa

# Circular imports moved inside functions
from ..forms import PkcostingsummaryForm,PkquotationsummaryForm
from ..models import pk_stock_statusinfo,PkcostingInfo,User_extInfo,Nadimension,PkquotationsummaryInfo,PkneedassessmentInfo,PkquotationInfo,PkcostingsummaryInfo,PkpurchaseorderInfo,StatusList,POdimension
from django.shortcuts import render, redirect
from django.db.models import Sum, F, Q
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from .general_utils import get_financial_year, generate_next_number, get_branch_code, get_session_branch_id
from ..sub_models.stock_maintenance_mod import StockMaintenance


@login_required(login_url='login_page')
def pk_quotationsummary_add(request, pk_quotationsummary_id=0):
    global financial_year, last_id
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID') or (request.user.id if request.user.is_authenticated else None)
    user_ext = User_extInfo.objects.filter(user=user_id).first() if user_id else None
    role = user_ext.emp_role if user_ext else None
    role_id = role.id if role else 1

    if request.method == "GET":
        if pk_quotationsummary_id == 0:
            # Check if na_id is passed from "Convert to Quotation" button
            na_id = request.GET.get('na_id')
            initial_data = {}
            if na_id:
                try:
                    na_obj = PkneedassessmentInfo.objects.get(pk=na_id)
                    initial_data['qs_assessment_num'] = na_obj.id
                    initial_data['qs_customer_name_2'] = na_obj.na_customer_name_id
                    initial_data['pkqt_customer_new_name'] = na_obj.na_customer_new_name or ''
                except PkneedassessmentInfo.DoesNotExist:
                    pass
            # If an existing quotation summary already exists for this assessment, redirect to it
            if na_id:
                existing_qs = PkquotationsummaryInfo.objects.filter(qs_assessment_num_id=na_id, qs_is_latest=True).first()
                if not existing_qs:
                    existing_qs = PkquotationsummaryInfo.objects.filter(qs_assessment_num_id=na_id).order_by('-id').first()
                if existing_qs:
                    return redirect('pk_quotationsummary_update', pk_quotationsummary_id=existing_qs.id)

            needassessment_id = None
            needassessment_num = None
            if na_id:
                try:
                    na_obj = PkneedassessmentInfo.objects.get(pk=na_id)
                    needassessment_id = na_obj.id
                    needassessment_num = na_obj.na_assessment_num
                    request.session['na_assessment_id'] = na_obj.id
                    request.session['na_assessment_num_id'] = na_obj.id
                except PkneedassessmentInfo.DoesNotExist:
                    pass

            form = PkquotationsummaryForm(initial=initial_data, na_id=na_id)
            context = {
                'form': form,
                'first_name': first_name,
                'user_id': user_id,
                'role': role,
                'role_id': role_id,
                'current_step': 'quotation',
                'na_assessment_num_id': needassessment_id,
                'assessment_num': str(needassessment_num) if needassessment_num else '',
                'current_summary': None,
                'revisions_list': [],
                'has_revisions': False,
            }
        else:
            quotationsummary = PkquotationsummaryInfo.objects.get(pk=pk_quotationsummary_id)
            needassessment_id = quotationsummary.qs_assessment_num_id
            needassessment_num = quotationsummary.qs_assessment_num.na_assessment_num if quotationsummary.qs_assessment_num else None
            customer_name_id = quotationsummary.qs_customer_name_2.id if quotationsummary.qs_customer_name_2 else None
            customer_new_name_id = quotationsummary.pkqt_customer_new_name if quotationsummary.pkqt_customer_new_name else ""

            request.session['na_assessment_id'] = needassessment_id
            request.session['na_assessment_num_id'] = needassessment_id
            request.session['na_customer_name_id'] = customer_name_id
            request.session['na_customer_new_name'] = customer_new_name_id
            request.session['quotationsummary_id'] = quotationsummary.id
            # Ensure dependent costs (e.g. HT Cost per job type) are recalculated before aggregation
            from .pk_quotation_view import recalculate_dependent_costs
            recalculate_dependent_costs(needassessment_id, request)

            # Revision-aware line items retrieval
            rev_items = PkquotationInfo.objects.filter(pkqt_quotation_summary=quotationsummary)
            if rev_items.exists():
                quotation_list = rev_items
                all_q_items = rev_items.select_related('pkqt_requirement')
            else:
                quotation_list = PkquotationInfo.objects.filter(pkqt_assessment_num=needassessment_id)
                all_q_items = quotation_list.select_related('pkqt_requirement')

            revisions_list = PkquotationsummaryInfo.objects.filter(qs_assessment_num=needassessment_id).order_by('qs_revision_number', 'id')

            wood_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [1, 5]), 3)
            plywood_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [4, 6]), 3)
            total_cft = round(sum((q.pkqt_sqrt_req or 0.0) * (q.pkqt_na_quantity or 1) for q in all_q_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [1, 5]), 3)
            total_sqft = round(sum((q.pkqt_sqrt_req or 0.0) * (q.pkqt_na_quantity or 1) for q in all_q_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [4, 6]), 3)
            engineer_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id == 2), 3)
            labour_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id in [3, 9]), 3)
            crane_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id == 6), 3)
            ht_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id in [5, 10]), 3)
            management_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id == 7), 3)
            material_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if (q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id == 2) or q.pkqt_cost_type_id == 11), 3)
            transport_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in all_q_items if q.pkqt_cost_type_id == 4), 3)

            # Grouping by job type in Python memory (0 extra queries)
            job_map = {}
            for q in all_q_items:
                if not q.pkqt_requirement or not q.pkqt_requirement.nad_item:
                    continue
                jname = q.pkqt_requirement.nad_item
                qty_val = int(q.pkqt_na_quantity or (q.pkqt_requirement.nad_na_quantity if hasattr(q.pkqt_requirement, 'nad_na_quantity') else 0) or q.pkqt_requirement.nad_quantity or 1)
                if jname not in job_map:
                    job_map[jname] = {
                        'req_id': q.pkqt_requirement_id,
                        'assessment_id': quotationsummary.qs_assessment_num_id,
                        'qty': qty_val,
                        'wood': 0.0, 'plywood': 0.0, 'consumables': 0.0, 'engineer': 0.0, 'labour': 0.0, 'crane': 0.0, 'ht': 0.0, 'transport': 0.0
                    }

                ct = q.pkqt_cost_type_id
                st = q.pkqt_stock_type_id
                val = float(q.pkqt_totalbox_cost or 0.0)

                if ct == 8 and st in [1, 5]: job_map[jname]['wood'] += val
                elif ct == 8 and st in [4, 6]: job_map[jname]['plywood'] += val
                elif (ct == 8 and st == 2) or ct == 11: job_map[jname]['consumables'] += val
                elif ct == 2: job_map[jname]['engineer'] += val
                elif ct in [3, 9]: job_map[jname]['labour'] += val
                elif ct == 6: job_map[jname]['crane'] += val
                elif ct in [5, 10]: job_map[jname]['ht'] += val
                elif ct == 4: job_map[jname]['transport'] += val

            aggregated_jobs = []
            margin_pct = float(quotationsummary.qs_margin or 0.0)
            for jname, costs in job_map.items():
                j_wood = round(costs['wood'], 2)
                j_plywood = round(costs['plywood'], 2)
                j_consumables = round(costs['consumables'], 2)
                j_engineer = round(costs['engineer'], 2)
                j_labour = round(costs['labour'], 2)
                j_crane = round(costs['crane'], 2)
                j_ht = round(costs['ht'], 2)
                j_transport = round(costs['transport'], 2)
                j_total_cost = round(sum([j_wood, j_plywood, j_consumables, j_engineer, j_labour, j_crane, j_ht, j_transport]), 2)
                j_qty = costs.get('qty', 1) or 1
                j_unit_cost = round(j_total_cost / j_qty, 2)
                j_margin_cost = round(j_total_cost * (margin_pct / 100.0), 2)
                j_total_with_margin = round(j_total_cost + j_margin_cost, 2)
                j_unit_with_margin = round(j_total_with_margin / j_qty, 2)

                aggregated_jobs.append({
                    'job_type': jname,
                    'req_id': costs.get('req_id'),
                    'assessment_id': costs.get('assessment_id'),
                    'qty': j_qty,
                    'wood_cost': j_wood,
                    'plywood_cost': j_plywood,
                    'consumables': j_consumables,
                    'engineer_cost': j_engineer,
                    'labour_cost': j_labour,
                    'crane_cost': j_crane,
                    'ht_cost': j_ht,
                    'transport_cost': j_transport,
                    'margin_pct': margin_pct,
                    'margin_cost': j_margin_cost,
                    'unit_cost': j_unit_cost,
                    'total_cost': j_total_cost,
                    'unit_with_margin': j_unit_with_margin,
                    'total_with_margin': j_total_with_margin,
                })

            rate_per_cft = round(wood_cost / total_cft, 2) if total_cft > 0 else 0.0
            rate_per_sqft = round(plywood_cost / total_sqft, 2) if total_sqft > 0 else 0.0

            # Update quotation summary
            PkquotationsummaryInfo.objects.filter(id=pk_quotationsummary_id).update(
                qs_wood_cost=wood_cost,
                qs_plywood_cost=plywood_cost,
                qs_total_cft=total_cft,
                qs_total_sqft=total_sqft,
                qs_rate_per_cft=rate_per_cft,
                qs_engineer_cost=engineer_cost,
                qs_labour_cost=labour_cost,
                qs_crane_cost=crane_cost,
                qs_ht_cost=ht_cost,
                qs_management_cost=management_cost,
                qs_material_cost=material_cost,
                qs_transport_cost=transport_cost
            )
            quotationsummary.refresh_from_db()
            form = PkquotationsummaryForm(instance=quotationsummary)

            # Fetch linked POs for the hub
            linked_pos = PkpurchaseorderInfo.objects.filter(po_quotation_num=pk_quotationsummary_id)

            assess_requirements = Nadimension.objects.filter(nad_assess_num_id=needassessment_id).order_by('id')
            assessment_items_summary = []
            quoted_req_ids = set(all_q_items.filter(pkqt_requirement__isnull=False).values_list('pkqt_requirement_id', flat=True))
            for req in assess_requirements:
                assessment_items_summary.append({
                    'id': req.id,
                    'item_number': req.nad_item,
                    'type_of_req': req.nad_type_of_req or '',
                    'length': float(req.nad_length or 0.0),
                    'width': float(req.nad_width or 0.0),
                    'height': float(req.nad_height or 0.0),
                    'quantity': req.nad_quantity or 1,
                    'is_quoted': req.id in quoted_req_ids,
                })

            context = {
                'form': form,
                'first_name': first_name,
                'user_id': user_id,
                'na_assessment_num_id': needassessment_id,
                'assessment_num': str(needassessment_num),
                'quotationsummary_id': pk_quotationsummary_id,
                'assessment_items_summary': assessment_items_summary,
                'quotation_list': quotation_list,
                'aggregated_jobs': aggregated_jobs,
                'wood_cost': wood_cost,
                'plywood_cost': plywood_cost,
                'engineer_cost': engineer_cost,
                'labour_cost': labour_cost,
                'crane_cost': crane_cost,
                'ht_cost': ht_cost,
                'management_cost': management_cost,
                'material_cost': material_cost,
                'transport_cost': transport_cost,
                'rate_per_cft': rate_per_cft,
                'total_sqft': total_sqft,
                'rate_per_sqft': rate_per_sqft,
                'role_id': role_id,
                'role': role,
                'linked_pos': linked_pos,
                'current_step': 'quotation',
                'current_summary': quotationsummary,
                'revisions_list': revisions_list,
                'has_revisions': (revisions_list.count() > 1),
                'tracker_flags': (lambda nid: getattr(__import__('sms_app.views', fromlist=['get_tracker_flags']), 'get_tracker_flags')(nid))(needassessment_id),
            }

        return render(request, "asset_mgt_app/pk_quotationsummary_add.html", context)

    else:
        post_na_id = request.POST.get('qs_assessment_num')
        if pk_quotationsummary_id == 0:
            form = PkquotationsummaryForm(request.POST, na_id=post_na_id)
        else:
            quotationsummary = PkquotationsummaryInfo.objects.get(pk=pk_quotationsummary_id)
            form = PkquotationsummaryForm(request.POST, instance=quotationsummary, na_id=post_na_id)

        if form.is_valid():
            print("Requirement Form is Valid")
            quotation_num = form.cleaned_data['qs_quotation_number']
            
            # Uniqueness check logic
            is_duplicate = False
            if quotation_num:
                is_duplicate = PkquotationsummaryInfo.objects.filter(qs_quotation_number=quotation_num).exclude(id=pk_quotationsummary_id).exists()
                
            if not is_duplicate:
                instance = form.save()
                if pk_quotationsummary_id == 0:
                    try:
                        # Generate Quotation Summary number based on financial year (Branch specific)
                        fy = get_financial_year()
                        branch_id = get_session_branch_id(request)
                        branch_code = get_branch_code(branch_id)
                        prefix = f"{fy}_{branch_code}_QS_"
                        quotation_num_next = generate_next_number(PkquotationsummaryInfo, 'qs_quotation_number', prefix, 6)
                        
                        # Update the instance with the generated number
                        instance.qs_quotation_number = quotation_num_next
                        instance.save()
                        messages.success(request, 'Record Created Successfully with Quotation Number: ' + quotation_num_next)
                        last_id = instance.id # For redirection
                    except Exception as e:
                        print(f"Error generating quotation number: {str(e)}")
                        last_id = instance.id
                else:
                    last_id = pk_quotationsummary_id
                    messages.success(request, 'Record Updated Successfully')
                
                # Fetch the saved instance to check the status and update parent assessment
                saved_summary = PkquotationsummaryInfo.objects.get(id=last_id)
                if saved_summary.qs_status and saved_summary.qs_status.id == 5:
                    if saved_summary.qs_assessment_num:
                        saved_summary.qs_assessment_num.na_status_id = 5
                        saved_summary.qs_assessment_num.save()
                        
                if pk_quotationsummary_id == 0:
                    return redirect('/SMS/pk_quotationsummary_update/' + str(last_id))
                else:
                    # Redirect back to where they came from or referer
                    referer = request.META.get('HTTP_REFERER')
                    if referer:
                        return redirect(referer)
                    else:
                        return redirect('/SMS/pk_quotationsummary_list')
            else:
                messages.error(request, 'Please enter a Unique Quotation Number.')
        else:
            messages.error(request, 'Record NOT Updated Successfully')
            # If the form is not valid, print errors for debugging
            print(f"Form errors: {form.errors}")
        
        # In case of error (duplicate or invalid form), instead of just REFERER which can cause issues or redirect loops if they just clicked submit
        # we try to stay on the same page or redirect back
        referer = request.META.get('HTTP_REFERER')
        if referer:
            return redirect(referer)
        return redirect('/SMS/pk_quotationsummary_list')
# List quotationsummary
@login_required(login_url='login_page')
def pk_quotationsummary_list(request):
    first_name = request.session.get('first_name')
    context = {'quotationsummary_list' : PkquotationsummaryInfo.objects.all().order_by('-id'),'first_name': first_name}
    return render(request,"asset_mgt_app/pk_quotationsummary_list.html",context)

#Delete quotationsummary
@login_required(login_url='login_page')
def pk_quotationsummary_delete(request,pk_quotationsummary_id):
    quotationsummary = PkquotationsummaryInfo.objects.get(pk=pk_quotationsummary_id)
    assessment_num=quotationsummary.qs_assessment_num

    from sms_app.views import Pkcosting_delete, Pkcostingsummary_delete, Pkpurchaseorder_delete, Pkpurchaseorder_dim_delete, Pkquotation_delete, Pkquotation_summary_delete
    # Deleting PkcostingInfo objects
    Pkcosting_delete(assessment_num)

    # Deleting Pkcosting summary objects
    Pkcostingsummary_delete(assessment_num)

    # Deleting Pkpurchaseorders objects
    Pkpurchaseorder_delete(assessment_num)

    # Deleting Pkpurchaseorders dims objects
    Pkpurchaseorder_dim_delete(assessment_num)

    # Deleting Pkquotations objects
    Pkquotation_delete(assessment_num)

    # Deleting quotation summary objects
    Pkquotation_summary_delete(assessment_num)

    return redirect('/SMS/pk_quotationsummary_list')


@login_required(login_url='login_page')
def pk_quotation_summary_check_unique_field(request):
    qs_assessment_num = request.GET.get('qs_assessment_num')

    try:
        need_assessment = PkneedassessmentInfo.objects.get(id=qs_assessment_num)

        # Safely access fields, handling possible None values
        customer_name_id = need_assessment.na_customer_name.id if need_assessment.na_customer_name else None
        customer_new_name = need_assessment.na_customer_new_name if need_assessment.na_customer_new_name else ""

    except ObjectDoesNotExist:
        # Return an error if the specified assessment does not exist
        return JsonResponse({'error': 'Assessment not found'}, status=404)

    # Check if the assessment number already exists in the PkquotationsummaryInfo table
    exists = PkquotationsummaryInfo.objects.filter(qs_assessment_num=qs_assessment_num).exists()

    return JsonResponse({
        'exists': exists,
        'customer_name_id': customer_name_id,
        'customer_new_name': customer_new_name,
    })

@login_required(login_url='login_page')
def pk_bvm_quotation_pdf(request,quotation_id=0):
    if not quotation_id:
        qid_param = request.GET.get('quotation_id')
        if qid_param and str(qid_param).isdigit():
            quotation_id = int(qid_param)

    needassessment_id = request.session.get('na_assessment_id') or request.session.get('na_assessment_num_id')
    qs_obj = None
    if quotation_id:
        qs_obj = PkquotationsummaryInfo.objects.filter(pk=quotation_id).first()
        if qs_obj:
            request.session['quotationsummary_id'] = qs_obj.id
    else:
        summary_id = request.session.get('quotationsummary_id')
        if summary_id and needassessment_id:
            qs_obj = PkquotationsummaryInfo.objects.filter(pk=summary_id, qs_assessment_num=needassessment_id).first()
        elif summary_id:
            qs_obj = PkquotationsummaryInfo.objects.filter(pk=summary_id).first()
        if not qs_obj and needassessment_id:
            qs_obj = PkquotationsummaryInfo.objects.filter(qs_assessment_num=needassessment_id).order_by('-qs_is_latest', '-id').first()

    if qs_obj and qs_obj.qs_assessment_num:
        assess_obj = qs_obj.qs_assessment_num
        needassessment_id = assess_obj.id if hasattr(assess_obj, 'id') else assess_obj
    else:
        assess_obj = PkneedassessmentInfo.objects.filter(pk=needassessment_id).first() if needassessment_id else None

    address = qs_obj.qs_address if qs_obj else ''
    cost_includes = qs_obj.qs_cost_includes if qs_obj else ''
    notes = qs_obj.qs_notes if qs_obj else ''
    terms_condition = qs_obj.qs_terms_condition if qs_obj else ''
    client_scope = qs_obj.qs_client_scope if qs_obj else ''
    bvm_scope = qs_obj.qs_bvm_scope if qs_obj else ''

    needassessment_num = assess_obj.na_assessment_num if assess_obj else ''
    
    # Filter dimensions: Only include dimensions that were actually quoted (exist in PkquotationInfo for this assessment)
    quoted_dim_ids = list(
        PkquotationInfo.objects.filter(pkqt_assessment_num=needassessment_id)
        .values_list('pkqt_requirement_id', flat=True)
        .distinct()
    )

    if quoted_dim_ids:
        na_req = Nadimension.objects.filter(id__in=quoted_dim_ids)
    else:
        na_req = Nadimension.objects.filter(nad_assess_num=needassessment_id)
    quotation_summary = qs_obj
    quotation_number = qs_obj.qs_quotation_number if qs_obj else ''
    margin = qs_obj.qs_margin if qs_obj else 0.0
    gst_val = qs_obj.qs_gst if qs_obj else 0.0
    customer_obj = quotation_summary.qs_customer_name_2
    new_customer_name = quotation_summary.pkqt_customer_new_name

    if customer_obj and customer_obj.id == 210:
        customer_display_name = new_customer_name or ""
    elif customer_obj:
        customer_display_name = customer_obj.cu_nameshort or customer_obj.cu_name
    else:
        customer_display_name = new_customer_name or ""

    # Construct complete address: fallback to CustomerInfo address if qs_address is blank/incomplete
    address = quotation_summary.qs_address or ""
    if customer_obj and (not address or len(address.strip()) == 0):
        addr_parts = []
        if customer_obj.cu_address:
            addr_parts.append(customer_obj.cu_address.strip())
        if customer_obj.cu_pincode:
            addr_parts.append(f"Pincode: {customer_obj.cu_pincode.strip()}")
        address = "\n".join(addr_parts)
    total_sum=0
    for i in na_req:
        k=i.id
        qty=i.nad_quantity
        print('i', i)
        print('k', k)
        print('qty', qty)
        total_cost_wom=PkquotationInfo.objects.filter(pkqt_assessment_num=needassessment_id,pkqt_requirement=i).aggregate(total_cost=Sum('pkqt_total_cost'))['total_cost'] or 0
        print('total_cost_wom',total_cost_wom)
        try:
            total_cost_wm = round(total_cost_wom + (total_cost_wom * margin / 100), 0)
            gst = round(total_cost_wm * gst_val / 100, 0)
            final_cost = round(total_cost_wm + gst, 0)
            Nadimension.objects.filter(pk=k).update(nad_cost_unit=round(total_cost_wm,0))
        except:
            Nadimension.objects.filter(pk=k).update(nad_cost_unit=0)
        try:
            Nadimension.objects.filter(pk=k).update(nad_cost_total=round(total_cost_wm*qty,0))
        except:
            Nadimension.objects.filter(pk=k).update(nad_cost_total=0)
        # total_sum=round((total_sum+total_cost),2)
        
    # Re-fetch only quoted dimensions with updated costs for the PDF
    if quoted_dim_ids:
        quotation = list(Nadimension.objects.filter(id__in=quoted_dim_ids))
        totalbox_cost = Nadimension.objects.filter(id__in=quoted_dim_ids).aggregate(totalbox_cost=Sum('nad_cost_total'))['totalbox_cost'] or 0
    else:
        quotation = list(Nadimension.objects.filter(nad_assess_num=needassessment_id))
        totalbox_cost = Nadimension.objects.filter(nad_assess_num=needassessment_id).aggregate(totalbox_cost=Sum('nad_cost_total'))['totalbox_cost'] or 0

    for q in quotation:
        q.formatted_assess_num = str(q.nad_assess_num.na_assessment_num).replace('_', '_ ')

    print('totalbox_cost',totalbox_cost)
    gst=round(totalbox_cost*gst_val/100,0)
    final_cost=round((totalbox_cost+gst),0)
    today = datetime.now()
    formatted_date = today.strftime("%d-%b-%Y")
    context = {
        'address': address,
        'cost_includes': cost_includes,
        'notes': notes,
        'terms_condition': terms_condition,
        'client_scope': client_scope,
        'bvm_scope': bvm_scope,
        'quotation': quotation,
        'total_sum': totalbox_cost,
        'gst': gst,
        'gst_val': gst_val,
        'final_cost': final_cost,
        'quotation_number': quotation_number,
        'today_date': formatted_date,
        'customer_name': customer_display_name,
    }
    file_name = str("Quotation_") + str(needassessment_num) + str(".pdf")
    template_path = 'asset_mgt_app/bvm_pk_quotation_pdf.html'
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename={file_name}'

    template = get_template(template_path)
    html = template.render(context)

    # Create PDF
    pisa_status = pisa.CreatePDF(html, dest=response)

    if pisa_status.err:
        return HttpResponse('We has some error <pre>' + html + '</pre>')
    return response


@login_required(login_url='login_page')
def pk_quotationsummary_clone(request, pk_quotationsummary_id):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID') or (request.user.id if request.user.is_authenticated else None)
    user_ext = User_extInfo.objects.filter(user=user_id).first() if user_id else None
    role = user_ext.emp_role if user_ext else None
    role_id = role.id if role else 1
    quotationsummary = get_object_or_404(PkquotationsummaryInfo, pk=pk_quotationsummary_id)

    if request.method == "GET":
        na_id = quotationsummary.qs_assessment_num.id if quotationsummary.qs_assessment_num else None

        # Prefill the form with values from the quotation summary
        form = PkcostingsummaryForm(na_id=na_id, initial={
            'cs_assessment_num': quotationsummary.qs_assessment_num,
            'cs_wood_cost': quotationsummary.qs_wood_cost,
            'cs_engineer_cost': quotationsummary.qs_engineer_cost,
            'cs_labour_cost': quotationsummary.qs_labour_cost,
            'cs_margin': quotationsummary.qs_margin,
            'cs_total_cost_wm': quotationsummary.qs_total_cost_wm,
            'cs_rate_per_cft': quotationsummary.qs_rate_per_cft,
            'cs_total_cft': quotationsummary.qs_total_cft,
            'cs_crane_cost': quotationsummary.qs_crane_cost,
            'cs_ht_cost': quotationsummary.qs_ht_cost,
            'cs_management_cost': quotationsummary.qs_management_cost,
            'cs_material_cost': quotationsummary.qs_material_cost,
            'cs_transport_cost': quotationsummary.qs_transport_cost,
            'cs_total_cost_wom': quotationsummary.qs_total_cost_wom,
            'cs_address': quotationsummary.qs_address,
            'cs_cost_includes': quotationsummary.qs_cost_includes,
            'cs_notes': quotationsummary.qs_notes,
            'cs_terms_condition': quotationsummary.qs_terms_condition,
            'cs_client_scope': quotationsummary.qs_client_scope,
            'cs_bvm_scope': quotationsummary.qs_bvm_scope,
            'cs_customer_name': quotationsummary.qs_customer_name_2,
            'cs_customer_new_name': quotationsummary.pkqt_customer_new_name,
            'cs_gst': quotationsummary.qs_gst,
            'cs_final_cost': quotationsummary.qs_final_cost,
            'cs_estimation_type': 1,
        })

        context = {
            'form': form,
            'first_name': first_name,
            'user_id': user_id,
            'role': role,
            'role_id': role_id,
        }
        return render(request, "asset_mgt_app/pk_costingsummary_add.html", context)

    elif request.method == "POST":
        costing_summary_id = None
        na_id = request.POST.get('cs_assessment_num')
        form = PkcostingsummaryForm(request.POST, request.FILES, na_id=na_id)
        if form.is_valid():
            customer_po = form.cleaned_data['cs_customer_po']

            # Check for an existing costing summary with the same assessment number and customer PO
            existing_summary = PkcostingsummaryInfo.objects.filter(
                cs_assessment_num=quotationsummary.qs_assessment_num,
                cs_customer_po=customer_po
            ).exists()

            if existing_summary:
                messages.error(request, 'A costing summary with the same assessment number and customer PO already exists.')
            else:
                # Create a new costing summary and copy all the necessary values from quotation
                costing_summary = form.save(commit=False)
                costing_summary.cs_updated_by_id = user_id
                costing_summary.save()
                messages.success(request, 'Costing summary cloned and saved successfully.')
                costing_summary_id = costing_summary.id


                # Fetch the quotation data using cs_assessment_num
                quotations = PkquotationInfo.objects.filter(
                    pkqt_assessment_num=quotationsummary.qs_assessment_num,
                )


                print(f"DEBUG: Found {quotations.count()} quotations for assessment {quotationsummary.qs_assessment_num}")
                stock_status_instance = pk_stock_statusinfo.objects.get(id=1)
                if quotations.exists():
                    for quotation in quotations:
                        print(f"DEBUG: Cloning quotation ID {quotation.id} / Item {quotation.pkqt_item}")
                        # Fetch quotation data and directly save it to costing summary
                        try:
                            costing_info = PkcostingInfo.objects.create(
                                ct_cost_type=quotation.pkqt_cost_type,
                                ct_stock_description=quotation.pkqt_stock_description,
                                ct_width=quotation.pkqt_width,
                                ct_height=quotation.pkqt_height,
                                ct_cft=quotation.pkqt_cft,
                                ct_rate=quotation.pkqt_rate,
                                ct_days=quotation.pkqt_days,
                                ct_total_cost=quotation.pkqt_total_cost,
                                ct_quantity=quotation.pkqt_quantity,
                                ct_size=quotation.pkqt_size,
                                ct_uom=quotation.pkqt_uom,
                                ct_assessment_num=quotation.pkqt_assessment_num,
                                ct_length=quotation.pkqt_length,
                                ct_stock_type=quotation.pkqt_stock_type,
                                ct_stock_purchase_number=quotation.pkqt_stock_purchase_number,
                                ct_item=quotation.pkqt_item,
                                ct_itemdescription=quotation.pkqt_itemdescription,
                                ct_requirement=quotation.pkqt_requirement,
                                ct_requirement_size=quotation.pkqt_requirement_size,
                                ct_width_req=quotation.pkqt_width_req,
                                ct_height_req=quotation.pkqt_height_req,
                                ct_length_req=quotation.pkqt_length_req,
                                ct_quantity_req=quotation.pkqt_quantity_req,
                                ct_sqrt_req=quotation.pkqt_sqrt_req,
                                ct_stock_status=stock_status_instance,
                                ct_customer_name=quotation.pkqt_customer_name,
                                ct_customer_new_name=quotation.pkqt_customer_new_name2,
                                ct_customer_po=customer_po,
                                ct_updated_by=request.user,
                                ct_na_quantity=quotation.pkqt_na_quantity,
ct_totalbox_cost=quotation.pkqt_totalbox_cost,
                                ct_part_code=quotation.pkqt_part_code,
                                ct_weight_sqft=quotation.pkqt_weight_sqft,
                                ct_weight_received=quotation.pkqt_weight_received,
                                ct_weight_Consumption=quotation.pkqt_weight_Consumption,
                                ct_total_cft_display=round(quotation.pkqt_total_cft_display, 3),
                            )

                            # Create StockMaintenance Retrieval Record if it's a stock item (Type 8, Stock Type 1/4)
                            if quotation.pkqt_cost_type.id == 8 and quotation.pkqt_stock_purchase_number:
                                # User request: original GRN number should be in the 'sm_invoice_no' field for retrievals.
                                # No more 'RET-CLONE-' prefix.
                                ref_no = quotation.pkqt_stock_purchase_number
                                StockMaintenance.objects.create(
                                    sm_stock_type_id=2, # Retrieval
                                    sm_invoice_date=datetime.now().date(),
                                    sm_invoice_no=ref_no, # Standardizing: Putting original GRN here
                                    sm_description=f"Retrieved via Cloning for Assessment {quotation.pkqt_assessment_num}",
                                    sm_count=quotation.pkqt_quantity or 0,
                                    sm_total_cft=quotation.pkqt_sqrt_req or 0,
                                    sm_per_unit_cost=quotation.pkqt_rate or 0,
                                    sm_total_price=quotation.pkqt_totalbox_cost or 0,
                                    sm_updated_by_id=user_id
                                )
                            print(f"DEBUG: Successfully created costing info for quotation ID {quotation.id}")
                        except Exception as e:
                            print(f"DEBUG: Error cloning quotation ID {quotation.id} - {str(e)}")
                    messages.success(request, 'Quotation data saved to costing info successfully.')
                else:
                    messages.error(request, 'Quotation data could not be found.')
        else:
            # If the form is not valid, display specific field errors
            for field, errors in form.errors.items():
                messages.error(request, f"Error in {field}: {', '.join(errors)}")
            messages.error(request, 'Form is not valid. Please correct the errors.')

            # Check if costing_summary_id is set before redirecting
        if costing_summary_id:
            return redirect('/SMS/costingsummary_update/' + str(costing_summary_id))
        else:
            return redirect(request.META.get('HTTP_REFERER', '/'))

@login_required(login_url='login_page')
def pk_quotationsummary_clone_po(request, purchaseorder_id):
    """
    Clones all items from the Purchase Order Dimensions into a single Costing Summary.
    Uses 'Line-Level' cloning to support multiple lines of the same item with different quantities/dates.
    """
    po = get_object_or_404(PkpurchaseorderInfo, id=purchaseorder_id)
    po_items = POdimension.objects.filter(pod_po_num=po)
    
    # Get stock status for costing (default 1)
    try:
        stock_status_instance = pk_stock_statusinfo.objects.get(id=1)
    except pk_stock_statusinfo.DoesNotExist:
        stock_status_instance = None

    try:
        wip_status = StatusList.objects.get(id=6)
    except StatusList.DoesNotExist:
        wip_status = None

    cloned_count = 0
    
    # NEW: Cleanup existing costing records for this PO that are no longer in the PO dimensions
    # Using Line-Level ID (POdimension ID) for cleanup
    current_pod_ids = po_items.values_list('id', flat=True)
    PkcostingInfo.objects.filter(ct_customer_po=po).exclude(ct_po_dimension_id__in=current_pod_ids).delete()



    summary = PkcostingsummaryInfo.objects.filter(cs_customer_po=po).order_by('-id').first()
    if not summary:
        summary = PkcostingsummaryInfo.objects.create(
            cs_customer_po=po,
            cs_assessment_num=po_items.first().pod_assess_num if po_items.exists() else po.po_assessment_num,
            cs_customer_name=po.po_customer_name,
            cs_status=wip_status,
        )

    # Auto-generate Job Number for the Costing Summary if not assigned
    if not summary.cs_job_no:
        fy = get_financial_year()
        branch_id = get_session_branch_id(request)
        branch_code = get_branch_code(branch_id)
        prefix = f"{fy}_{branch_code}_JOB_"
        summary.cs_job_no = generate_next_number(PkcostingsummaryInfo, 'cs_job_no', prefix, 4)
        summary.save()

    for po_item in po_items:
        # Find all quotation details matching this item (Nadimension)
        quotations = PkquotationInfo.objects.filter(
            pkqt_requirement=po_item.pod_nad
        )
        
        for q in quotations:
            # Check if already cloned to prevent duplicates for this SPECIFIC PO LINE & Stock Item
            if not PkcostingInfo.objects.filter(
                ct_customer_po=po,
                ct_po_dimension=po_item,
                ct_cost_type=q.pkqt_cost_type,
                ct_stock_description=q.pkqt_stock_description,
                ct_part_code=q.pkqt_part_code
            ).exists():
                PkcostingInfo.objects.create(
                    ct_cost_type=q.pkqt_cost_type,
                    ct_stock_description=q.pkqt_stock_description,
                    ct_width=q.pkqt_width,
                    ct_height=q.pkqt_height,
                    ct_cft=q.pkqt_cft,
                    ct_rate=q.pkqt_rate,
                    ct_days=q.pkqt_days,
                    ct_total_cost=q.pkqt_total_cost,
                    ct_quantity=q.pkqt_quantity,
                    ct_size=q.pkqt_size,
                    ct_uom=q.pkqt_uom,
                    ct_assessment_num=q.pkqt_assessment_num,
                    ct_length=q.pkqt_length,
                    ct_stock_type=q.pkqt_stock_type,
                    ct_stock_purchase_number=q.pkqt_stock_purchase_number,
                    ct_item=q.pkqt_item,
                    ct_itemdescription=q.pkqt_itemdescription,
                    ct_requirement=q.pkqt_requirement,
                    ct_requirement_size=q.pkqt_requirement_size,
                    ct_width_req=q.pkqt_width_req,
                    ct_height_req=q.pkqt_height_req,
                    ct_length_req=q.pkqt_length_req,
                    ct_quantity_req=po_item.pod_quantity,  # IMPORTANT: Use quantity from PO line
                    ct_sqrt_req=q.pkqt_sqrt_req,
                    ct_stock_status=stock_status_instance,
                    ct_customer_name=q.pkqt_customer_name,
                    ct_customer_new_name=q.pkqt_customer_new_name2,
                    ct_customer_po=po,
                    ct_updated_by=request.user,
                    ct_na_quantity=q.pkqt_na_quantity,
                    ct_totalbox_cost=q.pkqt_totalbox_cost,
                    ct_part_code=q.pkqt_part_code,
                    ct_total_cft_display=q.pkqt_total_cft_display,
                    ct_po_dimension=po_item,  # NEW: Link to the specific PO line
                    ct_job_no=summary.cs_job_no  # NEW: Assign the job number to costing lines
                )
                cloned_count += 1

    if cloned_count > 0:
        messages.success(request, f'Successfully cloned {cloned_count} items to Costing.')
    else:
        messages.info(request, 'No new items found to clone for this PO (Already synced or missing quotations).')
    
    # Redirect to the Costing Summary update page
    if summary:
        return redirect('/SMS/costingsummary_update/' + str(summary.id))
    
    return redirect('costing_list')

@login_required(login_url='login_page')
def pk_quotationsummary_revise(request, pk_quotationsummary_id):
    """
    Creates a new Revision of an existing Quotation Summary.
    Preserves the previous revision intact with status 'Cancelled/Rejected',
    creates the new revision with -R{N} suffix, clones all line items,
    and opens the new revision for editing in the Excel Costing Matrix.
    """
    user_id = request.session.get('ses_userID')
    quotationsummary = get_object_or_404(PkquotationsummaryInfo, pk=pk_quotationsummary_id)

    revision_reason = request.POST.get('revision_reason', '').strip()
    if not revision_reason and request.GET.get('reason'):
        revision_reason = request.GET.get('reason', '').strip()
    if not revision_reason:
        revision_reason = 'Customer requested pricing / specification revision'

    root_parent = quotationsummary.qs_parent_quotation or quotationsummary
    current_rev = quotationsummary.qs_revision_number or 0
    new_rev = current_rev + 1

    # Base quotation number
    raw_num = quotationsummary.qs_quotation_number or f"QS_{quotationsummary.id}"
    if '-R' in raw_num:
        base_num = raw_num.split('-R')[0]
    else:
        base_num = raw_num
    new_quotation_number = f"{base_num}-R{new_rev}"

    # Archive the old quotation summary
    try:
        cancelled_status = StatusList.objects.get(id=8)
    except StatusList.DoesNotExist:
        cancelled_status = quotationsummary.qs_status

    quotationsummary.qs_status = cancelled_status
    quotationsummary.qs_is_latest = False
    quotationsummary.save()

    # Also mark any sibling revisions as not latest
    PkquotationsummaryInfo.objects.filter(
        Q(id=root_parent.id) | Q(qs_parent_quotation=root_parent)
    ).update(qs_is_latest=False)

    try:
        wip_status = StatusList.objects.get(id=6)
    except StatusList.DoesNotExist:
        wip_status = quotationsummary.qs_status

    # Create new revision record
    new_qs = PkquotationsummaryInfo.objects.create(
        qs_assessment_num=quotationsummary.qs_assessment_num,
        qs_wood_cost=quotationsummary.qs_wood_cost,
        qs_plywood_cost=quotationsummary.qs_plywood_cost,
        qs_engineer_cost=quotationsummary.qs_engineer_cost,
        qs_labour_cost=quotationsummary.qs_labour_cost,
        qs_margin=quotationsummary.qs_margin,
        qs_total_cost_wm=quotationsummary.qs_total_cost_wm,
        qs_rate_per_cft=quotationsummary.qs_rate_per_cft,
        qs_total_cft=quotationsummary.qs_total_cft,
        qs_total_sqft=quotationsummary.qs_total_sqft,
        qs_crane_cost=quotationsummary.qs_crane_cost,
        qs_ht_cost=quotationsummary.qs_ht_cost,
        qs_management_cost=quotationsummary.qs_management_cost,
        qs_material_cost=quotationsummary.qs_material_cost,
        qs_transport_cost=quotationsummary.qs_transport_cost,
        qs_total_cost_wom=quotationsummary.qs_total_cost_wom,
        qs_address=quotationsummary.qs_address,
        qs_cost_includes=quotationsummary.qs_cost_includes,
        qs_notes=quotationsummary.qs_notes,
        qs_terms_condition=quotationsummary.qs_terms_condition,
        qs_client_scope=quotationsummary.qs_client_scope,
        qs_bvm_scope=quotationsummary.qs_bvm_scope,
        qs_quotation_number=new_quotation_number,
        qs_customer_name_2=quotationsummary.qs_customer_name_2,
        qs_status=wip_status,
        qs_gst=quotationsummary.qs_gst,
        qs_final_cost=quotationsummary.qs_final_cost,
        pkqt_customer_new_name=quotationsummary.pkqt_customer_new_name,
        qs_revision_number=new_rev,
        qs_parent_quotation=root_parent,
        qs_revision_reason=revision_reason,
        qs_is_latest=True,
        qs_updated_by_id=user_id
    )

    # Clone all line items from the old quote to the new revision
    items_to_clone = PkquotationInfo.objects.filter(pkqt_quotation_summary=quotationsummary)
    if not items_to_clone.exists():
        items_to_clone = PkquotationInfo.objects.filter(
            pkqt_assessment_num=quotationsummary.qs_assessment_num,
            pkqt_quotation_summary__isnull=True
        )

    cloned_items_count = 0
    for itm in items_to_clone:
        itm.pk = None
        itm.id = None
        itm.pkqt_quotation_summary = new_qs
        itm.save()
        cloned_items_count += 1

    # Update session
    request.session['na_assessment_id'] = new_qs.qs_assessment_num_id
    request.session['na_assessment_num_id'] = new_qs.qs_assessment_num_id
    request.session['quotationsummary_id'] = new_qs.id

    from django.contrib import messages
    messages.success(
        request, 
        f'Quotation Revision Created! Revision R{new_rev} ({new_quotation_number}) is now ready. Previous Revision R{current_rev} has been archived.'
    )

    redirect_target = request.GET.get('target', 'summary')
    if redirect_target == 'matrix':
        return redirect(f"/SMS/box_costing_matrix/{new_qs.qs_assessment_num_id}/?summary_id={new_qs.id}")
    return redirect(f"/SMS/pk_quotationsummary_update/{new_qs.id}")


@login_required(login_url='login_page')
def pk_quotation_job_delete(request, pk_quotationsummary_id, req_id):
    """
    Deletes all quotation line items associated with a specific requirement / job
    from the quotation summary and recalculates totals.
    """
    quotationsummary = get_object_or_404(PkquotationsummaryInfo, pk=pk_quotationsummary_id)
    needassessment_id = quotationsummary.qs_assessment_num_id

    # Target quotation items for this requirement
    q_filter = Q(pkqt_assessment_num_id=needassessment_id, pkqt_requirement_id=req_id)
    if PkquotationInfo.objects.filter(pkqt_quotation_summary_id=pk_quotationsummary_id, pkqt_requirement_id=req_id).exists():
        q_filter = Q(pkqt_quotation_summary_id=pk_quotationsummary_id, pkqt_requirement_id=req_id)

    deleted_count, _ = PkquotationInfo.objects.filter(q_filter).delete()

    from .pk_quotation_view import recalculate_dependent_costs
    recalculate_dependent_costs(needassessment_id, request)

    # Recalculate remaining summary costs
    remaining_items = PkquotationInfo.objects.filter(
        Q(pkqt_quotation_summary_id=pk_quotationsummary_id) |
        (Q(pkqt_assessment_num_id=needassessment_id) & Q(pkqt_quotation_summary__isnull=True))
    )

    wood_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [1, 5]), 3)
    plywood_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [4, 6]), 3)
    material_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if (q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id == 2) or q.pkqt_cost_type_id == 11), 3)
    engineer_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 2), 3)
    labour_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if q.pkqt_cost_type_id in [3, 9]), 3)
    crane_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 6), 3)
    ht_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 5), 3)
    transport_cost = round(sum(q.pkqt_totalbox_cost or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 4), 3)
    total_cft = round(sum(q.pkqt_total_cft_display or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [1, 5]), 3)
    total_sqft = round(sum(q.pkqt_sqrt_req or 0.0 for q in remaining_items if q.pkqt_cost_type_id == 8 and q.pkqt_stock_type_id in [4, 6]), 3)

    total_wom = round(sum([wood_cost, plywood_cost, material_cost, engineer_cost, labour_cost, crane_cost, ht_cost, transport_cost]), 2)
    margin_pct = float(quotationsummary.qs_margin or 0.0)
    total_wm = round(total_wom / (1.0 - margin_pct / 100.0), 2) if margin_pct < 100 else total_wom
    gst_pct = float(quotationsummary.qs_gst or 0.0)
    final_cost = round(total_wm * (1.0 + gst_pct / 100.0), 2)

    rate_per_cft = round(wood_cost / total_cft, 2) if total_cft > 0 else 0.0
    rate_per_sqft = round(plywood_cost / total_sqft, 2) if total_sqft > 0 else 0.0

    PkquotationsummaryInfo.objects.filter(id=pk_quotationsummary_id).update(
        qs_wood_cost=wood_cost,
        qs_plywood_cost=plywood_cost,
        qs_total_cft=total_cft,
        qs_total_sqft=total_sqft,
        qs_rate_per_cft=rate_per_cft,
        qs_engineer_cost=engineer_cost,
        qs_labour_cost=labour_cost,
        qs_crane_cost=crane_cost,
        qs_ht_cost=ht_cost,
        qs_material_cost=material_cost,
        qs_transport_cost=transport_cost,
        qs_total_cost_wom=total_wom,
        qs_total_cost_wm=total_wm,
        qs_final_cost=final_cost
    )

    from django.contrib import messages
    messages.success(request, f'Quotation line items for the selected box item deleted successfully.')
    return redirect('pk_quotationsummary_update', pk_quotationsummary_id=pk_quotationsummary_id)
