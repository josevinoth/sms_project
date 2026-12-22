"""Read-only TMS (Consignment & Trip) tools for the Ollama tool-calling agent."""

from datetime import datetime
from typing import Any, Dict, Optional

from django.db.models import Q


def _parse_date(date_str: Optional[str]):
    if not date_str:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(date_str.strip(), fmt).date()
        except ValueError:
            continue
    return None


def count_consignments(
    user,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    vehicle_type: Optional[str] = None,
    consignor: Optional[str] = None,
) -> Dict[str, Any]:
    """Count consignment records in ConsignmentdetailInfo with optional filters."""
    if not getattr(user, "is_staff", False):
        return {"error": "Permission denied: staff access required."}

    from sms_app.models import ConsignmentdetailInfo

    qs = ConsignmentdetailInfo.objects.all()
    sd = _parse_date(start_date)
    ed = _parse_date(end_date)
    if sd:
        qs = qs.filter(co_consignmentdate__gte=sd)
    if ed:
        qs = qs.filter(co_consignmentdate__lte=ed)
    if vehicle_type:
        qs = qs.filter(
            Q(co_vehicletype__icontains=vehicle_type)
            | Q(co_vehicle_type__icontains=vehicle_type)
        ) if hasattr(ConsignmentdetailInfo, "co_vehicletype") or hasattr(ConsignmentdetailInfo, "co_vehicle_type") else qs
    if consignor:
        if hasattr(ConsignmentdetailInfo, "co_consignor"):
            qs = qs.filter(co_consignor__icontains=consignor)

    return {
        "count": qs.count(),
        "start_date": start_date,
        "end_date": end_date,
        "vehicle_type": vehicle_type,
        "consignor": consignor,
    }


def list_consignments(
    user,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 10,
) -> Dict[str, Any]:
    """List recent consignment numbers and dates."""
    if not getattr(user, "is_staff", False):
        return {"error": "Permission denied: staff access required."}

    from sms_app.models import ConsignmentdetailInfo

    limit = max(1, min(int(limit or 10), 50))
    qs = ConsignmentdetailInfo.objects.all().order_by("-co_consignmentdate")
    sd = _parse_date(start_date)
    ed = _parse_date(end_date)
    if sd:
        qs = qs.filter(co_consignmentdate__gte=sd)
    if ed:
        qs = qs.filter(co_consignmentdate__lte=ed)

    rows = list(qs.values("co_consignmentno", "co_consignmentdate")[:limit])
    for r in rows:
        if r.get("co_consignmentdate"):
            r["co_consignmentdate"] = str(r["co_consignmentdate"])
    return {"results": rows, "returned": len(rows)}


def get_pending_pods(user, limit: int = 15) -> Dict[str, Any]:
    """Return trips with missing/pending POD."""
    if not getattr(user, "is_staff", False):
        return {"error": "Permission denied: staff access required."}

    from sms_app.models import TripdetailInfo

    limit = max(1, min(int(limit or 15), 50))
    qs = TripdetailInfo.objects.filter(
        Q(tr_pod__isnull=True) | Q(tr_pod="")
    ).order_by("-id")
    total = qs.count()
    rows = list(qs.values("id", "tr_tripno")[:limit]) if hasattr(TripdetailInfo, "tr_tripno") else list(qs.values("id")[:limit])
    return {"total_pending_pods": total, "sample": rows}
