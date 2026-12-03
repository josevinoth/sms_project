from django.contrib import messages
from .general_utils import get_financial_year, generate_next_number, get_branch_code, get_session_branch_id
from django.contrib.auth.decorators import login_required
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db.models import Q, Value
from django.db.models.functions import Concat
from django.http import JsonResponse, HttpResponse
from django.template.loader import render_to_string
from xhtml2pdf import pisa

from ..forms import SalescommentForm,SalesinfoaddForm,SalesmultipleitemForm
from ..models import RoleInfo,Sales_Comments_Info,User_extInfo,SalesInfo,SalesmultipleitemInfo,QuoteMetadata,TmsQuoteItem,TmsHaltingTariff,CustomertypeInfo,NewCustomerMaster,SaleEnquiry,VehicletypeInfo,VehiclecategoryInfo,Places,VendorratemasterInfo1,RtratemasterInfo,RtratemasterHistory,CustomerdepartmentInfo,AgreementType
from django.shortcuts import render, redirect
from random import randint
from django.utils import timezone
from ..sub_models.customer_mod import CustomerInfo
from ..sub_models.my_user_mod import MyUser


def handle_business_won_customer(sales_instance):
    """
    If Business Won is 'Yes' (id=1):
    1. Check if a new customer name was used (s_customer_new_name).
    2. Add/find the customer in CustomerInfo (Customer Name master).
    3. Update sales_instance.s_customer_name to this CustomerInfo record so the won customer is set in Customer Name.
    4. Mark NewCustomerMaster for this customer as inactive (is_active=False),
       is_business_won=True, business_won_date=..., and link it.
    """
    if not sales_instance or not sales_instance.s_bus_won_not:
        return

    is_won = (sales_instance.s_bus_won_not_id == 1 or str(sales_instance.s_bus_won_not).strip().lower() == 'yes')
    if not is_won:
        return

    new_cust_name = (sales_instance.s_customer_new_name or '').strip()
    if not new_cust_name:
        return

    won_date = sales_instance.s_yesdate_business or timezone.now().date()

    # 1. Find or create in CustomerInfo (Customer Name field master)
    cust_obj = CustomerInfo.objects.filter(cu_name__iexact=new_cust_name).first()
    if not cust_obj:
        cust_type = None
        try:
            if sales_instance.s_customer_type_id:
                cust_type = sales_instance.s_customer_type
        except Exception:
            cust_type = None
        if not cust_type:
            cust_type = CustomertypeInfo.objects.first()

        industry_type = None
        try:
            if sales_instance.s_industry_type_id:
                industry_type = sales_instance.s_industry_type
        except Exception:
            industry_type = None

        cust_code = getattr(sales_instance, 's_customer_code', '') or new_cust_name[:50]
        cust_obj = CustomerInfo.objects.create(
            cu_name=new_cust_name,
            cu_nameshort=new_cust_name[:100],
            cu_customercode=cust_code,
            cu_type=cust_type,
            cu_industry_type=industry_type,
            cu_customerperson=sales_instance.s_Person_name or '',
            cu_designation=sales_instance.s_designation or '',
            cu_contactno=sales_instance.s_contact_no or '',
            cu_email=sales_instance.s_email_id or '',
            cu_business_sol=sales_instance.s_company,
            cu_lastmodifiedby=sales_instance.s_created_by or sales_instance.s_updated_by,
            cu_gstexcepmtion_id=1,
            cu_gstmodel_id=1,
            cu_paymenttype_id=1,
            cu_creditcountfrom_id=1,
            cu_businessmodel_id=1,
        )

    # 2. Update sales_instance to have this won customer in the Customer Name field
    if sales_instance.s_customer_name_id != cust_obj.id:
        SalesInfo.objects.filter(pk=sales_instance.pk).update(s_customer_name=cust_obj)
        sales_instance.s_customer_name = cust_obj

    # 3. Mark NewCustomerMaster record as inactive with business won date
    ncm_records = NewCustomerMaster.objects.filter(customer_name__iexact=new_cust_name)
    if ncm_records.exists():
        ncm_records.update(
            is_active=False,
            is_business_won=True,
            business_won_date=won_date,
            linked_customer=cust_obj
        )
    else:
        NewCustomerMaster.objects.create(
            customer_name=new_cust_name,
            is_active=False,
            is_business_won=True,
            business_won_date=won_date,
            linked_customer=cust_obj,
            created_by=sales_instance.s_created_by or sales_instance.s_updated_by
        )



def get_sales_queryset(user_id, sales_number=None, salesperson_id=None, search_query=None, from_date=None, to_date=None):
    user_ext = User_extInfo.objects.get(user=user_id)
    role_id = RoleInfo.objects.get(role_name=user_ext.emp_role).id

    sales_data_query = SalesInfo.objects.select_related(
        's_created_by',
        's_customer_name',
        's_industry_type',
        's_bus_won_not',
        's_status',
        's_updated_by'
    ).annotate(
        creator_full_name=Concat('s_created_by__first_name', Value(' '), 's_created_by__last_name'),
        updater_full_name=Concat('s_updated_by__first_name', Value(' '), 's_updated_by__last_name')
    )
    if from_date:
        sales_data_query = sales_data_query.filter(s_updated_at__date__gte=from_date)
    if to_date:
        sales_data_query = sales_data_query.filter(s_updated_at__date__lte=to_date)

    # 1. Sales Number filter (STRICTLY filter by Sale Number)
    if sales_number and sales_number.strip():
        sales_data_query = sales_data_query.filter(s_sale_number__icontains=sales_number.strip())

    # 2. Salesperson filter (STRICTLY filter by Salesperson / Created By)
    if salesperson_id and str(salesperson_id).strip():
        sp = str(salesperson_id).strip()
        if sp.isdigit():
            sales_data_query = sales_data_query.filter(s_created_by_id=int(sp))
        else:
            sales_data_query = sales_data_query.filter(
                Q(creator_full_name__icontains=sp) |
                Q(s_created_by__first_name__icontains=sp) |
                Q(s_created_by__last_name__icontains=sp) |
                Q(s_created_by__username__icontains=sp)
            )

    # 3. Global search above the table (searches across all fields)
    if search_query and search_query.strip():
        terms = search_query.strip().split()
        for term in terms:
            q_term = (
                Q(s_sale_number__icontains=term) |
                Q(creator_full_name__icontains=term) |
                Q(s_created_by__username__icontains=term) |
                Q(s_created_by__first_name__icontains=term) |
                Q(s_created_by__last_name__icontains=term) |
                Q(updater_full_name__icontains=term) |
                Q(s_updated_by__username__icontains=term) |
                Q(s_customer_name__cu_name__icontains=term) |
                Q(s_customer_name__cu_customercode__icontains=term) |
                Q(s_customer_new_name__icontains=term) |
                Q(s_industry_type__industry_type__icontains=term) |
                Q(s_status__status__icontains=term) |
                Q(s_bus_won_not__yesno_name__icontains=term) |
                Q(s_Person_name__icontains=term) |
                Q(s_contact_no__icontains=term) |
                Q(s_email_id__icontains=term)
            )
            if term.isdigit():
                q_term |= Q(id=int(term))
            sales_data_query = sales_data_query.filter(q_term)

    if role_id in [1, 3]:
        sales_list = sales_data_query.order_by('-s_created_at')
    else:
        sales_list = sales_data_query.filter(s_created_by=user_id).order_by('-s_created_at')

    return sales_list


@login_required(login_url='login_page')
def sales_list(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    sales_number = (request.GET.get('sales_number') or '').strip()
    salesperson_id = (request.GET.get('salesperson') or '').strip()
    search_query = (request.GET.get('search') or '').strip()
    from_date = request.GET.get('from_date', None)
    to_date = request.GET.get('to_date', None)
    role = User_extInfo.objects.get(user=user_id).emp_role

    salespersons = MyUser.objects.filter(
        Q(user_extinfo__department__dept_name="Sales") | Q(s_created_by__isnull=False)
    ).distinct().order_by('first_name', 'last_name')

    sales_list = get_sales_queryset(
        user_id,
        sales_number=sales_number,
        salesperson_id=salesperson_id,
        search_query=search_query,
        from_date=from_date,
        to_date=to_date
    )

    page_number = request.GET.get('page')
    paginator = Paginator(sales_list, 50)
    page_obj = paginator.get_page(page_number)
    context = {
        'first_name': first_name,
        'role': role,
        'page_obj': page_obj,
        'from_date': from_date,
        'to_date': to_date,
        'sales_number': sales_number,
        'salespersons': salespersons,
        'selected_salesperson': salesperson_id,
        'search_query': search_query,
    }
    return render(request, "asset_mgt_app/sales_list.html", context)

@login_required(login_url='login_page')
def sales_add(request, sales_id=0):
    context = {}
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    role = User_extInfo.objects.get(user=user_id).emp_role
    role_id = User_extInfo.objects.get(user=user_id).emp_role.id
    Salesmultipleitem_list = SalesmultipleitemInfo.objects.filter(sm_sales_num=sales_id)
    if request.method == "GET":
        if sales_id == 0:
            form = SalesinfoaddForm()
            created_by=user_id
            context = {
                'form': form,
                'role': role,
                'role_id': role_id,
                'sales_id':sales_id,
                'first_name': first_name,
                'created_by': created_by,
                'user_id': user_id,
                'Salesmultipleitem_list': Salesmultipleitem_list,
                # 'sales_num': sales_num,
            }
            return render(request, "asset_mgt_app/sales_add.html", context)
        else:
            salesinfo = SalesInfo.objects.get(pk=sales_id)
            form = SalesinfoaddForm(instance=salesinfo)
            # ses_sales_num_val = request.session.get('ses_sales_num')
            # sale_num = SalesInfo.objects.get(pk=sales_id).s_sale_number
            # sale_num_id=SalesInfo.objects.get(s_sale_number=sale_num).id
            request.session['ses_sales_num_id'] = sales_id
            comments_list_filterd = (Sales_Comments_Info.objects.filter(sc_sales_number=sales_id)).order_by('-sc_created_at')
            Sales_multiple_item_list = SalesmultipleitemInfo.objects.filter(sm_sales_num=sales_id)
            request.session['ses_sales_id'] = sales_id

            context={
                'form': form,
                'role': role,
                'role_id': role_id,
                'sales_id':sales_id,
                'first_name': first_name,
                'user_id': user_id,
                'comments_list_filterd': comments_list_filterd,
                'Salesmultipleitem_list': Sales_multiple_item_list,
            }
            return render(request, "asset_mgt_app/sales_add.html", context)
    else:
        print("I am inside POST")
        if sales_id == 0:
            form = SalesinfoaddForm(request.POST, request.FILES)
            if form.is_valid():
                # Save form but do not commit yet
                sales_instance = form.save(commit=False)

                # Generate Sale number based on financial year (Branch specific)
                fy = get_financial_year()
                branch_id = sales_instance.s_location.id if sales_instance.s_location else get_session_branch_id(request)
                branch_code = get_branch_code(branch_id)
                prefix = f"{fy}_{branch_code}_SL_"
                sales_instance.s_sale_number = generate_next_number(SalesInfo, 's_sale_number', prefix, 6)
                sales_instance.save()
                handle_business_won_customer(sales_instance)

                messages.success(request, 'Record Saved Successfully')
                request.session['ses_sales_id'] = sales_instance.id

                return redirect(f'/SMS/sales_update/{sales_instance.id}')
            else:
                print("Sales Form not saved")
                messages.error(request, 'Record Not Saved. Please Enter All Required Fields')
                # Display form errors
                for field, errors in form.errors.items():
                    for error in errors:
                        print(f"Error in {field}: {error}")
                        messages.error(request, f"Error in {field}: {error}")
                return redirect(request.META['HTTP_REFERER'])
        else:
            sale_num = SalesInfo.objects.get(pk=sales_id).s_sale_number
            request.session['ses_sales_num'] = sale_num
            salesinfo = SalesInfo.objects.get(pk=sales_id)
            form = SalesinfoaddForm(request.POST, request.FILES, instance=salesinfo)
            if form.is_valid():
                saved_sales = form.save()
                handle_business_won_customer(saved_sales)
                print("Sales Form Saved")
                messages.success(request, 'Record Updated Successfully')
            else:
                print("Sales Form not saved")
                # Display form errors
                for field, errors in form.errors.items():
                    for error in errors:
                        print(f"Error in {field}: {error}")
                        messages.error(request, f"Error in {field}: {error}")
                messages.error(request, 'Record Not Saved.Please Enter All Required Fields')
        return redirect(request.META['HTTP_REFERER'])
        # return redirect('/SMS/sales_list')

# Delete Assets
@login_required(login_url='login_page')
def sales_delete(request, sales_id):
    salesinfo = SalesInfo.objects.get(pk=sales_id)
    sales_num = SalesInfo.objects.get(pk=sales_id).s_sale_number
    salesinfo.delete()
    print('sales_num',sales_num)
    salescommentsinfo = (Sales_Comments_Info.objects.filter(sc_sales_number=sales_id)).order_by('-sc_created_at')
    for k in salescommentsinfo:
        k.delete()
    return redirect('/SMS/sales_list')

@login_required(login_url='login_page')
def sales_comments_add(request, sales_comments_id=0):
    context = {}
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    role = User_extInfo.objects.get(user=user_id).emp_role
    ses_sales_num_id=request.session.get('ses_sales_num_id')
    if request.method == "GET":
        if sales_comments_id == 0:
            sales_comments_form = SalescommentForm()
        else:
            # print(context)
            salescommentsinfo = Sales_Comments_Info.objects.get(pk=sales_comments_id)
            sales_comments_form = SalescommentForm(instance=salescommentsinfo)
        context={
            'sales_comments_form': sales_comments_form,
            'role': role,
            'first_name': first_name,
            'user_id': user_id,
            'ses_sales_num_id': ses_sales_num_id,
        }
        return render(request, "asset_mgt_app/sales_comments_add.html", context)
    else:
        if sales_comments_id == 0:
            sales_comments_form = SalescommentForm(request.POST)
        else:
            salescommentsinfo = Sales_Comments_Info.objects.get(pk=sales_comments_id)
            sales_comments_form = SalescommentForm(request.POST, instance=salescommentsinfo)
        if sales_comments_form.is_valid():
            sales_comments_form.save()
            print("Main Form Saved")
        else:
            print("Main form not saved")
        return redirect('/SMS/sales_update/' + str(ses_sales_num_id))
        # return redirect(request.META['HTTP_REFERER'])

        # return redirect(request.META['HTTP_REFERER'])
def get_sales_comments_queryset(user_id, search_query=None, from_date=None, to_date=None):
    user_ext = User_extInfo.objects.get(user=user_id)
    role_id = RoleInfo.objects.get(role_name=user_ext.emp_role).id

    comments_data_query = Sales_Comments_Info.objects.select_related(
        'sc_sales_number',
        'sc_sales_number__s_created_by',
        'sc_sales_number__s_customer_name',
        'sc_call_type',
        'sc_call_nature',
        'sc_call_purpose',
        'sc_updated_by'
    ).annotate(
        updater_full_name=Concat('sc_updated_by__first_name', Value(' '), 'sc_updated_by__last_name'),
        creator_full_name=Concat('sc_sales_number__s_created_by__first_name', Value(' '), 'sc_sales_number__s_created_by__last_name')
    )
    if from_date:
        comments_data_query = comments_data_query.filter(sc_date_of_call__gte=from_date)
    if to_date:
        comments_data_query = comments_data_query.filter(sc_date_of_call__lte=to_date)

    if search_query:
        terms = search_query.strip().split()
        for term in terms:
            q_term = (
                Q(sc_sales_number__s_sale_number__icontains=term) |
                Q(sc_sales_number__s_customer_name__cu_name__icontains=term) |
                Q(sc_sales_number__s_customer_new_name__icontains=term) |
                Q(creator_full_name__icontains=term) |
                Q(sc_sales_number__s_created_by__username__icontains=term) |
                Q(updater_full_name__icontains=term) |
                Q(sc_updated_by__username__icontains=term) |
                Q(sc_updated_by__first_name__icontains=term) |
                Q(sc_updated_by__last_name__icontains=term) |
                Q(sc_call_type__call_type__icontains=term) |
                Q(sc_call_nature__call_nature__icontains=term) |
                Q(sc_call_purpose__call_purpose__icontains=term) |
                Q(sc_comments__icontains=term)
            )
            if term.isdigit():
                q_term |= Q(id=int(term)) | Q(sc_sales_number__id=int(term))
            comments_data_query = comments_data_query.filter(q_term)

    if role_id in [1, 3]:
        comments_list = comments_data_query.order_by('-sc_date_of_call', '-sc_created_at')
    else:
        comments_list = comments_data_query.filter(sc_updated_by=user_id).order_by('-sc_date_of_call', '-sc_created_at')

    return comments_list


@login_required(login_url='login_page')
def sales_comments_list(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    search_query = (request.GET.get('sales_number') or request.GET.get('search') or '').strip()
    from_date = request.GET.get('from_date', None)
    to_date = request.GET.get('to_date', None)
    user_ext = User_extInfo.objects.get(user=user_id)

    sales_comments_list = get_sales_comments_queryset(user_id, search_query=search_query, from_date=from_date, to_date=to_date)

    if from_date or to_date or search_query:
        paginator = Paginator(sales_comments_list, 10000)
    else:
        paginator = Paginator(sales_comments_list, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'comments_list': sales_comments_list,
        'role': user_ext.emp_role,
        'user_id': user_id,
        'first_name': first_name,
        'page_obj': page_obj,
        'from_date': from_date,
        'to_date': to_date,
        'sales_number': search_query,
    }
    return render(request, "asset_mgt_app/sales_comments_list.html", context)


@login_required(login_url='login_page')
def sales_comments_delete(request, sales_comments_id):
    salescommentsinfo = Sales_Comments_Info.objects.get(pk=sales_comments_id)
    salescommentsinfo.delete()
    return redirect(request.META['HTTP_REFERER'])


@login_required(login_url='login_page')
def sales_search(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    sales_number = (request.GET.get('sales_number') or '').strip()
    salesperson_id = (request.GET.get('salesperson') or '').strip()
    search_query = (request.GET.get('search') or '').strip()
    from_date = request.GET.get('from_date', None)
    to_date = request.GET.get('to_date', None)
    role = User_extInfo.objects.get(user=user_id).emp_role

    salespersons = MyUser.objects.filter(
        Q(user_extinfo__department__dept_name="Sales") | Q(s_created_by__isnull=False)
    ).distinct().order_by('first_name', 'last_name')

    sales_list = get_sales_queryset(
        user_id,
        sales_number=sales_number,
        salesperson_id=salesperson_id,
        search_query=search_query,
        from_date=from_date,
        to_date=to_date
    )

    page_number = request.GET.get('page')
    paginator = Paginator(sales_list, 50)
    page_obj = paginator.get_page(page_number)
    context = {
        'first_name': first_name,
        'role': role,
        'page_obj': page_obj,
        'from_date': from_date,
        'to_date': to_date,
        'sales_number': sales_number,
        'salespersons': salespersons,
        'selected_salesperson': salesperson_id,
        'search_query': search_query,
    }
    return render(request, "asset_mgt_app/sales_list.html", context)


@login_required(login_url='login_page')
def sales_comments_search(request):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    search_query = (request.GET.get('sales_number') or request.GET.get('search') or '').strip()
    from_date = request.GET.get('from_date', None)
    to_date = request.GET.get('to_date', None)
    user_ext = User_extInfo.objects.get(user=user_id)

    sales_comments_list = get_sales_comments_queryset(user_id, search_query=search_query, from_date=from_date, to_date=to_date)

    if from_date or to_date or search_query:
        paginator = Paginator(sales_comments_list, 10000)
    else:
        paginator = Paginator(sales_comments_list, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    context = {
        'first_name': first_name,
        'role': user_ext.emp_role,
        'user_id': user_id,
        'page_obj': page_obj,
        'from_date': from_date,
        'to_date': to_date,
        'sales_number': search_query,
    }
    return render(request, "asset_mgt_app/sales_comments_list.html", context)

@login_required(login_url='login_page')
def sales_reports(request):
    first_name = request.session.get('first_name')
    context = {
               'first_name': first_name
               }
    return render(request,"asset_mgt_app/sales_reports.html",context)

COMPANY_QUOTE_CONFIG = {
    'transport': {
        'label': 'Transport (TMS)',
        'template': 'asset_mgt_app/quote_transport.html',
    },
    'warehouse': {
        'label': 'Warehouse',
        'template': None,
    },
    'packing': {
        'label': 'Packing',
        'template': None,
    },
    'express': {
        'label': 'Express',
        'template': None,
    },
    'support': {
        'label': 'Support',
        'template': None,
    },
    'mc': {
        'label': 'MC Tours & Travels',
        'template': None,
    },
}


def _get_enquiry_active_companies(enquiry):
    """Return ordered list of active company tabs for a SaleEnquiry instance."""
    if not enquiry:
        return []
    active = []
    if enquiry.wh_customer_type_id or enquiry.wh_sqft_req:
        active.append({'key': 'warehouse', 'label': COMPANY_QUOTE_CONFIG['warehouse']['label']})
    if enquiry.tr_customer_type_id or enquiry.tr_veh_type_req or enquiry.tr_from or enquiry.tr_to:
        active.append({'key': 'transport', 'label': COMPANY_QUOTE_CONFIG['transport']['label']})
    if enquiry.pa_customer_type_id or enquiry.pa_no_of_boxes_per_month:
        active.append({'key': 'packing', 'label': COMPANY_QUOTE_CONFIG['packing']['label']})
    if enquiry.ex_customer_type_id or enquiry.ex_pickup or enquiry.ex_delivery:
        active.append({'key': 'express', 'label': COMPANY_QUOTE_CONFIG['express']['label']})
    if enquiry.su_customer_type_id or enquiry.su_no_of_manpowers:
        active.append({'key': 'support', 'label': COMPANY_QUOTE_CONFIG['support']['label']})
    if enquiry.mc_customer_type_id or enquiry.mc_from or enquiry.mc_to:
        active.append({'key': 'mc', 'label': COMPANY_QUOTE_CONFIG['mc']['label']})
    return active


def _save_tms_quote_items(quote_instance, post_data):
    """Replace TMS line items on a quote from submitted form arrays."""
    from decimal import Decimal, InvalidOperation

    veh_types = post_data.getlist('tms_veh_type[]')
    veh_cats = post_data.getlist('tms_veh_category[]')
    from_locs = post_data.getlist('tms_from[]')
    to_locs = post_data.getlist('tms_to[]')
    touch_pts = post_data.getlist('tms_touch_points[]')
    rates = post_data.getlist('tms_rate[]')
    buy_rates = post_data.getlist('tms_buy_rate[]')

    row_count = max(len(veh_types), len(veh_cats), len(from_locs), len(to_locs), len(touch_pts), len(rates), 0)
    TmsQuoteItem.objects.filter(quote=quote_instance).delete()

    items_to_create = []
    sr = 1
    for i in range(row_count):
        vt = (veh_types[i] if i < len(veh_types) else '').strip()
        vc = (veh_cats[i] if i < len(veh_cats) else '').strip()
        fl = (from_locs[i] if i < len(from_locs) else '').strip()
        tl = (to_locs[i] if i < len(to_locs) else '').strip()
        tp = (touch_pts[i] if i < len(touch_pts) else '').strip()
        rt_raw = (rates[i] if i < len(rates) else '').strip()
        br_raw = (buy_rates[i] if i < len(buy_rates) else '').strip()

        if not any([vt, vc, fl, tl, tp, rt_raw]):
            continue

        rate_val = None
        if rt_raw:
            try:
                rate_val = Decimal(rt_raw)
            except (InvalidOperation, ValueError):
                rate_val = None

        buy_rate_val = None
        if br_raw:
            try:
                buy_rate_val = Decimal(br_raw)
            except (InvalidOperation, ValueError):
                buy_rate_val = None

        items_to_create.append(
            TmsQuoteItem(
                quote=quote_instance,
                sr_no=sr,
                veh_type=vt,
                veh_category=vc,
                from_location=fl,
                to_location=tl,
                touch_points=tp,
                rate=rate_val,
                buy_rate=buy_rate_val,
            )
        )
        sr += 1

    if items_to_create:
        TmsQuoteItem.objects.bulk_create(items_to_create)


def _save_tms_halting_tariffs(quote_instance, post_data):
    """Replace Halting Tariff rows on a TMS quote from submitted form arrays."""
    from decimal import Decimal, InvalidOperation

    veh_types = post_data.getlist('ht_veh_type[]')
    free_hrs = post_data.getlist('ht_free_hours[]')
    charges = post_data.getlist('ht_charge[]')
    remarks_list = post_data.getlist('ht_remarks[]')

    row_count = max(len(veh_types), len(free_hrs), len(charges), len(remarks_list), 0)
    TmsHaltingTariff.objects.filter(quote=quote_instance).delete()

    to_create = []
    sr = 1
    for i in range(row_count):
        vt = (veh_types[i] if i < len(veh_types) else '').strip()
        fh = (free_hrs[i] if i < len(free_hrs) else '').strip()
        ch_raw = (charges[i] if i < len(charges) else '').strip()
        rem = (remarks_list[i] if i < len(remarks_list) else '').strip()

        if not any([fh, ch_raw, rem]):
            continue

        ch_val = None
        if ch_raw:
            try:
                ch_val = Decimal(ch_raw)
            except (InvalidOperation, ValueError):
                ch_val = None

        to_create.append(
            TmsHaltingTariff(
                quote=quote_instance,
                sr_no=sr,
                veh_type=vt,
                free_hours=fh,
                halting_charge=ch_val,
                remarks=rem,
            )
        )
        sr += 1

    if to_create:
        TmsHaltingTariff.objects.bulk_create(to_create)


def _resolve_or_create_customer_for_quote(quote_obj, user_obj=None):
    """Return CustomerInfo for a quote, auto-creating from SaleEnquiry/SalesInfo new_customer_name if needed."""
    enquiry = quote_obj.sm_enquiry_num
    sale = quote_obj.sm_sales_num

    if enquiry and enquiry.customer_name_id:
        return enquiry.customer_name
    if sale and sale.s_customer_name_id:
        return sale.s_customer_name

    new_name = ''
    if enquiry and enquiry.new_customer_name:
        new_name = enquiry.new_customer_name.strip()
    elif sale and sale.s_customer_new_name:
        new_name = sale.s_customer_new_name.strip()

    if not new_name:
        return None

    cust_obj = CustomerInfo.objects.filter(cu_name__iexact=new_name).first()
    if not cust_obj:
        cust_type = CustomertypeInfo.objects.first()
        cust_obj = CustomerInfo.objects.create(
            cu_name=new_name[:100],
            cu_nameshort=new_name[:100],
            cu_customercode=(enquiry.customer_code if enquiry and enquiry.customer_code else new_name[:50]),
            cu_type=cust_type,
            cu_customerperson=(enquiry.contact_person_name if enquiry else '') or '',
            cu_contactno=((enquiry.contact_no if enquiry else '') or '')[:10],
            cu_email=(enquiry.mail if enquiry else '') or '',
            cu_address=(enquiry.address if enquiry else '') or '',
            cu_lastmodifiedby=user_obj,
            cu_gstexcepmtion_id=1,
            cu_gstmodel_id=1,
            cu_paymenttype_id=1,
            cu_creditcountfrom_id=1,
            cu_businessmodel_id=1,
        )

    if enquiry and enquiry.customer_name_id != cust_obj.id:
        SaleEnquiry.objects.filter(pk=enquiry.pk).update(customer_name=cust_obj)
        enquiry.customer_name = cust_obj

    won_date = quote_obj.sm_Date_of_Quote or timezone.now().date()
    ncm_records = NewCustomerMaster.objects.filter(customer_name__iexact=new_name)
    if ncm_records.exists():
        ncm_records.update(
            is_active=False,
            is_business_won=True,
            business_won_date=won_date,
            linked_customer=cust_obj,
        )
    return cust_obj


def sync_won_quote_to_route_master(quote_obj, user_obj=None):
    """When a TMS quote is marked Business Won, create/update RtratemasterInfo rows and log RtratemasterHistory."""
    status_text = (str(quote_obj.sm_quote_status) if quote_obj.sm_quote_status_id else '').strip().lower()
    if status_text != 'business won':
        return 0, []

    tms_items = list(quote_obj.tms_items.all())
    if not tms_items:
        return 0, []

    warnings = []
    meta = QuoteMetadata.objects.filter(quote=quote_obj).select_related('customer_department', 'agreement_type').first()
    department = meta.customer_department if meta else None
    if not department:
        warnings.append('Business Won quote not added to Route Rate Master: please select a Customer Department.')
        return 0, warnings

    customer = _resolve_or_create_customer_for_quote(quote_obj, user_obj=user_obj)
    if not customer:
        warnings.append('Business Won quote not added to Route Rate Master: no customer linked to this quote/enquiry.')
        return 0, warnings

    synced = 0
    for item in tms_items:
        if item.rate is None:
            warnings.append(f'Row {item.sr_no}: Rate (Sell) is empty, skipped Route Rate Master sync.')
            continue

        from_place = Places.objects.filter(place_name__iexact=(item.from_location or '').strip()).first()
        to_place = Places.objects.filter(place_name__iexact=(item.to_location or '').strip()).first()
        veh_type = VehicletypeInfo.objects.filter(vt_vehicletype__iexact=(item.veh_type or '').strip()).first()
        veh_cat = VehiclecategoryInfo.objects.filter(vc_vehiclecategory__iexact=(item.veh_category or '').strip()).first()

        missing = []
        if not from_place:
            missing.append(f'From "{item.from_location}"')
        if not to_place:
            missing.append(f'To "{item.to_location}"')
        if not veh_type:
            missing.append(f'Veh Type "{item.veh_type}"')
        if not veh_cat:
            missing.append(f'Veh Category "{item.veh_category}"')
        if missing:
            warnings.append(f'Row {item.sr_no}: skipped Route Rate Master sync (not found in master: {", ".join(missing)}).')
            continue

        tp_names = [t.strip() for t in (item.touch_points or '').split(',') if t.strip()][:4]
        tp_objs = [Places.objects.filter(place_name__iexact=name).first() for name in tp_names]
        while len(tp_objs) < 4:
            tp_objs.append(None)

        rate_int = int(round(item.rate))
        val_from = (meta.validity_from if meta else None) or quote_obj.sm_Date_of_Quote
        val_to = meta.validity_to if meta else None
        ag_type = meta.agreement_type if meta else None

        existing = RtratemasterInfo.objects.filter(
            ro_fromlocation=from_place,
            ro_tolocation=to_place,
            ro_vehicletype=veh_type,
            ro_customer=customer,
            ro_customerdepartment=department,
            ro_vehiclecategory=veh_cat,
            ro_touchpoint=tp_objs[0],
            ro_touchpoint2=tp_objs[1],
            ro_touchpoint3=tp_objs[2],
            ro_touchpoint4=tp_objs[3],
        ).first()

        if existing:
            old_rate = existing.ro_rate
            old_ag = existing.ro_agreement_type
            old_vf = existing.ro_validity_from
            old_vt = existing.ro_validity_to

            existing.ro_rate = rate_int
            if ag_type:
                existing.ro_agreement_type = ag_type
            if val_from:
                existing.ro_validity_from = val_from
            if val_to:
                existing.ro_validity_to = val_to
            existing.ro_status = 'Active'
            if user_obj:
                existing.ro_updated_by = user_obj
            existing.save()

            RtratemasterHistory.objects.create(
                rate_master=existing,
                old_rate=old_rate,
                new_rate=existing.ro_rate,
                old_agreement_type=old_ag,
                new_agreement_type=existing.ro_agreement_type,
                old_validity_from=old_vf,
                new_validity_from=existing.ro_validity_from,
                old_validity_to=old_vt,
                new_validity_to=existing.ro_validity_to,
                action_type='UPDATE',
                changed_by=user_obj,
                remarks=f'Updated from Business Won Quote {quote_obj.sm_Quote_Ref}',
            )
            rm_obj = existing
        else:
            rm_obj = RtratemasterInfo.objects.create(
                ro_fromlocation=from_place,
                ro_tolocation=to_place,
                ro_vehicletype=veh_type,
                ro_customer=customer,
                ro_customerdepartment=department,
                ro_rate=rate_int,
                ro_vehiclecategory=veh_cat,
                ro_touchpoint=tp_objs[0],
                ro_touchpoint2=tp_objs[1],
                ro_touchpoint3=tp_objs[2],
                ro_touchpoint4=tp_objs[3],
                ro_updated_by=user_obj,
                ro_agreement_type=ag_type,
                ro_validity_from=val_from,
                ro_validity_to=val_to,
                ro_status='Active',
            )
            RtratemasterHistory.objects.create(
                rate_master=rm_obj,
                old_rate=None,
                new_rate=rm_obj.ro_rate,
                old_agreement_type=None,
                new_agreement_type=rm_obj.ro_agreement_type,
                old_validity_from=None,
                new_validity_from=rm_obj.ro_validity_from,
                old_validity_to=None,
                new_validity_to=rm_obj.ro_validity_to,
                action_type='CREATE',
                changed_by=user_obj,
                remarks=f'Auto-created from Business Won Quote {quote_obj.sm_Quote_Ref}',
            )

        if item.generated_route_rate_id != rm_obj.id:
            item.generated_route_rate = rm_obj
            item.save(update_fields=['generated_route_rate'])
        synced += 1

    return synced, warnings


@login_required(login_url='login_page')
def get_tms_buy_rate(request):
    """Fetch all matching market buy rates in tier format (L1, L2, ...) from VendorratemasterInfo1."""
    veh_type = (request.GET.get('veh_type') or '').strip()
    veh_category = (request.GET.get('veh_category') or '').strip()
    from_location = (request.GET.get('from_location') or '').strip()
    to_location = (request.GET.get('to_location') or '').strip()
    touch_points_raw = (request.GET.get('touch_points') or '').strip()

    if not (veh_type and from_location and to_location):
        return JsonResponse({'found': False, 'min_rate': None, 'avg_rate': None, 'vendors': []})

    qs = VendorratemasterInfo1.objects.filter(
        vr1_vehicletype__vt_vehicletype__iexact=veh_type,
        vr1_fromlocation__place_name__iexact=from_location,
        vr1_tolocation__place_name__iexact=to_location,
    ).select_related(
        'vr1_vendor', 'vr1_vehiclecategory', 'vr1_agreement_type',
        'vr1_touchpoint', 'vr1_touchpoint2', 'vr1_touchpoint3', 'vr1_touchpoint4',
    )

    if veh_category:
        qs = qs.filter(vr1_vehiclecategory__vc_vehiclecategory__iexact=veh_category)

    if touch_points_raw:
        tp_list = [tp.strip() for tp in touch_points_raw.split(',') if tp.strip()]
        for tp in tp_list:
            qs = qs.filter(
                Q(vr1_touchpoint__place_name__iexact=tp) |
                Q(vr1_touchpoint2__place_name__iexact=tp) |
                Q(vr1_touchpoint3__place_name__iexact=tp) |
                Q(vr1_touchpoint4__place_name__iexact=tp)
            )

    qs = qs.order_by('vr1_rate', 'vr1_status')
    records = list(qs[:20])
    if not records:
        return JsonResponse({'found': False, 'min_rate': None, 'avg_rate': None, 'vendors': []})

    active_rates = [r.vr1_rate for r in records if r.vr1_rate is not None and r.vr1_status == 'Active']
    all_rates = [r.vr1_rate for r in records if r.vr1_rate is not None]
    rates_for_calc = active_rates or all_rates

    min_rate = min(rates_for_calc) if rates_for_calc else None
    avg_rate = round(sum(rates_for_calc) / len(rates_for_calc), 2) if rates_for_calc else None

    vendors = []
    tier_num = 0
    prev_rate = object()
    for r in records:
        if r.vr1_rate != prev_rate:
            tier_num += 1
            prev_rate = r.vr1_rate
        tps = [
            str(tp) for tp in (r.vr1_touchpoint, r.vr1_touchpoint2, r.vr1_touchpoint3, r.vr1_touchpoint4)
            if tp
        ]
        vendors.append({
            'tier': f'L{tier_num}',
            'vendor': str(r.vr1_vendor) if r.vr1_vendor else '-',
            'rate': r.vr1_rate,
            'category': str(r.vr1_vehiclecategory) if r.vr1_vehiclecategory else '-',
            'touch_points': ', '.join(tps) if tps else '-',
            'agreement': str(r.vr1_agreement_type) if r.vr1_agreement_type else '-',
            'validity_to': r.vr1_validity_to.strftime('%d-%m-%Y') if r.vr1_validity_to else '-',
            'status': r.vr1_status or 'Active',
        })

    return JsonResponse({
        'found': True,
        'min_rate': min_rate,
        'avg_rate': avg_rate,
        'vendors': vendors,
    })


@login_required(login_url='login_page')
def sales_multiple_item_add(request, sales_multiple_id=0, enquiry_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    sales_id = request.session.get('ses_sales_id')

    salesmultiple = None
    if sales_multiple_id != 0:
        try:
            salesmultiple = SalesmultipleitemInfo.objects.get(pk=sales_multiple_id)
            if enquiry_id == 0 and salesmultiple.sm_enquiry_num_id:
                enquiry_id = salesmultiple.sm_enquiry_num_id
        except SalesmultipleitemInfo.DoesNotExist:
            messages.error(request, 'Sales multiple item not found.')
            return redirect('/SMS/salesmultipleitem_list')

    enquiry = None
    if enquiry_id and int(enquiry_id) != 0:
        enquiry = SaleEnquiry.objects.filter(pk=enquiry_id).first()

    active_companies = _get_enquiry_active_companies(enquiry)
    requested_company = (request.GET.get('company') or request.POST.get('sm_company') or '').strip().lower()
    quote_meta = QuoteMetadata.objects.filter(quote=salesmultiple).first() if salesmultiple else None

    if requested_company in COMPANY_QUOTE_CONFIG:
        selected_company = requested_company
    elif quote_meta and quote_meta.company in COMPANY_QUOTE_CONFIG:
        selected_company = quote_meta.company
    elif salesmultiple and salesmultiple.tms_items.exists():
        selected_company = 'transport'
    elif active_companies:
        selected_company = active_companies[0]['key']
    else:
        selected_company = ''

    company_cfg = COMPANY_QUOTE_CONFIG.get(selected_company, {})
    company_template = company_cfg.get('template')

    if request.method == "GET":
        if sales_multiple_id == 0:
            form = SalesmultipleitemForm()
        else:
            form = SalesmultipleitemForm(instance=salesmultiple)

        tms_items = []
        enquiry_lanes = []
        selected_lane = (request.GET.get('lane') or '').strip()
        if selected_company == 'transport':
            if enquiry:
                if enquiry.tr_veh_type_req or enquiry.tr_from or enquiry.tr_to:
                    enquiry_lanes.append({
                        'id': 'primary',
                        'label': f"{enquiry.tr_veh_type_req or '-'} | {enquiry.tr_from or '-'} → {enquiry.tr_to or '-'}",
                        'veh_type': enquiry.tr_veh_type_req or '',
                        'veh_category': enquiry.tr_veh_category or '',
                        'from_location': enquiry.tr_from or '',
                        'to_location': enquiry.tr_to or '',
                    })
                for ln in enquiry.transport_lanes.all():
                    enquiry_lanes.append({
                        'id': str(ln.id),
                        'label': f"{ln.veh_type or '-'} | {ln.from_location or '-'} → {ln.to_location or '-'}",
                        'veh_type': ln.veh_type or '',
                        'veh_category': ln.veh_category or '',
                        'from_location': ln.from_location or '',
                        'to_location': ln.to_location or '',
                    })

            if enquiry_lanes and (not selected_lane or selected_lane == 'all'):
                selected_lane = enquiry_lanes[0]['id']

            if salesmultiple:
                tms_items = list(salesmultiple.tms_items.all())
            if not tms_items and enquiry_lanes:
                matched = [l for l in enquiry_lanes if l['id'] == selected_lane]
                lane_to_load = matched[0] if matched else enquiry_lanes[0]
                tms_items.append({
                    'sr_no': 1,
                    'veh_type': lane_to_load['veh_type'],
                    'veh_category': lane_to_load['veh_category'],
                    'from_location': lane_to_load['from_location'],
                    'to_location': lane_to_load['to_location'],
                    'touch_points': '',
                    'rate': '',
                })
            elif not tms_items:
                tms_items = [{
                    'sr_no': 1,
                    'veh_type': '',
                    'veh_category': '',
                    'from_location': '',
                    'to_location': '',
                    'touch_points': '',
                    'rate': '',
                }]

        halting_tariffs = []
        if selected_company == 'transport':
            if salesmultiple:
                halting_tariffs = list(salesmultiple.halting_tariffs.all())
            if not halting_tariffs:
                default_vt = tms_items[0]['veh_type'] if tms_items and isinstance(tms_items[0], dict) else (tms_items[0].veh_type if tms_items else '')
                halting_tariffs = [{
                    'sr_no': 1,
                    'veh_type': default_vt,
                    'free_hours': '',
                    'halting_charge': '',
                    'remarks': '',
                }]

        curr_user_obj = MyUser.objects.filter(pk=user_id).first() if user_id else None
        user_email = (curr_user_obj.email or '').strip() if curr_user_obj else ''

        from .arinfo_view import _get_customer_to_cc_recipients
        cust_obj = None
        if enquiry:
            if enquiry.customer_name_id:
                cust_obj = enquiry.customer_name
            elif enquiry.new_customer_name:
                cust_obj = CustomerInfo.objects.filter(cu_name__iexact=enquiry.new_customer_name.strip()).first()

        em_to, em_cc = _get_customer_to_cc_recipients(cust_obj)
        enquiry_email = em_to or ((enquiry.mail or '').strip() if enquiry else '')

        cc_parts = [e.strip() for e in (em_cc or '').split(',') if e.strip()]
        if user_email and user_email.lower() not in [c.lower() for c in cc_parts]:
            cc_parts.append(user_email)
        enquiry_cc_email = ', '.join(cc_parts)

        enquiry_customer_name = enquiry.effective_customer_name if enquiry else ''
        from django.conf import settings as dj_settings
        tms_sender_email = getattr(dj_settings, 'TMS_QUOTE_EMAIL_HOST_USER', '')

        context = {
            'form': form,
            'first_name': first_name,
            'sales_id': sales_id,
            'enquiry_id': enquiry_id,
            'user_id': user_id,
            'user_email': user_email,
            'enquiry_email': enquiry_email,
            'enquiry_cc_email': enquiry_cc_email,
            'enquiry_customer_name': enquiry_customer_name,
            'tms_sender_email': tms_sender_email,
            'sales_multiple_id': sales_multiple_id,
            'selected_company': selected_company,
            'selected_company_label': company_cfg.get('label', ''),
            'active_companies': active_companies,
            'all_companies': [{'key': k, 'label': v['label']} for k, v in COMPANY_QUOTE_CONFIG.items()],
            'company_template': company_template,
            'tms_items': tms_items,
            'halting_tariffs': halting_tariffs,
            'enquiry_lanes': enquiry_lanes,
            'selected_lane': selected_lane,
            'veh_types': VehicletypeInfo.objects.all().order_by('vt_vehicletype'),
            'veh_categories': VehiclecategoryInfo.objects.all().order_by('vc_vehiclecategory'),
            'places': Places.objects.all().order_by('place_name'),
            'quote_meta': quote_meta,
            'customer_departments': CustomerdepartmentInfo.objects.all().order_by('ct_customerdepartment'),
            'agreement_types': AgreementType.objects.all().order_by('agreement_name'),
        }
        return render(request, "asset_mgt_app/salesmultipleitem_add.html", context)
    else:
        def _save_quote_meta(quote_obj):
            dept_id = (request.POST.get('sm_customer_department') or '').strip() or None
            ag_id = (request.POST.get('sm_agreement_type') or '').strip() or None
            vf = (request.POST.get('sm_validity_from') or '').strip() or None
            vt = (request.POST.get('sm_validity_to') or '').strip() or None
            QuoteMetadata.objects.update_or_create(
                quote=quote_obj,
                defaults={
                    'company': selected_company or None,
                    'customer_department_id': dept_id,
                    'agreement_type_id': ag_id,
                    'validity_from': vf,
                    'validity_to': vt,
                },
            )

        if sales_multiple_id == 0:
            form = SalesmultipleitemForm(request.POST, request.FILES)
            if form.is_valid():
                quote_obj = form.save()
                _save_quote_meta(quote_obj)
                if selected_company == 'transport':
                    _save_tms_quote_items(quote_obj, request.POST)
                    _save_tms_halting_tariffs(quote_obj, request.POST)
                curr_user = MyUser.objects.filter(pk=user_id).first() if user_id else None
                synced_count, sync_warnings = sync_won_quote_to_route_master(quote_obj, user_obj=curr_user)
                messages.success(request, 'saved successfully')
                if synced_count:
                    messages.success(request, f'{synced_count} route rate(s) added/updated in Route Rate Master.')
                for w in sync_warnings:
                    messages.warning(request, w)
                return redirect(f'/SMS/sales_multiple_item_update/{quote_obj.id}/')
            else:
                messages.error(request, 'Form is not valid')
                print(form.errors)
                if enquiry_id and int(enquiry_id) != 0:
                    suffix = f'?company={selected_company}' if selected_company else ''
                    return redirect(f'/SMS/sales_multiple_item_add/{enquiry_id}/{suffix}')
                return redirect('/SMS/sales_multiple_item_add/')
        else:
            form = SalesmultipleitemForm(request.POST, request.FILES, instance=salesmultiple)
            if form.is_valid():
                quote_obj = form.save()
                _save_quote_meta(quote_obj)
                if selected_company == 'transport':
                    _save_tms_quote_items(quote_obj, request.POST)
                    _save_tms_halting_tariffs(quote_obj, request.POST)
                curr_user = MyUser.objects.filter(pk=user_id).first() if user_id else None
                synced_count, sync_warnings = sync_won_quote_to_route_master(quote_obj, user_obj=curr_user)
                messages.success(request, 'updated successfully')
                if synced_count:
                    messages.success(request, f'{synced_count} route rate(s) added/updated in Route Rate Master.')
                for w in sync_warnings:
                    messages.warning(request, w)
                return redirect(f'/SMS/sales_multiple_item_update/{quote_obj.id}/')
            else:
                messages.error(request, 'Form is not valid')
                print(form.errors)
                return redirect(request.META.get('HTTP_REFERER', f'/SMS/sales_multiple_item_update/{sales_multiple_id}/'))


@login_required(login_url='login_page')
def sales_multiple_item_list(request):
    first_name = request.session.get('first_name')
    sales_id = request.session.get('ses_sales_id')

    Salesmultipleitem_list = SalesmultipleitemInfo.objects.filter(sm_customer_name=sales_id)

    context = {
        'Salesmultipleitem_list': Salesmultipleitem_list,
        'first_name': first_name,
    }
    return render(request, "asset_mgt_app/salesmultipleitem_list.html", context)

@login_required(login_url='login_page')
def sales_multiple_item_delete(request, sales_multiple_id):
    salesmultiple = SalesmultipleitemInfo.objects.get(pk=sales_multiple_id)
    salesmultiple.delete()
    messages.success(request, 'deleted successfully')
    return redirect(request.META['HTTP_REFERER'])


@login_required(login_url='login_page')
def sales_multiple_item_cancel(request, sales_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    salesmultiple_id = request.session.get('sales_multiple_id')
    sales_id = request.session.get('ses_sales_id')
    return redirect(f'/SMS/sales_update/{sales_id}')


@login_required(login_url='login_page')
def quoted_rates_history(request, enquiry_id=0):
    """Display quoted TMS rates (filtered to a specific enquiry if enquiry_id is given) with lane-wise price tracking."""
    first_name = request.session.get('first_name')
    if not enquiry_id:
        raw_enq = (request.GET.get('enquiry_id') or '').strip()
        if raw_enq.isdigit():
            enquiry_id = int(raw_enq)

    enquiry = SaleEnquiry.objects.filter(pk=enquiry_id).first() if enquiry_id else None

    qs = TmsQuoteItem.objects.select_related(
        'quote',
        'quote__sm_enquiry_num',
        'quote__sm_enquiry_num__customer_name',
        'quote__sm_quote_status',
        'quote__sm_lastmodifiedby',
        'generated_route_rate',
    )
    if enquiry:
        qs = qs.filter(quote__sm_enquiry_num=enquiry)

    items = list(qs.order_by('quote__sm_Date_of_Quote', 'id'))

    # Build lane-wise price progression (oldest -> newest to compute price delta, then display newest first)
    lane_map = {}
    for item in items:
        fl = (item.from_location or '-').strip()
        tl = (item.to_location or '-').strip()
        vt = (item.veh_type or '-').strip()
        vc = (item.veh_category or '-').strip()
        key = (fl.lower(), tl.lower(), vt.lower(), vc.lower())
        if key not in lane_map:
            lane_map[key] = {
                'from_location': fl,
                'to_location': tl,
                'veh_type': vt,
                'veh_category': vc,
                'entries': [],
            }
        prev_rate = lane_map[key]['entries'][-1]['rate'] if lane_map[key]['entries'] else None
        price_diff = None
        if item.rate is not None and prev_rate is not None:
            price_diff = item.rate - prev_rate
        lane_map[key]['entries'].append({
            'item': item,
            'rate': item.rate,
            'price_diff': price_diff,
        })

    lane_groups = list(lane_map.values())
    for g in lane_groups:
        g['entries'].reverse()
        g['latest_rate'] = g['entries'][0]['rate'] if g['entries'] else None
        g['quote_count'] = len(g['entries'])

    items_desc = list(reversed(items))
    return render(request, "asset_mgt_app/quoted_rates_history.html", {
        'first_name': first_name,
        'quoted_items': items_desc,
        'lane_groups': lane_groups,
        'enquiry': enquiry,
        'enquiry_id': enquiry.id if enquiry else 0,
    })


def _extract_tms_quote_data(request, sales_multiple_id=0):
    """Extract TMS rate rows, halting tariff rows, and metadata from POST or saved quote."""
    rows = []
    halting_rows = []
    quote_ref = '-'
    quote_date = '-'
    validity_to = '-'
    customer_name = '-'
    enquiry_no = '-'

    if request.method == 'POST' and request.POST.getlist('tms_veh_type[]'):
        quote_ref = (request.POST.get('pdf_quote_ref') or '-').strip() or '-'
        quote_date = (request.POST.get('pdf_quote_date') or '-').strip() or '-'
        validity_to = (request.POST.get('pdf_validity_to') or '-').strip() or '-'
        enq_id = (request.POST.get('pdf_enquiry_id') or '').strip()
        if enq_id and enq_id.isdigit() and int(enq_id) != 0:
            enq = SaleEnquiry.objects.filter(pk=int(enq_id)).first()
            if enq:
                enquiry_no = enq.enquiry_id or '-'
                customer_name = enq.effective_customer_name

        vts = request.POST.getlist('tms_veh_type[]')
        vcs = request.POST.getlist('tms_veh_category[]')
        fls = request.POST.getlist('tms_from[]')
        tls = request.POST.getlist('tms_to[]')
        tps = request.POST.getlist('tms_touch_points[]')
        rts = request.POST.getlist('tms_rate[]')
        count = max(len(vts), len(vcs), len(fls), len(tls), len(tps), len(rts), 0)
        sr = 1
        for i in range(count):
            vt = (vts[i] if i < len(vts) else '').strip()
            vc = (vcs[i] if i < len(vcs) else '').strip()
            fl = (fls[i] if i < len(fls) else '').strip()
            tl = (tls[i] if i < len(tls) else '').strip()
            tp = (tps[i] if i < len(tps) else '').strip()
            rt = (rts[i] if i < len(rts) else '').strip()
            if not any([vt, vc, fl, tl, tp, rt]):
                continue
            rows.append({
                'sr_no': sr,
                'veh_type': vt or '-',
                'veh_category': vc or '-',
                'from_location': fl or '-',
                'to_location': tl or '-',
                'touch_points': tp,
                'rate': rt or '-',
            })
            sr += 1

        ht_vts = request.POST.getlist('ht_veh_type[]')
        ht_fhs = request.POST.getlist('ht_free_hours[]')
        ht_chs = request.POST.getlist('ht_charge[]')
        ht_rems = request.POST.getlist('ht_remarks[]')
        ht_count = max(len(ht_vts), len(ht_fhs), len(ht_chs), len(ht_rems), 0)
        ht_sr = 1
        for i in range(ht_count):
            vt = (ht_vts[i] if i < len(ht_vts) else '').strip()
            fh = (ht_fhs[i] if i < len(ht_fhs) else '').strip()
            ch = (ht_chs[i] if i < len(ht_chs) else '').strip()
            rem = (ht_rems[i] if i < len(ht_rems) else '').strip()
            if not any([fh, ch, rem]):
                continue
            halting_rows.append({
                'sr_no': ht_sr,
                'veh_type': vt or '-',
                'free_hours': fh or '-',
                'halting_charge': ch or '-',
                'remarks': rem or '-',
            })
            ht_sr += 1
    elif sales_multiple_id != 0:
        quote_obj = SalesmultipleitemInfo.objects.select_related('sm_enquiry_num', 'sm_enquiry_num__customer_name').filter(pk=sales_multiple_id).first()
        if quote_obj:
            quote_ref = quote_obj.sm_Quote_Ref or '-'
            quote_date = quote_obj.sm_Date_of_Quote.strftime('%d-%m-%Y') if quote_obj.sm_Date_of_Quote else '-'
            meta = QuoteMetadata.objects.filter(quote=quote_obj).first()
            if meta and meta.validity_to:
                validity_to = meta.validity_to.strftime('%d-%m-%Y')
            if quote_obj.sm_enquiry_num:
                enquiry_no = quote_obj.sm_enquiry_num.enquiry_id or '-'
                customer_name = quote_obj.sm_enquiry_num.effective_customer_name
            for item in quote_obj.tms_items.all():
                rows.append({
                    'sr_no': item.sr_no,
                    'veh_type': item.veh_type or '-',
                    'veh_category': item.veh_category or '-',
                    'from_location': item.from_location or '-',
                    'to_location': item.to_location or '-',
                    'touch_points': (item.touch_points or '').strip(),
                    'rate': f"{item.rate:.2f}" if item.rate is not None else '-',
                })
            for ht in quote_obj.halting_tariffs.all():
                halting_rows.append({
                    'sr_no': ht.sr_no,
                    'veh_type': ht.veh_type or '-',
                    'free_hours': ht.free_hours or '-',
                    'halting_charge': f"{ht.halting_charge:.2f}" if ht.halting_charge is not None else '-',
                    'remarks': ht.remarks or '-',
                })

    has_touch_points = any(bool(r.get('touch_points')) for r in rows)
    return {
        'rows': rows,
        'halting_rows': halting_rows,
        'has_touch_points': has_touch_points,
        'quote_ref': quote_ref,
        'quote_date': quote_date,
        'validity_to': validity_to,
        'customer_name': customer_name,
        'enquiry_no': enquiry_no,
    }


def _build_tms_quote_pdf_bytes(request, sales_multiple_id=0):
    """Build TMS Quote + Halting Tariff PDF bytes from POST rows or a saved quote."""
    from io import BytesIO

    data = _extract_tms_quote_data(request, sales_multiple_id)
    html = render_to_string('asset_mgt_app/tms_quote_pdf.html', data)
    pdf_buffer = BytesIO()
    pisa_status = pisa.CreatePDF(html, dest=pdf_buffer)
    if pisa_status.err:
        return None, data['quote_ref'], data
    return pdf_buffer.getvalue(), data['quote_ref'], data


@login_required(login_url='login_page')
@xframe_options_sameorigin
def export_tms_quote_pdf(request, sales_multiple_id=0):
    """Export TMS Rate Details + Halting Tariff table as PDF."""
    pdf_bytes, quote_ref, _ = _build_tms_quote_pdf_bytes(request, sales_multiple_id)
    if pdf_bytes is None:
        return HttpResponse('Error generating PDF', status=500)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    clean_ref = (quote_ref or '-').replace('/', '_').replace('\\', '_')
    response['Content-Disposition'] = f'inline; filename="TMS_Quote_{clean_ref}.pdf"'
    return response


@login_required(login_url='login_page')
def send_tms_quote_email(request, sales_multiple_id=0):
    """Send TMS Quote & Halting Tariff PDF to customer in AR-style HTML email format."""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'POST method required.'}, status=405)

    from django.conf import settings as dj_settings
    from django.core.mail import EmailMessage, get_connection
    from django.utils.html import escape

    smtp_user = (getattr(dj_settings, 'TMS_QUOTE_EMAIL_HOST_USER', '') or '').strip()
    smtp_pass = getattr(dj_settings, 'TMS_QUOTE_EMAIL_HOST_PASSWORD', '') or ''
    if not smtp_user or not smtp_pass:
        return JsonResponse({
            'success': False,
            'error': 'TMS quote sender email & password are not configured yet in settings/.env (TMS_QUOTE_EMAIL_HOST_USER / TMS_QUOTE_EMAIL_HOST_PASSWORD).',
        }, status=400)

    to_raw = (request.POST.get('to_email') or '').strip()
    cc_raw = (request.POST.get('cc_email') or '').strip()
    reply_to_raw = (request.POST.get('reply_to_email') or '').strip()
    subject = (request.POST.get('subject') or 'Transport (TMS) Quotation').strip()
    body = (request.POST.get('body') or '').strip()

    to_list = [e.strip() for e in to_raw.replace(';', ',').split(',') if e.strip()]
    cc_list = [e.strip() for e in cc_raw.replace(';', ',').split(',') if e.strip()]
    reply_to_list = [e.strip() for e in reply_to_raw.replace(';', ',').split(',') if e.strip()]

    if not to_list:
        return JsonResponse({'success': False, 'error': 'Please enter at least one recipient (To) email.'}, status=400)

    pdf_bytes, quote_ref, data = _build_tms_quote_pdf_bytes(request, sales_multiple_id)
    if pdf_bytes is None:
        return JsonResponse({'success': False, 'error': 'Failed to generate TMS Quotation PDF.'}, status=500)

    formatted_body_html = f'<p style="margin: 0 0 12px 0;">{escape(body).replace(chr(10), "<br>")}</p>'

    rate_rows_html = ''
    for r in data['rows']:
        tp_td = f'<td style="padding: 8px 12px; border: 1px solid #cbd5e1;">{escape(r["touch_points"] or "-")}</td>' if data['has_touch_points'] else ''
        rate_rows_html += f"""
        <tr>
            <td style="padding: 8px 12px; border: 1px solid #cbd5e1; text-align: center;">{r['sr_no']}</td>
            <td style="padding: 8px 12px; border: 1px solid #cbd5e1;">{escape(r['veh_type'])}</td>
            <td style="padding: 8px 12px; border: 1px solid #cbd5e1;">{escape(r['veh_category'])}</td>
            <td style="padding: 8px 12px; border: 1px solid #cbd5e1;">{escape(r['from_location'])}</td>
            <td style="padding: 8px 12px; border: 1px solid #cbd5e1;">{escape(r['to_location'])}</td>
            {tp_td}
            <td style="padding: 8px 12px; border: 1px solid #cbd5e1; text-align: right; font-weight: bold; white-space: nowrap;">&#8377;&nbsp;{escape(r['rate'])}</td>
        </tr>
        """

    tp_header_th = '<th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: left;">Touch Points</th>' if data['has_touch_points'] else ''

    halting_html = ''
    if data['halting_rows']:
        ht_rows_html = ''
        for ht in data['halting_rows']:
            ht_rows_html += f"""
            <tr>
                <td style="padding: 8px 12px; border: 1px solid #cbd5e1; text-align: center;">{ht['sr_no']}</td>
                <td style="padding: 8px 12px; border: 1px solid #cbd5e1;">{escape(ht['veh_type'])}</td>
                <td style="padding: 8px 12px; border: 1px solid #cbd5e1; text-align: center;">{escape(ht['free_hours'])}</td>
                <td style="padding: 8px 12px; border: 1px solid #cbd5e1; text-align: right; font-weight: bold;">&#8377;&nbsp;{escape(ht['halting_charge'])}</td>
                <td style="padding: 8px 12px; border: 1px solid #cbd5e1;">{escape(ht['remarks'])}</td>
            </tr>
            """
        halting_html = f"""
        <h4 style="color: #0f172a; margin-top: 18px; margin-bottom: 8px;">Halting Tariff:</h4>
        <table style="width: 100%; border-collapse: collapse; margin-top: 5px; font-size: 0.9rem;">
            <thead>
                <tr style="background-color: #001f3f; color: #ffffff;">
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: center;">Sr. No.</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: left;">Veh Type</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: center;">Free Time</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: right;">Halting Charge (INR)</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: left;">Remarks</th>
                </tr>
            </thead>
            <tbody>{ht_rows_html}</tbody>
        </table>
        """

    html_body = f"""
    <html>
    <body style="font-family: Arial, sans-serif; color: #1e293b; line-height: 1.5; padding: 10px;">
        {formatted_body_html}
        <p style="margin: 0 0 10px 0; font-size: 0.9rem;">
            <strong>Quote Ref:</strong> {escape(data['quote_ref'])} &nbsp;|&nbsp;
            <strong>Enquiry No.:</strong> {escape(data['enquiry_no'])} &nbsp;|&nbsp;
            <strong>Validity To:</strong> {escape(data['validity_to'])}
        </p>
        <h4 style="color: #0f172a; margin-top: 12px; margin-bottom: 8px;">Transport (TMS) Rate Summary:</h4>
        <table style="width: 100%; border-collapse: collapse; margin-top: 5px; font-size: 0.9rem;">
            <thead>
                <tr style="background-color: #001f3f; color: #ffffff;">
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: center;">Sr. No.</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: left;">Veh Type</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: left;">Veh Category</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: left;">From</th>
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: left;">To</th>
                    {tp_header_th}
                    <th style="padding: 8px 12px; border: 1px solid #001f3f; text-align: right;">Rate (INR)</th>
                </tr>
            </thead>
            <tbody>{rate_rows_html}</tbody>
        </table>
        {halting_html}
        <br>
        <p style="font-size: 0.85rem; color: #64748b;">This is an automated notification from BVM Management System.</p>
    </body>
    </html>
    """

    clean_ref = (quote_ref or 'Offer').replace('/', '_').replace('\\', '_')
    try:
        conn = get_connection(
            backend='django.core.mail.backends.smtp.EmailBackend',
            host=getattr(dj_settings, 'TMS_QUOTE_EMAIL_HOST', 'smtp.office365.com'),
            port=getattr(dj_settings, 'TMS_QUOTE_EMAIL_PORT', 587),
            username=smtp_user,
            password=smtp_pass,
            use_tls=getattr(dj_settings, 'TMS_QUOTE_EMAIL_USE_TLS', True),
        )
        msg = EmailMessage(
            subject=subject,
            body=html_body,
            from_email=smtp_user,
            to=to_list,
            cc=cc_list,
            reply_to=reply_to_list or None,
            connection=conn,
        )
        msg.content_subtype = 'html'
        msg.attach(f'TMS_Quote_{clean_ref}.pdf', pdf_bytes, 'application/pdf')
        msg.send(fail_silently=False)
        return JsonResponse({'success': True, 'message': f'Quotation emailed to {", ".join(to_list)}.'})
    except Exception as exc:
        return JsonResponse({'success': False, 'error': f'Email send failed: {exc}'}, status=500)