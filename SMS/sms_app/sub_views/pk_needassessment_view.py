from datetime import datetime

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpResponse
from django.template.loader import get_template
from xhtml2pdf import pisa

from ..forms import PkneedassessmentForm,NadimensionForm
from ..models import (
    PkquotationsummaryInfo, PkquotationInfo, POdimension, Natypeofreq, Unitofmeasure, 
    Naconsumables, VehicletypeInfo, Pkstocktype, Pkwooddescription, Nadimensiontype, 
    PkpurchaseorderInfo, PkcostingsummaryInfo, PkcostingInfo, commentsInfo, User_extInfo, 
    PkneedassessmentInfo, PkneedassessmentAttachmentInfo, Nadimension, Natypeofwork, Packreuqirementinfo, 
    Nawoodtreatmentreq, Nabvmcustomer, Nawoodnorms, Natypeofaccess, Naplywoodthickness, 
    Natypeofplywood, Natypeofwood
)
from django.shortcuts import render, redirect, get_object_or_404
from random import randint
from django.contrib import messages
from django.http import JsonResponse
from .general_utils import get_financial_year, generate_next_number, get_branch_code, get_session_branch_id

def get_tracker_flags(na_id):
    """
    Return a dict of completed flags for each PMS stage.
    """
    flags = {
        'assessment_done': False,
        'quotation_done': False,
        'po_done': False,
        'costing_done': False,
        'acceptance_done': False,
        'gate_pass_done': False,
    }
    if not na_id:
        return flags
        
    # 1. Assessment
    na = PkneedassessmentInfo.objects.filter(pk=na_id).first()
    if na:
        flags['assessment_done'] = bool(na.na_status and na.na_status.id == 5)

    # 2. Quotation
    qs = PkquotationsummaryInfo.objects.filter(qs_assessment_num=na_id).first()
    if qs:
        flags['quotation_done'] = bool(qs.qs_status and qs.qs_status.id == 5)

    # 3. Purchase Order
    po = PkpurchaseorderInfo.objects.filter(po_assessment_num=na_id).first()
    if po:
        flags['po_done'] = bool(po.po_status and po.po_status.id == 5)

    # 4. Costing
    cs = PkcostingsummaryInfo.objects.filter(cs_assessment_num=na_id).first()
    if cs:
        flags['costing_done'] = bool(cs.cs_status and cs.cs_status.id == 5)
        
    # 5. Acceptance (All costing items must be accepted, status id 5)
    from ..models import PkcostingInfo
    has_items = PkcostingInfo.objects.filter(ct_assessment_num=na_id).exists()
    if has_items:
        pending = PkcostingInfo.objects.filter(ct_assessment_num=na_id).exclude(ct_stock_status_id=5).exists()
        flags['acceptance_done'] = not pending
    else:
        flags['acceptance_done'] = False

    # 6. Invoice
    from ..sub_models.pk_invoice_mod import PkInvoice
    flags['invoice_done'] = PkInvoice.objects.filter(inv_assessment_num=na_id).exists()

    # 7. Gate Pass / DC
    from ..models import PackingGateReturn
    flags['gate_pass_done'] = PackingGateReturn.objects.filter(gp_assessment_num=na_id).exists()

    return flags



@login_required(login_url='login_page')
def needassessment_add(request,needassessment_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID') or (request.user.id if request.user.is_authenticated else None)
    user_ext = User_extInfo.objects.filter(user=user_id).first() if user_id else None
    role = user_ext.emp_role if user_ext else None

    if request.method == "GET":
        if needassessment_id == 0:
            form = PkneedassessmentForm()
            context = {
                'form': form,
                'first_name': first_name,
                'user_id': user_id,
                'role': role,
            }
        else:
            needassessment=PkneedassessmentInfo.objects.get(pk=needassessment_id)
            form = PkneedassessmentForm(instance=needassessment)
            needassessment_id=PkneedassessmentInfo.objects.get(pk=needassessment_id).id
            needassessment_num=PkneedassessmentInfo.objects.get(pk=needassessment_id).na_assessment_num
            request.session['na_assessment_id'] = needassessment_id
            request.session['na_assessment_num'] = needassessment_num
            na_dimension_list=Nadimension.objects.filter(nad_assess_num=needassessment_id)
            comments_list= commentsInfo.objects.filter(comments_ref=needassessment_num)
            
            # Fetch linked quotations for the hub
            linked_quotations = PkquotationsummaryInfo.objects.filter(qs_assessment_num=needassessment_id)
            na_attachments = PkneedassessmentAttachmentInfo.objects.filter(na=needassessment).order_by('-uploaded_at')
            
            context={
                'form': form,
                'first_name': first_name,
                'user_id': user_id,
                'role': role,
                'na_dimension_list': na_dimension_list,
                'comments_list': comments_list,
                'linked_quotations': linked_quotations,
                'na_attachments': na_attachments,
                'current_step': 'assessment',
                'tracker_flags': get_tracker_flags(needassessment_id),
                'hide_top_messages': True,
                }
        return render(request, "asset_mgt_app/pk_needassessment_add.html", context)
    else:
        if needassessment_id == 0:
            form = PkneedassessmentForm(request.POST,request.FILES)
            if form.is_valid():
                # Generate Random Assessment number
                # Save the form but don't commit immediately
                instance = form.save(commit=False)
                instance.save()  # Now the ID is generated
                form.save_m2m()  # CRITICAL: Save Many-to-Many fields when using commit=False

                # Generate assessment number based on the financial year and next sequence (Branch specific)
                fy = get_financial_year()
                branch_id = get_session_branch_id(request)
                branch_code = get_branch_code(branch_id)
                prefix = f"{fy}_{branch_code}_AS_"
                assessment_num_next = generate_next_number(PkneedassessmentInfo, 'na_assessment_num', prefix, 6)

                # Update the field and save only that field
                instance.na_assessment_num = assessment_num_next
                instance.save(update_fields=['na_assessment_num'])

                # Process multiple attachments
                for f in request.FILES.getlist('na_attach_files'):
                    PkneedassessmentAttachmentInfo.objects.create(
                        na=instance,
                        file=f,
                        filename=f.name
                    )

                messages.success(request, 'Record Updated Successfully with Assessment Number: ' + assessment_num_next)
                return redirect(f'/SMS/needassessment_update/{instance.id}')
            else:
                print("needassessment Form is Not Valid")
                messages.error(request, 'Record Not Updated Successfully')

                for field, errors in form.errors.items():
                    for error in errors:
                        print(f"Error in {field}: {error}")
                        messages.error(request, f"Error in {field}: {error}")

                return redirect(request.META['HTTP_REFERER'])
        else:
            needassessment = PkneedassessmentInfo.objects.get(pk=needassessment_id)
            form = PkneedassessmentForm(request.POST,request.FILES,instance=needassessment)
            if form.is_valid():
                instance = form.save()
                
                # Process multiple attachments
                for f in request.FILES.getlist('na_attach_files'):
                    PkneedassessmentAttachmentInfo.objects.create(
                        na=instance,
                        file=f,
                        filename=f.name
                    )

                print("needassessment Form is Valid")
                messages.success(request, 'Record Updated Successfully')
            else:
                print("needassessment Form is Not Valid")
                messages.error(request, 'Record Not Updated Successfully')
            return redirect(request.META['HTTP_REFERER'])


@login_required(login_url='login_page')
def delete_na_attachment(request, att_id):
    if request.method == 'POST':
        try:
            att = PkneedassessmentAttachmentInfo.objects.get(id=att_id)
            att.file.delete(save=False)
            att.delete()
            return JsonResponse({'status': 'success'})
        except PkneedassessmentAttachmentInfo.DoesNotExist:
            return JsonResponse({'status': 'error', 'message': 'Attachment not found'}, status=404)
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)
        # return redirect('/SMS/requirements_list')

# List needassessment
@login_required(login_url='login_page')
def needassessment_list(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID') or (request.user.id if request.user.is_authenticated else None)
    user_ext = User_extInfo.objects.filter(user=user_id).first() if user_id else None
    role = user_ext.emp_role if user_ext else None
    context = {
            'needassessment_list' : PkneedassessmentInfo.objects.all().order_by('-na_updated_at'),
            'first_name': first_name,
            'role': role,
        }
    return render(request,"asset_mgt_app/pk_needassessment_list.html",context)

def _resolve_assessment_id(assessment_ref):
    if isinstance(assessment_ref, int):
        return assessment_ref
    if isinstance(assessment_ref, PkneedassessmentInfo):
        return assessment_ref.id
    if isinstance(assessment_ref, str):
        if assessment_ref.isdigit():
            return int(assessment_ref)
        na = PkneedassessmentInfo.objects.filter(na_assessment_num=assessment_ref).first()
        return na.id if na else None
    return None

#Delete needassessment
@login_required(login_url='login_page')
def needassessment_delete(request,needassessment_id):
    needassessment = PkneedassessmentInfo.objects.get(pk=needassessment_id)

    # Deleting PkcostingInfo objects
    Pkcosting_delete(needassessment.id)

    # Deleting Pkcosting summary objects
    Pkcostingsummary_delete(needassessment.id)

    # Deleting Pkpurchaseorders objects
    Pkpurchaseorder_delete(needassessment.id)

    # Deleting Pkpurchaseorders dims objects
    Pkpurchaseorder_dim_delete(needassessment.id)

    #Deleting Pkquotations objects
    Pkquotation_delete(needassessment.id)

    # Deleting quotation summary objects
    Pkquotation_summary_delete(needassessment.id)

    # Deleting Pkneedassessment dims objects
    Pkneedassessment_dim_delete(needassessment.id)

    # Deleting need assessment objects
    needassessment.delete()

    return redirect('/SMS/needassessment_list')


def Pkcosting_delete(assessment_num, job_no=None):
    try:
        if job_no:
            costing_objects = PkcostingInfo.objects.filter(ct_job_no=job_no)
        else:
            aid = _resolve_assessment_id(assessment_num)
            costing_objects = PkcostingInfo.objects.filter(ct_assessment_num_id=aid) if aid else PkcostingInfo.objects.none()

        if costing_objects.exists():
            costing_objects.delete()
    except Exception as e:
        print(f"Error in Pkcosting_delete: {e}")


def Pkcostingsummary_delete(assessment_num, job_no=None):
    try:
        if job_no:
            summaries = PkcostingsummaryInfo.objects.filter(cs_job_no=job_no)
        else:
            aid = _resolve_assessment_id(assessment_num)
            summaries = PkcostingsummaryInfo.objects.filter(cs_assessment_num_id=aid) if aid else PkcostingsummaryInfo.objects.none()
            
        if summaries.exists():
            summaries.delete()
    except Exception as e:
        print(f"Error in Pkcostingsummary_delete: {e}")


def Pkpurchaseorder_delete(assessment_num):
    try:
        aid = _resolve_assessment_id(assessment_num)
        customer_po_objects = PkpurchaseorderInfo.objects.filter(po_assessment_num_id=aid) if aid else PkpurchaseorderInfo.objects.none()
        if customer_po_objects.exists():
            customer_po_objects.delete()
    except Exception as e:
        print(f"An error occurred while deleting PkpurchaseorderInfo: {e}")


def Pkpurchaseorder_dim_delete(assessment_num):
    try:
        aid = _resolve_assessment_id(assessment_num)
        customer_po_dim_objects = POdimension.objects.filter(pod_assess_num_id=aid) if aid else POdimension.objects.none()
        if customer_po_dim_objects.exists():
            customer_po_dim_objects.delete()
    except Exception as e:
        print(f"An error occurred while deleting Pkpurchaseorder dimensions: {e}")


def Pkquotation_delete(assessment_num):
    try:
        aid = _resolve_assessment_id(assessment_num)
        quotation_objects = PkquotationInfo.objects.filter(pkqt_assessment_num_id=aid) if aid else PkquotationInfo.objects.none()
        if quotation_objects.exists():
            quotation_objects.delete()
    except Exception as e:
        print(f"An error occurred while deleting PkquotationInfo: {e}")


def Pkquotation_summary_delete(assessment_num):
    try:
        aid = _resolve_assessment_id(assessment_num)
        quotationsummary_objects = PkquotationsummaryInfo.objects.filter(qs_assessment_num_id=aid) if aid else PkquotationsummaryInfo.objects.none()
        if quotationsummary_objects.exists():
            quotationsummary_objects.delete()
    except Exception as e:
        print(f"An error occurred while deleting PkquotationsummaryInfo: {e}")

def Pkneedassessment_dim_delete(assessment_num):
    try:
        aid = _resolve_assessment_id(assessment_num)
        na_dim_objects = Nadimension.objects.filter(nad_assess_num_id=aid) if aid else Nadimension.objects.none()
        if na_dim_objects.exists():
            na_dim_objects.delete()
    except Exception as e:
        print(f"An error occurred in Pkneedassessment_dim_delete: {e}")

@login_required(login_url='login_page')
def na_dimension_cancel(request,needassessment_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    needassessment_id=request.session.get('na_assessment_id')
    return redirect('/SMS/needassessment_update/' + str(needassessment_id))
@login_required(login_url='login_page')
def na_dimension_add(request, na_dimension_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID') or (request.user.id if request.user.is_authenticated else None)
    user_ext = User_extInfo.objects.filter(user=user_id).first() if user_id else None
    role = user_ext.emp_role if user_ext else None
    role_id = role.id if role else 1
    na_assessment_num_id = request.session.get('na_assessment_id')
    # Retrieve related status from PkneedassessmentInfo
    na_status = None
    assessment_instance = None
    if na_assessment_num_id:
        try:
            assessment_instance = PkneedassessmentInfo.objects.select_related('na_customer_name').get(id=na_assessment_num_id)
            na_status = assessment_instance.na_status.id if assessment_instance.na_status else None
        except PkneedassessmentInfo.DoesNotExist:
            na_status = None

    if request.method == "GET":
        if na_dimension_id == 0:
            # Get session values and only prefill if it's the SAME assessment
            last_assessment_id = request.session.get('last_nad_assessment_id')
            
            if last_assessment_id and str(last_assessment_id) == str(na_assessment_num_id):
                wood_type_ids = request.session.get('last_nad_wood_type_list', [])
                wood_desc_ids = request.session.get('last_nad_wood_description_list', [])
                consumables_ids = request.session.get('last_nad_consumables_list', [])

                initial_data = {
                    'nad_type_of_req': Natypeofreq.objects.filter(id=request.session.get('last_nad_type_of_req')).first(),
                    'nad_quantity': request.session.get('last_nad_quantity'),
                    'nad_vechicle_type': VehicletypeInfo.objects.filter(id=request.session.get('last_nad_vechicle_type')).first(),
                    'nad_uom': Unitofmeasure.objects.filter(id=request.session.get('last_nad_uom')).first(),
                    'nad_dimension_type': Nadimensiontype.objects.filter(id=request.session.get('last_nad_dimension_type')).first(),
                }

                form = NadimensionForm(initial=initial_data)

                # Prefill ManyToMany after form init
                if wood_type_ids:
                    form.fields['nad_wood_type'].initial = Pkstocktype.objects.filter(id__in=wood_type_ids)
                if wood_desc_ids:
                    form.fields['nad_wood_description'].initial = Pkwooddescription.objects.filter(id__in=wood_desc_ids)
                if consumables_ids:
                    form.fields['nad_consumables'].initial = Naconsumables.objects.filter(id__in=consumables_ids)
            else:
                form = NadimensionForm()

        else:
            na_dimensioninfo = Nadimension.objects.get(pk=na_dimension_id)
            form = NadimensionForm(instance=na_dimensioninfo)

        from ..models import PkBomRuleMaster
        cust_id = assessment_instance.na_customer_name_id if assessment_instance else None
        bom_rules = PkBomRuleMaster.objects.filter(br_is_active=True).select_related('br_customer').order_by('br_bom_code', 'br_name')
        if cust_id:
            from django.db.models import Q
            bom_rules = bom_rules.filter(Q(br_customer_id=cust_id) | Q(br_customer__isnull=True))

        context = {
            'form': form,
            'bom_rules': bom_rules,
            'first_name': first_name,
            'user_id': user_id,
            'role_id': role_id,
            'na_assessment_num_id': na_assessment_num_id,
            'na_status': na_status,  # Pass to template
            'na_customer_id': assessment_instance.na_customer_name_id if assessment_instance else None,
            'na_customer_name': str(assessment_instance.na_customer_name) if (assessment_instance and assessment_instance.na_customer_name) else '',
        }

        return render(request, "asset_mgt_app/na_dimension_add.html", context)

    else:
        if na_dimension_id == 0:
            form = NadimensionForm(request.POST)
            if form.is_valid():
                instance = form.save()
                # Generate Item number based on financial year (Branch specific)
                fy = get_financial_year()
                branch_id = get_session_branch_id(request)
                branch_code = get_branch_code(branch_id)
                prefix = f"{fy}_{branch_code}_ITM_"
                na_item_num_next = generate_next_number(Nadimension, 'nad_item', prefix, 6)
                bom_rule_id = request.POST.get('nad_bom_rule') or None
                Nadimension.objects.filter(id=instance.id).update(nad_item=na_item_num_next, nad_bom_rule_id=bom_rule_id)

                # Save/Sync to Customer Box Item Master
                if request.POST.get('save_to_master') == 'on':
                    from ..models import CustomerBoxItemMaster
                    master_name = (request.POST.get('master_item_name') or '').strip() or str(instance.nad_type_of_req or 'Standard Box')
                    cust_obj = instance.nad_assess_num.na_customer_name if instance.nad_assess_num else None

                    if instance.nad_master_item:
                        master_obj = instance.nad_master_item
                        if master_name:
                            master_obj.cbm_item_name = master_name
                        master_obj.cbm_length = instance.nad_length
                        master_obj.cbm_width = instance.nad_width
                        master_obj.cbm_height = instance.nad_height
                        master_obj.cbm_clearance = instance.nad_clearance or 0.0
                        master_obj.cbm_plywood_thickness = instance.nad_plywood_thickness or 0.0
                        master_obj.cbm_clr_length = instance.nad_clr_length
                        master_obj.cbm_clr_width = instance.nad_clr_width
                        master_obj.cbm_clr_top = instance.nad_clr_top
                        master_obj.cbm_thk_length = instance.nad_thk_length
                        master_obj.cbm_thk_width = instance.nad_thk_width
                        master_obj.cbm_thk_height = instance.nad_thk_height
                        master_obj.cbm_uom = instance.nad_uom
                        master_obj.cbm_job_weight = instance.nad_job_weight
                        master_obj.cbm_dimension_type = instance.nad_dimension_type
                        master_obj.cbm_type_of_req = instance.nad_type_of_req
                        master_obj.cbm_vechicle_type = instance.nad_vechicle_type
                        master_obj.save()
                        master_obj.cbm_wood_type.set(instance.nad_wood_type.all())
                        master_obj.cbm_wood_description.set(instance.nad_wood_description.all())
                        master_obj.cbm_consumables.set(instance.nad_consumables.all())
                    else:
                        cbm_code = generate_next_number(CustomerBoxItemMaster, 'cbm_bvm_code', 'CBM_', 5)
                        master_obj = CustomerBoxItemMaster.objects.create(
                            cbm_customer=cust_obj,
                            cbm_bvm_code=cbm_code,
                            cbm_item_code=cbm_code,
                            cbm_item_name=master_name,
                            cbm_type_of_req=instance.nad_type_of_req,
                            cbm_dimension_type=instance.nad_dimension_type,
                            cbm_length=instance.nad_length,
                            cbm_width=instance.nad_width,
                            cbm_height=instance.nad_height,
                            cbm_clearance=instance.nad_clearance or 0.0,
                            cbm_plywood_thickness=instance.nad_plywood_thickness or 0.0,
                            cbm_clr_length=instance.nad_clr_length,
                            cbm_clr_width=instance.nad_clr_width,
                            cbm_clr_top=instance.nad_clr_top,
                            cbm_thk_length=instance.nad_thk_length,
                            cbm_thk_width=instance.nad_thk_width,
                            cbm_thk_height=instance.nad_thk_height,
                            cbm_uom=instance.nad_uom,
                            cbm_job_weight=instance.nad_job_weight,
                            cbm_vechicle_type=instance.nad_vechicle_type,
                            cbm_updated_by=instance.nad_updated_by,
                        )
                        master_obj.cbm_wood_type.set(instance.nad_wood_type.all())
                        master_obj.cbm_wood_description.set(instance.nad_wood_description.all())
                        master_obj.cbm_consumables.set(instance.nad_consumables.all())
                        part_label = f"{master_obj.cbm_bvm_code} - {master_obj.cbm_item_name}".strip(' -')
                        Nadimension.objects.filter(id=instance.id).update(
                            nad_master_item=master_obj,
                            nad_customer_part_code=part_label[:120],
                        )

                # Store last submitted values in session
                request.session['last_nad_type_of_req'] = form.cleaned_data['nad_type_of_req'].id if form.cleaned_data.get('nad_type_of_req') else None
                request.session['last_nad_quantity'] = form.cleaned_data.get('nad_quantity')

                request.session['last_nad_wood_type_list'] = [obj.id for obj in form.cleaned_data.get('nad_wood_type')] if form.cleaned_data.get('nad_wood_type') else []
                request.session['last_nad_wood_description_list'] = [obj.id for obj in form.cleaned_data.get('nad_wood_description')] if form.cleaned_data.get('nad_wood_description') else []
                request.session['last_nad_consumables_list'] = [obj.id for obj in form.cleaned_data.get('nad_consumables')] if form.cleaned_data.get('nad_consumables') else []

                request.session['last_nad_vechicle_type'] = form.cleaned_data['nad_vechicle_type'].id if form.cleaned_data.get('nad_vechicle_type') else None
                request.session['last_nad_uom'] = form.cleaned_data['nad_uom'].id if form.cleaned_data.get('nad_uom') else None
                request.session['last_nad_dimension_type'] = form.cleaned_data['nad_dimension_type'].id if form.cleaned_data.get('nad_dimension_type') else None
                request.session['last_nad_assessment_id'] = na_assessment_num_id

                messages.success(request, "Record Saved Successfully")
            else:
                for field, errors in form.errors.items():
                    for error in errors:
                        messages.error(request, f"Error in {field}: {error}")
                messages.error(request, "Record Not Saved")
        else:
            na_dimensioninfo = Nadimension.objects.get(pk=na_dimension_id)
            form = NadimensionForm(request.POST, instance=na_dimensioninfo)
            if form.is_valid():
                inst = form.save()
                bom_rule_id = request.POST.get('nad_bom_rule') or None
                Nadimension.objects.filter(id=inst.id).update(nad_bom_rule_id=bom_rule_id)
                messages.success(request, "Record Updated Successfully")
            else:
                for field, errors in form.errors.items():
                    for error in errors:
                        messages.error(request, f"Error in {field}: {error}")
                messages.error(request, "Update Failed")

            return redirect(request.META.get('HTTP_REFERER', 'redirect_if_referer_not_found'))

        return redirect(request.META['HTTP_REFERER'])

@login_required(login_url='login_page')
def na_dimension_list(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    context = {
        'user_id': user_id,
        'first_name': first_name,
    }
    return render(request, "asset_mgt_app/na_dimension_list.html", context)
@login_required(login_url='login_page')
def na_dimension_delete(request, na_dimension_id):
    na_dimensioninfo = Nadimension.objects.get(pk=na_dimension_id)
    na_dimensioninfo.delete()
    return redirect(request.META['HTTP_REFERER'])
    # return redirect('/SMS/sales_list')

@login_required(login_url='login_page')
def need_assessment_print_pdf(request, assessment_id):
    try:
        need_assessment = PkneedassessmentInfo.objects.get(pk=assessment_id)
        dimensions = Nadimension.objects.filter(nad_assess_num=need_assessment)

        today = datetime.now().strftime("%d-%b-%Y")

        # Fetch all options for categories to render as checkboxes/options in PDF
        type_of_work_list = Natypeofwork.objects.all()
        type_of_packing_list = Packreuqirementinfo.objects.all()
        type_of_req_list = Natypeofreq.objects.all()
        wood_treatment_list = Nawoodtreatmentreq.objects.all()
        unloading_options = Nabvmcustomer.objects.all()
        wood_norms_list = Nawoodnorms.objects.all()
        type_of_access_list = Natypeofaccess.objects.all()
        
        # Plywood thickness and type (if models exist)
        ply_thickness_list = Naplywoodthickness.objects.all() if 'Naplywoodthickness' in globals() else []
        ply_type_list = Natypeofplywood.objects.all() if 'Natypeofplywood' in globals() else []
        wood_type_list = Natypeofwood.objects.all() if 'Natypeofwood' in globals() else []

        import os
        from django.conf import settings
        logo_path = os.path.join(settings.MEDIA_ROOT, 'logo1.png')

        context = {
            "need_assessment": need_assessment,
            "dimensions": dimensions,
            "today_date": today,
            "logo_path": logo_path,
            "type_of_work_list": type_of_work_list,
            "type_of_packing_list": type_of_packing_list,
            "type_of_req_list": type_of_req_list,
            "wood_treatment_list": wood_treatment_list,
            "unloading_options": unloading_options,
            "wood_norms_list": wood_norms_list,
            "type_of_access_list": type_of_access_list,
            "ply_thickness_list": ply_thickness_list,
            "ply_type_list": ply_type_list,
            "wood_type_list": wood_type_list,
        }

        file_name = f"NeedAssessment_{need_assessment.na_assessment_num}.pdf"
        template_path = 'asset_mgt_app/need_assessment_pdf.html'  # Use new template

        template = get_template(template_path)
        html = template.render(context)

        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{file_name}"'
        
        # Create PDF
        pisa_status = pisa.CreatePDF(html, dest=response)

        if pisa_status.err:
            return HttpResponse(f"Error during PDF generation: <pre>{html}</pre>")
        return response

    except PkneedassessmentInfo.DoesNotExist:
        return HttpResponse("Assessment not found", status=404)
