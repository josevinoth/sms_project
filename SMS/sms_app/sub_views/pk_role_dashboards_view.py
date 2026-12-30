import datetime
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from ..models import (
    SaleEnquiry,
    PkneedassessmentInfo,
    PkquotationsummaryInfo,
    PkProductionSchedule,
    PkProductionTeam,
    PkTeamDailyAttendance,
    PkcostingsummaryInfo,
    PkcostingInfo,
    PkQualityCheck,
    PackingGateReturn,
    PkInvoiceItem,
    PkProductionReturn,
    Packingjobs,
)


@login_required(login_url='login_page')
def pms_engg_dashboard(request):
    """ENGG (Engineering) Pack Dashboard."""
    today = datetime.date.today()
    enq_count = SaleEnquiry.objects.filter(pa_customer_type__isnull=False).count()
    na_total = PkneedassessmentInfo.objects.count()
    na_completed = PkneedassessmentInfo.objects.filter(na_status_id=5).count()
    quote_total = PkquotationsummaryInfo.objects.count()
    na_with_quote = PkquotationsummaryInfo.objects.values('qs_assessment_num_id').distinct().count()

    prod_planned = PkProductionSchedule.objects.count()
    indents_created = PkcostingsummaryInfo.objects.count()

    qc_total = PkQualityCheck.objects.count()
    qc_passed = PkQualityCheck.objects.filter(qc_status__iexact='Passed').count()
    qc_failed = PkQualityCheck.objects.filter(qc_status__iexact='Failed').count()

    gp_jobs = set(PackingGateReturn.objects.values_list('gp_job_no', flat=True))
    invoiced_jobs = set(PkInvoiceItem.objects.values_list('inv_job_no', flat=True))
    ready_to_inv = len([j for j in gp_jobs if j and j not in invoiced_jobs])

    return render(request, 'asset_mgt_app/pms_engg_dashboard.html', {
        'today': today,
        'enq_count': enq_count,
        'na_total': na_total,
        'na_completed': na_completed,
        'quote_total': quote_total,
        'na_with_quote': na_with_quote,
        'prod_planned': prod_planned,
        'indents_created': indents_created,
        'qc_total': qc_total,
        'qc_passed': qc_passed,
        'qc_failed': qc_failed,
        'ready_to_inv': ready_to_inv,
    })


@login_required(login_url='login_page')
def pms_pr_head_dashboard(request):
    """PR HE (Production Head) Dashboard."""
    today = datetime.date.today()
    teams = PkProductionTeam.objects.filter(is_active=True)
    total_team_cap = round(sum(t.regular_capacity_hours for t in teams), 1)
    planned_hrs = round(
        PkProductionSchedule.objects.filter(scheduled_date=today).aggregate(h=Sum('man_hours_required'))['h'] or 0.0,
        1,
    )
    planned_jobs = PkProductionSchedule.objects.count()
    attendance_today = PkTeamDailyAttendance.objects.filter(date=today).count()

    qc_passed = PkQualityCheck.objects.filter(qc_status__iexact='Passed').count()
    qc_failed = PkQualityCheck.objects.filter(qc_status__iexact='Failed').count()

    gp_total = PackingGateReturn.objects.count()
    completed_jobs = Packingjobs.objects.filter(pj_production_completed_flag='Completed').count()

    return render(request, 'asset_mgt_app/pms_pr_head_dashboard.html', {
        'today': today,
        'teams_count': teams.count(),
        'total_team_cap': total_team_cap,
        'planned_hrs': planned_hrs,
        'planned_jobs': planned_jobs,
        'attendance_today': attendance_today,
        'qc_passed': qc_passed,
        'qc_failed': qc_failed,
        'gp_total': gp_total,
        'completed_jobs': completed_jobs,
    })


@login_required(login_url='login_page')
def pms_pr_sup_dashboard(request):
    """PR SUP (Production Supervisor) Dashboard."""
    today = datetime.date.today()
    indent_issued = PkcostingInfo.objects.filter(ct_cost_type_id=8, ct_stock_status_id=2).count()
    indent_recd = PkcostingInfo.objects.filter(ct_cost_type_id=8, ct_stock_status_id=4).count()
    indent_req = PkcostingInfo.objects.filter(ct_cost_type_id=8, ct_stock_status_id=1).count()

    jobs_started = Packingjobs.objects.filter(pj_production_completed_flag='Started').count()
    jobs_hold = Packingjobs.objects.filter(pj_production_completed_flag='Hold').count()
    jobs_completed = Packingjobs.objects.filter(pj_production_completed_flag='Completed').count()

    returns_total = PkProductionReturn.objects.count()
    returns_pending = Packingjobs.objects.filter(pj_material_returned_flag='Needed').count()

    return render(request, 'asset_mgt_app/pms_pr_sup_dashboard.html', {
        'today': today,
        'indent_issued': indent_issued,
        'indent_recd': indent_recd,
        'indent_req': indent_req,
        'jobs_started': jobs_started,
        'jobs_hold': jobs_hold,
        'jobs_completed': jobs_completed,
        'returns_total': returns_total,
        'returns_pending': returns_pending,
    })
