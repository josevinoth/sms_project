
import re

from django.urls import reverse
from sms_app.models import TripdetailInfo
from sms_app.sub_views.customer_enquiry_view import get_customer_context
from urllib.parse import urlencode
from sms_app.models import CustomerInfo
from sms_app.sub_views.dmr_report_view import (
    BASE_DMR_Q,
    apply_dmr_date_filter,
)
from sms_app.models import TransInvoiceInfo
from datetime import datetime
from sms_app.sub_views.tripdetail_add_view import generate_combined_pod_pdf

def is_report_query(message):
    message = message.lower()

    # Let POD pending/missing queries reach the database chatbot
    pod_pending_terms = [
        "pending",
        "missing",
        "without",
        "not uploaded",
        "not available",
        "no pod",
        "not recorded",
    ]

    if (
        ("pod" in message or "proof of delivery" in message)
        and any(term in message for term in pod_pending_terms)
    ):
        return False

    report_keywords = [
        "report",
        "pod",
        "proof of delivery",
        "customer invoice",
        "invoice document",
        "invoice pdf",
        "invoice excel",
        "download invoice",
        "goods movement",
        "dmr",
    ]

    if any(keyword in message for keyword in report_keywords):
        return True

    # Invoice request containing a trip number
    trip_match = re.search(
        r"\b[A-Z0-9]+(?:[-_][A-Z0-9]+)+\b",
        message,
        re.IGNORECASE
    )

    return "invoice" in message and bool(trip_match)

def get_customer_trip(request, trip_number, is_admin=False):

    print("TRIP SEARCH:", trip_number)
    print("IS ADMIN:", is_admin)

    if is_admin:
        trip = TripdetailInfo.objects.filter(
            tr_tripnumber__iexact=trip_number
        ).first()

        print("ADMIN TRIP RESULT:", trip)
        print("ADMIN TRIP ID:", trip.id if trip else None)

        return trip

    customer, department, is_lp, agent_name = get_customer_context(request)

    if not customer:
        return None

    return TripdetailInfo.objects.filter(
        tr_tripnumber__iexact=trip_number,
        tr_enquirynumber__en_customername=customer
    ).first()

def handle_report_query(message, request, is_admin=False):
    print("REPORT HANDLER ADMIN:", is_admin)
    original_message = message.strip()
    message = original_message.lower()

    # Extract trip number
    trip_match = re.search(
        r"\b[A-Z0-9]+(?:[-_][A-Z0-9]+)+\b",
        original_message,
        re.IGNORECASE
    )

    trip_number = trip_match.group(0) if trip_match else None

    # POD Report
    if "pod" in message or "proof of delivery" in message:

        if not trip_number:
            return "Please provide the trip number to view the POD."

        trip = get_customer_trip(
            request,
            trip_number,
            is_admin=is_admin
        )

        if not trip:
            return "Trip not found or you don't have access to this trip."

        # Check whether POD documents are available
        pdf_buf = generate_combined_pod_pdf(trip.tr_tripnumber)

        if not pdf_buf:
            return (
                f"POD document is not available for "
                f"trip {trip.tr_tripnumber}. "
                "Please upload the POD document first."
            )

        pdf_buf.close()

        pod_url = reverse(
            "chatbot_download_pod",
            kwargs={"trip_id": trip.id}
        ) + "?download=1"
        return (
            f"POD report found for {trip_number}.\n"
            f"URL: {pod_url}"
        )


    # Customer Invoice Documents
    # Customer Invoice Documents
    if (
            any(term in message for term in [
                "customer invoice",
                "invoice document",
                "invoice pdf",
                "invoice excel",
                "download invoice",
            ])
            or ("invoice" in message and trip_number)
    ):

        if not trip_number:
            return "Please provide the trip number for the invoice documents."

        trip = get_customer_trip(
            request,
            trip_number,
            is_admin=is_admin
        )

        if not trip:
            return "Trip not found or you don't have access to this trip."

        customer_id = (
            trip.tr_enquirynumber.en_customername_id
            if trip.tr_enquirynumber else None
        )

        invoice_numbers = TransInvoiceInfo.objects.filter(
            ti_trip_id=trip.id,
            ti_customer_id=customer_id,
            is_woh=True
        ).exclude(
            ti_inv_no__isnull=True
        ).exclude(
            ti_inv_no=""
        ).values_list(
            "ti_inv_no", flat=True
        ).distinct()

        has_invoice = TransInvoiceInfo.objects.filter(
            ti_inv_no__in=invoice_numbers,
            ti_customer_id=customer_id,
            is_woh=False
        ).exists()

        if not has_invoice:
            return f"No customer invoice found for {trip.tr_tripnumber}."
        invoice_pdf_url = reverse(
            "chatbot_download_invoice_pdf",
            kwargs={"trip_num": trip.tr_tripnumber}
        )

        invoice_excel_url = reverse(
            "chatbot_download_invoice_excel",
            kwargs={"trip_num": trip.tr_tripnumber}
        )
        print("CUSTOMER INVOICE HANDLER EXECUTED")
        print("TRIP:", trip.tr_tripnumber)
        print("PDF URL:", invoice_pdf_url)
        print("EXCEL URL:", invoice_excel_url)

        return (
            f"Customer Invoice found for {trip_number}.\n"
            f"PDF URL: {invoice_pdf_url}\n"
            f"Excel URL: {invoice_excel_url}"
        )



    # Goods Movement / DMR Report

    if "goods movement" in message or "dmr" in message:

        # Single-trip DMR report
        if trip_number:

            trip = get_customer_trip(
                request,
                trip_number,
                is_admin=is_admin
            )

            if not trip:
                return (
                    "Trip not found or you don't have "
                    "access to this trip."
                )

            dmr_url = reverse(
                "chatbot_download_dmr",
                kwargs={"trip_id": trip.id}
            )

            return (
                f"DMR report found for {trip_number}.\n"
                f"Excel URL: {dmr_url}"
            )

        # Check for date-range DMR first
        # Extract dates in YYYY-MM-DD format first
        dates = re.findall(
            r"\b\d{4}-\d{2}-\d{2}\b",
            original_message
        )

        # Also support natural dates like 1st December 2026
        if len(dates) < 2:
            natural_dates = re.findall(
                r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
                r"(January|February|March|April|May|June|"
                r"July|August|September|October|November|December)"
                r"\s+(\d{4})\b",
                original_message,
                re.IGNORECASE
            )

            dates = [
                datetime.strptime(
                    f"{day} {month} {year}",
                    "%d %B %Y"
                ).strftime("%Y-%m-%d")
                for day, month, year in natural_dates
            ]

        if len(dates) >= 2:

            from_date = dates[0]
            to_date = dates[1]

            # Validate dates
            try:
                start_date = datetime.strptime(
                    from_date, "%Y-%m-%d"
                ).date()

                end_date = datetime.strptime(
                    to_date, "%Y-%m-%d"
                ).date()

            except ValueError:
                return "Invalid date format. Please use YYYY-MM-DD."

            if start_date > end_date:
                return "From date cannot be later than To date."

            params = {
                "from_date": from_date,
                "to_date": to_date,
            }

            # Identify customer
            if is_admin:

                customer_match = re.search(
                    r"\bfor\s+(.+?)\s+from\s+",
                    original_message,
                    re.IGNORECASE
                )
                if not customer_match:
                    return (
                        "Please specify the customer name. "
                        "Example: Show DMR for ABC Customer "
                        "from 2026-12-01 to 2026-12-10."
                    )

                customer_name = customer_match.group(1).strip()

                customers = CustomerInfo.objects.filter(
                    cu_name__iexact=customer_name
                )

                if not customers.exists():
                    return f"Customer '{customer_name}' not found."

                if customers.count() > 1:
                    return "Multiple customers found. Please specify the exact customer name."

                customer_obj = customers.first()
                dept_id = None

                params["customer_id"] = customer_obj.id

            else:
                customer_obj, department, is_lp, agent_name = (
                    get_customer_context(request)
                )

                if not customer_obj:
                    return "Customer account not found."

                dept_id = department.id if department else None

            # Check whether DMR records exist
            trips = TripdetailInfo.objects.filter(
                BASE_DMR_Q,
                tr_enquirynumber__en_customername_id=customer_obj.id
            )

            if dept_id:
                trips = trips.filter(
                    tr_enquirynumber__en_customerdepartment_id=dept_id
                )

            trips = apply_dmr_date_filter(
                trips,
                from_date_str=from_date,
                to_date_str=to_date
            )

            if not trips.exists():
                return (
                    f"No DMR records found for {customer_obj.cu_name} "
                    f"between {from_date} and {to_date}. "
                    "Please try another date range."
                )

            # Records exist - create download URL
            dmr_url = (
                reverse("chatbot_download_dmr_by_date")
                + "?"
                + urlencode(params)
            )

            return (
                f"DMR Excel report for {customer_obj.cu_name} "
                f"from {from_date} to {to_date} is ready.\n"
                f"Excel URL: {dmr_url}"
            )
