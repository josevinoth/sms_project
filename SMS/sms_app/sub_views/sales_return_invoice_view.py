from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Value
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..sub_forms.sales_return_invoice_form import SalesReturnInvoiceForm
from ..sub_models.sales_return_invoice_mod import (
    SalesReturnInvoiceInfo,
    SalesReturnInvoiceItem,
)
from ..sub_models.trans_invoice_mod import TransInvoiceInfo

CHARGE_KEYS = (
    "transportation_charges",
    "toll_charges",
    "parking_charges",
    "loading_charges",
    "unloading_charges",
    "halting_charges",
    "weighment_charges",
    "handling_charges",
    "cancellation_charges",
)


def _safe_float(val):
    try:
        return float(val) if val not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def _apply_customer_metadata(invoice):
    """Populate customer-derived branch, state, GSTIN, pincode, and short name."""
    cust = invoice.sri_customer
    if not cust:
        return
    invoice.sri_gst_in = getattr(cust, "cu_gst", "") or invoice.sri_gst_in
    invoice.sri_pincode = getattr(cust, "cu_pincode", "") or invoice.sri_pincode
    invoice.sri_customer_short_name = (
        getattr(cust, "cu_nameshort", "") or invoice.sri_customer_short_name
    )
    customer_name = str(cust).upper()
    if "MAA" in customer_name:
        invoice.sri_branch = "Chennai"
        invoice.sri_state = "Tamil Nadu"
    elif "BLR" in customer_name:
        invoice.sri_branch = "Bangalore"
        invoice.sri_state = "Karnataka"
    else:
        invoice.sri_branch = invoice.sri_branch or ""
        invoice.sri_state = invoice.sri_state or ""


def _get_actual_trip_items(customer, inv_no):
    """Return actual trip rows from TransInvoiceInfo for the selected customer & invoice no."""
    if not customer or not inv_no:
        return TransInvoiceInfo.objects.none()
    return (
        TransInvoiceInfo.objects.filter(ti_customer=customer, ti_inv_no=inv_no)
        .exclude(ti_trip_id__isnull=True)
        .select_related("ti_trip", "ti_trip__tr_enquirynumber", "ti_consignment")
        .annotate(
            trip_total=(
                Coalesce(F("ti_transportation_charges"), Value(0.0))
                + Coalesce(F("ti_toll_charges"), Value(0.0))
                + Coalesce(F("ti_parking_charges"), Value(0.0))
                + Coalesce(F("ti_loading_charges"), Value(0.0))
                + Coalesce(F("ti_unloading_charges"), Value(0.0))
                + Coalesce(F("ti_halting_charges"), Value(0.0))
                + Coalesce(F("ti_weighment_charges"), Value(0.0))
                + Coalesce(F("ti_handling_charges"), Value(0.0))
                + Coalesce(F("ti_cancellation_charges"), Value(0.0))
            )
        )
        .order_by("-id")
    )


def _extract_manual_rows(post_data):
    """Parse manual-edited charge rows from POST data and compute column sums."""
    source_ids = post_data.getlist("manual_source_id[]")
    trip_ids = post_data.getlist("manual_trip_id[]")
    charge_lists = {key: post_data.getlist(f"manual_{key}[]") for key in CHARGE_KEYS}

    row_count = max(
        [len(source_ids), len(trip_ids)] + [len(v) for v in charge_lists.values()]
    )

    rows = []
    totals = {key: 0.0 for key in CHARGE_KEYS}

    for idx in range(row_count):
        row_charges = {}
        row_total = 0.0
        for key in CHARGE_KEYS:
            vals = charge_lists[key]
            val = _safe_float(vals[idx]) if idx < len(vals) else 0.0
            row_charges[key] = val
            totals[key] += val
            row_total += val

        src_id = source_ids[idx] if idx < len(source_ids) and source_ids[idx] else None
        trp_id = trip_ids[idx] if idx < len(trip_ids) and trip_ids[idx] else None
        rows.append(
            {
                "source_item_id": int(src_id) if src_id and str(src_id).isdigit() else None,
                "trip_id": int(trp_id) if trp_id and str(trp_id).isdigit() else None,
                "charges": row_charges,
                "total": row_total,
            }
        )

    grand_total = sum(totals.values())
    return rows, totals, grand_total


def _render_sales_return_form(request, instance=None):
    first_name = request.session.get("first_name")
    is_edit = instance is not None

    if request.method == "POST":
        form = SalesReturnInvoiceForm(request.POST, instance=instance)
        if form.is_valid():
            invoice = form.save(commit=False)
            if invoice.sri_ref_invoice:
                invoice.sri_ref_inv_no = invoice.sri_ref_invoice.ti_inv_no
            else:
                invoice.sri_ref_inv_no = ""

            _apply_customer_metadata(invoice)

            manual_rows, col_totals, grand_total = _extract_manual_rows(request.POST)
            for key in CHARGE_KEYS:
                setattr(invoice, f"sri_{key}", col_totals[key])
            invoice.sri_total = grand_total

            if is_edit:
                invoice.sri_updated_at = timezone.now()
                if request.user.is_authenticated:
                    invoice.sri_updated_by = request.user
            else:
                if request.user.is_authenticated:
                    invoice.sri_created_by = request.user
                invoice.sri_updated_at = None
                invoice.sri_updated_by = None

            invoice.save()

            # Replace manual-edited child rows
            invoice.items.all().delete()
            items_to_create = [
                SalesReturnInvoiceItem(
                    sri_master=invoice,
                    sri_source_item_id=row["source_item_id"],
                    sri_trip_id=row["trip_id"],
                    sri_total=row["total"],
                    **{f"sri_{key}": row["charges"][key] for key in CHARGE_KEYS},
                )
                for row in manual_rows
            ]
            if items_to_create:
                SalesReturnInvoiceItem.objects.bulk_create(items_to_create)

            msg = (
                "Sales Return Updated Successfully!"
                if is_edit
                else "Sales Return Saved Successfully!"
            )
            messages.success(request, msg)
            return redirect("sales_return_invoice_list")
        else:
            messages.error(request, "Please fix the errors below")
    else:
        form = SalesReturnInvoiceForm(instance=instance)

    actual_items = []
    manual_items = []
    if is_edit and instance.sri_customer and instance.sri_ref_inv_no:
        actual_items = list(
            _get_actual_trip_items(instance.sri_customer, instance.sri_ref_inv_no)
        )
        manual_items = list(
            instance.items.select_related(
                "sri_source_item__ti_consignment", "sri_trip__tr_enquirynumber"
            ).order_by("id")
        )

    context = {
        "form": form,
        "invoice": instance,
        "is_edit": is_edit,
        "first_name": first_name,
        "total_charges": instance.sri_total if is_edit else 0,
        "actual_items": actual_items,
        "manual_items": manual_items,
    }
    return render(request, "asset_mgt_app/sales_return_invoice_add.html", context)


@login_required(login_url="login_page")
def sales_return_invoice_add(request):
    return _render_sales_return_form(request, instance=None)


@login_required(login_url="login_page")
def sales_return_invoice_edit(request, invoice_id):
    invoice = get_object_or_404(SalesReturnInvoiceInfo, id=invoice_id)
    return _render_sales_return_form(request, instance=invoice)


@login_required(login_url="login_page")
def sales_return_invoice_list(request):
    first_name = request.session.get("first_name")
    invoices = SalesReturnInvoiceInfo.objects.select_related(
        "sri_customer", "sri_ref_invoice", "sri_created_by", "sri_updated_by"
    ).order_by("-id")
    return render(
        request,
        "asset_mgt_app/sales_return_invoice_list.html",
        {"invoices": invoices, "first_name": first_name},
    )


@login_required(login_url="login_page")
def sales_return_invoice_delete(request, invoice_id):
    invoice = get_object_or_404(SalesReturnInvoiceInfo, id=invoice_id)
    invoice.delete()
    messages.success(request, "Sales Return deleted successfully!")
    return redirect("sales_return_invoice_list")


@login_required(login_url="login_page")
def fetch_customer_invoices(request):
    customer_id = request.GET.get("customer_id")
    if not customer_id:
        return JsonResponse({"invoices": []})

    invoices = (
        TransInvoiceInfo.objects.filter(ti_customer_id=customer_id, is_woh=False)
        .order_by("-id")
        .values("id", "ti_inv_no")
    )
    return JsonResponse({"invoices": list(invoices)})


@login_required(login_url="login_page")
def fetch_invoice_trip_charges(request):
    invoice_id = request.GET.get("invoice_id")
    if not invoice_id:
        return JsonResponse({"items": []})

    master = TransInvoiceInfo.objects.filter(id=invoice_id).first()
    if not master:
        return JsonResponse({"items": []})

    trip_items = _get_actual_trip_items(master.ti_customer, master.ti_inv_no)
    items_data = []
    for item in trip_items:
        pickup_dt = (
            item.ti_trip.tr_enquirynumber.en_pickupdatetime
            if item.ti_trip and item.ti_trip.tr_enquirynumber
            else None
        )
        planning_date = pickup_dt.strftime("%d/%m/%Y") if pickup_dt else "-"
        cnote_no = (
            item.ti_consignment.co_consignmentnumber
            if item.ti_consignment and item.ti_consignment.co_consignmentnumber
            else "-"
        )
        vehicle_no = (
            item.ti_trip.tr_vehiclenumber
            if item.ti_trip and item.ti_trip.tr_vehiclenumber
            else "-"
        )
        row = {
            "source_item_id": item.id,
            "trip_id": item.ti_trip_id,
            "planning_date": planning_date,
            "cnote_no": cnote_no,
            "vehicle_no": vehicle_no,
            "trip_total": float(item.trip_total or 0),
        }
        for key in CHARGE_KEYS:
            row[key] = float(getattr(item, f"ti_{key}") or 0)
        items_data.append(row)

    return JsonResponse({"items": items_data})
