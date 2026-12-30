from datetime import datetime

from django.contrib.auth.decorators import login_required
from ..forms import HighvalueForm
from ..models import HighvalueInfo
from django.contrib import messages
from django.shortcuts import render, redirect, get_object_or_404

from ..sub_models.gatein_mod_pre import Gatein_pre_info
from ..sub_models.user_ext_mod import User_extInfo


@login_required(login_url='login_page')
def highvalue_add(request, high_value_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    role=User_extInfo.objects.get(user=user_id).emp_role
    role_id = User_extInfo.objects.get(user=user_id).emp_role.id
    pregateintruck_id = request.session.get('ses_pregateintruck_id')
    wh_job_id = request.session.get('ses_gatein_id_nam')
    gatein_num_id = request.session.get('gatein_num_id')  # this is Gatein_pre_info.id
    if wh_job_id:
        from ..models import Gatein_info
        _gi = Gatein_info.objects.filter(gatein_job_no=wh_job_id).first()
        if _gi and _gi.gatein_pre_id_id:
            gatein_num_id = _gi.gatein_pre_id_id
            request.session['gatein_num_id'] = gatein_num_id
    print("Gatein Num ID:", gatein_num_id, "Pregatein ID:", pregateintruck_id)

    if request.method == "GET":
        if high_value_id == 0:
            initial_data = {}
            if wh_job_id and '_gi' in locals() and _gi and _gi.gatein_customer_id:
                initial_data['hc_customer'] = _gi.gatein_customer_id
            user_ext = User_extInfo.objects.filter(user=user_id).first()
            if user_ext and user_ext.emp_branch_id:
                initial_data['hc_location'] = user_ext.emp_branch_id
            ses_unit_id = request.session.get('ses_unit_id')
            if ses_unit_id:
                initial_data['hc_unit'] = ses_unit_id
                initial_data['hc_unit_reference'] = ses_unit_id
            form = HighvalueForm(initial=initial_data)
        else:
            high = get_object_or_404(HighvalueInfo, pk=high_value_id)
            # Sync session with this record’s gatein
            request.session['ses_pregateintruck_id'] = high.hc_pregatein_number.id
            form = HighvalueForm(instance=high)

        context = {
            'form': form,
            'first_name': first_name,
            'user_id': user_id,
            'role': role,
            'role_id': role_id,
            'pregateintruck_id': pregateintruck_id,
            'gatein_num_id': gatein_num_id,
            'wh_job_id': wh_job_id,
        }
        return render(request, "asset_mgt_app/wh_highvaluecheck_add.html", context)

    else:
        if high_value_id == 0:
            form = HighvalueForm(request.POST)
        else:
            high = get_object_or_404(HighvalueInfo, pk=high_value_id)
            form = HighvalueForm(request.POST, instance=high)

        if form.is_valid():
            try:
                # gatein_num_id is the PK → filter by id
                gatein_obj = Gatein_pre_info.objects.get(id=gatein_num_id)
            except Gatein_pre_info.DoesNotExist:
                messages.error(request, f"No Gatein record found with ID {gatein_num_id}")
                return redirect(request.META.get('HTTP_REFERER', '/'))

            obj = form.save(commit=False)
            obj.hc_pregatein_number = gatein_obj
            obj.save()

            if high_value_id == 0:
                messages.success(request, 'Record Saved Successfully')
            else:
                messages.success(request, 'Record Updated Successfully')
        else:
            messages.error(request, 'Error: Please correct the errors below.')
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"Error in {field}: {error}")

        return redirect(request.META.get('HTTP_REFERER', '/'))

# List bay
@login_required(login_url='login_page')
def highvalue_list(request):
    first_name = request.session.get('first_name')
    pregateintruck_id = request.session.get('ses_pregateintruck_id')
    high_list = HighvalueInfo.objects.all()
    context = {'high_list': high_list, 'first_name': first_name}
    return render(request, "asset_mgt_app/wh_highvaluecheck_list.html", context)

#Delete bay
@login_required(login_url='login_page')
def highvalue_delete(request,high_value_id):
    high = HighvalueInfo.objects.get(pk=high_value_id)
    high.delete()
    return redirect('/SMS/high_value_list')

@login_required(login_url='login_page')
def highvalue_cancel(request, pregateintruck_id=0):
    first_name = request.session.get('first_name')
    user_id = request.session.get('ses_userID')
    pregateintruck_id = request.session.get('ses_pregateintruck_id')
    return redirect(f'/SMS/pregateintruck_update/{pregateintruck_id}')


@login_required(login_url='login_page')
def highvalue_report_list(request):
    first_name = request.session.get('first_name')
    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')

    high_list = HighvalueInfo.objects.all()

    if from_date:
        from_date_obj = datetime.strptime(from_date, "%Y-%m-%d").date()
        high_list = high_list.filter(hv_updated_on__gte=from_date_obj)

    if to_date:
        to_date_obj = datetime.strptime(to_date, "%Y-%m-%d").date()
        high_list = high_list.filter(hv_updated_on__lte=to_date_obj)

    context = {
        'high_list': high_list,
        'first_name': first_name,
        'from_date': from_date or '',
        'to_date': to_date or '',
    }
    return render(request, "asset_mgt_app/wh_highvaluecheck_report_list.html", context)