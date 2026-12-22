import json
import logging
import urllib.request
import urllib.error
from django.conf import settings

logger = logging.getLogger(__name__)


def _post_json(url: str, payload: dict, api_key: str = '') -> tuple[bool, dict]:
    if not url:
        return True, {'simulated': True, 'message': 'No Intugine URL configured; logged locally.'}
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers=headers,
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode('utf-8') or '{}'
            return True, json.loads(body)
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as exc:
        logger.warning("Intugine POST %s failed: %s", url, exc)
        return False, {'error': str(exc)}


def push_trip_start(elock_trip) -> tuple[bool, dict]:
    url = getattr(settings, 'INTUGINE_TRIP_START_URL', '')
    api_key = getattr(settings, 'INTUGINE_API_KEY', '')
    payload = {
        'trip_id': elock_trip.trip_number,
        'vehicle_number': elock_trip.vehicle_number,
        'from': elock_trip.from_location,
        'to': elock_trip.to_location,
        'elock_id': elock_trip.elock.elock_id,
        'status': 'STARTED',
    }
    return _post_json(url, payload, api_key)


def push_trip_end(elock_trip) -> tuple[bool, dict]:
    url = getattr(settings, 'INTUGINE_TRIP_END_URL', '')
    api_key = getattr(settings, 'INTUGINE_API_KEY', '')
    payload = {
        'trip_id': elock_trip.trip_number,
        'vehicle_number': elock_trip.vehicle_number,
        'elock_id': elock_trip.elock.elock_id,
        'status': 'ENDED',
    }
    return _post_json(url, payload, api_key)
