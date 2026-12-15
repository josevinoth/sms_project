import re
from django.urls import reverse
from sms_app.models import TripdetailInfo
from sms_app.sub_views.customer_enquiry_view import get_customer_context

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

        if not trip_number:
            return "Please provide the trip number to view the DMR report."

        trip = get_customer_trip(
            request,
            trip_number,
            is_admin=is_admin
        )

        if not trip:
            return "Trip not found or you don't have access to this trip."
        dmr_excel_url = reverse(
            "chatbot_download_dmr",
            kwargs={"trip_id": trip.id}
        )
        return (
            f"DMR Excel report found for {trip_number}.\n"
            f"Excel URL: {dmr_excel_url}"
        )
        print("NEW DMR HANDLER EXECUTED")
        print("EXCEL URL:", dmr_excel_url)
        print("PDF URL:", dmr_pdf_url)
        return (
            f"DMR report found for {trip_number}.\n"
            f"Excel URL: {dmr_excel_url}\n"
            f"PDF URL: {dmr_pdf_url}"
        )
    return (
        "Reports Service supports POD Reports, "
        "Customer Invoice Documents and Goods Movement / DMR Reports. "
        "Please specify which report you need."
    )
