import datetime
import html
import logging
from typing import Dict, List, Optional, Tuple

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db.models import Q
from django.utils import timezone

from sms_app.models import TripdetailInfo
from sms_app.sub_models.emailmaster_mod import Emailmaster

logger = logging.getLogger(__name__)


def get_halt_cutoff_datetime() -> datetime.datetime:
    """Return timezone-aware cutoff datetime from HALT_DIGEST_START_DATE."""
    raw = getattr(settings, "HALT_DIGEST_START_DATE", "2026-12-22 14:46:00")
    tz = timezone.get_current_timezone()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(str(raw).strip(), fmt)
            return timezone.make_aware(dt, tz)
        except ValueError:
            continue
    return timezone.now()


def _fmt_dt(dt: Optional[datetime.datetime]) -> str:
    if not dt:
        return "N/A"
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.strftime("%d-%m-%Y %H:%M")


def _fmt_hours(hours: float) -> str:
    total_mins = int(round(hours * 60))
    hrs, mins = divmod(total_mins, 60)
    return f"{hrs}h {mins:02d}m ({hours:.1f} hrs)"


def _parse_email_list(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    emails = []
    for part in str(raw).replace(";", ",").split(","):
        addr = part.strip()
        if addr and "@" in addr and addr not in emails:
            emails.append(addr)
    return emails


def get_email_master_recipients(customer_ids: Optional[List[int]] = None) -> Tuple[List[str], List[str]]:
    """
    Fetch deduplicated To and CC recipients from Emailmaster.
    Prefers Email_type='Halt Alert' if configured, otherwise uses all Emailmaster rows
    (filtered by customer_ids if provided).
    """
    qs = Emailmaster.objects.all()
    halt_qs = qs.filter(em_emailtype__email_type__iexact="Halt Alert")
    if halt_qs.exists():
        qs = halt_qs
    elif customer_ids:
        cust_qs = qs.filter(em_Customer_name_id__in=customer_ids)
        if cust_qs.exists():
            qs = cust_qs

    to_list: List[str] = []
    cc_list: List[str] = []
    for record in qs:
        for addr in _parse_email_list(record.em_to_names):
            if addr not in to_list:
                to_list.append(addr)
        for addr in _parse_email_list(record.em_cc_names):
            if addr not in cc_list and addr not in to_list:
                cc_list.append(addr)
    return to_list, cc_list


def _build_trip_row(
    trip: TripdetailInfo,
    reported_dt: datetime.datetime,
    dock_out_dt: Optional[datetime.datetime],
    started_dt: Optional[datetime.datetime],
    location_obj,
    now: datetime.datetime,
) -> Dict[str, str]:
    enquiry = trip.tr_enquirynumber
    cons = trip.tr_consignmentnumber
    trip_no = (
        (trip.tr_tripnumber or "").strip()
        or (cons.co_consignmentnumber if cons and cons.co_consignmentnumber else "")
        or (enquiry.en_enquirynumber if enquiry and enquiry.en_enquirynumber else "")
        or f"TRIP-{trip.id}"
    )
    customer = str(enquiry.en_customername) if enquiry and enquiry.en_customername else "N/A"
    vehicle_no = (trip.tr_vehiclenumber or "N/A").strip()
    driver_name = (trip.tr_drivername or "").strip()
    driver_phone = (trip.tr_drivernumber or "").strip()
    if driver_name and driver_phone:
        driver_info = f"{driver_name} ({driver_phone})"
    else:
        driver_info = driver_name or driver_phone or "N/A"

    location = str(location_obj) if location_obj else "N/A"
    elapsed_hours = (now - reported_dt).total_seconds() / 3600.0

    return {
        "trip_number": trip_no,
        "customer": customer,
        "customer_id": enquiry.en_customername_id if enquiry else None,
        "vehicle_number": vehicle_no,
        "driver_info": driver_info,
        "location": location,
        "reported_time": _fmt_dt(reported_dt),
        "dock_out_time": _fmt_dt(dock_out_dt),
        "vehicle_started_time": _fmt_dt(started_dt) if started_dt else "Not Departed",
        "elapsed_halt": _fmt_hours(elapsed_hours),
        "elapsed_hours_val": elapsed_hours,
    }


def get_halted_trips(
    now: Optional[datetime.datetime] = None,
    threshold_hours: Optional[float] = None,
) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    """
    Return (loading_halts, unloading_halts) for trips created on/after HALT_DIGEST_START_DATE.
    - Loading Halt: reported at loading (tr_departeddate_pickup) and not departed (tr_departeddate is None) >= threshold_hours.
    - Unloading Halt: reported at unloading (tr_reporteddate) and not departed (tr_reporteddate_pickup is None) >= threshold_hours.
    """
    now = now or timezone.now()
    if threshold_hours is None:
        threshold_hours = float(getattr(settings, "HALT_THRESHOLD_HOURS", 6.0))

    cutoff_threshold = now - datetime.timedelta(hours=threshold_hours)

    base_qs = (
        TripdetailInfo.objects.filter(
            tr_category_id=1,
        )
        .exclude(
            Q(tc_financestatus_id__in=[3, 10, 11]) | Q(tc_cancellation_check=True)
        )
        .select_related(
            "tr_enquirynumber",
            "tr_enquirynumber__en_customername",
            "tr_consignmentnumber",
            "tr_departedlocation",
            "tr_reportedlocation",
        )
    )

    loading_qs = base_qs.filter(
        tr_departeddate_pickup__isnull=False,
        tr_departeddate__isnull=True,
        tr_departeddate_pickup__lte=cutoff_threshold,
    ).order_by("tr_departeddate_pickup")

    unloading_qs = base_qs.filter(
        tr_reporteddate__isnull=False,
        tr_reporteddate_pickup__isnull=True,
        tr_reporteddate__lte=cutoff_threshold,
    ).order_by("tr_reporteddate")

    loading_halts = [
        _build_trip_row(
            trip=t,
            reported_dt=t.tr_departeddate_pickup,
            dock_out_dt=t.tr_dock_out_time,
            started_dt=t.tr_departeddate,
            location_obj=t.tr_departedlocation,
            now=now,
        )
        for t in loading_qs
    ]

    unloading_halts = [
        _build_trip_row(
            trip=t,
            reported_dt=t.tr_reporteddate,
            dock_out_dt=t.tr_unloading_time,
            started_dt=t.tr_reporteddate_pickup,
            location_obj=t.tr_reportedlocation,
            now=now,
        )
        for t in unloading_qs
    ]

    return loading_halts, unloading_halts


def _render_section(title: str, rows: List[Dict[str, str]]) -> str:
    if not rows:
        return f"""
        <h3 style="color:#1e293b;margin-top:20px;">{html.escape(title)} (0)</h3>
        <p style="color:#64748b;font-size:13px;">No vehicles currently halted beyond threshold.</p>
        """

    trs = []
    for r in rows:
        trs.append(
            "<tr>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(r['trip_number'])}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(r['customer'])}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(r['vehicle_number'])}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(r['driver_info'])}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(r['location'])}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(r['reported_time'])}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;'>{html.escape(r['vehicle_started_time'])}</td>"
            f"<td style='padding:8px;border:1px solid #cbd5e1;color:#b91c1c;font-weight:bold;'>{html.escape(r['elapsed_halt'])}</td>"
            "</tr>"
        )

    return f"""
    <h3 style="color:#1e293b;margin-top:20px;">{html.escape(title)} ({len(rows)})</h3>
    <table style="border-collapse:collapse;width:100%;font-size:13px;font-family:Arial,sans-serif;">
        <thead>
            <tr style="background-color:#1e293b;color:#ffffff;text-align:left;">
                <th style="padding:8px;border:1px solid #cbd5e1;">Trip Number</th>
                <th style="padding:8px;border:1px solid #cbd5e1;">Customer</th>
                <th style="padding:8px;border:1px solid #cbd5e1;">Vehicle Number</th>
                <th style="padding:8px;border:1px solid #cbd5e1;">Driver Name / Phone</th>
                <th style="padding:8px;border:1px solid #cbd5e1;">Location</th>
                <th style="padding:8px;border:1px solid #cbd5e1;">Reported Time</th>
                <th style="padding:8px;border:1px solid #cbd5e1;">Vehicle Started Time</th>
                <th style="padding:8px;border:1px solid #cbd5e1;">Elapsed Halt Hours</th>
            </tr>
        </thead>
        <tbody>
            {''.join(trs)}
        </tbody>
    </table>
    """


def build_halt_digest_html(
    loading_halts: List[Dict[str, str]],
    unloading_halts: List[Dict[str, str]],
    now: datetime.datetime,
    threshold_hours: float,
) -> str:
    local_now = timezone.localtime(now) if timezone.is_aware(now) else now
    generated_str = local_now.strftime("%d-%m-%Y %H:%M %Z")
    return f"""
    <html>
    <body style="font-family:Arial,sans-serif;color:#0f172a;">
        <h2 style="color:#0f172a;margin-bottom:4px;">Vehicle Halt Digest Report (&ge; {threshold_hours:g} Hours)</h2>
        <p style="color:#475569;font-size:13px;margin-top:0;">Generated at: {html.escape(generated_str)}</p>
        {_render_section("Loading Point Halts", loading_halts)}
        {_render_section("Unloading Point Halts", unloading_halts)}
        <p style="color:#64748b;font-size:12px;margin-top:24px;">
            This is an automated twice-daily digest (9:00 AM &amp; 6:00 PM) from BVM Management System.
        </p>
    </body>
    </html>
    """


def send_halt_digest_email(
    dry_run: bool = False,
    threshold_hours: Optional[float] = None,
) -> Dict[str, object]:
    now = timezone.now()
    if threshold_hours is None:
        threshold_hours = float(getattr(settings, "HALT_THRESHOLD_HOURS", 6.0))

    loading_halts, unloading_halts = get_halted_trips(now=now, threshold_hours=threshold_hours)
    customer_ids = list(
        {r["customer_id"] for r in (loading_halts + unloading_halts) if r.get("customer_id")}
    )
    to_list, cc_list = get_email_master_recipients(customer_ids=customer_ids or None)

    total_halts = len(loading_halts) + len(unloading_halts)
    subject = (
        f"BVM Halt Digest ({timezone.localtime(now).strftime('%d-%m-%Y %I:%M %p')}) - "
        f"{len(loading_halts)} Loading, {len(unloading_halts)} Unloading"
    )
    html_body = build_halt_digest_html(loading_halts, unloading_halts, now, threshold_hours)

    result = {
        "loading_count": len(loading_halts),
        "unloading_count": len(unloading_halts),
        "total_halts": total_halts,
        "to": to_list,
        "cc": cc_list,
        "subject": subject,
        "sent": False,
    }

    if dry_run:
        return result

    if not to_list:
        logger.warning("Halt digest skipped: no recipients found in Emailmaster.")
        return result

    from_email = getattr(settings, "ITADMIN_EMAIL_HOST_USER", None) or "itadmin@thebvmgroup.com"
    connection = get_connection(
        host=getattr(settings, "ITADMIN_EMAIL_HOST", "smtp.office365.com"),
        port=getattr(settings, "ITADMIN_EMAIL_PORT", 587),
        username=from_email,
        password=getattr(settings, "ITADMIN_EMAIL_HOST_PASSWORD", ""),
        use_tls=getattr(settings, "ITADMIN_EMAIL_USE_TLS", True),
    )
    msg = EmailMessage(
        subject=subject,
        body=html_body,
        from_email=from_email,
        to=to_list,
        cc=cc_list,
        connection=connection,
    )
    msg.content_subtype = "html"
    msg.send(fail_silently=False)
    result["sent"] = True
    return result
