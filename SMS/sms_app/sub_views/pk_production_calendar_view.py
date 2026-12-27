import datetime
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Sum
from ..models import (
    PkProductionTeam,
    PkBoxProductivityNorm,
    PkTeamDailyAttendance,
    PkProductionSchedule,
    PkpurchaseorderInfo,
    POdimension,
    Packreuqirementinfo,
)


def get_effective_team_capacity(team, target_date):
    """Returns effective regular capacity (man-hours) for a team on a date, accounting for attendance/transfers."""
    att = PkTeamDailyAttendance.objects.filter(team=team, date=target_date).first()
    if att:
        workers = att.present_workers + att.borrowed_workers
    else:
        workers = team.headcount
    # Subtract any workers loaned out to other teams on the same date
    loaned_out = PkTeamDailyAttendance.objects.filter(
        loaned_from_team=team, date=target_date
    ).aggregate(total=Sum('borrowed_workers'))['total'] or 0
    effective_workers = max(0, workers - loaned_out)
    return round(effective_workers * team.shift_hours, 2), effective_workers


def get_man_hours_per_unit(pod):
    """Looks up dimension-based man-hours per unit from tagged Master BOM Rule or PkBoxProductivityNorm."""
    if not pod:
        return 8.0
    if getattr(pod, 'pod_nad', None) and getattr(pod.pod_nad, 'nad_bom_rule', None):
        return float(pod.pod_nad.nad_bom_rule.br_man_hours_per_box or 8.0)
    # Convert cm/mm/ft to meters if needed (assume cm by default if > 10)
    l_val = float(pod.pod_length or 0)
    w_val = float(pod.pod_width or 0)
    h_val = float(pod.pod_height or 0)
    uom_str = str(pod.pod_uom).lower() if pod.pod_uom else 'cm'
    factor = 0.01 if 'cm' in uom_str else (0.001 if 'mm' in uom_str else (0.3048 if 'ft' in uom_str else 1.0))
    l_m, w_m, h_m = l_val * factor, w_val * factor, h_val * factor

    norms = PkBoxProductivityNorm.objects.filter(is_active=True)
    if pod.pod_type_of_req_id:
        req_norms = norms.filter(requirement_type_id=pod.pod_type_of_req_id)
        if req_norms.exists():
            norms = req_norms

    match = norms.filter(
        max_length_m__gte=l_m,
        max_width_m__gte=w_m,
        max_height_m__gte=h_m,
    ).order_by('max_length_m', 'max_width_m', 'max_height_m').first()
    return float(match.man_hours_per_unit) if match else 8.0


def auto_schedule_po(po, delivery_date):
    """
    Splits and schedules a PO's dimensions across active teams so production finishes
    at least 1 day before delivery_date.
    """
    today = datetime.date.today()
    target_date = max(today, delivery_date - datetime.timedelta(days=1))
    teams = list(PkProductionTeam.objects.filter(is_active=True).order_by('name'))
    if not teams:
        return []

    dims = list(POdimension.objects.filter(pod_po_num=po))
    created = []
    for pod in dims:
        rem_qty = float(pod.pod_quantity or 0)
        if rem_qty <= 0:
            continue
        hrs_per_unit = get_man_hours_per_unit(pod)

        # Try target_date first, then earlier days back to today
        check_date = target_date
        while rem_qty > 0.001 and check_date >= today:
            for team in teams:
                if rem_qty <= 0.001:
                    break
                cap_hrs, _ = get_effective_team_capacity(team, check_date)
                booked_hrs = PkProductionSchedule.objects.filter(
                    team=team, scheduled_date=check_date
                ).aggregate(h=Sum('man_hours_required'))['h'] or 0.0
                free_hrs = max(0.0, cap_hrs - booked_hrs)
                if free_hrs <= 0:
                    continue
                can_fit_qty = min(rem_qty, round(free_hrs / hrs_per_unit, 2))
                if can_fit_qty <= 0:
                    continue
                req_hrs = round(can_fit_qty * hrs_per_unit, 2)
                created.append(PkProductionSchedule.objects.create(
                    po=po,
                    po_dimension=pod,
                    team=team,
                    scheduled_date=check_date,
                    delivery_date=delivery_date,
                    qty=can_fit_qty,
                    man_hours_required=req_hrs,
                    ot_hours=0.0,
                    status='Scheduled',
                ))
                rem_qty = round(rem_qty - can_fit_qty, 2)
            check_date -= datetime.timedelta(days=1)

        # If still remaining (all regular capacity full), assign remainder on target_date with OT
        if rem_qty > 0.001:
            team = min(
                teams,
                key=lambda t: PkProductionSchedule.objects.filter(team=t, scheduled_date=target_date).aggregate(h=Sum('man_hours_required'))['h'] or 0.0
            )
            cap_hrs, _ = get_effective_team_capacity(team, target_date)
            booked_hrs = PkProductionSchedule.objects.filter(team=team, scheduled_date=target_date).aggregate(h=Sum('man_hours_required'))['h'] or 0.0
            req_hrs = round(rem_qty * hrs_per_unit, 2)
            ot_needed = max(0.0, round((booked_hrs + req_hrs) - cap_hrs, 2))
            created.append(PkProductionSchedule.objects.create(
                po=po,
                po_dimension=pod,
                team=team,
                scheduled_date=target_date,
                delivery_date=delivery_date,
                qty=rem_qty,
                man_hours_required=req_hrs,
                ot_hours=ot_needed,
                status='Scheduled',
            ))
    return created


@login_required(login_url='login_page')
def pk_production_calendar(request):
    """Full-page 14-day Team x Date visual Production Calendar."""
    today = datetime.date.today()
    tomorrow = today + datetime.timedelta(days=1)
    teams = PkProductionTeam.objects.filter(is_active=True)
    days = [today + datetime.timedelta(days=i) for i in range(14)]
    schedules = PkProductionSchedule.objects.filter(
        scheduled_date__gte=today,
        scheduled_date__lte=days[-1]
    ).select_related('po', 'po__po_customer_name', 'team', 'po_dimension')

    calendar_rows = []
    for team in teams:
        day_cells = []
        for d in days:
            cell_tasks = [s for s in schedules if s.team_id == team.id and s.scheduled_date == d]
            booked = round(sum(s.man_hours_required for s in cell_tasks), 1)
            eff_cap, eff_workers = get_effective_team_capacity(team, d)
            ot = round(max(0.0, booked - eff_cap), 1)
            day_cells.append({
                'date': d,
                'tasks': cell_tasks,
                'booked': booked,
                'capacity': eff_cap,
                'workers': eff_workers,
                'ot': ot,
                'is_overloaded': booked > eff_cap,
            })
        calendar_rows.append({'team': team, 'cells': day_cells})

    return render(request, 'asset_mgt_app/pk_production_calendar.html', {
        'today': today,
        'tomorrow': tomorrow,
        'days': days,
        'calendar_rows': calendar_rows,
        'teams': teams,
        'schedules': schedules,
    })


@login_required(login_url='login_page')
def pk_production_team_master(request):
    """Separate Team Master & Dimension Effort Norm configuration + PO Auto-Schedule page."""
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_team':
            name = (request.POST.get('team_name') or '').strip()
            skilled = int(request.POST.get('skilled_count') or 0)
            unskilled = int(request.POST.get('unskilled_count') or 0)
            helper = int(request.POST.get('helper_count') or 0)
            total_hc = skilled + unskilled + helper
            headcount = total_hc if total_hc > 0 else int(request.POST.get('headcount') or 10)
            shift_hours = float(request.POST.get('shift_hours') or 8.0)
            max_ot_hours = float(request.POST.get('max_ot_hours') or 2.0)
            if name:
                PkProductionTeam.objects.update_or_create(
                    name=name,
                    defaults={
                        'headcount': headcount,
                        'skilled_count': skilled,
                        'unskilled_count': unskilled,
                        'helper_count': helper,
                        'shift_hours': shift_hours,
                        'max_ot_hours': max_ot_hours,
                        'is_active': True,
                    }
                )
                messages.success(request, f"Team '{name}' saved ({headcount} workers).")
        elif action == 'add_norm':
            req_id = request.POST.get('requirement_type') or None
            max_l = float(request.POST.get('max_length_m') or 2.0)
            max_w = float(request.POST.get('max_width_m') or 2.0)
            max_h = float(request.POST.get('max_height_m') or 2.0)
            hrs = float(request.POST.get('man_hours_per_unit') or 8.0)
            PkBoxProductivityNorm.objects.create(
                requirement_type_id=req_id,
                max_length_m=max_l,
                max_width_m=max_w,
                max_height_m=max_h,
                man_hours_per_unit=hrs,
            )
            messages.success(request, "Dimension effort norm added.")
        elif action == 'schedule_po':
            po = PkpurchaseorderInfo.objects.filter(id=request.POST.get('po_id')).first()
            del_str = request.POST.get('delivery_date')
            if po and del_str:
                created = auto_schedule_po(po, datetime.date.fromisoformat(del_str))
                messages.success(request, f"Auto-scheduled {len(created)} task(s) for PO {po.po_num or po.id}.")
        return redirect('pk_production_team_master')

    return render(request, 'asset_mgt_app/pk_production_team_master.html', {
        'teams': PkProductionTeam.objects.all(),
        'norms': PkBoxProductivityNorm.objects.select_related('requirement_type').all(),
        'req_types': Packreuqirementinfo.objects.all(),
        'pos': PkpurchaseorderInfo.objects.select_related('po_customer_name').order_by('-id')[:50],
    })


@login_required(login_url='login_page')
def pk_production_attendance(request):
    """Separate Daily Attendance & Cross-Team Manpower Transfer page."""
    selected_date_str = request.GET.get('date') or request.POST.get('date') or datetime.date.today().isoformat()
    selected_date = datetime.date.fromisoformat(selected_date_str)
    teams = PkProductionTeam.objects.filter(is_active=True)

    if request.method == 'POST':
        for t in teams:
            present = int(request.POST.get(f'present_{t.id}') or t.headcount)
            borrowed = int(request.POST.get(f'borrowed_{t.id}') or 0)
            from_id = request.POST.get(f'from_team_{t.id}') or None
            PkTeamDailyAttendance.objects.update_or_create(
                team=t,
                date=selected_date,
                defaults={
                    'present_workers': present,
                    'borrowed_workers': borrowed,
                    'loaned_from_team_id': from_id if borrowed > 0 else None,
                }
            )
        messages.success(request, f"Attendance & manpower transfers saved for {selected_date}.")
        return redirect(f"/SMS/pk_production_attendance/?date={selected_date.isoformat()}")

    rows = []
    for t in teams:
        att = PkTeamDailyAttendance.objects.filter(team=t, date=selected_date).first()
        eff_cap, eff_workers = get_effective_team_capacity(t, selected_date)
        rows.append({
            'team': t,
            'present': att.present_workers if att else t.headcount,
            'borrowed': att.borrowed_workers if att else 0,
            'from_team_id': att.loaned_from_team_id if att else None,
            'eff_workers': eff_workers,
            'eff_cap': eff_cap,
        })

    return render(request, 'asset_mgt_app/pk_production_attendance.html', {
        'selected_date': selected_date,
        'rows': rows,
        'teams': teams,
    })
