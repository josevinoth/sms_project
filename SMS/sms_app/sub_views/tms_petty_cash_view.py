import re
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.http import JsonResponse, HttpResponse
from datetime import datetime
from django.utils import timezone
from ..sub_models.tms_petty_cash_mod import TMSPettyCashInfo, TMSPettyCashAttachment
from ..sub_models.tms_expense_type_mod import TMSExpenseTypeInfo
from ..sub_models.tripdetail_mod import TripdetailInfo
from ..sub_models.credit_ledger_mod import CreditLedgerInfo
from ..models import Business_Sol_info, Location_info, VehiclemasterInfo
from ..sub_forms.tms_petty_cash_form import TMSPettyCashForm
from .general_utils import get_financial_year, get_session_branch_id
from django.views.decorators.csrf import csrf_exempt


def is_admin_or_supervisor_user(request):
    """
    Returns True if current user is admin, superuser, staff, or has supervisor/manager/admin role or designation.
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        ses_user_id = request.session.get('ses_userID')
        if not ses_user_id:
            return False
        from django.contrib.auth.models import User
        try:
            user = User.objects.get(id=ses_user_id)
        except User.DoesNotExist:
            return False

    if user.is_superuser or user.is_staff:
        return True

    user_role = (request.session.get('ses_role') or '').lower()
    if user_role in ['admin', 'super user', 'superuser']:
        return True

    try:
        from ..sub_models.user_ext_mod import User_extInfo
        user_ext = User_extInfo.objects.select_related('emp_designation', 'emp_role').get(user_id=user.id)
        desig = str(user_ext.emp_designation).lower() if user_ext.emp_designation else ''
        role = str(user_ext.emp_role).lower() if user_ext.emp_role else ''
        if 'supervisor' in desig or 'admin' in role or 'super' in role:
            return True
    except Exception:
        pass
    return False


def get_user_branch_code(request):
    """
    Determines the user's branch code: 'MAA', 'BLR', etc.
    Checks User_extInfo.emp_branch, falling back to session ses_branch_id.
    """
    user = getattr(request, 'user', None)
    user_id = user.id if (user and user.is_authenticated) else request.session.get('ses_userID')
    branch_name = ''

    if user_id:
        try:
            from ..sub_models.user_ext_mod import User_extInfo
            user_ext = User_extInfo.objects.select_related('emp_branch').get(user_id=user_id)
            if user_ext.emp_branch and user_ext.emp_branch.loc_name:
                branch_name = user_ext.emp_branch.loc_name
        except Exception:
            pass

    if not branch_name:
        branch_id = request.session.get('ses_branch_id')
        if branch_id:
            try:
                from ..models import Location_info
                loc = Location_info.objects.get(id=branch_id)
                branch_name = loc.loc_name or ''
            except Exception:
                pass

    name_upper = branch_name.upper()
    if 'BLR' in name_upper or 'BANGALORE' in name_upper or 'BENGALURU' in name_upper:
        return 'BLR'
    elif 'MAA' in name_upper or 'CHENNAI' in name_upper:
        return 'MAA'
    elif 'PNY' in name_upper or 'PONDICHERRY' in name_upper:
        return 'PNY'
    elif 'HYD' in name_upper or 'HYDERABAD' in name_upper:
        return 'HYD'
    elif 'CJB' in name_upper or 'COIMBATORE' in name_upper:
        return 'CJB'
    elif branch_name:
        return branch_name.split()[-1].upper()
    return ''


def generate_tms_petty_cash_number(model_class, field_name, branch_obj=None, voucher_date=None, credit_ledger=None):
    """
    Generates TMS voucher number based on branch, credit ledger, and voucher_date.
    """
    if not voucher_date:
        raise ValueError("Voucher Date is strictly required to generate TMS voucher number. No fallback date is permitted.")

    if isinstance(voucher_date, str):
        try:
            v_date = datetime.strptime(voucher_date[:10], "%Y-%m-%d").date()
        except Exception:
            raise ValueError(f"Invalid voucher_date format: {voucher_date}")
    elif isinstance(voucher_date, datetime):
        v_date = voucher_date.date()
    elif hasattr(voucher_date, 'month') and hasattr(voucher_date, 'year'):
        v_date = voucher_date
    else:
        raise ValueError(f"Invalid voucher_date: {voucher_date}")

    fy = get_financial_year(v_date) # returns e.g. "26-27"
    month_str = f"{v_date.month:02d}"
    
    branch_prefix = "M"
    if branch_obj and branch_obj.loc_name:
        loc_name_lower = branch_obj.loc_name.lower()
        if "blr" in loc_name_lower or "bengaluru" in loc_name_lower or "bangalore" in loc_name_lower:
            branch_prefix = "B"

    series_code = "T"
    if credit_ledger and getattr(credit_ledger, 'ledger_name', None):
        ledger_lower = credit_ledger.ledger_name.lower()
        if "bank" in ledger_lower:
            if "naresh" in ledger_lower:
                series_code = "T_B1"
            elif "saravanan" in ledger_lower:
                series_code = "T_B2"
            else:
                series_code = "T_B"
        elif "admin" in ledger_lower:
            series_code = "A"

    prefix = f"{branch_prefix}_{series_code}_{fy}_{month_str}_"
    
    # fetch all existing numbers with this prefix to get the maximum sequence
    existing_nums = model_class.objects.filter(**{f"{field_name}__startswith": prefix}).values_list(field_name, flat=True)
    max_seq = 0
    for num_str in existing_nums:
        if num_str:
            try:
                seq = int(num_str.split('_')[-1])
                if seq > max_seq:
                    max_seq = seq
            except (ValueError, IndexError):
                pass
    new_seq = max_seq + 1
    new_num = f"{prefix}{str(new_seq).zfill(3)}"

    while model_class.objects.filter(**{field_name: new_num}).exists():
        new_seq += 1
        new_num = f"{prefix}{str(new_seq).zfill(3)}"

    return new_num

def tms_petty_cash_add(request, tpc_id=0):
    initial_data = {}
    if tpc_id == 0:
        # Default Business
        bvm_trans = Business_Sol_info.objects.filter(bvm_business__icontains='bvm trans solutions').first()
        if bvm_trans:
            initial_data['tpc_business'] = bvm_trans.id
            
        # Default Expense Category to Cash Expense
        from ..models import ExpenseCategoryInfo
        cash_cat = ExpenseCategoryInfo.objects.filter(exp_category_name__icontains='Cash').first()
        if cash_cat:
            initial_data['tpc_category'] = cash_cat.id

        # Default Branch based on session
        branch_id = get_session_branch_id(request)
        if branch_id:
            initial_data['tpc_branch'] = branch_id
            
            # Default Credit Ledger based on branch name
            branch_obj = Location_info.objects.filter(id=branch_id).first()
            if branch_obj:
                branch_code = branch_obj.loc_name.split()[-1] # e.g. "MAA" or "BLR"
                ledger = CreditLedgerInfo.objects.filter(
                    ledger_name__icontains='Trans Petty Cash'
                ).filter(
                    ledger_name__icontains=branch_code
                ).exclude(
                    ledger_name__icontains='Admin'
                ).first()
                if not ledger:
                    ledger = CreditLedgerInfo.objects.filter(
                        ledger_name__icontains='Trans'
                    ).filter(
                        ledger_name__icontains=branch_code
                    ).first()
                if ledger:
                    initial_data['tpc_credit_ledger'] = ledger.id
                    
        form = TMSPettyCashForm(initial=initial_data, request=request)
    else:
        tpc = get_object_or_404(TMSPettyCashInfo, pk=tpc_id)
        form = TMSPettyCashForm(instance=tpc, request=request)
        
    if request.method == 'POST':
        post_data = request.POST.copy()
        
        # Handle vehicle number: if selected from master (digit), link to master.
        # If entered manually or from a trip where vehicle is not in master,
        # DO NOT add to Vehicle Master; store in tpc_vehicle_number_manual.
        if post_data.get('tpc_vehicle_number'):
            veh_input = str(post_data['tpc_vehicle_number']).strip()
            if not veh_input.isdigit():
                from ..models import VehiclemasterInfo
                veh = VehiclemasterInfo.objects.filter(vm_registrationnumber__iexact=veh_input).first()
                if veh:
                    post_data['tpc_vehicle_number'] = str(veh.id)
                    post_data['tpc_vehicle_number_manual'] = ''
                else:
                    post_data['tpc_vehicle_number'] = ''
                    post_data['tpc_vehicle_number_manual'] = veh_input.upper()
            else:
                post_data['tpc_vehicle_number_manual'] = ''
        else:
            post_data['tpc_vehicle_number_manual'] = ''

        # Handle driver name: if selected from master (digit), link to master.
        # If entered manually, DO NOT add to Driver Master; store in tpc_driver_name_manual.
        if post_data.get('tpc_driver_name'):
            drv_input = str(post_data['tpc_driver_name']).strip()
            if not drv_input.isdigit():
                from ..models import DrivermasterInfo
                drv = DrivermasterInfo.objects.filter(dm_name__iexact=drv_input).first()
                if drv:
                    post_data['tpc_driver_name'] = str(drv.id)
                    post_data['tpc_driver_name_manual'] = ''
                else:
                    post_data['tpc_driver_name'] = ''
                    post_data['tpc_driver_name_manual'] = drv_input
            else:
                post_data['tpc_driver_name_manual'] = ''
        else:
            post_data['tpc_driver_name_manual'] = ''

        if post_data.get('tpc_to'):
            if not str(post_data['tpc_to']).isdigit():
                post_data['tpc_to_manual'] = str(post_data['tpc_to']).strip()
                post_data['tpc_to'] = ''
            else:
                post_data['tpc_to_manual'] = ''
        else:
            post_data['tpc_to_manual'] = ''

        if tpc_id == 0:
            form = TMSPettyCashForm(post_data, request.FILES, request=request)
        else:
            tpc = get_object_or_404(TMSPettyCashInfo, pk=tpc_id)
            form = TMSPettyCashForm(post_data, request.FILES, instance=tpc, request=request)
            
        from_location = ""
        to_location = ""
        job_lookup = post_data.get('tpc_job_no') if tpc_id == 0 else tpc.tpc_job_no
        if job_lookup:
            trip = TripdetailInfo.objects.filter(
                Q(tr_consignmentnumber__co_consignmentnumber=job_lookup) | 
                Q(tr_tripnumber=job_lookup)
            ).first()
            if trip:
                from_location = trip.tr_departedlocation.place_name if trip.tr_departedlocation else ""
                to_location = trip.tr_reportedlocation.place_name if trip.tr_reportedlocation else ""

        import os
        bill_filename = ""
        if form.instance and form.instance.tpc_bill_attachment:
            bill_filename = os.path.basename(form.instance.tpc_bill_attachment.name)

        # Sync single legacy attachment to TMSPettyCashAttachment if not already synced
        attachments = []
        if tpc_id != 0:
            if tpc.tpc_bill_attachment and bool(tpc.tpc_bill_attachment.name):
                if not TMSPettyCashAttachment.objects.filter(petty_cash=tpc).exists():
                    try:
                        TMSPettyCashAttachment.objects.create(
                            petty_cash=tpc,
                            file=tpc.tpc_bill_attachment,
                            filename=os.path.basename(tpc.tpc_bill_attachment.name),
                            uploaded_by=tpc.tpc_created_by
                        )
                    except Exception:
                        pass
            attachments = TMSPettyCashAttachment.objects.filter(petty_cash=tpc).order_by('-uploaded_at')

        context = {
            'form': form,
            'tpc_id': tpc_id,
            'from_location': from_location,
            'to_location': to_location,
            'bill_filename': bill_filename,
            'attachments': attachments,
        }

        if form.is_valid():
            saved_tpc = form.save(commit=False)
            if post_data.get('tpc_bill_attachment-clear') in ['on', '1', 'true']:
                saved_tpc.tpc_bill_attachment = None

            # Auto-populate Remarks with From-To route if blank and trip details exist
            if not saved_tpc.tpc_remarks and (from_location or to_location):
                saved_tpc.tpc_remarks = f"{from_location}-{to_location}"
            voucher_date = saved_tpc.tpc_transaction_date
            if not voucher_date:
                messages.error(request, "Voucher Date is strictly required to generate voucher number.")
                return render(request, "asset_mgt_app/tms_petty_cash_add.html", context)

            branch_prefix = "M"
            if saved_tpc.tpc_branch and saved_tpc.tpc_branch.loc_name:
                loc_lower = saved_tpc.tpc_branch.loc_name.lower()
                if "blr" in loc_lower or "bengaluru" in loc_lower or "bangalore" in loc_lower:
                    branch_prefix = "B"

            v_fy = get_financial_year(voucher_date)
            v_month = f"{voucher_date.month:02d}"
            series_code = "T"
            if saved_tpc.tpc_credit_ledger and getattr(saved_tpc.tpc_credit_ledger, 'ledger_name', None):
                ledger_lower = saved_tpc.tpc_credit_ledger.ledger_name.lower()
                if "bank" in ledger_lower:
                    if "naresh" in ledger_lower:
                        series_code = "T_B1"
                    elif "saravanan" in ledger_lower:
                        series_code = "T_B2"
                    else:
                        series_code = "T_B"
                elif "admin" in ledger_lower:
                    series_code = "A"
            expected_prefix = f"{branch_prefix}_{series_code}_{v_fy}_{v_month}_"

            created_user = request.user if (request.user and request.user.is_authenticated) else None
            if not created_user and request.session.get('ses_userID'):
                from django.contrib.auth.models import User
                try:
                    created_user = User.objects.get(id=request.session['ses_userID'])
                except User.DoesNotExist:
                    pass

            if tpc_id == 0:
                saved_tpc.tpc_number = generate_tms_petty_cash_number(TMSPettyCashInfo, 'tpc_number', saved_tpc.tpc_branch, voucher_date=voucher_date, credit_ledger=saved_tpc.tpc_credit_ledger)
                saved_tpc.tpc_created_by = created_user
            else:
                if not saved_tpc.tpc_number or not saved_tpc.tpc_number.startswith(expected_prefix):
                    saved_tpc.tpc_number = generate_tms_petty_cash_number(TMSPettyCashInfo, 'tpc_number', saved_tpc.tpc_branch, voucher_date=voucher_date, credit_ledger=saved_tpc.tpc_credit_ledger)
                if not saved_tpc.tpc_created_by and created_user:
                    saved_tpc.tpc_created_by = created_user
            saved_tpc.tpc_updated_by = created_user
            saved_tpc.save()

            # Handle Multi-attachments
            uploaded_files = request.FILES.getlist('tpc_bill_attachments')
            if not uploaded_files and 'tpc_bill_attachment' in request.FILES:
                uploaded_files = request.FILES.getlist('tpc_bill_attachment')

            for f in uploaded_files:
                TMSPettyCashAttachment.objects.create(
                    petty_cash=saved_tpc,
                    file=f,
                    filename=f.name,
                    uploaded_by=created_user
                )

            # Sync legacy field if present or set from first attachment
            if uploaded_files and not saved_tpc.tpc_bill_attachment:
                first_att = saved_tpc.attachments.first()
                if first_att and first_att.file:
                    saved_tpc.tpc_bill_attachment = first_att.file
                    saved_tpc.save(update_fields=['tpc_bill_attachment'])

            messages.success(request, "Petty Cash saved successfully.")
            return redirect('tms_petty_cash_list')
        else:
            messages.error(request, "Please correct the errors below.")
            
    else:
        from_location = ""
        to_location = ""
        if tpc_id != 0:
            trip = TripdetailInfo.objects.filter(
                Q(tr_consignmentnumber__co_consignmentnumber=tpc.tpc_job_no) | 
                Q(tr_tripnumber=tpc.tpc_job_no)
            ).first()
            if trip:
                from_location = trip.tr_departedlocation.place_name if trip.tr_departedlocation else ""
                to_location = trip.tr_reportedlocation.place_name if trip.tr_reportedlocation else ""

        import os
        bill_filename = ""
        if form.instance and form.instance.tpc_bill_attachment:
            bill_filename = os.path.basename(form.instance.tpc_bill_attachment.name)

        # Sync single legacy attachment to TMSPettyCashAttachment if not already synced
        attachments = []
        if tpc_id != 0:
            if tpc.tpc_bill_attachment and bool(tpc.tpc_bill_attachment.name):
                if not TMSPettyCashAttachment.objects.filter(petty_cash=tpc).exists():
                    try:
                        TMSPettyCashAttachment.objects.create(
                            petty_cash=tpc,
                            file=tpc.tpc_bill_attachment,
                            filename=os.path.basename(tpc.tpc_bill_attachment.name),
                            uploaded_by=tpc.tpc_created_by
                        )
                    except Exception:
                        pass
            attachments = TMSPettyCashAttachment.objects.filter(petty_cash=tpc).order_by('-uploaded_at')

        context = {
            'form': form,
            'tpc_id': tpc_id,
            'from_location': from_location,
            'to_location': to_location,
            'bill_filename': bill_filename,
            'attachments': attachments,
        }
    return render(request, "asset_mgt_app/tms_petty_cash_add.html", context)


def tms_petty_cash_list(request):
    tpc_number = request.GET.get('tpc_number', "").strip()
    search_date = request.GET.get('search_date', "").strip()
    from_date = request.GET.get('from_date', "").strip()
    to_date = request.GET.get('to_date', "").strip()
    search_vehicle = request.GET.get('search_vehicle', "").strip()
    search_branch = request.GET.get('search_branch', "").strip()
    search_user = request.GET.get('search_user', "").strip()
    
    filters = Q()
    if tpc_number:
        filters &= Q(tpc_number__icontains=tpc_number)
    if search_date:
        filters &= Q(tpc_trip_date=search_date)
    if from_date:
        filters &= Q(tpc_transaction_date__gte=from_date)
    if to_date:
        filters &= Q(tpc_transaction_date__lte=to_date)
    if search_vehicle:
        if search_vehicle.isdigit():
            filters &= (Q(tpc_vehicle_number_id=int(search_vehicle)) | Q(tpc_vehicle_number__vm_registrationnumber__icontains=search_vehicle) | Q(tpc_vehicle_number_manual__icontains=search_vehicle))
        else:
            filters &= (Q(tpc_vehicle_number__vm_registrationnumber__icontains=search_vehicle) | Q(tpc_vehicle_number_manual__icontains=search_vehicle))
        
    is_admin_or_supervisor = is_admin_or_supervisor_user(request)

    if not is_admin_or_supervisor:
        user_branch_code = get_user_branch_code(request)
        if user_branch_code == 'BLR':
            filters &= (Q(tpc_branch__loc_name__icontains='BLR') | Q(tpc_branch__loc_name__icontains='Bangalore') | Q(tpc_branch__loc_name__icontains='Bengaluru'))
        elif user_branch_code == 'MAA':
            filters &= (Q(tpc_branch__loc_name__icontains='MAA') | Q(tpc_branch__loc_name__icontains='Chennai'))
        elif user_branch_code:
            filters &= Q(tpc_branch__loc_name__icontains=user_branch_code)
    else:
        if search_branch:
            if search_branch == 'BLR':
                filters &= (Q(tpc_branch__loc_name__icontains='BLR') | Q(tpc_branch__loc_name__icontains='Bangalore') | Q(tpc_branch__loc_name__icontains='Bengaluru'))
            elif search_branch == 'MAA':
                filters &= (Q(tpc_branch__loc_name__icontains='MAA') | Q(tpc_branch__loc_name__icontains='Chennai'))
            else:
                filters &= Q(tpc_branch__loc_name__icontains=search_branch)
        if search_user:
            filters &= Q(tpc_created_by_id=search_user)
            
    tpc_list = TMSPettyCashInfo.objects.filter(filters).select_related(
        'tpc_business', 'tpc_branch', 'tpc_customer', 'tpc_vehicle_number', 'tpc_created_by', 'tpc_updated_by'
    ).order_by('-id')

    if request.GET.get('draw'):
        draw = int(request.GET.get('draw', 1))
        start = int(request.GET.get('start', 0))
        length = int(request.GET.get('length', 10))
        search_value = request.GET.get('search[value]', '').strip()
        
        records_total = tpc_list.count()
        
        if search_value:
            search_filters = (
                Q(tpc_number__icontains=search_value) |
                Q(tpc_business__bvm_business__icontains=search_value) |
                Q(tpc_branch__loc_name__icontains=search_value) |
                Q(tpc_customer__cu_name__icontains=search_value) |
                Q(tpc_vehicle_number__vm_registrationnumber__icontains=search_value) |
                Q(tpc_vehicle_number_manual__icontains=search_value) |
                Q(tpc_created_by__first_name__icontains=search_value) |
                Q(tpc_created_by__username__icontains=search_value)
            )
            tpc_list = tpc_list.filter(search_filters)

        # Check column-specific searches from header inputs
        for col_idx in range(14):
            col_search = request.GET.get(f'columns[{col_idx}][search][value]', '').strip()
            if col_search:
                if col_idx == 1:
                    tpc_list = tpc_list.filter(tpc_number__icontains=col_search)
                elif col_idx == 2:
                    tpc_list = tpc_list.filter(tpc_transaction_date__icontains=col_search)
                elif col_idx == 3:
                    tpc_list = tpc_list.filter(tpc_business__bvm_business__icontains=col_search)
                elif col_idx == 4:
                    tpc_list = tpc_list.filter(tpc_branch__loc_name__icontains=col_search)
                elif col_idx == 5:
                    tpc_list = tpc_list.filter(tpc_customer__cu_name__icontains=col_search)
                elif col_idx == 6:
                    try:
                        amt_val = float(col_search)
                        tpc_list = tpc_list.filter(tpc_amount=amt_val)
                    except ValueError:
                        tpc_list = tpc_list.filter(tpc_amount__icontains=col_search)
                elif col_idx == 7:
                    matching_trips = TripdetailInfo.objects.filter(
                        Q(tr_departedlocation__place_name__icontains=col_search) |
                        Q(tr_reportedlocation__place_name__icontains=col_search)
                    ).values_list('tr_consignmentnumber__co_consignmentnumber', 'tr_tripnumber')
                    trip_numbers = set()
                    for c_no, t_no in matching_trips:
                        if c_no: trip_numbers.add(c_no)
                        if t_no: trip_numbers.add(t_no)
                    tpc_list = tpc_list.filter(Q(tpc_job_no__icontains=col_search) | Q(tpc_job_no__in=trip_numbers))
                elif col_idx == 8:
                    tpc_list = tpc_list.filter(
                        Q(tpc_vehicle_number__vm_registrationnumber__icontains=col_search) |
                        Q(tpc_vehicle_number_manual__icontains=col_search)
                    )
                elif col_idx == 9:
                    tpc_list = tpc_list.filter(tpc_created_on__icontains=col_search)
                elif col_idx == 10:
                    tpc_list = tpc_list.filter(
                        Q(tpc_created_by__first_name__icontains=col_search) |
                        Q(tpc_created_by__username__icontains=col_search)
                    )
                elif col_idx == 11:
                    tpc_list = tpc_list.filter(
                        Q(tpc_updated_by__first_name__icontains=col_search) |
                        Q(tpc_updated_by__username__icontains=col_search)
                    )
                elif col_idx == 12:
                    tpc_list = tpc_list.filter(tpc_updated_at__icontains=col_search)
            
        records_filtered = tpc_list.count()
        
        if length > 0:
            tpc_page = tpc_list[start:start+length]
        else:
            tpc_page = tpc_list
            
        data = []
        for i, tpc in enumerate(tpc_page):
            from_to_location = ""
            if tpc.tpc_job_no:
                try:
                    trip = TripdetailInfo.objects.filter(
                        Q(tr_consignmentnumber__co_consignmentnumber=tpc.tpc_job_no) | 
                        Q(tr_tripnumber=tpc.tpc_job_no)
                    ).first()
                    if trip:
                        fr = trip.tr_departedlocation.place_name if trip.tr_departedlocation else ""
                        to = trip.tr_reportedlocation.place_name if trip.tr_reportedlocation else ""
                        if fr or to:
                            from_to_location = f"{fr} - {to}"
                except Exception:
                    pass
            
            created_by = tpc.tpc_created_by.first_name if tpc.tpc_created_by and tpc.tpc_created_by.first_name else (tpc.tpc_created_by.username if tpc.tpc_created_by else "-")
            updated_by = tpc.tpc_updated_by.first_name if tpc.tpc_updated_by and tpc.tpc_updated_by.first_name else (tpc.tpc_updated_by.username if tpc.tpc_updated_by else "-")
            veh_no = tpc.tpc_vehicle_number.vm_registrationnumber if tpc.tpc_vehicle_number else (tpc.tpc_vehicle_number_manual or "")
            if not veh_no and tpc.tpc_job_no:
                try:
                    trip_obj = TripdetailInfo.objects.filter(
                        Q(tr_consignmentnumber__co_consignmentnumber=tpc.tpc_job_no) | 
                        Q(tr_tripnumber=tpc.tpc_job_no)
                    ).first()
                    if trip_obj and trip_obj.tr_vehiclenumber:
                        veh_no = trip_obj.tr_vehiclenumber
                except Exception:
                    pass
            
            edit_url = f"/SMS/petty_cash_insert/{tpc.id}/"
            if tpc.tpc_source_driver_expense_id:
                edit_url = f"/SMS/driver_expense_add/{tpc.tpc_source_driver_expense_id}/"
            elif tpc.tpc_remarks and "Auto-generated from Driver Settlement Expense ID: " in tpc.tpc_remarks:
                try:
                    driver_expense_id = int(tpc.tpc_remarks.split("Auto-generated from Driver Settlement Expense ID: ")[1].strip())
                    edit_url = f"/SMS/driver_expense_add/{driver_expense_id}/"
                except ValueError:
                    pass

            combined_pdf_btn = f'''<a href="/SMS/tms_petty_cash_combined_pdf/{tpc.id}/" target="_blank" class="btn-modern py-1 px-2" style="min-width:auto; display:inline-flex; align-items:center; background-color: #dc3545; color: white; border-color: #dc3545;" title="Combined Voucher & Bill PDF">
                <i class="fas fa-file-pdf"></i>
            </a>'''

            customer_name = tpc.tpc_customer.cu_name if tpc.tpc_customer else "-"

            row = [
                start + i + 1,
                tpc.tpc_number or "",
                tpc.tpc_transaction_date.strftime("%Y-%m-%d") if tpc.tpc_transaction_date else "",
                tpc.tpc_business.bvm_business if tpc.tpc_business else "",
                tpc.tpc_branch.loc_name if tpc.tpc_branch else "",
                customer_name,
                str(tpc.tpc_amount) if tpc.tpc_amount else "0.0",
                from_to_location,
                veh_no,
                timezone.localtime(tpc.tpc_created_on).strftime("%Y-%m-%d %H:%M") if tpc.tpc_created_on else "-",
                created_by,
                updated_by,
                (timezone.localtime(tpc.tpc_updated_at).strftime("%Y-%m-%d %H:%M")
                 if tpc.tpc_updated_at and tpc.tpc_created_on and
                    abs((tpc.tpc_updated_at - tpc.tpc_created_on).total_seconds()) > 5
                 else "-") if tpc.tpc_updated_at else "-",
                f'''<div class="d-flex justify-content-center" style="gap: 5px;">
                    <a href="/SMS/tms_petty_cash_voucher_print/{tpc.id}/" target="_blank" class="btn-modern py-1 px-2" style="min-width:auto; display:inline-flex; align-items:center; background-color: #0dcaf0; color: white; border-color: #0dcaf0;" title="Print Voucher">
                        <i class="fas fa-print"></i>
                    </a>
                    {combined_pdf_btn}
                    <a href="{edit_url}" class="btn-modern btn-submit py-1 px-2" style="min-width:auto; display:inline-flex; align-items:center;">
                        <i class="far fa-edit"></i>
                    </a>
                    <form action="/SMS/tms_petty_cash_delete/{tpc.id}/" method="post" onsubmit="return confirm('Are you sure you want to delete this record?');" style="display:inline-flex;">
                        <input type="hidden" name="csrfmiddlewaretoken" value="{request.META.get('CSRF_COOKIE', '')}">
                        <button type="submit" class="btn-modern btn-cancel py-1 px-2" style="min-width:auto; display:inline-flex; align-items:center;">
                            <i class="fas fa-trash-alt"></i>
                        </button>
                    </form>
                </div>'''
            ]
            data.append(row)
            
        return JsonResponse({
            'draw': draw,
            'recordsTotal': records_total,
            'recordsFiltered': records_filtered,
            'data': data
        })
        
    user_list = []
    if is_admin_or_supervisor:
        from django.contrib.auth.models import User
        creator_ids = TMSPettyCashInfo.objects.filter(tpc_created_by__isnull=False).values_list('tpc_created_by_id', flat=True).distinct()
        user_list = User.objects.filter(id__in=creator_ids).order_by('first_name', 'username')

    vehicle_list = VehiclemasterInfo.objects.all().order_by('vm_registrationnumber')

    context = {
        'search_tpc_number': tpc_number,
        'search_date': search_date,
        'from_date': from_date,
        'to_date': to_date,
        'search_vehicle': search_vehicle,
        'search_branch': search_branch,
        'search_user': search_user,
        'user_list': user_list,
        'vehicle_list': vehicle_list,
        'is_admin_or_supervisor': is_admin_or_supervisor,
    }
    return render(request, "asset_mgt_app/tms_petty_cash_list.html", context)


def number_to_words(n):
    if n == 0 or n is None: return 'Zero'
    ones = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen']
    tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']
    def _convert(num):
        if num < 20: return ones[num]
        elif num < 100: return tens[num // 10] + ('' if num % 10 == 0 else ' ' + ones[num % 10])
        elif num < 1000: return ones[num // 100] + ' Hundred' + ('' if num % 100 == 0 else ' ' + _convert(num % 100))
        elif num < 100000: return _convert(num // 1000) + ' Thousand' + ('' if num % 1000 == 0 else ' ' + _convert(num % 1000))
        elif num < 10000000: return _convert(num // 100000) + ' Lakh' + ('' if num % 100000 == 0 else ' ' + _convert(num % 100000))
        else: return _convert(num // 10000000) + ' Crore' + ('' if num % 10000000 == 0 else ' ' + _convert(num % 10000000))
    try:
        n_int = int(n)
        return _convert(n_int) + ' Only'
    except:
        return ''

def tms_petty_cash_voucher_print(request, tpc_id):
    tpc = get_object_or_404(TMSPettyCashInfo, pk=tpc_id)
    amount_in_words = number_to_words(tpc.tpc_amount or 0)
    
    # Determine the 'Payment to' value based on available fields
    payment_to = ''
    if tpc.tpc_to_manual:
        payment_to = tpc.tpc_to_manual
    elif tpc.tpc_driver_name:
        payment_to = tpc.tpc_driver_name.dm_name
    elif tpc.tpc_driver_name_manual:
        payment_to = tpc.tpc_driver_name_manual
    elif tpc.tpc_to:
        payment_to = tpc.tpc_to.first_name or tpc.tpc_to.username
        
    # Clean remarks for printing
    clean_remarks = tpc.tpc_remarks or ''
    if 'Auto-generated' in clean_remarks:
        clean_remarks = re.sub(r'\s*\[?Auto-generated.*', '', clean_remarks).strip()

    context = {
        'tpc': tpc,
        'amount_in_words': amount_in_words,
        'payment_to': payment_to,
        'clean_remarks': clean_remarks,
    }
    return render(request, 'asset_mgt_app/tms_petty_cash_voucher.html', context)

def tms_petty_cash_attachment_delete(request, attachment_id):
    if request.method in ["POST", "DELETE"]:
        attachment = get_object_or_404(TMSPettyCashAttachment, pk=attachment_id)
        tpc = attachment.petty_cash
        if attachment.file:
            try:
                attachment.file.delete(save=False)
            except Exception:
                pass
        attachment.delete()

        # Update or clean legacy field if needed
        if tpc:
            remaining = TMSPettyCashAttachment.objects.filter(petty_cash=tpc).first()
            tpc.tpc_bill_attachment = remaining.file if remaining else None
            tpc.save(update_fields=['tpc_bill_attachment'])

        messages.success(request, "Attachment deleted successfully.")
        return JsonResponse({"status": "success", "message": "Attachment deleted successfully"})
    return JsonResponse({"status": "error", "message": "Invalid request method"}, status=400)


def tms_petty_cash_delete(request, tpc_id):
    tpc = get_object_or_404(TMSPettyCashInfo, pk=tpc_id)
    tpc.delete()
    messages.success(request, "Petty Cash deleted successfully.")
    return redirect('tms_petty_cash_list')

def get_tms_trips_by_date(request):
    trip_date = request.GET.get('trip_date')
    if not trip_date:
        return JsonResponse({'status': 'error', 'message': 'No date provided'})
        
    try:
        from datetime import datetime
        # Check if format is DD-MM-YYYY
        if len(trip_date.split('-')[0]) == 2:
            parsed_date = datetime.strptime(trip_date, "%d-%m-%Y").date()
            trip_date = parsed_date.strftime("%Y-%m-%d")
    except Exception:
        pass
        
    cancel_billing_q = (
        (Q(tc_financestatus__id=10) | Q(tr_operational_status__id=10) | Q(tc_cancellation_check=True)) &
        ~Q(tc_financestatus__id=11) &
        ~Q(tr_operational_status__id=11)
    )

    cancel_no_billing_q = (
        Q(tc_financestatus__id=11) |
        Q(tr_operational_status__id=11) |
        (Q(tc_financestatus__id=3) & Q(tc_cancellation_check=False))
    )

    # Normal trips strictly filter by Loading Vehicle Started Date (tr_departeddate);
    # cancellation-with-billing trips (e.g. without cnote / cancelled before departure)
    # may lack tr_departeddate, so fall back to their available operational or created date.
    date_filter = Q(tr_departeddate__date=trip_date) | (
        cancel_billing_q & Q(cancel_effective_date__date=trip_date)
    )

    trips = TripdetailInfo.objects.annotate(
        cancel_effective_date=Coalesce(
            'tr_departeddate',
            'tr_departeddate_pickup',
            'tr_loading_time',
            'tr_reporteddate',
            'tr_reporteddate_pickup',
            'tr_reporteddate_delivery',
            'tr_departeddate_delivery',
            'tr_unloading_time',
            'tr_dock_in_time',
            'tr_dock_out_time',
            'tr_created_at',
        )
    ).filter(
        date_filter
    ).filter(
        (~Q(tr_category__category__icontains='empty') | cancel_billing_q)
    ).exclude(
        cancel_no_billing_q
    ).distinct()
    
    trip_data = []
    for t in trips:
        customer_name = ""
        cnote_no = ""
        customer_id = ""
        
        if t.tr_consignmentnumber:
            cnote_no = t.tr_consignmentnumber.co_consignmentnumber or ""
            if t.tr_consignmentnumber.co_customer:
                customer_name = t.tr_consignmentnumber.co_customer.cu_name or ""
                customer_id = t.tr_consignmentnumber.co_customer.id
        elif getattr(t, 'tr_enquirynumber', None) and getattr(t.tr_enquirynumber, 'en_customername', None):
            cnote_no = t.tr_tripnumber or ""
            customer_name = t.tr_enquirynumber.en_customername.cu_name or ""
            customer_id = t.tr_enquirynumber.en_customername.id
        else:
            cnote_no = t.tr_tripnumber or ""

        from_loc = ""
        if t.tr_departedlocation:
            from_loc = t.tr_departedlocation.place_name
        elif getattr(t, 'tr_enquirynumber', None) and getattr(t.tr_enquirynumber, 'en_fromlocaion', None):
            from_loc = t.tr_enquirynumber.en_fromlocaion.place_name

        to_loc = ""
        if t.tr_reportedlocation:
            to_loc = t.tr_reportedlocation.place_name
        elif getattr(t, 'tr_enquirynumber', None) and getattr(t.tr_enquirynumber, 'en_tolocation', None):
            to_loc = t.tr_enquirynumber.en_tolocation.place_name
                
        trip_data.append({
            'trip_id': t.id,
            'cnote_no': cnote_no,
            'customer_id': customer_id,
            'customer_name': customer_name,
            'vehicle_source_id': t.tr_vehiclesource.id if t.tr_vehiclesource else "",
            'vehicle_source_name': t.tr_vehiclesource.ow_ownership if t.tr_vehiclesource else "",
            'vehicle_number': t.tr_vehiclenumber or "",
            'driver_name': t.tr_drivername or "",
            'from_location': from_loc,
            'to_location': to_loc
        })
        
    return JsonResponse({'status': 'success', 'data': trip_data})

def _backfill_missing_vehicle_sources(tpc_list):
    """Populate tpc_vehicle_source from matching TripdetailInfo for saved records where it is missing."""
    missing = [tpc for tpc in tpc_list if not tpc.tpc_vehicle_source_id and (tpc.tpc_job_no or "").strip()]
    if not missing:
        return

    unique_jobs = list({tpc.tpc_job_no.strip() for tpc in missing})
    source_by_job = {}

    def _collect(qs, key_field):
        for trip_id, key, src in qs.order_by('id').values_list('id', key_field, 'tr_vehiclesource_id'):
            if key and src and key not in source_by_job:
                source_by_job[key] = src

    chunk_size = 1000
    for i in range(0, len(unique_jobs), chunk_size):
        chunk = unique_jobs[i:i + chunk_size]
        base_qs = TripdetailInfo.objects.filter(tr_vehiclesource__isnull=False)
        _collect(base_qs.filter(tr_tripnumber__in=chunk), 'tr_tripnumber')
        _collect(base_qs.filter(tr_consignmentnumber__co_consignmentnumber__in=chunk), 'tr_consignmentnumber__co_consignmentnumber')

    if not source_by_job:
        return

    rel_model = TMSPettyCashInfo._meta.get_field('tpc_vehicle_source').related_model
    src_objs = {
        obj.id: obj
        for obj in rel_model.objects.filter(id__in=set(source_by_job.values()))
    }

    to_update = []
    for tpc in missing:
        src_id = source_by_job.get(tpc.tpc_job_no.strip())
        if src_id:
            tpc.tpc_vehicle_source_id = src_id
            if src_id in src_objs:
                tpc.tpc_vehicle_source = src_objs[src_id]
            to_update.append(tpc)

    if to_update:
        TMSPettyCashInfo.objects.bulk_update(to_update, ['tpc_vehicle_source'])


def _build_trip_route_map(job_nos):
    """Preload first-matching trip route strings ('from-to') keyed by job/consignment number."""
    unique_jobs = [j for j in set(job_nos) if j]
    if not unique_jobs:
        return {}

    best_match = {}

    def _record_matches(rows):
        for trip_id, key, from_loc, to_loc in rows:
            if not key:
                continue
            prev = best_match.get(key)
            if prev is None or trip_id < prev[0]:
                route = f"{from_loc or ''}-{to_loc or ''}" if (from_loc or to_loc) else ""
                best_match[key] = (trip_id, route)

    chunk_size = 1000
    for i in range(0, len(unique_jobs), chunk_size):
        chunk = unique_jobs[i:i + chunk_size]
        _record_matches(
            TripdetailInfo.objects.filter(tr_tripnumber__in=chunk)
            .order_by('id')
            .values_list(
                'id',
                'tr_tripnumber',
                'tr_departedlocation__place_name',
                'tr_reportedlocation__place_name',
            )
        )
        _record_matches(
            TripdetailInfo.objects.filter(tr_consignmentnumber__co_consignmentnumber__in=chunk)
            .order_by('id')
            .values_list(
                'id',
                'tr_consignmentnumber__co_consignmentnumber',
                'tr_departedlocation__place_name',
                'tr_reportedlocation__place_name',
            )
        )

    return {k: v[1] for k, v in best_match.items() if v[1]}


def tms_petty_cash_export_tally(request):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font, PatternFill, Alignment
    from django.http import HttpResponse
    
    tpc_number = request.GET.get('tpc_number', "").strip()
    search_date = request.GET.get('search_date', "").strip()
    from_date = request.GET.get('from_date', "").strip()
    to_date = request.GET.get('to_date', "").strip()
    search_vehicle = request.GET.get('search_vehicle', "").strip()
    search_branch = request.GET.get('search_branch', "").strip()
    search_user = request.GET.get('search_user', "").strip()
    
    filters = Q()
    if tpc_number:
        filters &= Q(tpc_number__icontains=tpc_number)
    if search_date:
        filters &= Q(tpc_trip_date=search_date)
    if from_date:
        filters &= Q(tpc_transaction_date__gte=from_date)
    if to_date:
        filters &= Q(tpc_transaction_date__lte=to_date)
    if search_vehicle:
        if search_vehicle.isdigit():
            filters &= (Q(tpc_vehicle_number_id=int(search_vehicle)) | Q(tpc_vehicle_number__vm_registrationnumber__icontains=search_vehicle) | Q(tpc_vehicle_number_manual__icontains=search_vehicle))
        else:
            filters &= (Q(tpc_vehicle_number__vm_registrationnumber__icontains=search_vehicle) | Q(tpc_vehicle_number_manual__icontains=search_vehicle))

    is_admin_or_supervisor = is_admin_or_supervisor_user(request)

    if not is_admin_or_supervisor:
        user_branch_code = get_user_branch_code(request)
        if user_branch_code == 'BLR':
            filters &= (Q(tpc_branch__loc_name__icontains='BLR') | Q(tpc_branch__loc_name__icontains='Bangalore') | Q(tpc_branch__loc_name__icontains='Bengaluru'))
        elif user_branch_code == 'MAA':
            filters &= (Q(tpc_branch__loc_name__icontains='MAA') | Q(tpc_branch__loc_name__icontains='Chennai'))
        elif user_branch_code:
            filters &= Q(tpc_branch__loc_name__icontains=user_branch_code)
    else:
        if search_branch:
            if search_branch == 'BLR':
                filters &= (Q(tpc_branch__loc_name__icontains='BLR') | Q(tpc_branch__loc_name__icontains='Bangalore') | Q(tpc_branch__loc_name__icontains='Bengaluru'))
            elif search_branch == 'MAA':
                filters &= (Q(tpc_branch__loc_name__icontains='MAA') | Q(tpc_branch__loc_name__icontains='Chennai'))
            else:
                filters &= Q(tpc_branch__loc_name__icontains=search_branch)
        if search_user:
            filters &= Q(tpc_created_by_id=search_user)
        
    tpc_list = list(
        TMSPettyCashInfo.objects.filter(filters).order_by('-id').select_related(
            'tpc_expense_type', 'tpc_credit_ledger', 'tpc_branch', 'tpc_customer',
            'tpc_vehicle_source', 'tpc_vehicle_number', 'tpc_vehicle_number__vm_ownership'
        )
    )
    trip_route_map = _build_trip_route_map(tpc.tpc_job_no for tpc in tpc_list if tpc.tpc_job_no)

    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title="Tally Export")

    headers = [
        "DATE", "VOU. NO.", "DEBIT", "CREDIT", "PRIMARY COST CATEGORY",
        "CUSTOMER", "JOB NO", "VEH.NO.", "AMOUNT",
        "TRN DATE", "REMARKS"
    ]
    # Style Header: Yellow Background (#FFFF00), Bold, Center alignment
    header_font = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="FFFF00")
    header_alignment = Alignment(horizontal="center")
    header_cells = []
    for header in headers:
        cell = WriteOnlyCell(ws, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        header_cells.append(cell)
    ws.append(header_cells)

    TALLY_DEBIT_MAP = {
        'supervisor cost': 'Handling',
        'supervisor': 'Handling',
        'handling cost': 'Handling',
        'handling': 'Handling',
        'parking cost': 'Parking',
        'parking': 'Parking',
        'batta expense': 'Driver Betta',
        'driver betta': 'Driver Betta',
        'driver bata': 'Driver Betta',
        'weighment cost': 'Weighment',
        'weightment cost': 'Weighment',
        'weighment': 'Weighment',
        'rto': 'Rates & Taxes',
        'rto cost': 'Rates & Taxes',
    }

    trans_petty_cash_ledgers = list(
        CreditLedgerInfo.objects.filter(ledger_name__icontains='Trans Petty Cash')
        .exclude(ledger_name__icontains='Admin')
        .values_list('ledger_name', flat=True)
    )

    def _resolve_trans_petty_cash_credit(tpc_obj, vou_str):
        branch_hint = (tpc_obj.tpc_branch.loc_name.upper() if tpc_obj.tpc_branch and tpc_obj.tpc_branch.loc_name else "")
        if not branch_hint and vou_str:
            vou_upper = vou_str.upper()
            if vou_upper.startswith("M_T"):
                branch_hint = "MAA"
            elif vou_upper.startswith("B_T"):
                branch_hint = "BLR"
        branch_code = branch_hint.split()[-1] if branch_hint else ""
        if branch_code:
            for name in trans_petty_cash_ledgers:
                if branch_code in name.upper():
                    return name
        return trans_petty_cash_ledgers[0] if trans_petty_cash_ledgers else ""

    _backfill_missing_vehicle_sources(tpc_list)

    # Process and append data rows
    for tpc in tpc_list:
        date_str = tpc.tpc_transaction_date.strftime("%d-%m-%Y") if tpc.tpc_transaction_date else ""
        vou_no = tpc.tpc_number or ""
        debit_raw = tpc.tpc_expense_type.tms_exp_type_name if tpc.tpc_expense_type else ""
        # Tally ledger mapping: Supervisor Cost & Handling Cost → "Handling"
        debit = TALLY_DEBIT_MAP.get(debit_raw.lower().strip(), debit_raw)
        credit = tpc.tpc_credit_ledger.ledger_name if tpc.tpc_credit_ledger else ""
        if credit.strip().lower() == 'staff salary advance':
            credit = _resolve_trans_petty_cash_credit(tpc, vou_no) or credit
        
        # Primary Cost Category: Own, Attached, Market, M-Dept, B-Dept
        primary_cost_cat = ""
        if tpc.tpc_vehicle_source:
            source_name = tpc.tpc_vehicle_source.ow_ownership.lower()
            if "market" in source_name:
                primary_cost_cat = "Market"
            elif "attached" in source_name:
                primary_cost_cat = "Attached"
            elif "own" in source_name:
                primary_cost_cat = "Own"
            else:
                primary_cost_cat = tpc.tpc_vehicle_source.ow_ownership.title()
        elif tpc.tpc_unit:
            unit_val = str(tpc.tpc_unit).strip()
            unit_clean = unit_val.lower().replace(" ", "").replace("-", "").replace("_", "")
            if "mdept" in unit_clean:
                primary_cost_cat = "M-Dept"
            elif "bdept" in unit_clean:
                primary_cost_cat = "B-Dept"
            else:
                primary_cost_cat = unit_val
        elif tpc.tpc_vehicle_number and tpc.tpc_vehicle_number.vm_ownership:
            source_name = tpc.tpc_vehicle_number.vm_ownership.ow_ownership.lower()
            if "market" in source_name:
                primary_cost_cat = "Market"
            elif "attached" in source_name:
                primary_cost_cat = "Attached"
            elif "own" in source_name:
                primary_cost_cat = "Own"
            else:
                primary_cost_cat = tpc.tpc_vehicle_number.vm_ownership.ow_ownership.title()

        # Fallback to branch department if not vehicle-based
        if not primary_cost_cat:
            branch_name = tpc.tpc_branch.loc_name.upper() if tpc.tpc_branch and tpc.tpc_branch.loc_name else ""
            if not branch_name and tpc.tpc_credit_ledger and tpc.tpc_credit_ledger.ledger_name:
                branch_name = tpc.tpc_credit_ledger.ledger_name.upper()
            if not branch_name and vou_no:
                branch_name = vou_no.upper()

            if "MAA" in branch_name or "CHENNAI" in branch_name or branch_name.startswith("M_T"):
                primary_cost_cat = "M-Dept"
            elif "BLR" in branch_name or "BANGALORE" in branch_name or "BENGALURU" in branch_name or branch_name.startswith("B_T"):
                primary_cost_cat = "B-Dept"
        
        # Customer
        customer = tpc.tpc_customer.cu_name if tpc.tpc_customer else "NA"
        
        # Job No
        raw_job_no = tpc.tpc_job_no or ""
        job_no = raw_job_no if raw_job_no.strip() else "NA"
        
        # Veh. No: "Mkt" constant for market vehicles, else the registration number, or "NA" if blank
        veh_no = ""
        if tpc.tpc_vehicle_source and "market" in tpc.tpc_vehicle_source.ow_ownership.lower():
            veh_no = "Mkt"
        elif tpc.tpc_vehicle_number:
            reg_num = tpc.tpc_vehicle_number.vm_registrationnumber or ""
            if tpc.tpc_vehicle_source and "attached" in tpc.tpc_vehicle_source.ow_ownership.lower():
                veh_no = f"{reg_num}(A)"
            else:
                veh_no = reg_num
        elif tpc.tpc_vehicle_number_manual:
            veh_no = tpc.tpc_vehicle_number_manual
            
        if not veh_no or not veh_no.strip():
            veh_no = "NA"
            
        # Amount
        amount = tpc.tpc_amount or 0.0
        
        # Trn Date (DD-MMM, e.g. 28-Jul)
        trn_date = tpc.tpc_trip_date.strftime("%d-%b") if tpc.tpc_trip_date else ""
        
        # Remarks: Route string from trip if available, else tpc_remarks
        remarks = trip_route_map.get(raw_job_no) if raw_job_no else None
        if not remarks:
            remarks = tpc.tpc_remarks or ""
                    
        ws.append([
            date_str, vou_no, debit, credit, primary_cost_cat,
            customer, job_no, veh_no, amount,
            trn_date, remarks
        ])
        
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="TMS_Petty_Cash_Tally_Export.xlsx"'
    wb.save(response)
    return response


def get_ledger_balance(request):
    ledger_id = request.GET.get('ledger_id')
    if not ledger_id:
        return JsonResponse({'status': 'error', 'message': 'No ledger ID provided'})
    
    from django.db.models import Sum
    from ..models import iou_info
    from ..sub_models.pms_petty_cash_mod import PMSPettyCashInfo
    from ..sub_models.wms_petty_cash_mod import WMSPettyCashInfo
    
    total_iou = iou_info.objects.filter(iou_credit_ledger_id=ledger_id).aggregate(Sum('amount'))['amount__sum'] or 0.0
    
    total_tms_spent = TMSPettyCashInfo.objects.filter(tpc_credit_ledger_id=ledger_id).aggregate(Sum('tpc_amount'))['tpc_amount__sum'] or 0.0
    total_pms_spent = PMSPettyCashInfo.objects.filter(ppc_credit_ledger_id=ledger_id).aggregate(Sum('ppc_amount'))['ppc_amount__sum'] or 0.0
    total_wms_spent = WMSPettyCashInfo.objects.filter(wpc_credit_ledger_id=ledger_id).aggregate(Sum('wpc_total_amount'))['wpc_total_amount__sum'] or 0.0
    
    total_spent = total_tms_spent + total_pms_spent + total_wms_spent
    balance = total_iou - total_spent
    
    return JsonResponse({
        'status': 'success',
        'balance': f"{balance:.2f}"
    })


@csrf_exempt
def add_tms_expense_type(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            return JsonResponse({"success": False, "error": "Expense type name cannot be empty."})

        existing = TMSExpenseTypeInfo.objects.filter(tms_exp_type_name__iexact=name).first()
        if existing:
            if not existing.tms_exp_type_status:
                existing.tms_exp_type_status = True
                existing.save()
            return JsonResponse({
                "success": True,
                "id": existing.id,
                "name": existing.tms_exp_type_name,
                "message": "Expense type already exists."
            })

        from django.db.models import Max
        from django.db import connection
        try:
            new_obj = TMSExpenseTypeInfo.objects.create(tms_exp_type_name=name, tms_exp_type_status=True)
        except Exception:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT setval(pg_get_serial_sequence('sms_app_tmsexpensetypeinfo', 'id'), (SELECT COALESCE(MAX(id), 1) FROM sms_app_tmsexpensetypeinfo));")
                new_obj = TMSExpenseTypeInfo.objects.create(tms_exp_type_name=name, tms_exp_type_status=True)
            except Exception:
                max_id = TMSExpenseTypeInfo.objects.aggregate(Max('id'))['id__max'] or 0
                new_obj = TMSExpenseTypeInfo.objects.create(id=max_id + 1, tms_exp_type_name=name, tms_exp_type_status=True)

        return JsonResponse({
            "success": True,
            "id": new_obj.id,
            "name": new_obj.tms_exp_type_name
        })
    return JsonResponse({"success": False, "error": "Invalid request method."})


def tms_petty_cash_combined_pdf(request, tpc_id):
    tpc = get_object_or_404(TMSPettyCashInfo, pk=tpc_id)
    from ..utils.petty_cash_pdf_utils import generate_petty_cash_combined_pdf
    pdf_bytes = generate_petty_cash_combined_pdf(tpc, pc_type='TMS')
    safe_name = re.sub(r'[\\/*?:"<>|]', '_', tpc.tpc_number or f'TMS_{tpc.id}')
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{safe_name}_combined.pdf"'
    return response


def tms_petty_cash_export_zip(request):
    tpc_number = request.GET.get('tpc_number', "").strip()
    search_date = request.GET.get('search_date', "").strip()
    from_date = request.GET.get('from_date', "").strip()
    to_date = request.GET.get('to_date', "").strip()
    search_vehicle = request.GET.get('search_vehicle', "").strip()
    search_branch = request.GET.get('search_branch', "").strip()
    search_user = request.GET.get('search_user', "").strip()

    filters = Q()
    if tpc_number:
        filters &= Q(tpc_number__icontains=tpc_number)
    if search_date:
        filters &= Q(tpc_trip_date=search_date)
    if from_date:
        filters &= Q(tpc_transaction_date__gte=from_date)
    if to_date:
        filters &= Q(tpc_transaction_date__lte=to_date)
    if search_vehicle:
        if search_vehicle.isdigit():
            filters &= (Q(tpc_vehicle_number_id=int(search_vehicle)) | Q(tpc_vehicle_number__vm_registrationnumber__icontains=search_vehicle) | Q(tpc_vehicle_number_manual__icontains=search_vehicle))
        else:
            filters &= (Q(tpc_vehicle_number__vm_registrationnumber__icontains=search_vehicle) | Q(tpc_vehicle_number_manual__icontains=search_vehicle))

    is_admin_or_supervisor = is_admin_or_supervisor_user(request)
    if not is_admin_or_supervisor:
        user_branch = get_user_branch_code(request)
        if user_branch:
            filters &= (Q(tpc_branch__loc_name__icontains=user_branch) | Q(tpc_number__startswith=f"{user_branch[:1].upper()}_T_"))
    else:
        if search_branch:
            filters &= (Q(tpc_branch__loc_name__icontains=search_branch) | Q(tpc_number__startswith=f"{search_branch[:1].upper()}_T_"))

    if search_user:
        filters &= (Q(tpc_created_by__id=search_user) | Q(tpc_created_by__username__icontains=search_user))

    tpc_list = TMSPettyCashInfo.objects.filter(filters).order_by('-id').select_related(
        'tpc_business', 'tpc_branch', 'tpc_category', 'tpc_expense_type',
        'tpc_credit_ledger', 'tpc_to', 'tpc_customer', 'tpc_vehicle_source',
        'tpc_vehicle_number', 'tpc_driver_name', 'tpc_created_by', 'tpc_updated_by'
    )
    from ..utils.petty_cash_pdf_utils import export_petty_cash_zip
    return export_petty_cash_zip(tpc_list, pc_type='TMS', zip_filename='TMS_Petty_Cash_Attachments.zip')


