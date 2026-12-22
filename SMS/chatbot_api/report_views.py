from io import BytesIO
import io

from django.http import HttpResponse, Http404
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404

from sms_app.models import (
    TripdetailInfo,
    Trip_closure_files_Info,
    TransInvoiceInfo,
    CustomerInfo,
    CustomerdepartmentInfo,
)

from sms_app.sub_views.customer_enquiry_view import get_customer_context

from sms_app.sub_views.dmr_report_view import (
    BASE_DMR_Q,
    DMR_EFFECTIVE_DATE_EXPR,
    apply_dmr_date_filter,
    build_dmr_excel_workbook,
)

from .views import get_user_admin_permission

def _get_chatbot_report_trip(request, trip_id):
    """
    Fetch a trip only if the logged-in user has permission
    to access it.
    """
    is_admin = get_user_admin_permission(request.user)

    if is_admin:
        return get_object_or_404(
            TripdetailInfo,
            id=trip_id
        )

    customer, department, is_lp, agent_name = get_customer_context(request)

    if not customer:
        raise Http404("Customer access not found.")

    return get_object_or_404(
        TripdetailInfo,
        id=trip_id,
        tr_enquirynumber__en_customername=customer
    )


@login_required
def chatbot_download_pod(request, trip_id):
    """Generate and download the trip POD as PDF."""

    from sms_app.sub_views.tripdetail_add_view import generate_combined_pod_pdf

    trip = _get_chatbot_report_trip(request, trip_id)

    # First try generating a combined PDF from uploaded POD attachments.
    pdf_buf = generate_combined_pod_pdf(trip.tr_tripnumber)

    filename = str(trip.tr_tripnumber)

    if trip.tr_consignmentnumber:
        filename = str(
            trip.tr_consignmentnumber.co_consignmentnumber
        )

    filename = filename.replace(" ", "_").replace("/", "_")

    if pdf_buf:
        response = HttpResponse(
            pdf_buf.read(),
            content_type="application/pdf"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{filename}.pdf"'
        )
        return response

    # Fallback: check closure POD, then trip POD attachment.
    closure = Trip_closure_files_Info.objects.filter(
        tcf_tripnumber=trip.tr_tripnumber
    ).first()

    pod_file = None

    if closure and closure.tcf_pod:
        pod_file = closure.tcf_pod

    if not pod_file and trip.tc_pod_attachment:
        pod_file = trip.tc_pod_attachment

    if not pod_file:
        raise Http404("POD document not found.")

    # Chatbot POD endpoint supports PDF only.
    if not str(pod_file.name).lower().endswith(".pdf"):
        raise Http404("No PDF POD document is available.")

    try:
        pod_file.open("rb")
        pdf_content = pod_file.read()
    except Exception:
        raise Http404("Unable to read the POD document.")
    finally:
        try:
            pod_file.close()
        except Exception:
            pass

    response = HttpResponse(
        pdf_content,
        content_type="application/pdf"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{filename}.pdf"'
    )
    return response

@login_required
def chatbot_download_dmr(request, trip_id):
    """Generate and download a single-trip DMR Excel report."""

    from sms_app.sub_views.dmr_report_view import build_dmr_excel_workbook

    trip = _get_chatbot_report_trip(request, trip_id)

    enquiry = trip.tr_enquirynumber

    customer_obj = enquiry.en_customername
    department = enquiry.en_customerdepartment

    dept_id = department.id if department else None
    dept_name = (
        department.ct_customerdepartment
        if department else "Transport"
    )
    wb, template_key = build_dmr_excel_workbook(
        customer_obj=customer_obj,
        dept_id=dept_id,
        dept_name=dept_name,
        from_loc=trip.tr_departedlocation_id,
        to_loc=trip.tr_reportedlocation_id,
        trips=[trip]
    )

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    filename = str(trip.tr_tripnumber).replace("/", "_").replace(" ", "_")

    response = HttpResponse(
        output.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )
    response["Content-Disposition"] = (
        f'attachment; filename="DMR_{filename}.xlsx"'
    )

    return response

@login_required
def chatbot_download_dmr_by_date(request):

    from datetime import datetime
    from sms_app.models import CustomerdepartmentInfo
    from sms_app.sub_views.customer_enquiry_view import get_customer_context
    from sms_app.sub_views.dmr_report_view import (
        BASE_DMR_Q,
        DMR_EFFECTIVE_DATE_EXPR,
        apply_dmr_date_filter,
        build_dmr_excel_workbook,
    )

    # Get date range
    from_date = request.GET.get("from_date", "").strip()
    to_date = request.GET.get("to_date", "").strip()

    if not from_date or not to_date:
        return HttpResponse(
            "Please provide both from_date and to_date.",
            status=400
        )

    try:
        start_date = datetime.strptime(from_date, "%Y-%m-%d").date()
        end_date = datetime.strptime(to_date, "%Y-%m-%d").date()
    except ValueError:
        return HttpResponse(
            "Invalid date format. Use YYYY-MM-DD.",
            status=400
        )

    if start_date > end_date:
        return HttpResponse(
            "From date cannot be later than To date.",
            status=400
        )

    # Identify customer
    is_admin = get_user_admin_permission(request.user)

    if is_admin:
        customer_id = request.GET.get("customer_id")

        if not customer_id:
            return HttpResponse(
                "Customer selection is required for admin.",
                status=400
            )

        customer_obj = CustomerInfo.objects.filter(
            id=customer_id
        ).first()

    else:
        customer_obj, department, is_lp, agent_name = (
            get_customer_context(request)
        )

    if not customer_obj:
        return HttpResponse(
            "Customer not found or you don't have access.",
            status=403
        )

    # Optional department filter
    dept_id = None
    dept_name = "Transport"

    if not is_admin:
        dept_id = department.id if department else None
    else:
        dept_id = request.GET.get("dept_id") or None

    if dept_id:
        dept_obj = CustomerdepartmentInfo.objects.filter(
            id=dept_id
        ).first()

        if not dept_obj:
            return HttpResponse(
                "Invalid customer department.",
                status=400
            )

        dept_id = dept_obj.id
        dept_name = dept_obj.ct_customerdepartment
    # Build the same base queryset as website DMR
    trips = TripdetailInfo.objects.filter(
        BASE_DMR_Q,
        tr_enquirynumber__en_customername_id=customer_obj.id
    ).select_related(
        "tr_enquirynumber",
        "tr_enquirynumber__en_customername",
        "tr_enquirynumber__en_customerdepartment",
        "tr_enquirynumber__en_fromlocaion",
        "tr_enquirynumber__en_tolocation",
        "tr_consignmentnumber",
        "tr_departedlocation",
        "tr_reportedlocation",
        "tc_financestatus"
    ).order_by(
        DMR_EFFECTIVE_DATE_EXPR.asc(nulls_last=True)
    )

    if dept_id:
        trips = trips.filter(
            tr_enquirynumber__en_customerdepartment_id=dept_id
        )

    # Apply existing DMR effective-date logic
    trips = apply_dmr_date_filter(
        trips,
        from_date_str=from_date,
        to_date_str=to_date
    )

    # No pagination: fetch every matching record
    trips = list(trips)

    if not trips:
        return HttpResponse(
            "No DMR records found for the selected customer and date range.",
            status=404
        )

    # Generate Excel using the existing workbook builder
    wb, template_key = build_dmr_excel_workbook(
        customer_obj=customer_obj,
        dept_id=dept_id,
        dept_name=dept_name,
        from_loc=None,
        to_loc=None,
        trips=trips
    )

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    filename = (
        f"DMR_{customer_obj.cu_nameshort or customer_obj.cu_name}_"
        f"{from_date}_to_{to_date}.xlsx"
    ).replace("/", "_").replace(" ", "_")

    response = HttpResponse(
        output.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )

    response["Content-Disposition"] = (
        f'attachment; filename="{filename}"'
    )

    return response

def _get_chatbot_invoice_for_trip(request, trip_num):
    """
    Get master invoices linked to a trip through WOH records.
    Admin and customer access are validated.
    """

    trip_num = str(trip_num).strip()

    trip = TripdetailInfo.objects.filter(
        tr_tripnumber__iexact=trip_num
    ).select_related("tr_enquirynumber").first()

    if not trip:
        return []

    # Validate access using the same permission logic.
    is_admin = get_user_admin_permission(request.user)

    if not is_admin:
        customer, department, is_lp, agent_name = (
            get_customer_context(request)
        )

        if not customer:
            return []

        if trip.tr_enquirynumber.en_customername != customer:
            return []

    customer_id = trip.tr_enquirynumber.en_customername_id

    if not customer_id:
        return []

    invoice_numbers = list(
        TransInvoiceInfo.objects.filter(
            ti_trip_id=trip.id,
            ti_customer_id=customer_id,
            is_woh=True
        )
        .exclude(ti_inv_no__isnull=True)
        .exclude(ti_inv_no="")
        .values_list("ti_inv_no", flat=True)
        .distinct()
    )

    if not invoice_numbers:
        return []

    invoices = TransInvoiceInfo.objects.filter(
        ti_inv_no__in=invoice_numbers,
        ti_customer_id=customer_id,
        is_woh=False
    ).select_related(
        "ti_customer"
    ).order_by(
        "-ti_inv_date", "-id"
    )

    return list(invoices)



def _chatbot_build_combined_invoice_pdf(inv_no_list):
    import io
    from pypdf import PdfWriter, PdfReader

    from sms_app.sub_views.trans_invoice_view import (
        _render_ann1_pdf_bytes,
        _render_cnote_pdf_bytes,
    )

    combined_writer = PdfWriter()
    total_pages = 0

    def add_pdf_bytes(pdf_bytes):
        nonlocal total_pages

        if not pdf_bytes:
            return

        reader = PdfReader(io.BytesIO(pdf_bytes))

        for page in reader.pages:
            combined_writer.add_page(page)
            total_pages += 1

    def add_file_pages(file_field, label):
        nonlocal total_pages

        if not file_field or not file_field.name:
            return

        try:
            if not file_field.storage.exists(file_field.name):
                print(f"{label}: File missing, skipping:", file_field.name)
                return

            with file_field.open("rb") as pdf_file:
                reader = PdfReader(pdf_file)

                for page in reader.pages:
                    combined_writer.add_page(page)
                    total_pages += 1

        except Exception as e:
            print(f"{label} read error:", e)

    for inv_no in inv_no_list:

        master_inv = TransInvoiceInfo.objects.filter(
            ti_inv_no=inv_no,
            is_woh=False
        ).first()

        if not master_inv:
            continue

        # Add original invoice PDF only if the file exists.
        add_file_pages(
            master_inv.ti_invoice_pdf,
            "Invoice PDF"
        )

        # Generate Annexure 1.
        try:
            ann1_bytes = _render_ann1_pdf_bytes(inv_no)
            add_pdf_bytes(ann1_bytes)

        except Exception as e:
            print("Annexure 1 error:", e)

        # Generate Annexure 2.
        try:
            ann2_bytes = _render_cnote_pdf_bytes(master_inv)
            add_pdf_bytes(ann2_bytes)

        except Exception as e:
            print("Annexure 2 error:", e)

        # Add existing merged PDF only if its file exists.
        add_file_pages(
            master_inv.ti_merged_pdf,
            "Merged PDF"
        )

    if total_pages == 0:
        return None

    output = io.BytesIO()
    combined_writer.write(output)
    output.seek(0)

    return output.getvalue()


@login_required
def chatbot_download_invoice_pdf(request, trip_num):

    invoices = _get_chatbot_invoice_for_trip(
        request,
        trip_num
    )

    if not invoices:
        raise Http404("Customer invoice not found.")

    invoice_numbers = list(
        dict.fromkeys(inv.ti_inv_no for inv in invoices)
    )

    pdf_content = _chatbot_build_combined_invoice_pdf(
        invoice_numbers
    )

    if not pdf_content:
        raise Http404("Invoice PDF documents are not available.")

    filename = str(trip_num).replace("/", "_").replace(" ", "_")

    response = HttpResponse(
        pdf_content,
        content_type="application/pdf"
    )

    response["Content-Disposition"] = (
        f'attachment; filename="Customer_Invoice_{filename}.pdf"'
    )

    return response


@login_required
def chatbot_download_invoice_excel(request, trip_num):

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    invoices = _get_chatbot_invoice_for_trip(
        request,
        trip_num
    )

    if not invoices:
        raise Http404("Customer invoice not found.")

    wb = Workbook()
    ws = wb.active
    ws.title = "Customer Invoice"

    headers = [
        "S.No",
        "Invoice Number",
        "Invoice Date",
        "Customer",
        "Department",
        "Branch",
        "GSTIN",
        "State",
        "Pincode",
        "Transportation Charges",
        "Toll Charges",
        "Parking Charges",
        "Loading Charges",
        "Unloading Charges",
        "Halting Charges",
        "Docket Charges",
        "Weighment Charges",
        "Handling Charges",
        "Cancellation Charges",
        "Total Amount",
    ]

    ws.append(headers)

    header_fill = PatternFill(
        start_color="FFFF00",
        end_color="FFFF00",
        fill_type="solid"
    )

    border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin")
    )

    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True
        )
        cell.border = border

    charge_fields = [
        "ti_transportation_charges",
        "ti_toll_charges",
        "ti_parking_charges",
        "ti_loading_charges",
        "ti_unloading_charges",
        "ti_halting_charges",
        "ti_docket_charges",
        "ti_weighment_charges",
        "ti_handling_charges",
        "ti_cancellation_charges",
    ]

    for index, inv in enumerate(invoices, start=1):

        customer = inv.ti_customer
        department = inv.ti_department
        branch = inv.ti_branch

        row = [
            index,
            inv.ti_inv_no or "",
            inv.ti_inv_date,
            getattr(customer, "cu_name", str(customer or "")),
            str(department or ""),
            str(branch or ""),
            inv.ti_gst_in or "",
            inv.ti_state or "",
            inv.ti_pincode or "",
        ]

        for field in charge_fields:
            row.append(getattr(inv, field, 0) or 0)

        row.append(inv.ti_total or 0)

        ws.append(row)

    # Format data cells
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(
                horizontal="center",
                vertical="center"
            )

    # Auto column widths
    for column in ws.columns:
        max_length = max(
            (len(str(cell.value)) for cell in column if cell.value is not None),
            default=10
        )
        ws.column_dimensions[column[0].column_letter].width = min(
            max(max_length + 3, 12),
            35
        )

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    filename = str(trip_num).replace("/", "_").replace(" ", "_")

    response = HttpResponse(
        output.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )

    response["Content-Disposition"] = (
        f'attachment; filename="Customer_Invoice_{filename}.xlsx"'
    )

    return response
