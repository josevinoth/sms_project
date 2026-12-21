
# chatbot_api/services/report_service.py

import io
import logging
logger = logging.getLogger(__name__)

from pypdf import PdfWriter, PdfReader

from sms_app.models import TransInvoiceInfo


def build_combined_pdf_for_invoices(inv_no_list):
    """
    Builds a combined PDF containing:
    1. Primary uploaded invoice PDF
    2. Ann-1 Billing Statement
    3. Ann-2 Combined CNote
    4. Ann-3 Merged invoice documents
    """

    from sms_app.sub_views.trans_invoice_view import (
        _render_ann1_pdf_bytes,
        _render_cnote_pdf_bytes,
        _sync_trans_invoice_pdf,
    )

    combined_writer = PdfWriter()
    total_pages = 0

    for inv_no in inv_no_list:

        master_inv = TransInvoiceInfo.objects.filter(
            ti_inv_no=inv_no,
            is_woh=False
        ).first()

        if not master_inv:
            master_inv = TransInvoiceInfo.objects.filter(
                ti_inv_no=inv_no
            ).first()

        if not master_inv:
            continue

        try:
            _sync_trans_invoice_pdf(
                master_inv.ti_inv_no,
                master_inv.ti_customer_id
            )
            master_inv.refresh_from_db()

        except Exception:
            logger.exception("INVOICE PDF SYNC ERROR")

        # 1. Primary uploaded invoice PDF
        if master_inv.ti_invoice_pdf:
            try:
                master_inv.ti_invoice_pdf.open("rb")

                reader = PdfReader(master_inv.ti_invoice_pdf)

                for page in reader.pages:
                    combined_writer.add_page(page)
                    total_pages += 1

            except Exception:
                logger.exception("Error reading invoice PDF %s", inv_no)
            finally:
                try:
                    master_inv.ti_invoice_pdf.close()
                except Exception:
                    pass

        # 2. Ann-1 Billing Statement
        try:
            ann1_bytes = _render_ann1_pdf_bytes(inv_no)

            if ann1_bytes:
                reader = PdfReader(io.BytesIO(ann1_bytes))

                for page in reader.pages:
                    combined_writer.add_page(page)
                    total_pages += 1

        except Exception:
            logger.exception("Error rendering Ann-1 %s", inv_no)
        # 3. Ann-2 Combined CNote
        try:
            ann2_bytes = _render_cnote_pdf_bytes(master_inv)

            if ann2_bytes:
                reader = PdfReader(io.BytesIO(ann2_bytes))

                for page in reader.pages:
                    combined_writer.add_page(page)
                    total_pages += 1

        except Exception:
            logger.exception("Error rendering Ann-2 %s", inv_no)
        # 4. Ann-3 Merged invoice documents
        if master_inv.ti_merged_pdf:
            try:
                master_inv.ti_merged_pdf.open("rb")

                reader = PdfReader(master_inv.ti_merged_pdf)

                for page in reader.pages:
                    combined_writer.add_page(page)
                    total_pages += 1

            except Exception:
                logger.exception("Error reading merged PDF %s", inv_no)
            finally:
                try:
                    master_inv.ti_merged_pdf.close()
                except Exception:
                    pass

    if total_pages > 0:
        output = io.BytesIO()
        combined_writer.write(output)
        output.seek(0)

        return output.getvalue()

    return None
