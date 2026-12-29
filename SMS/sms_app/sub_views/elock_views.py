import json
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from ..models import ELock, ELockAlert, ELockTrip, Location_info, TripdetailInfo
from ..utils.elock_api import push_trip_end, push_trip_start


def _check_api_key(request) -> bool:
    expected = getattr(settings, 'ELOCK_API_KEY', '')
    if not expected:
        return True
    provided = request.headers.get('X-ELOCK-API-KEY', '')
    return provided == expected


@login_required
def elock_management(request):
    elocks = ELock.objects.select_related('branch').all()
    active_trips = ELockTrip.objects.select_related('elock', 'trip').filter(
        status__in=['STARTED', 'RETURNING']
    )
    recent_alerts = ELockAlert.objects.select_related('elock', 'elock_trip')[:25]
    available_trips = (
        TripdetailInfo.objects.select_related(
            'tr_departedlocation', 'tr_reportedlocation', 'tr_consignmentnumber'
        )
        .exclude(tr_tripnumber__isnull=True)
        .exclude(tr_tripnumber='')
        .order_by('-id')[:100]
    )

    active_trip_map = {t.elock_id: t for t in active_trips}
    elock_rows = [
        {
            'elock': lock,
            'active_trip': active_trip_map.get(lock.id),
        }
        for lock in elocks
    ]

    stats = {
        'total': elocks.count(),
        'available': elocks.filter(status='AVAILABLE').count(),
        'in_trip': elocks.filter(status='IN_TRIP').count(),
        'returning': elocks.filter(status='RETURNING').count(),
        'unacked_alerts': ELockAlert.objects.filter(acknowledged=False).count(),
    }

    context = {
        'elock_rows': elock_rows,
        'elocks': elocks,
        'active_trips': active_trips,
        'recent_alerts': recent_alerts,
        'available_trips': available_trips,
        'stats': stats,
    }
    return render(request, 'asset_mgt_app/elock_management.html', context)


@login_required
def elock_master_list(request):
    elocks = ELock.objects.select_related('branch').all()
    return render(request, 'asset_mgt_app/elock_master_list.html', {'elocks': elocks})


@login_required
def elock_add(request):
    branches = Location_info.objects.order_by('loc_name')
    if request.method == 'POST':
        elock_id = (request.POST.get('elock_id') or '').strip()
        device_name = (request.POST.get('device_name') or '').strip()
        branch_id = request.POST.get('branch_id') or None
        if not elock_id:
            messages.error(request, 'E-Lock ID is required.')
            return render(request, 'asset_mgt_app/elock_master_form.html', {
                'branches': branches,
                'elock_id': elock_id,
                'device_name': device_name,
                'branch_id': str(branch_id or ''),
            })

        if ELock.objects.filter(elock_id__iexact=elock_id).exists():
            messages.error(request, f'E-Lock ID "{elock_id}" already exists. Duplicate E-Lock IDs are not allowed.')
            return render(request, 'asset_mgt_app/elock_master_form.html', {
                'branches': branches,
                'elock_id': elock_id,
                'device_name': device_name,
                'branch_id': str(branch_id or ''),
            })

        ELock.objects.create(
            elock_id=elock_id,
            device_name=device_name,
            branch_id=branch_id,
        )
        messages.success(request, f'E-Lock {elock_id} added.')
        return redirect('elock_management')

    return render(request, 'asset_mgt_app/elock_master_form.html', {'branches': branches})


def _resolve_trip_fields(request):
    trip_pk = request.POST.get('trip_id')
    trip_obj = None
    trip_number = (request.POST.get('trip_number') or '').strip()
    vehicle_number = (request.POST.get('vehicle_number') or '').strip()
    from_location = (request.POST.get('from_location') or '').strip()
    to_location = (request.POST.get('to_location') or '').strip()

    if trip_pk:
        trip_obj = TripdetailInfo.objects.select_related(
            'tr_departedlocation', 'tr_reportedlocation'
        ).filter(pk=trip_pk).first()
        if trip_obj:
            trip_number = trip_number or (trip_obj.tr_tripnumber or '')
            vehicle_number = vehicle_number or (trip_obj.tr_vehiclenumber or '')
            if not from_location and trip_obj.tr_departedlocation:
                from_location = str(trip_obj.tr_departedlocation)
            if not to_location and trip_obj.tr_reportedlocation:
                to_location = str(trip_obj.tr_reportedlocation)

    return trip_obj, trip_number, vehicle_number, from_location, to_location


@login_required
def elock_start_trip(request):
    if request.method == 'POST':
        elock = get_object_or_404(ELock, pk=request.POST.get('elock_pk'))
        trip_obj, trip_number, vehicle_number, from_loc, to_loc = _resolve_trip_fields(request)

        if not all([trip_number, vehicle_number, from_loc, to_loc]):
            messages.error(request, 'Trip Number, Vehicle Number, From, and To are required.')
            return redirect('elock_start_trip')

        elock_trip = ELockTrip.objects.create(
            elock=elock,
            trip=trip_obj,
            trip_number=trip_number,
            vehicle_number=vehicle_number,
            from_location=from_loc,
            to_location=to_loc,
            status='STARTED',
            created_by=request.user if request.user.is_authenticated else None,
        )
        elock.status = 'IN_TRIP'
        elock.is_locked = True
        elock.last_updated_at = timezone.now()
        elock.save(update_fields=['status', 'is_locked', 'last_updated_at'])

        ok, resp = push_trip_start(elock_trip)
        if ok:
            messages.success(request, f'Trip {trip_number} started on E-Lock {elock.elock_id}.')
        else:
            messages.warning(
                request,
                f'Trip {trip_number} saved locally, but Intugine Trip Start failed: {resp.get("error")}',
            )
        return redirect('elock_management')

    elocks = ELock.objects.all()
    available_trips = (
        TripdetailInfo.objects.select_related(
            'tr_departedlocation', 'tr_reportedlocation', 'tr_consignmentnumber'
        )
        .exclude(tr_tripnumber__isnull=True)
        .exclude(tr_tripnumber='')
        .order_by('-id')[:100]
    )
    elock_trip_map = {}
    for t in available_trips:
        lock_code = getattr(t.tr_consignmentnumber, 'co_smart_lock_number', '') if t.tr_consignmentnumber else ''
        if lock_code and lock_code not in elock_trip_map:
            elock_trip_map[lock_code] = t

    elock_options = [
        {
            'lock': lock,
            'mapped_trip': elock_trip_map.get(lock.elock_id),
        }
        for lock in elocks
    ]
    selected_elock_id = request.GET.get('elock_id', '')
    return render(
        request,
        'asset_mgt_app/elock_map_trip_form.html',
        {
            'elocks': elocks,
            'elock_options': elock_options,
            'available_trips': available_trips,
            'selected_elock_id': str(selected_elock_id),
        },
    )


@login_required
def elock_mark_returning(request, elock_id):
    elock = get_object_or_404(ELock, pk=elock_id)
    active_trip = elock.elock_trips.filter(status='STARTED').first()

    if request.method == 'POST':
        if active_trip:
            active_trip.status = 'RETURNING'
            active_trip.return_courier_name = (request.POST.get('return_courier_name') or '').strip()
            active_trip.return_awb_number = (request.POST.get('return_awb_number') or '').strip()
            active_trip.return_expected_date = request.POST.get('return_expected_date') or None
            active_trip.return_remarks = (request.POST.get('return_remarks') or '').strip()
            active_trip.save(update_fields=[
                'status',
                'return_courier_name',
                'return_awb_number',
                'return_expected_date',
                'return_remarks',
            ])
        elock.status = 'RETURNING'
        elock.last_updated_at = timezone.now()
        elock.save(update_fields=['status', 'last_updated_at'])
        messages.success(request, f'E-Lock {elock.elock_id} marked as Returning (GPS stays active).')
        return redirect('elock_management')

    return render(
        request,
        'asset_mgt_app/elock_return_form.html',
        {'elock': elock, 'active_trip': active_trip},
    )


@login_required
@require_POST
def elock_mark_returned(request, elock_id):
    elock = get_object_or_404(ELock, pk=elock_id)
    active_trip = elock.elock_trips.filter(status__in=['STARTED', 'RETURNING']).first()
    if active_trip:
        active_trip.status = 'ENDED'
        active_trip.ended_at = timezone.now()
        active_trip.save(update_fields=['status', 'ended_at'])
        push_trip_end(active_trip)

    elock.status = 'AVAILABLE'
    elock.is_locked = False
    elock.last_updated_at = timezone.now()
    elock.save(update_fields=['status', 'is_locked', 'last_updated_at'])
    messages.success(request, f'E-Lock {elock.elock_id} marked Returned and available.')
    return redirect('elock_management')


@login_required
def elock_reassign(request, elock_id):
    elock = get_object_or_404(ELock, pk=elock_id)
    old_trip = elock.elock_trips.filter(status__in=['STARTED', 'RETURNING']).first()

    if request.method == 'POST':
        trip_obj, trip_number, vehicle_number, from_loc, to_loc = _resolve_trip_fields(request)
        if not all([trip_number, vehicle_number, from_loc, to_loc]):
            messages.error(request, 'New Trip Number, Vehicle Number, From, and To are required.')
            return redirect('elock_reassign', elock_id=elock.id)

        if old_trip:
            old_trip.status = 'ENDED'
            old_trip.ended_at = timezone.now()
            old_trip.save(update_fields=['status', 'ended_at'])
            push_trip_end(old_trip)

        new_trip = ELockTrip.objects.create(
            elock=elock,
            trip=trip_obj,
            trip_number=trip_number,
            vehicle_number=vehicle_number,
            from_location=from_loc,
            to_location=to_loc,
            status='STARTED',
            created_by=request.user if request.user.is_authenticated else None,
        )
        elock.status = 'IN_TRIP'
        elock.is_locked = True
        elock.last_updated_at = timezone.now()
        elock.save(update_fields=['status', 'is_locked', 'last_updated_at'])
        push_trip_start(new_trip)
        messages.success(request, f'E-Lock {elock.elock_id} reassigned to Trip {trip_number}.')
        return redirect('elock_management')

    available_trips = (
        TripdetailInfo.objects.select_related(
            'tr_departedlocation', 'tr_reportedlocation', 'tr_consignmentnumber'
        )
        .exclude(tr_tripnumber__isnull=True)
        .exclude(tr_tripnumber='')
        .order_by('-id')[:100]
    )
    return render(
        request,
        'asset_mgt_app/elock_reassign_form.html',
        {
            'elock': elock,
            'old_trip': old_trip,
            'available_trips': available_trips,
        },
    )


@login_required
def elock_alerts(request):
    alerts = ELockAlert.objects.select_related('elock', 'elock_trip')[:100]
    return render(request, 'asset_mgt_app/elock_alerts.html', {'alerts': alerts})


@login_required
@require_POST
def elock_ack_alert(request, alert_id):
    alert = get_object_or_404(ELockAlert, pk=alert_id)
    alert.acknowledged = True
    alert.save(update_fields=['acknowledged'])
    return redirect('elock_alerts')


@require_GET
def api_elock_trip_details(request, trip_number=None):
    if not _check_api_key(request):
        return JsonResponse({'error': 'Unauthorized'}, status=401)

    qs = ELockTrip.objects.select_related('elock').all()
    if trip_number:
        qs = qs.filter(trip_number=trip_number)
    else:
        status_filter = request.GET.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter.upper())

    data = [
        {
            'trip_id': t.trip_number,
            'vehicle_number': t.vehicle_number,
            'from': t.from_location,
            'to': t.to_location,
            'elock_id': t.elock.elock_id,
            'status': t.status,
            'started_at': t.started_at.isoformat() if t.started_at else None,
            'ended_at': t.ended_at.isoformat() if t.ended_at else None,
        }
        for t in qs[:100]
    ]
    if trip_number:
        if not data:
            return JsonResponse({'error': 'Trip not found'}, status=404)
        return JsonResponse(data[0])
    return JsonResponse({'trips': data})


@csrf_exempt
@require_POST
def api_elock_alert_webhook(request):
    if not _check_api_key(request):
        return JsonResponse({'error': 'Unauthorized'}, status=401)

    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    elock_code = (payload.get('elock_id') or '').strip()
    if not elock_code:
        return JsonResponse({'error': 'elock_id is required'}, status=400)

    event_id = (payload.get('event_id') or '').strip() or None
    if event_id:
        existing = ELockAlert.objects.filter(event_id=event_id).first()
        if existing:
            return JsonResponse(
                {'status': 'duplicate', 'alert_id': existing.id, 'event_id': event_id},
                status=409,
            )

    elock, _ = ELock.objects.get_or_create(elock_id=elock_code)
    trip_id = (payload.get('trip_id') or '').strip()
    active_trip = None
    if trip_id:
        active_trip = elock.elock_trips.filter(trip_number=trip_id).first()
    if not active_trip:
        active_trip = elock.elock_trips.filter(status__in=['STARTED', 'RETURNING']).first()

    if payload.get('latitude') is not None:
        elock.last_latitude = payload.get('latitude')
    if payload.get('longitude') is not None:
        elock.last_longitude = payload.get('longitude')
    if payload.get('location'):
        elock.last_location_name = str(payload.get('location'))[:255]
    if payload.get('battery_level') is not None:
        elock.battery_level = payload.get('battery_level')
    if payload.get('is_locked') is not None:
        elock.is_locked = bool(payload.get('is_locked'))
    if payload.get('device_status'):
        elock.device_status = str(payload.get('device_status'))[:60]
    if payload.get('tamper_status'):
        elock.tamper_status = str(payload.get('tamper_status'))[:60]
    if payload.get('tamper_time'):
        elock.tamper_time = payload.get('tamper_time')
    elock.last_updated_at = timezone.now()
    elock.save()

    alert = ELockAlert.objects.create(
        elock=elock,
        elock_trip=active_trip,
        event_id=event_id,
        alert_type=str(payload.get('alert_type') or 'INFO')[:100],
        message=str(payload.get('message') or ''),
        latitude=payload.get('latitude'),
        longitude=payload.get('longitude'),
        raw_payload=payload,
    )
    return JsonResponse({'status': 'ok', 'alert_id': alert.id}, status=201)
