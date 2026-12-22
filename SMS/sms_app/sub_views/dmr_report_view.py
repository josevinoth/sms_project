from django.utils import timezone
import calendar
from datetime import datetime, date
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect
from django.core.paginator import Paginator
from django.db.models import Q, Count, Case, When
from django.db.models.functions import Coalesce
from io import BytesIO
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.cell_range import CellRange
from ..models import TripdetailInfo, EnquirynoteInfo, ConsignmentdetailInfo, MyUser, Places, Emailmaster
from .send_department_email import send_department_email
from ..sub_forms.dmr_report_form import DmrForm
from ..sub_models.consignmentgoods_mod import ConsignmentgoodsInfo
from ..sub_models.customer_mod import CustomerInfo
from ..sub_models.customerdepartment_mod import CustomerdepartmentInfo
from ..sub_models.vehicle_allotment_mod import Vehicle_allotmentInfo
from ..sub_models.dmr_template_studio_mod import DmrTemplateMaster, DmrTemplateColumn
from .dmr_field_catalog import extract_dmr_cell_value, is_dmr_column_mergeable, _checked_charge, calculate_custom_charge_total
from sms_app.sub_views.transport_reports_view import build_allotment_map, resolve_trip_allotment

# Q expression defining cancelled trips (with or without billing)
IS_CANCELLATION_Q = (
    Q(tc_financestatus_id__in=[3, 10, 11]) |
    Q(tr_operational_status_id__in=[3, 10, 11]) |
    Q(tc_cancellation_check=True) |
    Q(tc_cancellation__gt=0) |
    Q(tr_enquirynumber__en_status_id__in=[8, 10]) |
    Q(tc_financestatus__status__icontains='cancel') |
    Q(tr_operational_status__status__icontains='cancel') |
    Q(tr_enquirynumber__en_status__status_title__icontains='cancel')
)

# DMR base filter:
# 1. Normal Business trips (category 1, not cancelled, vehicle got reported date/time at loading point)
# 2. Cancellation trips (with or without billing) across Business (1), Empty (2), and Business Empty (3)
NORMAL_BUSINESS_Q = Q(tr_category_id=1, tr_departeddate_pickup__isnull=False) & ~IS_CANCELLATION_Q
CANCELLATION_TRIPS_Q = IS_CANCELLATION_Q & Q(tr_category_id__in=[1, 2, 3])
BASE_DMR_Q = NORMAL_BUSINESS_Q | CANCELLATION_TRIPS_Q

# Effective loading point date expression:
# For Empty (2) and Business Empty (3) cancelled trips: take departed date in loading point (tr_departeddate),
# falling back to tr_departeddate_pickup, tr_loading_time, or tr_created_at.
# For Business (1) trips: take loading reported date (tr_departeddate_pickup),
# falling back to tr_departeddate, tr_loading_time, or tr_created_at.
DMR_EFFECTIVE_DATE_EXPR = Case(
    When(tr_category_id__in=[2, 3], then=Coalesce('tr_departeddate', 'tr_departeddate_pickup', 'tr_loading_time', 'tr_created_at')),
    default=Coalesce('tr_departeddate_pickup', 'tr_departeddate', 'tr_loading_time', 'tr_created_at')
)


def apply_dmr_date_filter(qs, from_date_str=None, to_date_str=None, month=None, year=None):
    """
    Filters TripdetailInfo queryset by date range or month/year.
    Evaluates against effective loading date:
    - Normal business trips: reported date in loading point (tr_departeddate_pickup)
    - Empty & Business Empty cancelled trips: departed/starting date in loading point (tr_departeddate)
    """
    qs = qs.annotate(effective_dmr_date=DMR_EFFECTIVE_DATE_EXPR)

    valid_from = None
    if from_date_str:
        try:
            valid_from = datetime.strptime(str(from_date_str).strip(), '%Y-%m-%d').date()
        except (ValueError, TypeError):
            valid_from = None

    valid_to = None
    if to_date_str:
        try:
            valid_to = datetime.strptime(str(to_date_str).strip(), '%Y-%m-%d').date()
        except (ValueError, TypeError):
            valid_to = None

    if valid_from and valid_to:
        return qs.filter(
            effective_dmr_date__date__gte=valid_from,
            effective_dmr_date__date__lte=valid_to
        )
    elif valid_from:
        return qs.filter(effective_dmr_date__date__gte=valid_from)
    elif valid_to:
        return qs.filter(effective_dmr_date__date__lte=valid_to)
    elif month and year:
        try:
            m, y = int(month), int(year)
            if 1 <= m <= 12:
                first_day = date(y, m, 1)
                last_day = date(y, m, calendar.monthrange(y, m)[1])
                return qs.filter(
                    effective_dmr_date__date__gte=first_day,
                    effective_dmr_date__date__lte=last_day
                )
        except (ValueError, TypeError):
            pass
    return qs


def get_trip_cnote_or_fallback(trip, cons_detail=None, default=""):
    """
    Returns consignment number if available; if not available, falls back to trip number (tr_tripnumber).
    """
    if cons_detail and getattr(cons_detail, 'co_consignmentnumber', None):
        val = str(cons_detail.co_consignmentnumber).strip()
        if val:
            return val
    if trip:
        cons = getattr(trip, 'tr_consignmentnumber', None)
        if cons and getattr(cons, 'co_consignmentnumber', None):
            val = str(cons.co_consignmentnumber).strip()
            if val:
                return val
        val = getattr(trip, 'tr_tripnumber', None)
        if val:
            return str(val).strip()
    return default


def build_dmr_search_filter(search_val):
    """
    Build a comprehensive Q filter for DMR table searching across all visible fields:
    consignment, trip number, customer, department, truck no, truck type, origin/destination locations,
    consignor, consignee, HBL/HAWB, MAWB, BOE, eway bill, invoice, customer ref, seal, driver,
    remarks, finance status, and vendor.
    """
    if not search_val:
        return Q()
    sv = str(search_val).strip()
    return (
        Q(tr_consignmentnumber__co_consignmentnumber__icontains=sv) |
        Q(tr_tripnumber__icontains=sv) |
        Q(tr_enquirynumber__en_customername__cu_name__icontains=sv) |
        Q(tr_enquirynumber__en_customerdepartment__ct_customerdepartment__icontains=sv) |
        Q(tr_vehiclenumber__icontains=sv) |
        Q(tr_vehicletype__vt_vehicletype__icontains=sv) |
        Q(tr_departedlocation__place_name__icontains=sv) |
        Q(tr_reportedlocation__place_name__icontains=sv) |
        Q(tr_enquirynumber__en_fromlocaion__place_name__icontains=sv) |
        Q(tr_enquirynumber__en_tolocation__place_name__icontains=sv) |
        Q(tr_consignmentnumber__cg_consignmentnumber__cg_consigner__consigner_name__icontains=sv) |
        Q(tr_consignmentnumber__cg_consignmentnumber__cg_consignee__consignee_name__icontains=sv) |
        Q(tr_consignmentnumber__cg_consignmentnumber__cg_hawbno__icontains=sv) |
        Q(tr_consignmentnumber__cg_consignmentnumber__cg_mawbno__icontains=sv) |
        Q(tr_consignmentnumber__cg_consignmentnumber__cg_boeno__icontains=sv) |
        Q(tr_consignmentnumber__cg_consignmentnumber__cg_ebillno__icontains=sv) |
        Q(tr_consignmentnumber__cg_consignmentnumber__cg_consignerinvoice__icontains=sv) |
        Q(tr_consignmentnumber__co_cusrefnum__icontains=sv) |
        Q(tr_consignmentnumber__co_seal_number__icontains=sv) |
        Q(tr_customerref__icontains=sv) |
        Q(tr_drivername__icontains=sv) |
        Q(tr_drivernumber__icontains=sv) |
        Q(tr_remarks__icontains=sv) |
        Q(tc_financestatus__status__icontains=sv) |
        Q(tr_enquirynumber__vehicle_allotmentinfo__va_vendor__vend_name__icontains=sv) |
        Q(tr_enquirynumber__vehicle_allotmentinfo__va_vendor__vend_code__icontains=sv)
    )

# -------------------------------------------------------------------------
# CONSTANTS & TEMPLATES (Consolidated)
# -------------------------------------------------------------------------

DMR_TEMPLATES = {
    "Air Export": [
        "S.NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "VEHICLE PLACED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "CHA NAME", "LLR NO", "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #",
        "PICKUP POINT IN DATE", "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE",
        "PICKUP POINT OUT TIME", "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT",
        "CBM", "SHIPPER SEAL #", "UNLOADING POINT IN DATE", "UNLOADING POINT IN TIME",
        "UNLOADING POINT", "UNLOADING POINT OUT DATE", "UNLOADING POINT OUT TIME",
        "NO OF DAYS HALTING", "ADDITIONAL CHARGES", "CANCELLATION CHARGES",
        "HALTING CHARGES", "CHARGES", "WEIGHTMENT CHARGES", "PARKING / UNLOADING CHARGES",
        "TOTAL CHARGES", "REMARKS"
    ],
    "Air Import": [
        "S.NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "VEHICLE PLACED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "CHA NAME", "LLR NO", "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #",
        "PICKUP POINT IN DATE", "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE",
        "PICKUP POINT OUT TIME", "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT",
        "CBM", "SHIPPER SEAL #", "UNLOADING POINT IN DATE", "UNLOADING POINT IN TIME",
        "UNLOADING POINT", "UNLOADING POINT OUT DATE", "UNLOADING POINT OUT TIME",
        "NO OF DAYS HALTING", "ADDITIONAL CHARGES", "CANCELLATION CHARGES",
        "HALTING CHARGES", "CHARGES", "WEIGHTMENT CHARGES", "PARKING CHARGES",
        "UNLOADING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "CHB": [
        "S.NO", "JOB NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "CHA NAME", "LLR NO", "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #",
        "PICKUP POINT IN DATE", "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE",
        "PICKUP POINT OUT TIME", "NO OF PIECES", "ACTUAL WEIGHT (KGS)",
        "CHARGEABLE WEIGHT", "CAPACITY", "SHIPPER SEAL #", "UNLOADING POINT IN DATE",
        "UNLOADING POINT IN TIME", "UNLOADING POINT", "UNLOADING POINT OUT DATE",
        "UNLOADING POINT OUT TIME", "HALTING STATUS (YES / NO)", "NO OF DAYS HALTING",
        "ADDITIONAL CHARGES", "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES",
        "PARKING / UNLOADING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "Hub Movement": [
        "S.NO", "OFD DATE", "VENDOR NAME", "VEH NO", "COC NO", "ORGIN", "DESTINATION",
        "CONSIGNOR", "CONSIGNEE NAME", "NO PKG", "WEIGHT", "DELIVERY STATUS", "REMARKS",
        "DELAY&ONTIME", "POD REMARKS", "RETURN BOX"
    ],
    "Order Management": [
        "S.NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "VEHICLE PLACED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #", "PICKUP POINT IN DATE",
        "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE", "PICKUP POINT OUT TIME",
        "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT", "CBM", "SHIPPER SEAL #",
        "UNLOADING POINT IN DATE", "UNLOADING POINT IN TIME", "UNLOADING POINT",
        "UNLOADING POINT OUT DATE", "UNLOADING POINT OUT TIME", "NO OF DAYS HALTING",
        "ADDITIONAL CHARGES", "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES",
        "WEIGHTMENT CHARGES", "UNLOADING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "Sea Export": [
        "S.NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "VEHICLE PLACED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #", "PICKUP POINT IN DATE",
        "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE", "PICKUP POINT OUT TIME",
        "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT", "CBM", "SHIPPER SEAL #",
        "UNLOADING POINT IN DATE", "UNLOADING POINT IN TIME", "UNLOADING POINT",
        "UNLOADING POINT OUT DATE", "UNLOADING POINT OUT TIME", "NO OF DAYS HALTING",
        "ADDITIONAL CHARGES", "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES",
        "WEIGHTMENT CHARGES", "UNLOADING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "Sea Import": [
        "S.NO", "JOB NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "CHA NAME", "LLR NO", "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #",
        "PICKUP POINT IN DATE", "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE",
        "PICKUP POINT OUT TIME", "NO OF PIECES", "ACTUAL WEIGHT (KGS)", "CHARGEABLE WEIGHT",
        "CAPACITY", "SHIPPER SEAL #", "UNLOADING POINT IN DATE", "UNLOADING POINT IN TIME",
        "UNLOADING POINT", "UNLOADING POINT OUT DATE", "UNLOADING POINT OUT TIME",
        "HALTING STATUS (YES / NO)", "NO OF DAYS HALTING", "ADDITIONAL CHARGES",
        "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES", "PARKING / UNLOADING CHARGES",
        "TOTAL CHARGES", "REMARKS"
    ],
    "TCS Local": [
        "SO NO", "JOB NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "DELIVERY LOCATION", "BOE NUMBER # / EWAYBILL #", "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )",
        "TRUCK NO", "TRUCK TYPE", "VENDOR", "DRIVER MOBILE", "PICKUP POINT IN DATE",
        "PICKUP POINT OUT DATE", "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT", "CBM",
        "SHIPPER SEAL #", "UNLOADING POINT IN DATE", "UNLOADING POINT OUT DATE", "NO OF DAYS HALTING",
        "ADDITIONAL CHARGES", "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES", "PARKING CHARGES",
        "UNLOADING CHARGES & LASHING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "TCS Outstation": [
        "S.NO", "JOB NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "DELIVERY LOCATION", "BOE NUMBER # / EWAYBILL #", "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )",
        "TRUCK NO", "TRUCK TYPE", "VENDOR", "DRIVER MOBILE", "PICKUP POINT IN DATE", "PICKUP POINT OUT DATE",
        "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT", "CBM", "SHIPPER SEAL #",
        "UNLOADING POINT IN DATE", "UNLOADING POINT OUT DATE", "NO OF DAYS HALTING", "ADDITIONAL CHARGES",
        "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES", "PARKING CHARGES",
        "UNLOADING CHARGES AND PARKING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "TCS Reefer": [
        "S.NO", "JOB NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "DELIVERY LOCATION", "BOE NUMBER # / EWAYBILL #", "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )",
        "TRUCK NO", "TRUCK TYPE", "VENDOR", "DRIVER MOBILE", "PICKUP POINT IN DATE", "PICKUP POINT OUT DATE",
        "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT", "CBM", "SHIPPER SEAL #",
        "UNLOADING POINT IN DATE", "UNLOADING POINT OUT DATE", "NO OF DAYS HALTING", "ADDITIONAL CHARGES",
        "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES", "PARKING CHARGES",
        "UNLOADING CHARGES AND PARKING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "WH TO AIRPORT": [
        "S.NO", "DEPT", "DATE", "SHIPPER NAME", "FROM", "TO", "CUTOMER SERVICE", "HBL #",
        "TRUCK NO", "TRUCK TYPE", "DRIVER MOBILE", "IN DATE", "IN TIME", "OUT DATE",
        "OUT TIME", "NO OF PIECES", "CARGO WEIGHT", "AIRPORT/BVM GATE IN DATE",
        "AIRPORT/BVM   GATE IN TIME", "UNLOADING  POINT", "IN TIME @ UNLOADING POINT",
        "UNLOADING  TIME", "DLV OUT  DATE", "DLV OUT TIME", "HALTING STATUS   (YES / NO)",
        "NO OF DAYS  HALTING", "ADDITIONAL CHARGES", "CANCELLING CHARGES", "HALTING CHARGES",
        "CHARGES", "WEIGHMENT PASS", "PARKING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "APMT": [
        "MONTH", "REQUESTOR", "SHIPPER", "TRANSPORTER", "CONTAINER SIZE", "BOOKING NO", "FROM",
        "TO", "BVM JOB", "VEHICLE NO.", "DRIVER NO.", "PLACEMENT & VEHICLE PLACED DATE",
        "VEHICLE PLACED TIME", "VEHICLE RELEASED DATE", "VEHICLE RELEASED TIME", "CFS REACHED DATE",
        "CFS REACHED TIME", "UNLOADING CHARGES", "HALTING CHARGES", "TRIP COST", "TOTAL COST",
        "LR NO", "COMMENTS", "DETENTION DAYS", "POD STATUS"
    ],
    "CEVA Air Import": [
        "DATE", "CONSIGNEE NAME", "HBL NUMBER", "BOE NO", "PKGS", "GROSS WEIGHT", "FROM",
        "DELIVERY PLACE", "CEVA JOB NO", "TRUCK NO", "TRUCK TYPE", "DELIVERY DATE",
        "HALTING CHARGES", "UNLOADING CHARGES", "AIRPORT PASS", "TRIP COST", "TOTAL COST",
        "BVM JOB NO", "POD STATUS"
    ],
    "CEVA Export": [
        "DATE", "BVM JOB NO", "CONSIGNEE NAME", "HBL NO", "PKGS", "G WEIGHT", "CEVA JOB NO",
        "FROM", "DELIVERY PLACE", "TRUCK NO", "TRUCK TYPE", "REACHED CFS", "DELIVERY DATE",
        "UNLOADING CHARGES", "TRIP COST", "TOTAL COST", "POD STATUS"
    ],
    "DHL Sea Import": [
        "DATE", "CONSIGNEE NAME", "HBL NO", "BE #", "PKGS", "G WEIGHT", "CBM", "FROM",
        "DELIVERY PLACE", "TRUCK NO", "TRUCK TYPE", "REACHED PLANT", "DELIVERY DATE",
        "HBL WISE SPLIT COST", "LOADING/UNLOADING CHARGES", "HALTING CHARGES",
        "TRANSPORT COST", "TOTAL COST", "VENDOR CODE", "REMARK", "BVM JOB NO", "POD STATUS"
    ],
    "DSVAIRSEA(T)MAA": [
        "S.NO", "DATE", "BVM JOB NO", "BVM LR NO", "USER NAME", "SHIPPER NAME", "HBL NO/REFERENCE NO",
        "TRANSPORT BILL TO", "VEHICLE NO", "VEHICLE TYPE", "DRIVER NAME", "DRIVER NAMBER", "FROM",
        "TO", "DIVISION", "SUM OF PIECES", "WEIGHT", "HALTING CHARGES", "LOADING CHARGES",
        "UNLOADING CHARGES", "WEIGHMENT CHARGES", "AAI S.NO.", "PARKING CHARGES", "TRIP COST",
        "TOTAL COST", "E-WAY BILL", "BVM INVOICE", "SEAL NO", "REMARK", "POD", "C NOTE"
    ],
    "DSV": [
        "S.NO", "DATE", "BVM JOB NO", "BVM LR NO", "USER NAME", "SHIPPER NAME", "HBL NO/REFERENCE NO",
        "TRANSPORT BILL TO", "VEHICLE NO", "VEHICLE TYPE", "DRIVER NAME", "DRIVER NAMBER", "FROM",
        "TO", "DIVISION", "SUM OF PIECES", "WEIGHT", "HALTING CHARGES", "LOADING CHARGES",
        "UNLOADING CHARGES", "WEIGHMENT CHARGES", "AAI S.NO.", "PARKING CHARGES", "TRIP COST",
        "TOTAL COST", "E-WAY BILL", "BVM INVOICE", "SEAL NO", "REMARK", "POD", "C NOTE"
    ],
    "DSV DD REPORT": [
        "DATE", "TRIP SHEET NO", "VEHICLE NO", "STARTING TIME", "CLOSING TIME", "STARTING KM",
        "CLOSING KM", "USED KM", "STARTING PLACE", "CLOSING PLACE", "HBL NO/REFERENCE NO",
        "DETENTION HOURS", "RATE PER KM", "TRIP CHARGE", "PARKING CHARGES", "HALTING CHARGES",
        "DETENTION CHARGES", "TOTAL COST"
    ],
    "EIPL Nagalkeni To Airport": [
        "S.NO", "DEPT", "DATE", "SHIPPER NAME", "FROM", "TO", "CUTOMER SERVICE", "HBL #",
        "TRUCK NO", "TRUCK TYPE", "DRIVER MOBILE", "IN DATE", "IN TIME", "OUT DATE",
        "OUT TIME", "NO OF PIECES", "CARGO WEIGHT", "AIRPORT/BVM GATE IN DATE",
        "AIRPORT/BVM   GATE IN TIME", "UNLOADING  POINT", "IN TIME @ UNLOADING POINT",
        "UNLOADING  TIME", "DLV OUT  DATE", "DLV OUT TIME", "HALTING STATUS   (YES / NO)",
        "NO OF DAYS  HALTING", "ADDITIONAL CHARGES", "CANCELLING CHARGES", "HALTING CHARGES",
        "CHARGES", "WEIGHMENT PASS", "PARKING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "EIPL Sea Export": [
        "S.NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "VEHICLE PLACED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #", "PICKUP POINT IN DATE",
        "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE", "PICKUP POINT OUT TIME",
        "NO OF PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT", "CBM", "SHIPPER SEAL #",
        "UNLOADING POINT IN DATE", "UNLOADING POINT IN TIME", "UNLOADING POINT",
        "UNLOADING POINT OUT DATE", "UNLOADING POINT OUT TIME", "NO OF DAYS HALTING",
        "ADDITIONAL CHARGES", "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES",
        "WEIGHTMENT CHARGES", "UNLOADING CHARGES", "TOTAL CHARGES", "REMARKS"
    ],
    "EIPL Sea Import": [
        "S.NO", "JOB NO", "DEPARTMENT NAME", "PICKUP DATE", "SHIPPER NAME", "PICKUP LOCATION",
        "CONSIGNEE NAME", "DELIVERY LOCATION", "CS NAME", "PLANNING RECEIVED DATE",
        "PLANNING RECEIVED TIME", "HAWB #", "BOE NUMBER # / EWAYBILL #",
        "REFERENCE NUMBER ( MASTER INVOICE # / FILE # )", "TRUCK NO", "TRUCK TYPE", "VENDOR",
        "CHA NAME", "LLR NO", "DRIVER NAME", "DRIVER MOBILE", "DRIVER DL #",
        "PICKUP POINT IN DATE", "PICKUP POINT IN TIME", "PICKUP POINT OUT DATE",
        "PICKUP POINT OUT TIME", "NO OF PIECES", "ACTUAL WEIGHT (KGS)", "CHARGEABLE WEIGHT",
        "CAPACITY", "SHIPPER SEAL #", "UNLOADING POINT IN DATE", "UNLOADING POINT IN TIME",
        "UNLOADING POINT", "UNLOADING POINT OUT DATE", "UNLOADING POINT OUT TIME",
        "HALTING STATUS (YES / NO)", "NO OF DAYS HALTING", "ADDITIONAL CHARGES",
        "CANCELLATION CHARGES", "HALTING CHARGES", "CHARGES", "PARKING / UNLOADING CHARGES",
        "TOTAL CHARGES", "REMARKS"
    ],
    "HBL wise cost split": [
        "DATE", "CONSIGNEE NAME", "HBL No", "BE #", "PKGS", "G WEIGHT", "CBM", "FROM",
        "DELIVERY PLACE", "TRUCK NO", "TRUCK TYPE", "REACHED PLANT", "DELIVERY DATE",
        "HBL WISE SPLIT COST", "LOADING/UNLOADING CHARGES", "HALTING CHARGES",
        "TRANSPORT COST", "TOTAL COST", "VENDOR CODE", "REMARKS"
    ],
    "DHL Other": [
        "DATE", "BVM JOB NO", "CONSIGNEE NAME", "HBL NO", "PKGS", "G WEIGHT", "CBM",
        "VENDOR CODE", "FROM", "DELIVERY PLACE", "TRUCK NO", "TRUCK TYPE", "REACHED",
        "DELIVERY DATE", "HBL WISE SPLIT COST", "TRANSPORT COST", "TOTAL COST",
        "REMARK", "POD STATUS"
    ],
    "DHL BLR Import": [
        "DATE", "CONSIGNEE NAME", "HBL No", "BE #", "PKGS", "G WEIGHT", "CBM", "FROM",
        "DELIVERY PLACE", "TRUCK NO", "TRUCK TYPE", "REACHED PLANT", "DELIVERY DATE",
        "HBL WISE SPLIT COST", "LOADING/UNLOADING CHARGES", "TOLL CHARGES", "PARKING CHARGES",
        "HALTING CHARGES", "TRANSPORT COST", "TOTAL COST", "VENDOR CODE", "REMARK", "Cnote No"
    ],
    "DHL BLR Export": [
        "DATE", "CONSIGNEE NAME", "HBL No", "PKGS", "G WEIGHT", "CBM", "FROM",
        "DELIVERY PLACE", "TRUCK NO", "TRUCK TYPE", "REACHED PLANT", "DELIVERY DATE",
        "HBL WISE SPLIT COST", "LOADING/UNLOADING CHARGES", "TOLL CHARGES", "PARKING CHARGES",
        "HALTING CHARGES", "TRANSPORT COST", "TOTAL COST", "VENDOR CODE", "REMARK", "BVM JOB NO"
    ],
    "UPS BLR": [
        "SE.No", "Indent Date", "BVM JOB NUMBER", "Customer Name",
        "Air AIR IMPORT &Air AIR EXPORT  &  Ocean AIR EXPORT & DOM",
        "Shipper", "From", "To", "PCS", "Weight", "INVOICE NO", "PO #;",
        "MAWB", "HAWB", "Vehicle Number", "VEHILE  SIZE", "TRIPCOST",
        "TOLL PASS", "PARKING CHARGES", "UnLoading charges", "Loading charges",
        "Halting charge", "Handling charges", "Total charges", "BVM IN", "UPDATE STATUS"
    ],
    "FEDEX BLR": [
        "SE.No", "Indent Date", "BVM JOB NUMBER", "Customer Name",
        "Air AIR IMPORT &Air AIR EXPORT  &  Ocean AIR EXPORT & DOM",
        "Shipper", "From", "To", "PCS", "Weight", "INVOICE NO",
        "Vehicle Number", "VEHILE  SIZE", "TRIPCOST", "TOLL PASS",
        "PARKING CHARGES", "UnLoading charges", "Loading charges", "Halting charge",
        "Handling charges", "Total charges", "BVM IN", "UPDATE STATUS"
    ],
    "GEODIS BLR": [
        "SE.No", "Indent Date", "BVM JOB NUMBER", "Customer Name",
        "Air AIR IMPORT &Air AIR EXPORT  &  Ocean AIR EXPORT & DOM",
        "Shipper", "From", "To", "PCS", "Weight", "INVOICE NO", "HAWB",
        "Vehicle Number", "VEHILE  SIZE", "TRIPCOST", "TOLL PASS",
        "PARKING CHARGES", "UnLoading charges", "Loading charges", "Halting charge",
        "Handling charges", "Total charges", "BVM IN"
    ]
}

DEFAULT_HEADERS = [
    "S.NO", "Pickup Date", "CUSTOMER NAME", "CNOTE NO", "DEPARTMENT", "PICKUP LOCATION", "DELIVERY LOCATION", "SHIPPER NAME",
    "Reference No", "TRUCK NO", "TRUCK TYPE", "No.of PKGS", "ACTUAL WEIGHT",
    "SEAL No", "DRIVER MOBILE",
    "VEHICLE Reported Date &Time at Loading Point",
    "VEHICLE Started Date &Time at Loading Point",
    "VEHICLE Reported Date &Time at UnLoading Point",
    "VEHICLE Started Date &Time at UnLoading Point",
    "NO OF HALTING Days", "Trip Charges", "Parking Charges",
    "Loading Charges", "Unloading Charges", "WEIGHTMENT CHARGES",
    "Handling/Additional Charges", "Halting Charges", "TOTAL CHARGES", "REMARKS"
]

CUSTOMER_DMR_TEMPLATES = {
    "EIPL": {
        "Air Export": DMR_TEMPLATES["Air Export"],
        "Air Import": DMR_TEMPLATES["Air Import"],
        "Sea Import": DMR_TEMPLATES["EIPL Sea Import"],
        "Ocean Import": DMR_TEMPLATES["EIPL Sea Import"],
        "Sea Export": DMR_TEMPLATES["EIPL Sea Export"],
        "Ocean Export": DMR_TEMPLATES["EIPL Sea Export"],
        "Order Management": DMR_TEMPLATES["Order Management"],
        "CHB": DMR_TEMPLATES["CHB"],
        "TCS Local": DMR_TEMPLATES["TCS Local"],
        "TCS Outstation": DMR_TEMPLATES["TCS Outstation"],
        "TCS Reefer": DMR_TEMPLATES["TCS Reefer"],
        "Hub Movement": DMR_TEMPLATES["Hub Movement"],  # Added for EIPL
        "Transcon": DMR_TEMPLATES["TCS Local"],  # Added Transcon using TCS Local template
        "Nagalkeni Airport": DMR_TEMPLATES["EIPL Nagalkeni To Airport"],
        "Nagalkeni To Airport": DMR_TEMPLATES["EIPL Nagalkeni To Airport"],
    },
    "TVS": {
        "Hub Movement": DMR_TEMPLATES["Hub Movement"],
    },
    "FORD": {
        "Order Management": DMR_TEMPLATES["Order Management"],
    },
    "CEVA": {
        "Air Import": DMR_TEMPLATES["CEVA Air Import"],
        "Air Export": DMR_TEMPLATES["CEVA Export"],  # Note: Original code mapped Air Export to "CEVA Export".
        "Sea Import": DMR_TEMPLATES["CEVA Air Import"],  # Note: Original code mapped Sea Import to "CEVA Air Import".
        "Sea Export": DMR_TEMPLATES["CEVA Export"],
    },
    "DHL BLR": {
        "Air Import": DMR_TEMPLATES["DHL BLR Import"],
        "Sea Import": DMR_TEMPLATES["DHL BLR Import"],
        "Air Export": DMR_TEMPLATES["DHL BLR Export"],
        "Sea Export": DMR_TEMPLATES["DHL BLR Export"],
    },
    "DHL": {
        "Air Import": DMR_TEMPLATES["DHL Other"],
        "Air Export": DMR_TEMPLATES["DHL Other"],
        "Sea Import": DMR_TEMPLATES["HBL wise cost split"],
        "Ocean Import": DMR_TEMPLATES["HBL wise cost split"],
        "Sea Export": DMR_TEMPLATES["DHL Other"],
        "Ocean Export": DMR_TEMPLATES["DHL Other"],
        "HBL wise cost split": DMR_TEMPLATES["HBL wise cost split"],
    },
    "DSVDD": {
        # Catch-all: if customer is DSVDD, use DSV DD REPORT for any department
        "DSVDD": DMR_TEMPLATES["DSV DD REPORT"],
        "Air Export": DMR_TEMPLATES["DSV DD REPORT"],
        "Air Import": DMR_TEMPLATES["DSV DD REPORT"],
        "Sea Export": DMR_TEMPLATES["DSV DD REPORT"],
        "Sea Import": DMR_TEMPLATES["DSV DD REPORT"],
        "CHB": DMR_TEMPLATES["DSV DD REPORT"],
        "Transcon": DMR_TEMPLATES["DSV DD REPORT"],
        "Order Management": DMR_TEMPLATES["DSV DD REPORT"],
        "Transport": DMR_TEMPLATES["DSV DD REPORT"],
    },
    "APMT": {
        # APMT uses APMT template for all departments
        "APMT": DMR_TEMPLATES["APMT"],
        "Air Export": DMR_TEMPLATES["APMT"],
        "Air Import": DMR_TEMPLATES["APMT"],
        "Sea Export": DMR_TEMPLATES["APMT"],
        "Sea Import": DMR_TEMPLATES["APMT"],
        "CHB": DMR_TEMPLATES["APMT"],
        "Transcon": DMR_TEMPLATES["APMT"],
        "Order Management": DMR_TEMPLATES["APMT"],
        "Transport": DMR_TEMPLATES["APMT"],
    },
    "UPS BLR": {
        "UPS BLR": DMR_TEMPLATES["UPS BLR"],
        "Air Export": DMR_TEMPLATES["UPS BLR"],
        "Air Import": DMR_TEMPLATES["UPS BLR"],
        "Sea Export": DMR_TEMPLATES["UPS BLR"],
        "Sea Import": DMR_TEMPLATES["UPS BLR"],
        "Transport": DMR_TEMPLATES["UPS BLR"],
    },
    "FEDEX BLR": {
        "FEDEX BLR": DMR_TEMPLATES["FEDEX BLR"],
        "Air Export": DMR_TEMPLATES["FEDEX BLR"],
        "Air Import": DMR_TEMPLATES["FEDEX BLR"],
        "Sea Export": DMR_TEMPLATES["FEDEX BLR"],
        "Sea Import": DMR_TEMPLATES["FEDEX BLR"],
        "Transport": DMR_TEMPLATES["FEDEX BLR"],
    },
    "GEODIS BLR": {
        "GEODIS BLR": DMR_TEMPLATES["GEODIS BLR"],
        "Air Export": DMR_TEMPLATES["GEODIS BLR"],
        "Air Import": DMR_TEMPLATES["GEODIS BLR"],
        "Sea Export": DMR_TEMPLATES["GEODIS BLR"],
        "Sea Import": DMR_TEMPLATES["GEODIS BLR"],
        "Transport": DMR_TEMPLATES["GEODIS BLR"],
    },
    "DSVAIRSEA(T)MAA": {
        "DSVAIRSEA(T)MAA": DMR_TEMPLATES["DSVAIRSEA(T)MAA"],
        "Air Export": DMR_TEMPLATES["DSVAIRSEA(T)MAA"],
        "Air Import": DMR_TEMPLATES["DSVAIRSEA(T)MAA"],
        "Sea Export": DMR_TEMPLATES["DSVAIRSEA(T)MAA"],
        "Sea Import": DMR_TEMPLATES["DSVAIRSEA(T)MAA"],
        "Transport": DMR_TEMPLATES["DSVAIRSEA(T)MAA"],
    },
}

COMMON_DMR_MAP = {
    "Air Export": DEFAULT_HEADERS,
    "Air Import": DEFAULT_HEADERS,
    "Sea Export": DEFAULT_HEADERS,
    "Sea Import": DEFAULT_HEADERS,
    "CHB": DEFAULT_HEADERS,
    "Transcon": DEFAULT_HEADERS,
    "Order Management": DEFAULT_HEADERS,
    "APMT": DEFAULT_HEADERS,
}

ADDITIONAL_CUSTOMERS = [
    "APMT",
    "ABRECO-MAA-WH", "AERTRANS-M", "AIR CARGO-", "AJITH-MAA", "ANOOP-MAA", "BVMPACK-MA",
    "CHROB-MAA", "CARGO-MAA", "CONT-MAA", "DACH-MAA", "DEURGO-MAA", "DHL-MAA", "EIPL-MAA",
    "FREI-MAA", "HAIKO-MAA", "HERPO-MAA", "INSIG-MAA", "JEENA-MAA", "KASA-MAA", "KWE(W)MAA",
    "KRISH-MAA", "LF-MAA", "MARINE-MAA", "MOVE-MAA", "NAVEEN-MAA", "PSKT-MAA", "ROHLIG-MAA",
    "DBS-MAA", "SHIFT-MAA", "TRANSY-MAA", "TVS-MAA", "VILLA-MAA", "VRRDI-MAA", "BOLLO-BLR",
    "CEVA-BLR", "DART-BLR", "DHL-BLR", "DM-BLR", "DSV-BLR", "EIPL-BLR", "FEDEX-BLR",
    "GEODIS-BLR", "HARI-BLR", "HELL-BLR", "HNC-BLR", "KSR-BLR", "KWE-BLR", "KRISH-BLR",
    "POSH-BLR", "RINGO-BLR", "DBS-BLR", "VTL-BLR", "SEAMAN-BLR", "SHIFT-BLR", "SUN-BLR",
    "TVS-BLR", "UPS-BLR", "EIPL-HYD", "EIPL-PNY", "LAU-MAA-PKG", "DBS-MAA-PKG", "GE-MAA-PKG",
    "WIT-MAA-PKG", "POW-MAA-PKG", "WALLA-MAA-PKG", "TULSI-MAA-PKG", "BENZ-MAA-PKG",
    "NORDEX-MAA-PKG", "GEA-MAA-PKG", "METAL-MAA-PKG", "GEODIS-MAA-PKG", "JUSDA-MAA-PKG",
    "PSKT-MAA-PKG", "TECRA-MAA-PKG", "EICK-MAA-PKG", "FLEX-MAA-PKG", "WHEELS-MAA-PKG",
    "VRDHI-MAA-PKG", "BVM-MAA-PKG", "SWAS-MAA-PKG", "EXP-MAA-PKG", "SHIFCO-MAA-PKG",
    "SWE-MAA-PKG", "FEDEX-MAA-PKG", "DIM-MAA-PKG", "ABRECO-MAA-PKG", "MCWNE-MAA-PKG",
    "CRAFT-MAA-PKG", "COOP-MAA-PKG", "MANGAL-MAA-PKG", "FLENDER-MAA-PKG", "TOTAL-MAA-PKG",
    "AARGUS-MAA-TRANS", "CONTINENTAL(T)MAA", "BROEKCLP(T)MAA", "BONFICLP(T)MAA",
    "DHL LCLP(T)MAA", "DSVAIRSEA(T)MAA", "HAIKO(T)MAA", "INSIGHT(T)MAA", "JUSDA(T)MAA",
    "ROBIN(T)MAA", "KWE(T)MAA", "KRISHKO(T)MAA", "DBS(T)MAA", "TRANSYS(T)MAA", "UCS)(T)MAA",
    "FLOMIC - MAA", "FFAF-MAA", "SM-MAA", "Leadking-MAA", "Dimerco-MAA", "MAERSK-MAA",
    "RCS - MAA", "R.M ENT - MAA", "SAR TRANSPORT - MAA", "VKL-MAA", "HIGHLIGHT-MAA",
    "GOODLUCK-MAA", "GE-MAA", "Wen-parker-MAA", "BROEKMAN-MAA", "FCSG-MAA", "DSV-SEA",
    "Freight Bridge -MAA", "APEX -MAA", "Reliance - MAA", "Penta-MAA", "Capricorn-MAA",
    "Gonsai-BLR", "KENSHO-MAA", "AVK-MAA", "MJOSE-MAA", "FLOMICLOG-MAA", "LUCAS-MAA",
    "KERRY-MAA", "AARGUS-MAA", "TOLL - BLR", "GEODIS-MAA", "TRIO-MAA", "JAGJA-MAA",
    "MRLOG-MAA", "APEX -BLR", "NAUT-MAA", "TRANSSAFE-MAA", "GAERISH-MAA", "VINAYAK-MAA",
    "OLS-MAA", "EAGLE-BLR", "LEAAP-MAA", "FEDEX(DD)-BLR", "ALONSO-BLR", "LIGI-MAA",
    "20CUBE-MAA", "ROBINSON-MAA", "KSR-MAA", "SUDHARSHAN-MAA", "EVO-MAA", "CARGOTRANS-MAA",
    "RENISHAW-BLR", "ROHLIG-BLR", "ASW-MAA", "QUICK-MAA", "SIJA-MAA", "SARVAM-MAA",
    "SHREE-MAA", "DAHNAY-MAA", "SA-MAA", "VNAI-MAA", "Asian-Maa - PKG", "DAMCO-MAA",
    "NNR-MAA", "DSV DD-MAA", "MARIANA-MAA", "RYAN-MAA", "TAG-MAA", "LA-MAA",
    "VRRDIc2c-MAA", "FLYCON-MAA", "SCAN-MAA", "India Impex - PKG", "Dukane-PKG",
    "GEODIS(H&M)-BLR", "DAMCO-BLR", "ORBIS-MAA", "Krishya(W)MAA", "SOL(W)MAA", "APM(W)MAA",
    "NILPETER-PKG", "KRR-PKG", "New Customer", "PACKDD-MAA", "APM(W)BLR", "BLUELION(W)BLR",
    "Eshwa- MAA - PKG", "BVM Trans - MAA - PKG", "DHL - MAA - PKG", "DPack - MAA - PKG",
    "Dsv - MAA - PKG", "EIPL-MAA-PKG", "KCP-MAA-PKG", "KWE-MAA-PKG", "Mogli-MAA-PKG",
    "NNR-MAA-PKG", "Nuventura-MAA-PKG", "TASE-MAA-PKG", "Willfred-MAA-PKG", "Bvmtrans(W)MAA",
    "PALANIAPPA(W)MAA", "UNIWORLD(W)MAA", "Scrab-pkg", "IR INDIA-MAA-PKG", "Sri Balaji(W)Blr",
    "AIR CONNECTION(W)MAA", "DBS-MAA(APPLE)", "DBS-MAA(LAND)", "JTB(W)BLR", "ROUND(W)BLR",
    "ANVAL-MAA-PKG", "CARRLANE-MAA-PKG", "Insaplex-MAA-PKG", "Techno Products-MAA-PKG",
    "VFG-MAA-PKG", "Excel-MAA-PKG", "Fretlog-MAA-PKG", "Aircargo-MAA-PKG",
    "Broekman-MAA-PKG", "Capricorn-MAA-PKG", "JEENA-MAA-PKG", "KCP-MAA-PKG", "KRISHKO-MAA-PKG",
    "SA-MAA-PKG", "SS ROADLINE-MAA-PKG", "UPS-MAA-PKG", "Sks-MAA-PKG", "LIMRA-MAA",
    "BRISK-MAA", "SHIFTCO(W)MAA", "NETWORK(W)MAA", "KAYVEE(W)MAA", "BVMTRANS(W)BLR",
    "KGL(T)MAA", "SRISAI(W)BLR", "COMPASS(W)BLR", "INBA(W)BLR", "BNR(W)BLR", "JUSDA(S)BLR",
    "SCANWELL(W)BLR", "INDEV(W)BLR", "BVMPACK(D)-MAA", "SF(E)MAA", "EIPL(T)MAA",
    "DBS(T)MAA", "DSVINTER(T)MAA", "SA GROUP(T)MAA", "GEODIS(T)MAA", "CONTI(T)MAA",
    "UPS(T)MAA", "SUDHARSHAN(T)MAA", "SHIFTCO(T)MAA", "APMT(T)MAA", "4G(T)MAA",
    "AARGUS(T)MAA", "AVA(T)MAA", "AIRCARGO(T)MAA", "BRISK(T)MAA", "BROKEMAN(T)MAA",
    "BROKEMAN CLE(T)MAA", "CEVA(T)MAA", "COMEN(T)MAA", "COMPASS(T)MAA", "TVS(T)MAA",
    "TRIPADAM(T)MAA", "HANKYU(T)MAA", "PROLOGIS(T)MAA", "DEUGRO(T)MAA", "MAGNUM(T)MAA",
    "DACHSER(T)MAA", "FEDEX(T)MAA", "KWE(T)MAA", "FCSG(T)MAA", "BVM PACK(T)MAA",
    "EXECUTIVE(T)MAA", "DUKANE(T)MAA", "RIKUN(T)MAA", "Udhaya Kumar D"
]


# Helper to normalize for matching
def _safe_fmt(dt, fmt):
    if not dt: return ""
    from datetime import datetime
    try:
        if isinstance(dt, datetime):
            dt = timezone.localtime(dt)
    except Exception:
        pass
    try:
        return dt.strftime(fmt)
    except Exception:
        return str(dt)

def _norm(s):
    return (s or "").lower().replace(" ", "").replace("-", "")


# INITIALIZE DYNAMIC MAPPINGS ON IMPORT
for cust_str in ADDITIONAL_CUSTOMERS:
    found_existing = False
    n_cust = _norm(cust_str)
    for existing_key in CUSTOMER_DMR_TEMPLATES:
        if _norm(existing_key) in n_cust:
            for k, v in COMMON_DMR_MAP.items():
                CUSTOMER_DMR_TEMPLATES[existing_key].setdefault(k, v)
            found_existing = True
            break
    if not found_existing:
        CUSTOMER_DMR_TEMPLATES[cust_str] = COMMON_DMR_MAP.copy()

    if "apmt" in n_cust:
        if cust_str in CUSTOMER_DMR_TEMPLATES:
            CUSTOMER_DMR_TEMPLATES[cust_str]["Transport"] = DMR_TEMPLATES.get("APMT", DEFAULT_HEADERS)
        else:
            for existing_key in CUSTOMER_DMR_TEMPLATES:
                if _norm(existing_key) in n_cust:
                    CUSTOMER_DMR_TEMPLATES[existing_key]["Transport"] = DMR_TEMPLATES.get("APMT", DEFAULT_HEADERS)

    if "dsv" in n_cust:
        if cust_str in CUSTOMER_DMR_TEMPLATES:
            if "dsv" not in CUSTOMER_DMR_TEMPLATES[cust_str]:
                CUSTOMER_DMR_TEMPLATES[cust_str]["DSV"] = DMR_TEMPLATES.get("DSV", DEFAULT_HEADERS)
        if "dsvdd" in n_cust:
            if cust_str in CUSTOMER_DMR_TEMPLATES:
                CUSTOMER_DMR_TEMPLATES[cust_str]["DSV DD"] = DMR_TEMPLATES.get("DSV DD REPORT", DEFAULT_HEADERS)


# -------------------------------------------------------------------------
# VIEW HELPERS
# -------------------------------------------------------------------------

def get_dmr_headers(customer_name, dept_name, from_loc_id, to_loc_id, customer_id=None, dept_id=None, template_id=None):
    # 0. Check for Dynamic Studio Template in Database
    try:
        studio_query = DmrTemplateMaster.objects.filter(is_active=True).prefetch_related('columns').order_by('-id')
        studio_tmpl = None
        if template_id:
            try:
                t_id = int(str(template_id).replace("STUDIO_", ""))
                studio_tmpl = studio_query.filter(id=t_id).first()
            except (ValueError, TypeError):
                studio_tmpl = studio_query.filter(template_name__iexact=str(template_id).strip()).first()
        if not studio_tmpl and customer_id and dept_id:
            studio_tmpl = studio_query.filter(customer_id=customer_id, department_id=dept_id).first()
        if not studio_tmpl and customer_id:
            # 1. Customer-wide template (no specific department)
            studio_tmpl = studio_query.filter(customer_id=customer_id, department__isnull=True).first()
            # 2. Or latest active template for this customer
            if not studio_tmpl:
                studio_tmpl = studio_query.filter(customer_id=customer_id).first()
        if not studio_tmpl and customer_name and dept_name:
            studio_tmpl = studio_query.filter(
                customer__cu_name__iexact=str(customer_name).strip(),
                department__ct_customerdepartment__iexact=str(dept_name).strip()
            ).first()
        if not studio_tmpl and customer_name:
            studio_tmpl = studio_query.filter(
                customer__cu_name__iexact=str(customer_name).strip(),
                department__isnull=True
            ).first()
            if not studio_tmpl:
                studio_tmpl = studio_query.filter(
                    customer__cu_name__iexact=str(customer_name).strip()
                ).first()

        if studio_tmpl:
            cols = list(studio_tmpl.columns.all().order_by('column_order'))
            if cols:
                return [c.column_header for c in cols], f"STUDIO_{studio_tmpl.id}"
    except Exception:
        pass

    # 1. Resolve Location Names (for Route matching)
    from_loc_name = ""
    to_loc_name = ""
    if from_loc_id:
        try:
            from_obj = Places.objects.get(id=from_loc_id)
            from_loc_name = from_obj.place_name
        except:
            pass
    if to_loc_id:
        try:
            to_obj = Places.objects.get(id=to_loc_id)
            to_loc_name = to_obj.place_name
        except:
            pass

    # Clean inputs
    cust_value = _norm(customer_name)
    n_dept = _norm(dept_name)

    # 3. Construct Search Strings
    n_route = _norm(f"{from_loc_name}-{to_loc_name}") if from_loc_name or to_loc_name else ""
    n_combined = ""
    if n_dept and n_route:
        n_combined = _norm(f"{dept_name}_{from_loc_name}-{to_loc_name}")
    elif n_route:
        n_combined = n_route
    elif n_dept:
        n_combined = n_dept

    SPECIFIED_CUSTOMERS = [
        "EIPL", "TVS", "FORD", "CEVA", "DHL", "DSV", "APMT", "UPS", "FEDEX", "GEODIS"
    ]
    is_specified = any(_norm(sc) in cust_value for sc in SPECIFIED_CUSTOMERS)

    headers = DEFAULT_HEADERS
    template_key = None

    if not is_specified:
        return headers, template_key

    # Search Logic for Specified Customers
    for cust_key, dept_map in CUSTOMER_DMR_TEMPLATES.items():
        if _norm(cust_key) in cust_value:
            matches = []
            for key, template in dept_map.items():
                n_key = _norm(key)
                prio = 0
                if n_combined and n_key in n_combined:
                    is_simple_dept = n_dept and (n_key in n_dept)
                    is_simple_route = n_route and (n_key in n_route)
                    if not is_simple_dept and not is_simple_route:
                        prio = 3
                    elif is_simple_route:
                        prio = 2
                    elif is_simple_dept:
                        prio = 1
                if prio == 0 and n_key in cust_value:
                    prio = 1
                if prio > 0:
                    matches.append((prio, len(n_key), key, template))

            if matches:
                matches.sort(key=lambda x: (x[0], x[1]), reverse=True)
                template_key = matches[0][2]
                headers = matches[0][3]
            elif dept_map:
                # If no specific department match found, fallback to the first template defined for this customer
                template_key = next(iter(dept_map))
                headers = dept_map[template_key]
            break

    return headers, template_key


def safe(value):
    if value is None: return ""
    return str(value)


def safe_str(v):
    return "" if v is None else str(v)


def safe_num(v):
    try:
        return float(v) if v not in ("", None, "None") else 0
    except:
        return 0


def get_dmr_rows(trips, headers, template_key, customer_name, start_idx=1, return_groups=False, consolidate_merged=False):
    rows = []
    trip_groups = []
    # Pre-attach vehicle category to all trips for maximum performance
    try:
        from .trans_invoice_view import attach_vehicle_category_to_trips
        attach_vehicle_category_to_trips(trips)
    except Exception:
        pass
    # Fetch all ConsignmentgoodsInfo and Vehicle_allotmentInfo for the current page in bulk
    trip_cons_nums = [t.tr_consignmentnumber_id for t in trips if t.tr_consignmentnumber_id]
    trip_enq_nums = [t.tr_enquirynumber_id for t in trips]

    # FIX: group all invoices per consignment in a LIST so multiple invoices each get their own row
    goods_map = {}
    for g in ConsignmentgoodsInfo.objects.filter(cg_consignmentnumber_id__in=trip_cons_nums):
        goods_map.setdefault(g.cg_consignmentnumber_id, []).append(g)
    all_allotments = Vehicle_allotmentInfo.objects.filter(
        va_enquirynumber_id__in=trip_enq_nums
    ).select_related('va_vendor', 'va_driver', 'va_vehiclenumber')
    va_map = build_allotment_map(all_allotments)
    cons_detail_map = {c.id: c for c in ConsignmentdetailInfo.objects.filter(id__in=trip_cons_nums)}

    # Determine should_merge based on template toggle or customer fallback
    should_merge = False
    if template_key and str(template_key).startswith("STUDIO_"):
        try:
            tmpl_id = int(str(template_key).replace("STUDIO_", ""))
            tmpl_obj = DmrTemplateMaster.objects.filter(id=tmpl_id).first()
            if tmpl_obj and tmpl_obj.merge_identical_cells:
                should_merge = True
        except Exception:
            pass
    elif customer_name and "EIPL" in str(customer_name).upper():
        should_merge = True

    # DYNAMIC STUDIO TEMPLATE PROCESSING
    if template_key and str(template_key).startswith("STUDIO_"):
        try:
            tmpl_id = int(str(template_key).replace("STUDIO_", ""))
            studio_cols = list(DmrTemplateColumn.objects.filter(template_id=tmpl_id).order_by('column_order'))
            studio_rows = []
            studio_trip_groups = []
            cur_idx = 0
            for idx, trip in enumerate(trips, start=start_idx):
                cons_detail = cons_detail_map.get(trip.tr_consignmentnumber_id)
                goods_list = goods_map.get(trip.tr_consignmentnumber_id) or [None]
                va = resolve_trip_allotment(trip, va_map)
                cancellation_val = safe_num(trip.tc_cancellation)
                is_cancel_without_billing = (
                    getattr(trip, 'tc_financestatus_id', None) == 11 or
                    getattr(trip, 'tr_operational_status_id', None) == 11 or
                    getattr(getattr(trip, 'tr_enquirynumber', None), 'en_status_id', None) == 10
                )
                from sms_app.sub_views.transport_reports_view import get_tms_report_transport_charge
                effective_tripcost = 0.0 if (cancellation_val > 0 or is_cancel_without_billing) else get_tms_report_transport_charge(trip, allotment=va)

                g_len = len(goods_list)

                # When consolidate_merged is enabled and merge is ON, consolidate multi-invoice trips into 1 single row for table view
                if consolidate_merged and should_merge and g_len > 1:
                    row = []
                    for col in studio_cols:
                        mergeable = is_dmr_column_mergeable(field_key=col.field_key, column_header=col.column_header)
                        if mergeable:
                            val = extract_dmr_cell_value(
                                field_key=col.field_key,
                                trip=trip,
                                cons_goods=goods_list[0],
                                cons_detail=cons_detail,
                                va=va,
                                effective_tripcost=effective_tripcost,
                                row_idx=idx,
                                date_fmt=col.date_format,
                                included_charges=col.included_charges,
                                static_val=col.static_value,
                                goods_count=g_len
                            )
                            row.append(val)
                        else:
                            # Cargo / invoice column: collect distinct values across all goods in this trip
                            vals = []
                            for cg_idx, cg in enumerate(goods_list):
                                v = extract_dmr_cell_value(
                                    field_key=col.field_key,
                                    trip=trip,
                                    cons_goods=cg,
                                    cons_detail=cons_detail,
                                    va=va,
                                    effective_tripcost=effective_tripcost,
                                    row_idx=idx,
                                    date_fmt=col.date_format,
                                    included_charges=col.included_charges,
                                    static_val=col.static_value,
                                    goods_count=g_len,
                                    goods_idx=cg_idx
                                )
                                if v not in (None, '', '-'):
                                    s = str(v).strip()
                                    if s and s not in vals:
                                        vals.append(s)
                            row.append(', '.join(vals) if vals else '')
                    studio_rows.append(row)
                    studio_trip_groups.append((cur_idx, cur_idx))
                    cur_idx += 1
                else:
                    studio_trip_groups.append((cur_idx, cur_idx + g_len - 1))
                    cur_idx += g_len

                    for goods_idx, cons_goods in enumerate(goods_list):
                        row = []
                        for col in studio_cols:
                            val = extract_dmr_cell_value(
                                field_key=col.field_key,
                                trip=trip,
                                cons_goods=cons_goods,
                                cons_detail=cons_detail,
                                va=va,
                                effective_tripcost=effective_tripcost,
                                row_idx=idx,
                                date_fmt=col.date_format,
                                included_charges=col.included_charges,
                                static_val=col.static_value,
                                goods_count=g_len,
                                goods_idx=goods_idx
                            )
                            row.append(val)
                        studio_rows.append(row)
            if return_groups:
                return studio_rows, studio_trip_groups
            return studio_rows
        except Exception:
            pass

    cur_idx = 0
    for idx, trip in enumerate(trips, start=start_idx):
        cons_detail = cons_detail_map.get(trip.tr_consignmentnumber_id)
        goods_list = goods_map.get(trip.tr_consignmentnumber_id) or [None]
        va = resolve_trip_allotment(trip, va_map)

        g_len = len(goods_list)
        if consolidate_merged and should_merge and g_len > 1:
            trip_groups.append((cur_idx, cur_idx))
            cur_idx += 1
            eval_goods = [goods_list[0]]
        else:
            trip_groups.append((cur_idx, cur_idx + g_len - 1))
            cur_idx += g_len
            eval_goods = goods_list

        # If cancellation charges are applicable for a trip, trip charges should be 0
        from sms_app.sub_views.transport_reports_view import get_tms_report_transport_charge
        cancellation_val = safe_num(trip.tc_cancellation)
        is_cancel_without_billing = (
            getattr(trip, 'tc_financestatus_id', None) == 11 or
            getattr(trip, 'tr_operational_status_id', None) == 11 or
            getattr(getattr(trip, 'tr_enquirynumber', None), 'en_status_id', None) == 10
        )
        effective_tripcost = 0.0 if (cancellation_val > 0 or is_cancel_without_billing) else get_tms_report_transport_charge(trip, allotment=va)

        for goods_idx, cons_goods in enumerate(eval_goods):
            row = []
            for h in headers:
                hh = " ".join(h.strip().lower().split())
                if hh in ("s.no", "sr. no.", "so no", "se.no"):
                    row.append(idx);
                    continue

                # 2. Pickup Point (Arrival at Shipper - IN) OR Generic Pickup/Loading Date
                if hh in ("pickup date", "pickup point in date", "in date", "airport/bvm gate in date"):
                    if getattr(trip, 'tr_category_id', None) in (2, 3):
                        val = trip.tr_departeddate or trip.tr_departeddate_pickup or trip.tr_loading_time or trip.tr_created_at
                    else:
                        val = trip.tr_departeddate_pickup or trip.tr_loading_time or trip.tr_departeddate or trip.tr_created_at
                    row.append(_safe_fmt(val, "%d-%m-%Y") if val else "");
                    continue
                if hh in ("loading date",):
                    if getattr(trip, 'tr_category_id', None) in (2, 3):
                        val = trip.tr_departeddate or trip.tr_loading_time or trip.tr_departeddate_pickup or trip.tr_created_at
                    else:
                        val = trip.tr_loading_time or trip.tr_departeddate_pickup or trip.tr_departeddate or trip.tr_created_at
                    row.append(_safe_fmt(val, "%d-%m-%Y") if val else "");
                    continue
                if hh in ("pickup point in time", "in time", "airport/bvm gate in time"):
                    if getattr(trip, 'tr_category_id', None) in (2, 3):
                        val = trip.tr_departeddate or trip.tr_departeddate_pickup or trip.tr_loading_time
                    else:
                        val = trip.tr_departeddate_pickup or trip.tr_loading_time or trip.tr_departeddate
                    row.append(_safe_fmt(val, "%H:%M") if val else "");
                    continue
                if hh in ("loading time", "veh reported time @ loading point",
                          "vehicle reported date &time at loading point"):
                    if getattr(trip, 'tr_category_id', None) in (2, 3):
                        val = trip.tr_departeddate or trip.tr_departeddate_pickup or trip.tr_loading_time or trip.tr_created_at
                    else:
                        val = trip.tr_departeddate_pickup or trip.tr_loading_time or trip.tr_departeddate or trip.tr_created_at
                    if hh == "vehicle reported date &time at loading point":
                        row.append(_safe_fmt(val, "%d-%m-%Y %H:%M") if val else "");
                        continue
                    row.append(_safe_fmt(val, "%H:%M") if val else "");
                    continue

                # 3. Pickup Point (Departure from Shipper - OUT) OR Generic Trip Date
                if hh in ("pickup point out date", "out date", "ofd date"):
                    # Strict: For specific "OUT" labels
                    val = trip.tr_departeddate or trip.tr_dock_in_time
                    row.append(_safe_fmt(val, "%d-%m-%Y") if val else "");
                    continue
                if hh in ("trip date", "indent date", "date"):
                    # Broader fallback for generic "date" / "trip date"
                    val = trip.tr_departeddate or trip.tr_loading_time or trip.tr_departeddate_pickup or trip.tr_created_at
                    row.append(_safe_fmt(val, "%d-%m-%Y") if val else "");
                    continue
                if hh in ("pickup point out time", "out time"):
                    # Strict: For specific "OUT" labels
                    val = trip.tr_departeddate or trip.tr_dock_in_time
                    row.append(_safe_fmt(val, "%H:%M") if val else "");
                    continue
                if hh in ("starting time", "vehicle started date &time at loading point"):
                    # Broader fallback for generic "starting time"
                    val = trip.tr_departeddate or trip.tr_loading_time or trip.tr_departeddate_pickup
                    if hh == "vehicle started date &time at loading point":
                        row.append(_safe_fmt(val, "%d-%m-%Y %H:%M") if val else "");
                        continue
                    row.append(_safe_fmt(val, "%H:%M") if val else "");
                    continue

                # 4. Unloading Point (Arrival at Destination - IN)
                if hh in ("unloading point in date", "gate in date", "reached plant", "reached cfs", "reached",
                          "cfs reached date", "closing place", "closing time",
                          "vehicle reported date &time at unloading point"):
                    val = trip.tr_reporteddate or trip.tr_departeddate_delivery
                    if hh == "vehicle reported date &time at unloading point":
                        row.append(_safe_fmt(val, "%d-%m-%Y %H:%M") if val else "");
                        continue
                    if "time" in hh:
                        row.append(_safe_fmt(val, "%H:%M") if val else "");
                        continue
                    row.append(_safe_fmt(val, "%d-%m-%Y") if val else "");
                    continue

                if hh in ("unloading point in time", "in time @ unloading point", "gate in time", "cfs reached time",
                          "closing time"):
                    val = trip.tr_reporteddate or trip.tr_departeddate_delivery
                    row.append(_safe_fmt(val, "%H:%M") if val else "");
                    continue

                # 5. Unloading Point (Departure from Destination - OUT) OR Generic Delivery Date
                if hh in ("unloading point out date", "dlv out date", "released date", "vehicle released date"):
                    val = trip.tr_reporteddate_pickup or trip.tr_unloading_time
                    row.append(_safe_fmt(val, "%d-%m-%Y") if val else "");
                    continue
                if hh in ("delivery date",):
                    val = trip.tr_unloading_time or trip.tr_reporteddate_pickup or trip.tr_reporteddate or trip.tr_departeddate_delivery
                    row.append(_safe_fmt(val, "%d-%m-%Y") if val else "");
                    continue
                if hh in ("dlv out time", "unloading point out time", "released time", "vehicle released time"):
                    val = trip.tr_reporteddate_pickup or trip.tr_unloading_time
                    row.append(_safe_fmt(val, "%H:%M") if val else "");
                    continue
                if hh in ("unloading time", "vehicle started date &time at unloading point"):
                    val = trip.tr_unloading_time or trip.tr_reporteddate_pickup or trip.tr_reporteddate
                    if hh == "vehicle started date &time at unloading point":
                        row.append(_safe_fmt(val, "%d-%m-%Y %H:%M") if val else "");
                        continue
                    row.append(_safe_fmt(val, "%H:%M") if val else "");
                    continue

                if hh == "bvm in":
                    # Special handler for 'BVM IN' which refers to arrival at hub/warehouse
                    v = trip.tr_reporteddate_pickup or trip.tr_reporteddate
                    if not v: row.append(""); continue
                    fmt = "%d-%m-%Y" if "date" in hh else "%H:%M" if "time" in hh else "%d-%m-%Y %H:%M"
                    row.append(_safe_fmt(v, fmt));
                    continue

                if "consignment note" in hh or "cnote" in hh or "c note" in hh or "c-note" in hh:
                    row.append(get_trip_cnote_or_fallback(trip, cons_detail));
                    continue
                if hh == "trip sheet no":
                    row.append(safe_str(trip.tr_tripnumber));
                    continue
                if hh in ("customer name", "customer"):
                    val = trip.tr_enquirynumber.en_customername if (trip.tr_enquirynumber and trip.tr_enquirynumber.en_customername) else ""
                    row.append(safe_str(val));
                    continue
                if hh == "customer dept":
                    row.append(safe_str(trip.tr_enquirynumber.en_customerdepartment));
                    continue
                if hh == "user name":
                    row.append(safe_str(trip.tr_enquirynumber.en_assignedto));
                    continue
                if hh == "transport bill to":
                    row.append(safe_str(trip.tr_enquirynumber.en_customername));
                    continue
                if hh in ("tripcost", "trip cost", "trip charges"):
                    row.append(effective_tripcost);
                    continue
                if hh in ("job no", "bvm job no", "bvm job number", "ceva job no", "bvm job"):
                    row.append(get_trip_cnote_or_fallback(trip, cons_detail));
                    continue
                if "department name" in hh or hh in ("dept", "department",
                                                     "air air import &air air export & ocean air export & dom", "division"):
                    row.append(safe_str(trip.tr_enquirynumber.en_customerdepartment));
                    continue

                if hh in ("veh reported km @ loading point", "starting km"):
                    row.append(safe_str(trip.tr_reportedkm_pickup));
                    continue
                if hh in ("veh reported km @ unloading point", "closing km"):
                    val = trip.tr_reportedkm_delivery if trip.tr_category_id == 1 else trip.tr_reportedkm
                    row.append(safe_str(val));
                    continue
                if hh in ("used km", "used kms"):
                    diff = ((trip.tr_reportedkm or 0) - (trip.tr_reportedkm_pickup or 0)) if trip.tr_category_id in (2,
                                                                                                                     3) else (
                                (trip.tr_reportedkm_delivery or 0) - (trip.tr_reportedkm_pickup or 0))
                    row.append(safe_num(diff));
                    continue

                if hh in ("from", "origin", "starting place", "pickup location", "orgin"):
                    row.append(safe_str(trip.tr_departedlocation));
                    continue
                if hh in ("unloading point", "unloading point", "unloading  point"):
                    row.append(safe_str(trip.tr_reportedlocation));
                    continue
                if hh in ("delivery location", "to", "destination", "delivery place", "delivery point", "closing place"):
                    if cons_goods and getattr(cons_goods, "cg_deliverylocation", None):
                        row.append(safe(cons_goods.cg_deliverylocation))
                    elif trip.tr_reportedlocation:
                        row.append(safe(trip.tr_reportedlocation))
                    else:
                        row.append(safe(trip.tr_enquirynumber.en_tolocation))
                    continue
                if hh == "planning received date":
                    en_date = getattr(trip.tr_enquirynumber, "en_created_at", None)
                    row.append(_safe_fmt(en_date, "%d-%m-%Y") if en_date else "");
                    continue
                if hh == "planning received time":
                    en_date = getattr(trip.tr_enquirynumber, "en_created_at", None)
                    row.append(_safe_fmt(en_date, "%H:%M") if en_date else "");
                    continue

                if hh == "month":
                    dt = trip.tr_loading_time or trip.tr_departeddate or trip.tr_created_at
                    row.append(_safe_fmt(dt, "%B") if dt else "");
                    continue

                if hh == "requestor":
                    row.append(safe_str(trip.tr_enquirynumber.en_assignedto));
                    continue

                # --- SHIPPER / CONSIGNEE ---
                if "shipper seal #" in hh or hh == "seal no" or hh == "seal no":
                    val = (cons_detail.co_seal_number or cons_detail.co_smart_lock_number) if cons_detail else ""
                    row.append(safe_str(val));
                    continue
                if "shipper" in hh or hh == "consignor":
                    row.append(safe_str(cons_goods.cg_consigner) if cons_goods else "");
                    continue
                if "llr no" in hh or "lr no" in hh or hh == "bvm lr no":
                    row.append(get_trip_cnote_or_fallback(trip, cons_detail));
                    continue
                if "consignee" in hh:
                    row.append(safe_str(cons_goods.cg_consignee) if cons_goods else "");
                    continue
                if "cs name" in hh or hh == "cutomer service":
                    row.append(safe_str(trip.tr_enquirynumber.en_assignedto));
                    continue
                if hh in ("vehicle placed time", "placement & vehicle placed date", "vehicle placed date"):
                    fmt = "%d-%m-%Y" if "date" in hh else "%H:%M"
                    v = trip.tr_loading_time or (va.va_created_at if va else None)
                    row.append(_safe_fmt(v, fmt) if v else "");
                    continue
                if "hawb" in hh or "hbl" in hh:
                    row.append(safe_str(cons_goods.cg_hawbno) if cons_goods else "");
                    continue
                if "boe" in hh or "ewaybill" in hh or hh == "e-way bill":
                    row.append(safe_str(cons_goods.cg_ebillno) if cons_goods else "");
                    continue
                if "reference" in hh or hh == "hbl no/reference no":
                    row.append(safe_str(cons_detail.co_cusrefnum if cons_detail else ""));
                    continue
                if "truck no" in hh or "veh no" in hh or hh in ("vehicle no.", "vehicle no", "vehicle number", "veh.no",
                                                                "veh no"):
                    row.append(safe_str(trip.tr_vehiclenumber));
                    continue
                if "truck type" in hh or "veh type" in hh or hh in ("container size", "vehicle type", "vehiile size",
                                                                    "vehicle type"):
                    row.append(safe_str(trip.tr_vehicletype));
                    continue
                if hh in ("booking no", "po #;", "bvm invoice"):
                    row.append(safe_str(trip.tr_customerref or (cons_detail.co_cusrefnum if cons_detail else "")));
                    continue

                # --- UPS / FEDEX / GEODIS BLR SPECIFIC ---
                if hh == "pcs":
                    row.append(safe_str(cons_goods.cg_qty) if cons_goods else "");
                    continue
                if hh == "weight":
                    row.append(safe_str(cons_goods.cg_weight) if cons_goods else "");
                    continue
                if hh == "invoice no":
                    row.append(safe_str(cons_detail.co_cusrefnum) if cons_detail else "");
                    continue
                if hh == "mawb":
                    row.append(safe_str(cons_goods.cg_mawbno) if cons_goods else "");
                    continue
                if hh == "vehile size":
                    row.append(safe_str(trip.tr_vehicletype_placed or trip.tr_vehicletype));
                    continue
                if hh == "toll pass":
                    row.append(_checked_charge(trip, "tc_tollcost_check", trip.tc_tollcost));
                    continue
                if hh in ("supervisor charges", "supervisor cost"):
                    row.append(_checked_charge(trip, "tc_supervisorcost_check", trip.tc_supervisorcost));
                    continue
                if hh == "unloading charges":
                    row.append(_checked_charge(trip, "tc_unloadingcost_check", trip.tc_unloadingcost));
                    continue
                if hh == "loading charges":
                    row.append(_checked_charge(trip, "tc_loadingcost_check", trip.tc_loadingcost));
                    continue
                if hh in ("total halting charge", "total halting charges"):
                    row.append(_checked_charge(trip, "tc_total_halting_cost_check", trip.tc_total_halting_cost));
                    continue
                if hh == "halting charge":
                    row.append(_checked_charge(trip, "tc_haltingcost_check", trip.tc_haltingcost));
                    continue
                if hh == "handling charges":
                    row.append(_checked_charge(trip, "tc_handlingcost_check", trip.tc_handlingcost));
                    continue
                if hh == "bvm in":
                    row.append(timezone.localtime(trip.tr_reporteddate).strftime("%d-%m-%Y") if "date" in hh else timezone.localtime(trip.tr_reporteddate).strftime(
                        "%H:%M") if "time" in hh else timezone.localtime(trip.tr_reporteddate).strftime(
                        "%d-%m-%Y %H:%M") if trip.tr_reporteddate else "");
                    continue
                if hh == "update status":
                    row.append(safe_str(trip.tc_financestatus));
                    continue

                if hh == "detention days":
                    row.append(safe_num(trip.tc_no_of_days_halting));
                    continue

                # --- GENERIC FIELDS ---
                if "vendor" in hh or "transporter" in hh:
                    row.append("BVM");
                    continue
                if "driver name" in hh:
                    val = trip.tr_drivername or (va.va_drivername if va else "") or (
                        va.va_driver.dm_name if va and va.va_driver else "")
                    row.append(safe_str(val));
                    continue
                if "driver mobile" in hh or "driver number" in hh or hh == "driver no." or hh == "driver namber":
                    val = trip.tr_drivernumber or (va.va_drivernumber if va else "") or (
                        va.va_driver.dm_drivernumber if va and va.va_driver else "")
                    row.append(safe_str(val));
                    continue
                if "driver dl" in hh:
                    val = trip.tr_driver_lic or (va.va_driver_lic if va else "") or (
                        va.va_driver.dm_driver_lic if va and va.va_driver else "")
                    row.append(safe_str(val));
                    continue
                if hh in ("trip number", "bvm job", "bvm job no", "bvm job number"):
                    row.append(safe_str(trip.tr_tripnumber));
                    continue
                if "no of pieces" in hh or hh in ("pcs", "no pkg", "pkgs", "sum of pieces", "no.of pkgs"):
                    qty = cons_goods.cg_loaded_qty if cons_goods and cons_goods.cg_loaded_qty else (
                        cons_goods.cg_qty if cons_goods else "")
                    row.append(safe_str(qty));
                    continue
                if "actual weight" in hh or "invoice weight" in hh or "gross weight" in hh or "cargo weight" in hh or hh in (
                        "weight", "g weight", "actual weight (kgs)"):
                    row.append(safe_str(cons_goods.cg_weight) if cons_goods else "");
                    continue
                if "chargeable weight" in hh:
                    row.append("");
                    continue
                if "cbm" in hh or "volume" in hh:
                    row.append("");
                    continue

                # --- UNLOADING ---
                if hh in ("unloading point in date", "gate in date", "reached plant", "reached cfs", "reached",
                          "cfs reached date"):
                    row.append(timezone.localtime(trip.tr_reporteddate).strftime("%d-%m-%Y") if trip.tr_reporteddate else "");
                    continue
                if hh in ("unloading point in time", "in time @ unloading point", "gate in time", "cfs reached time"):
                    row.append(timezone.localtime(trip.tr_reporteddate).strftime("%H:%M") if trip.tr_reporteddate else "");
                    continue
                if hh in ("unloading point out date", "dlv out date", "delivery date"):
                    row.append(timezone.localtime(trip.tr_unloading_time).strftime("%d-%m-%Y") if trip.tr_unloading_time else "");
                    continue
                if hh in ("dlv out time", "unloading time", "unloading time", "unloading point out time") or (
                        hh == "unloading time" and "time" in hh):
                    row.append(timezone.localtime(trip.tr_unloading_time).strftime("%H:%M") if trip.tr_unloading_time else "");
                    continue

                # --- CHARGES ---
                if "no of days halting" in hh or "no of halting days" in hh or hh in ("halting days", "detention days"):
                    row.append(safe_num(trip.tc_no_of_days_halting));
                    continue
                if "additional charges" in hh or hh == "handling/additional charges":
                    row.append(_checked_charge(trip, "tc_handlingcost_check", trip.tc_handlingcost));
                    continue
                if "cancellation charges" in hh or "cancelling charges" in hh:
                    row.append(_checked_charge(trip, "tc_cancellation_check", trip.tc_cancellation));
                    continue
                if "total halting charges" in hh or "total halting charge" in hh:
                    row.append(_checked_charge(trip, "tc_total_halting_cost_check", trip.tc_total_halting_cost));
                    continue
                if "halting charges" in hh:
                    row.append(_checked_charge(trip, "tc_haltingcost_check", trip.tc_haltingcost));
                    continue
                if hh in ("charges", "transport cost", "transport charges", "tripcost", "trip cost"):
                    row.append(_checked_charge(trip, "tc_tripcost_check", effective_tripcost, default_check=True));
                    continue
                if hh in ("hbl wise split cost", "hbl split cost", "split cost", "hbl wise split"):
                    g_cnt = g_len if g_len > 0 else 1
                    checked_tripcost = _checked_charge(trip, "tc_tripcost_check", effective_tripcost, default_check=True)
                    val = round(checked_tripcost / g_cnt, 2)
                    row.append(int(val) if val.is_integer() else val)
                    continue
                if hh in ("loading/unloading charges", "loading & unloading charges", "loading / unloading charges"):
                    row.append(_checked_charge(trip, "tc_loadingcost_check", trip.tc_loadingcost) + _checked_charge(trip, "tc_unloadingcost_check", trip.tc_unloadingcost));
                    continue
                if hh in ("vendor code", "transporter code"):
                    row.append(safe_str(va.va_vendor.vm_vendorcode if va and va.va_vendor else ""));
                    continue
                if "weightment charges" in hh or hh == "weighment pass":
                    row.append(_checked_charge(trip, "tc_weighmentcost_check", trip.tc_weighmentcost));
                    continue
                if hh == "parking charges":
                    row.append(_checked_charge(trip, "tc_parkingcost_check", trip.tc_parkingcost));
                    continue
                if hh == "unloading charges":
                    row.append(_checked_charge(trip, "tc_unloadingcost_check", trip.tc_unloadingcost));
                    continue
                if "parking / unloading charges" in hh or "unloading charges and parking charges" in hh:
                    row.append(_checked_charge(trip, "tc_parkingcost_check", trip.tc_parkingcost) + _checked_charge(trip, "tc_unloadingcost_check", trip.tc_unloadingcost));
                    continue
                if "unloading charges & lashing charges" in hh:
                    row.append(_checked_charge(trip, "tc_unloadingcost_check", trip.tc_unloadingcost));
                    continue
                if "total charges" in hh or hh == "total cost":
                    row.append(calculate_custom_charge_total(trip, effective_tripcost, None));
                    continue

                # --- REMARKS & STATUS ---
                if hh in ("remarks", "remark", "comments", "pod remarks", "return box"):
                    row.append(safe_str(cons_detail.co_remarks) if cons_detail else safe_str(trip.tr_remarks));
                    continue
                if hh in ("delivery status", "update status", "pod status", "pod"):
                    status_val = str(trip.tc_financestatus.status if trip.tc_financestatus else "PENDING")
                    row.append(status_val);
                    continue
                if hh == "c note":
                    row.append(get_trip_cnote_or_fallback(trip, cons_detail));
                    continue
                if hh == "aai s.no.":
                    row.append("");
                    continue
                if hh == "delay&ontime":
                    row.append("");
                    continue  # No direct field, could calculate later if needed

                row.append("")
            rows.append(row)
    if return_groups:
        return rows, trip_groups
    return rows



# -------------------------------------------------------------------------
# VIEWS
# -------------------------------------------------------------------------

@login_required(login_url='login_page')
def trip_report(request):
    first_name = request.session.get('first_name')
    form = DmrForm(request.POST or None)

    # -------------------------
    # GET FILTER VALUES FROM FORM
    # -------------------------
    customer_id = request.POST.get('dmr_customer') or request.GET.get('dmr_customer')
    dept_id = request.POST.get('customer_department') or request.GET.get('customer_department')
    today_dt = date.today()
    default_from_date = date(today_dt.year, today_dt.month, 1).strftime('%Y-%m-%d')
    if request.method == 'POST':
        from_date = request.POST.get('from_date')
        from_date = from_date.strip() if from_date is not None else default_from_date
    else:
        if 'from_date' in request.GET:
            from_date = request.GET.get('from_date', '').strip()
        else:
            from_date = default_from_date
    to_date = (request.POST.get('to_date') or request.GET.get('to_date') or '').strip()
    selected_month = request.POST.get('month') or request.GET.get('month')
    selected_year = request.POST.get('year') or request.GET.get('year')
    from_loc = request.POST.get('from_location') or request.GET.get('from_location')
    to_loc = request.POST.get('to_location') or request.GET.get('to_location')
    branch = (request.POST.get('branch') or request.GET.get('branch') or '').strip().upper()

    # -------------------------
    # GET CUSTOMER + DEPT NAMES
    # -------------------------
    cust_name = ""
    dept_name = ""

    if customer_id:
        try:
            cust_name = CustomerInfo.objects.get(id=customer_id).cu_name
        except:
            cust_name = ""

    if dept_id:
        try:
            dept_name = CustomerdepartmentInfo.objects.get(id=dept_id).ct_customerdepartment
        except:
            dept_name = ""

    cust_value = (cust_name or "").lower()
    dept_value = (dept_name or "").lower()

    # -------------------------
    # BASE QUERY
    # -------------------------
    trips = TripdetailInfo.objects.filter(
        BASE_DMR_Q
    ).select_related(
        'tr_enquirynumber',
        'tr_enquirynumber__en_customername',
        'tr_enquirynumber__en_customerdepartment',
        'tr_enquirynumber__en_fromlocaion',
        'tr_enquirynumber__en_tolocation',
        'tr_consignmentnumber',
        'tr_departedlocation',
        'tr_reportedlocation',
        'tc_financestatus'
    ).order_by(DMR_EFFECTIVE_DATE_EXPR.asc(nulls_last=True))

    if customer_id:
        trips = trips.filter(tr_enquirynumber__en_customername_id=customer_id)
    if dept_id:
        trips = trips.filter(tr_enquirynumber__en_customerdepartment_id=dept_id)

    # Filter based on reported date in loading point (tr_departeddate_pickup, fallback to tr_departeddate)
    trips = apply_dmr_date_filter(trips, from_date_str=from_date, to_date_str=to_date, month=selected_month, year=selected_year)

    if from_loc:
        trips = trips.filter(tr_enquirynumber__en_fromlocaion_id=from_loc)
    if to_loc:
        trips = trips.filter(tr_enquirynumber__en_tolocation_id=to_loc)
    if branch in ('MAA', 'BLR'):
        trips = trips.filter(
            Q(tr_consignmentnumber__co_consignmentnumber__icontains=branch) |
            ((Q(tr_consignmentnumber__isnull=True) | Q(tr_consignmentnumber__co_consignmentnumber='')) & Q(tr_tripnumber__icontains=branch))
        )

    # -------------------------
    # PAGINATION
    # -------------------------
    paginator = Paginator(trips, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # -------------------------
    # ATTACH CONSIGNER + REF NO (ONLY for paginated objects)
    # -------------------------
    page_cons_nums = [t.tr_consignmentnumber_id for t in page_obj if t.tr_consignmentnumber_id]
    goods_map = {g.cg_consignmentnumber_id: g for g in
                 ConsignmentgoodsInfo.objects.filter(cg_consignmentnumber_id__in=page_cons_nums)}

    for trip in page_obj:
        cg = goods_map.get(trip.tr_consignmentnumber_id)
        trip.consigner_name = str(cg.cg_consigner) if cg and cg.cg_consigner else ""
        trip.co_cusrefnum = trip.tr_consignmentnumber.co_cusrefnum if trip.tr_consignmentnumber else ""

    current_month = datetime.now().month
    current_year = datetime.now().year

    # -------------------------
    # PREPARE DYNAMIC HEADERS & ROWS (for HTML View)
    # -------------------------
    cust_name = ""
    dept_name = ""
    if customer_id:
        try:
            cust_name = CustomerInfo.objects.get(id=customer_id).cu_name
        except:
            pass
    if dept_id:
        try:
            dept_name = CustomerdepartmentInfo.objects.get(id=dept_id).ct_customerdepartment  # FIXED
        except:
            pass

    template_id = request.POST.get('dmr_template') or request.GET.get('dmr_template')
    headers, template_key = get_dmr_headers(cust_name, dept_name, from_loc, to_loc, customer_id=customer_id, dept_id=dept_id, template_id=template_id)
    data_rows = get_dmr_rows(page_obj, headers, template_key, cust_name, consolidate_merged=True)

    customer_templates = []
    if customer_id:
        try:
            customer_templates = list(DmrTemplateMaster.objects.filter(customer_id=customer_id, is_active=True).values('id', 'template_name'))
        except Exception:
            pass

    context = {
        'first_name': first_name,
        'form': form,
        'page_obj': page_obj,
        'headers': headers,
        'data_rows': data_rows,
        'customer_id': customer_id or '',
        'dept_id': dept_id or '',
        'selected_template_id': str(template_id or ''),
        'customer_templates': customer_templates,
        'from_date': from_date,
        'to_date': to_date,
        'selected_month': int(selected_month) if (selected_month and str(selected_month).isdigit()) else current_month,
        'selected_year': int(selected_year) if (selected_year and str(selected_year).isdigit()) else current_year,
        'years': range(current_year - 5, current_year + 1),
        'from_location': int(from_loc) if from_loc else '',
        'to_location': int(to_loc) if to_loc else '',
        'selected_branch': branch,
    }
    return render(request, "asset_mgt_app/dmr_report.html", context)


def build_dmr_excel_workbook(customer_obj, dept_id, dept_name, from_loc, to_loc, trips, start_idx=1, template_id=None):
    cust_name = customer_obj.cu_name if customer_obj else ""
    cust_id = customer_obj.id if customer_obj else None
    headers, template_key = get_dmr_headers(cust_name, dept_name, from_loc, to_loc, customer_id=cust_id, dept_id=dept_id, template_id=template_id)

    wb = Workbook()
    ws = wb.active
    ws.title = "DMR Report"

    # Styles
    header_font = Font(bold=True)
    yellow_fill = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
    border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'),
                    bottom=Side(style='thin'))
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.append(headers)
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = yellow_fill
        cell.border = border
        cell.alignment = center_align

    # Write Rows
    rows, trip_groups = get_dmr_rows(trips, headers, template_key, cust_name, start_idx=start_idx, return_groups=True)
    for row in rows:
        ws.append(row)

    data_start_row = 2  # Excel row 2 (1-indexed, header is row 1)
    total_rows = len(rows)

    # Apply center alignment (horizontal and vertical) and thin borders to ALL data cells
    for r_idx in range(data_start_row, data_start_row + total_rows):
        for c_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.border = border
            cell.alignment = center_align

    # Check studio columns for exact field_key lookup if applicable
    studio_col_map = {}
    if template_key and str(template_key).startswith("STUDIO_"):
        try:
            tmpl_id = int(str(template_key).replace("STUDIO_", ""))
            studio_cols = list(DmrTemplateColumn.objects.filter(template_id=tmpl_id).order_by('column_order'))
            for idx, sc in enumerate(studio_cols):
                studio_col_map[idx] = sc.field_key
        except Exception:
            pass

    # Find HBL Wise Split Cost column(s) and Transport Cost column for Idea 2 dynamic formula
    split_col_indices = []
    transport_col_idx = None

    for col_idx, h in enumerate(headers):
        h_str = str(h).strip()
        h_upper = h_str.upper()
        f_key = (studio_col_map.get(col_idx) or "").strip().lower()

        if f_key in ("hbl_wise_split_cost", "split_cost") or "SPLIT COST" in h_upper or "HBL WISE" in h_upper:
            split_col_indices.append(col_idx + 1)

        if transport_col_idx is None:
            if f_key == "tripcost" or f_key in ("transport_cost", "trip_cost"):
                transport_col_idx = col_idx + 1
            elif h_upper in (
                "TRANSPORT COST", "TRIP COST", "TRIP CHARGES", "FREIGHT CHARGES",
                "FREIGHT COST", "TRIP / FREIGHT CHARGES", "TRIP CHARGES / FREIGHT COST",
                "BASE FREIGHT", "VEHICLE FREIGHT"
            ) or ("TRANSPORT" in h_upper and "COST" in h_upper):
                transport_col_idx = col_idx + 1

    # Apply Idea 2: Dynamic Excel formula for HBL Wise Split Cost (=<TransportCostCell>/<Count>)
    if split_col_indices:
        trans_letter = get_column_letter(transport_col_idx) if transport_col_idx else None
        for start_i, end_i in trip_groups:
            first_row = data_start_row + start_i
            last_row = data_start_row + end_i
            g_cnt = max(end_i - start_i + 1, 1)

            for r_idx in range(first_row, last_row + 1):
                for sc_idx in split_col_indices:
                    cell = ws.cell(row=r_idx, column=sc_idx)
                    if trans_letter:
                        if g_cnt > 1:
                            cell.value = f"={trans_letter}{first_row}/{g_cnt}"
                        else:
                            cell.value = f"={trans_letter}{first_row}"
                    else:
                        try:
                            raw_val = rows[start_i][sc_idx - 1] if start_i < len(rows) and sc_idx - 1 < len(rows[start_i]) else 0
                            tot_val = float(raw_val) * g_cnt
                            cell.value = f"={tot_val:g}/{g_cnt}" if g_cnt > 1 else tot_val
                        except (ValueError, TypeError):
                            pass
                    cell.number_format = '0.00'

    # Check cell merging rule (Studio template toggle or EIPL fallback)
    should_merge = False
    if template_key and str(template_key).startswith("STUDIO_"):
        try:
            tmpl_id = int(str(template_key).replace("STUDIO_", ""))
            tmpl_obj = DmrTemplateMaster.objects.filter(id=tmpl_id).first()
            if tmpl_obj and tmpl_obj.merge_identical_cells:
                should_merge = True
        except Exception:
            pass
    elif cust_name and "EIPL" in str(cust_name).upper():
        should_merge = True

    if should_merge and len(rows) > 1:
        upper_headers = [str(h).strip().upper() for h in headers]

        # Merge strictly WITHIN each multi-row trip
        for start_i, end_i in trip_groups:
            if end_i <= start_i:
                continue  # Single-row trip, nothing to merge

            for col_idx, h in enumerate(upper_headers):
                f_key = studio_col_map.get(col_idx)
                if not is_dmr_column_mergeable(field_key=f_key, column_header=h):
                    continue  # Cargo line-items NEVER merge (remain individual per package row)

                ws.merge_cells(
                    start_row=data_start_row + start_i,
                    end_row=data_start_row + end_i,
                    start_column=col_idx + 1,
                    end_column=col_idx + 1
                )

    # Auto Width
    for col in ws.columns:
        max_len = 0
        for cell in col:
            try:
                if cell.value:
                    val_str = str(cell.value)
                    if val_str.startswith('='):
                        max_len = max(max_len, 10)
                    else:
                        max_len = max(max_len, len(val_str))
            except:
                pass
        ws.column_dimensions[col[0].column_letter].width = max(max_len + 3, 12)

    return wb, template_key


def _filter_trips_by_global_search(trips_qs, search_value, headers, template_key, cust_name):
    """Filter trips across all rendered columns in the DMR table, with ORM fallback for very large sets."""
    sv = (search_value or '').strip().lower()
    if not sv:
        return list(trips_qs)

    total = trips_qs.order_by().values('id').distinct().count()
    if total <= 2500:
        all_trips = list(trips_qs)
        if not all_trips:
            return []
        rows, trip_groups = get_dmr_rows(
            all_trips, headers, template_key, cust_name,
            start_idx=1, return_groups=True, consolidate_merged=True
        )
        matched = []
        for trip, (r_start, r_end) in zip(all_trips, trip_groups):
            trip_matched = False
            for r_idx in range(r_start, r_end + 1):
                if any(sv in str(cell).lower() for cell in rows[r_idx] if cell is not None):
                    trip_matched = True
                    break
            if trip_matched:
                matched.append(trip)
        return matched

    return list(trips_qs.filter(build_dmr_search_filter(search_value)).distinct())


def _get_filtered_dmr_trips(params, customer_id, dept_id, dept_name, from_loc, to_loc, customer_obj, template_id):
    """Build, filter, sort, and slice the DMR TripdetailInfo queryset to match the UI DataTable."""
    today_dt = date.today()
    default_from_date = date(today_dt.year, today_dt.month, 1).strftime('%Y-%m-%d')
    if 'from_date' in params:
        from_date = (params.get('from_date') or '').strip()
    else:
        from_date = default_from_date
    to_date = (params.get('to_date') or '').strip()
    month = params.get('month')
    year = params.get('year')
    branch = (params.get('branch') or '').strip().upper()

    qs = TripdetailInfo.objects.filter(
        BASE_DMR_Q,
    ).select_related(
        'tr_enquirynumber',
        'tr_enquirynumber__en_customername',
        'tr_enquirynumber__en_customerdepartment',
        'tr_enquirynumber__en_fromlocaion',
        'tr_enquirynumber__en_tolocation',
        'tr_consignmentnumber',
        'tr_departedlocation',
        'tr_reportedlocation',
        'tc_financestatus'
    )
    if customer_id:
        qs = qs.filter(tr_enquirynumber__en_customername_id=customer_id)

    if dept_id:
        try:
            qs = qs.filter(tr_enquirynumber__en_customerdepartment_id=int(dept_id))
        except Exception:
            qs = qs.filter(tr_enquirynumber__en_customerdepartment__icontains=str(dept_id))

    # Filter based on reported date in loading point (tr_departeddate_pickup, fallback to tr_departeddate)
    qs = apply_dmr_date_filter(qs, from_date_str=from_date, to_date_str=to_date, month=month, year=year)

    if from_loc:
        qs = qs.filter(tr_enquirynumber__en_fromlocaion_id=from_loc)
    if to_loc:
        qs = qs.filter(tr_enquirynumber__en_tolocation_id=to_loc)
    if branch in ('MAA', 'BLR'):
        qs = qs.filter(
            Q(tr_consignmentnumber__co_consignmentnumber__icontains=branch) |
            ((Q(tr_consignmentnumber__isnull=True) | Q(tr_consignmentnumber__co_consignmentnumber='')) & Q(tr_tripnumber__icontains=branch))
        )

    search_value = (params.get('search') or params.get('search[value]') or '').strip()

    cust_name = customer_obj.cu_name if customer_obj else ""
    cust_id = customer_obj.id if customer_obj else None
    headers, template_key = get_dmr_headers(
        cust_name, dept_name, from_loc, to_loc,
        customer_id=cust_id, dept_id=dept_id, template_id=template_id
    )

    try:
        start = int(params.get('start', 0))
    except (ValueError, TypeError):
        start = 0

    try:
        length = int(params.get('length', -1))
    except (ValueError, TypeError):
        length = -1

    try:
        order_col_idx = int(params.get('order[0][column]') or 0)
        order_dir = (params.get('order[0][dir]') or 'asc').lower()
    except Exception:
        order_col_idx, order_dir = 0, 'asc'

    col_header = headers[order_col_idx].strip().lower() if (0 <= order_col_idx < len(headers)) else ""

    if 'date' in col_header or not col_header or col_header in ('s.no', 'sr. no.', 'so no', 'se.no'):
        if order_dir == 'desc':
            qs = qs.order_by(DMR_EFFECTIVE_DATE_EXPR.desc(nulls_last=True))
        else:
            qs = qs.order_by(DMR_EFFECTIVE_DATE_EXPR.asc(nulls_last=True))
    elif 'consignment' in col_header or 'c-note' in col_header or 'cnote' in col_header or 'bvm job' in col_header or col_header == 'hbl no':
        from django.db.models.functions import Coalesce
        order_expr = Coalesce('tr_consignmentnumber__co_consignmentnumber', 'tr_tripnumber')
        if order_dir == 'desc':
            qs = qs.order_by(order_expr.desc())
        else:
            qs = qs.order_by(order_expr.asc())
    elif 'customer' in col_header or 'consignee' in col_header:
        if order_dir == 'desc':
            qs = qs.order_by('-tr_enquirynumber__en_customername__cu_name')
        else:
            qs = qs.order_by('tr_enquirynumber__en_customername__cu_name')
    elif 'truck' in col_header or 'vehicle' in col_header:
        if order_dir == 'desc':
            qs = qs.order_by('-tr_vehiclenumber')
        else:
            qs = qs.order_by('tr_vehiclenumber')
    else:
        if order_dir == 'desc':
            qs = qs.order_by(DMR_EFFECTIVE_DATE_EXPR.desc(nulls_last=True))
        else:
            qs = qs.order_by(DMR_EFFECTIVE_DATE_EXPR.asc(nulls_last=True))

    if search_value:
        matched_trips = _filter_trips_by_global_search(qs, search_value, headers, template_key, cust_name)
        if length != -1:
            trips = matched_trips[start : start + length]
            start_idx = start + 1
        else:
            trips = matched_trips[start:] if start > 0 else matched_trips
            start_idx = start + 1 if start > 0 else 1
    else:
        if length != -1:
            trips = list(qs[start : start + length])
            start_idx = start + 1
        else:
            trips = list(qs[start:]) if start > 0 else list(qs)
            start_idx = start + 1 if start > 0 else 1

    return trips, start_idx, from_date, month, year


@login_required(login_url='login_page')
def export_dmr_excel(request):
    customer_id = request.GET.get('customer_id') or request.GET.get('dmr_customer')
    dept_id = request.GET.get('customer_department') or request.GET.get('dept_id')
    from_loc = request.GET.get('from_location')
    to_loc = request.GET.get('to_location')

    customer_obj = None
    if customer_id:
        try:
            customer_obj = CustomerInfo.objects.get(id=customer_id)
        except CustomerInfo.DoesNotExist:
            messages.error(request, "Customer not found.")
            return redirect('trip_report')

    department = CustomerdepartmentInfo.objects.filter(id=dept_id).first() if dept_id else None
    dept_name = str(department) if department else None
    template_id = request.GET.get('dmr_template') or request.GET.get('template_id')

    trips, start_idx, _, _, _ = _get_filtered_dmr_trips(
        request.GET, customer_id, dept_id, dept_name, from_loc, to_loc, customer_obj, template_id
    )

    wb, template_key = build_dmr_excel_workbook(customer_obj, dept_id, dept_name, from_loc, to_loc, trips, start_idx=start_idx, template_id=template_id)

    excel_file = BytesIO()
    wb.save(excel_file)
    excel_file.seek(0)

    filename = f"{customer_obj.cu_name if customer_obj else 'All_Customers'}_DMR_Report.xlsx"
    response = HttpResponse(
        excel_file.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required(login_url='login_page')
def trip_send_email(request):
    if request.method != 'POST':
        messages.error(request, "Invalid request.")
        return redirect(request.META.get('HTTP_REFERER', '/'))

    customer_id = request.POST.get('customer_id') or request.POST.get('dmr_customer')
    dept_id = request.POST.get('customer_department') or request.POST.get('dept_id')
    from_loc = request.POST.get('from_location')
    to_loc = request.POST.get('to_location')
    recipient = request.POST.get('recipient', "")
    cc = request.POST.get('cc', "") or request.POST.get('cc_emails', "") or request.POST.get('cc_recipient', "")
    subject = request.POST.get('subject', "")
    message_body = request.POST.get('message', "")

    recipient_list = [x.strip() for x in recipient.split(",") if x.strip()]
    if not recipient_list:
        messages.error(request, "Please enter at least one recipient email.")
        return redirect(request.META.get('HTTP_REFERER', '/'))

    customer_obj = None
    if customer_id:
        try:
            customer_obj = CustomerInfo.objects.get(id=customer_id)
        except CustomerInfo.DoesNotExist:
            messages.error(request, "Customer not found.")
            return redirect('trip_report')

    department = CustomerdepartmentInfo.objects.filter(id=dept_id).first() if dept_id else None
    dept_name = str(department) if department else None
    template_id = request.POST.get('dmr_template') or request.POST.get('template_id')

    trips, start_idx, from_date, month, year = _get_filtered_dmr_trips(
        request.POST, customer_id, dept_id, dept_name, from_loc, to_loc, customer_obj, template_id
    )

    wb, template_key = build_dmr_excel_workbook(
        customer_obj, dept_id, dept_name, from_loc, to_loc, trips, start_idx=start_idx, template_id=template_id
    )

    excel_file = BytesIO()
    wb.save(excel_file)
    excel_file.seek(0)

    cust_label = customer_obj.cu_name if customer_obj else "All_Customers"
    cc_list = [x.strip() for x in cc.split(",") if x.strip()]
    subject = subject.strip() if subject else ""
    if not subject or "STUDIO" in subject.upper():
        subject = f"{cust_label} - DMR Report"
    message = message_body.replace("\n", "<br>")

    try:
        send_department_email(
            department='itadmin',
            subject=subject,
            message=message,
            recipient_list=recipient_list,
            attachment=excel_file,
            attachment_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            file_name=f"{cust_label}_DMR_Report.xlsx",
            cc_list=cc_list
        )
        # Log DMR send in DmrInfo table (requires customer_obj)
        if customer_obj:
            try:
                log_month = int(month) if (month and str(month).isdigit() and int(month) > 0) else None
                log_year = int(year) if (year and str(year).isdigit() and int(year) > 0) else None
                if not log_month and from_date:
                    try:
                        parsed_dt = datetime.strptime(from_date, "%Y-%m-%d").date()
                        log_month = parsed_dt.month
                        log_year = parsed_dt.year
                    except Exception:
                        pass
                from ..sub_models.DmrInfo_report import DmrInfo
                DmrInfo.objects.create(
                    dmr_customer=customer_obj,
                    dmr_department=department if isinstance(department, CustomerdepartmentInfo) else None,
                    dmr_month=log_month,
                    dmr_year=log_year,
                    dmr_recipient=", ".join(recipient_list),
                    dmr_cc=", ".join(cc_list),
                    dmr_subject=subject,
                    dmr_trip_count=len(trips),
                    dmr_sent_by=request.user if (request.user and request.user.is_authenticated) else None
                )
            except Exception as log_err:
                print(f"Error logging DMR send: {log_err}")

        messages.success(request, "DMR Report sent successfully.")
    except Exception as e:
        messages.error(request, f"Failed to send email. Please check server configuration. Error: {str(e)}")

    return redirect(request.META.get('HTTP_REFERER', '/'))


@login_required(login_url='login_page')
def get_dmr_email_details(request):
    customer_id = request.GET.get("customer_id")
    department_id = request.GET.get("department_id")
    department_name = request.GET.get("department_name")
    if not customer_id: return JsonResponse({'status': False})

    qs = Emailmaster.objects.filter(em_Customer_name_id=customer_id)
    if department_id:
        dept_qs = qs.filter(em_customerdepartment_id=department_id)
        if dept_qs.exists():
            qs = dept_qs
    elif department_name:
        dept_qs = qs.filter(em_customerdepartment__ct_customerdepartment__iexact=str(department_name).strip())
        if dept_qs.exists():
            qs = dept_qs
    else:
        top_dept = TripdetailInfo.objects.filter(
            tr_enquirynumber__en_customername_id=customer_id
        ).exclude(tr_enquirynumber__en_customerdepartment=None).values(
            'tr_enquirynumber__en_customerdepartment_id'
        ).annotate(c=Count('id')).order_by('-c').first()
        if top_dept and top_dept['tr_enquirynumber__en_customerdepartment_id']:
            cand = top_dept['tr_enquirynumber__en_customerdepartment_id']
            dept_qs = qs.filter(em_customerdepartment_id=cand)
            if dept_qs.exists():
                qs = dept_qs

    # Filter for Report email type if available (Email Type = 'For Report')
    report_qs = qs.filter(em_emailtype__email_type__icontains='Report')
    if report_qs.exists():
        qs = report_qs

    email_obj = qs.order_by('-em_updated_at', '-id').first()
    if not email_obj or (not email_obj.em_to_names and not email_obj.em_cc_names):
        return JsonResponse({'status': False})

    return JsonResponse({
        'status': True,
        'to_mail': email_obj.em_to_names or '',
        'cc_mail': email_obj.em_cc_names or ''
    })


def get_dmr_template(customer_name, dept_name):
    # Backward compatibility wrapper
    h, k = get_dmr_headers(customer_name, dept_name, None, None)
    return h


@login_required(login_url='login_page')
def trip_report_ajax(request):
    """AJAX endpoint for DataTables server-side processing for the DMR/trip report.

    Accepts the same filters as `trip_report` (dmr_customer, customer_department, month, year,
    from_location, to_location) via GET and standard DataTables parameters (draw, start, length,
    order, search[value]). Returns JSON with draw, recordsTotal, recordsFiltered and data rows
    (each row is a list matching the headers returned by get_dmr_headers).
    """
    try:
        draw = int(request.GET.get('draw') or 1)
        start = int(request.GET.get('start') or 0)
        length = int(request.GET.get('length') or 10)
    except Exception:
        draw, start, length = 1, 0, 10

    # Filters (same names as used in trip_report form)
    customer_id = request.GET.get('dmr_customer')
    dept_id = request.GET.get('customer_department')
    today_dt = date.today()
    default_from_date = date(today_dt.year, today_dt.month, 1).strftime('%Y-%m-%d')
    if 'from_date' in request.GET:
        from_date = (request.GET.get('from_date') or '').strip()
    else:
        from_date = default_from_date
    to_date = (request.GET.get('to_date') or '').strip()
    selected_month = request.GET.get('month')
    selected_year = request.GET.get('year')
    from_loc = request.GET.get('from_location')
    to_loc = request.GET.get('to_location')
    branch = (request.GET.get('branch') or '').strip().upper()
    search_value = request.GET.get('search[value]', '').strip()

    # Base queryset
    trips = TripdetailInfo.objects.filter(
        BASE_DMR_Q
    ).select_related(
        'tr_enquirynumber',
        'tr_enquirynumber__en_customername',
        'tr_enquirynumber__en_customerdepartment',
        'tr_enquirynumber__en_fromlocaion',
        'tr_enquirynumber__en_tolocation',
        'tr_consignmentnumber',
        'tr_departedlocation',
        'tr_reportedlocation',
        'tc_financestatus'
    )

    if customer_id:
        trips = trips.filter(tr_enquirynumber__en_customername_id=customer_id)
    if dept_id:
        trips = trips.filter(tr_enquirynumber__en_customerdepartment_id=dept_id)

    # Filter based on reported date in loading point (tr_departeddate_pickup, fallback to tr_departeddate)
    trips = apply_dmr_date_filter(trips, from_date_str=from_date, to_date_str=to_date, month=selected_month, year=selected_year)

    if from_loc:
        trips = trips.filter(tr_enquirynumber__en_fromlocaion_id=from_loc)
    if to_loc:
        trips = trips.filter(tr_enquirynumber__en_tolocation_id=to_loc)
    if branch in ('MAA', 'BLR'):
        trips = trips.filter(
            Q(tr_consignmentnumber__co_consignmentnumber__icontains=branch) |
            ((Q(tr_consignmentnumber__isnull=True) | Q(tr_consignmentnumber__co_consignmentnumber='')) & Q(tr_tripnumber__icontains=branch))
        )

    # Determine headers/template_key for this filter set (use customer/dept names if available)
    cust_name = ''
    dept_name = ''
    if customer_id:
        try:
            cust_name = CustomerInfo.objects.get(id=customer_id).cu_name
        except Exception:
            cust_name = ''
    if dept_id:
        try:
            dept_name = CustomerdepartmentInfo.objects.get(id=dept_id).ct_customerdepartment
        except Exception:
            dept_name = ''

    template_id = request.GET.get('dmr_template') or request.GET.get('template_id')
    headers, template_key = get_dmr_headers(cust_name, dept_name, from_loc, to_loc, customer_id=customer_id, dept_id=dept_id, template_id=template_id)

    # Ordering: simple mapping (if provided). Default to Date ascending
    try:
        order_col_idx = int(request.GET.get('order[0][column]') or 0)
        order_dir = request.GET.get('order[0][dir]', 'asc').lower()
    except Exception:
        order_col_idx, order_dir = 0, 'asc'

    col_header = headers[order_col_idx].strip().lower() if (0 <= order_col_idx < len(headers)) else ""

    if 'date' in col_header or not col_header or col_header in ('s.no', 'sr. no.', 'so no', 'se.no'):
        if order_dir == 'desc':
            trips = trips.order_by(DMR_EFFECTIVE_DATE_EXPR.desc(nulls_last=True))
        else:
            trips = trips.order_by(DMR_EFFECTIVE_DATE_EXPR.asc(nulls_last=True))
    elif 'consignment' in col_header or 'c-note' in col_header or 'cnote' in col_header or 'bvm job' in col_header or col_header == 'hbl no':
        from django.db.models.functions import Coalesce
        order_expr = Coalesce('tr_consignmentnumber__co_consignmentnumber', 'tr_tripnumber')
        if order_dir == 'desc':
            trips = trips.order_by(order_expr.desc())
        else:
            trips = trips.order_by(order_expr.asc())
    elif 'customer' in col_header or 'consignee' in col_header:
        if order_dir == 'desc':
            trips = trips.order_by('-tr_enquirynumber__en_customername__cu_name')
        else:
            trips = trips.order_by('tr_enquirynumber__en_customername__cu_name')
    elif 'truck' in col_header or 'vehicle' in col_header:
        if order_dir == 'desc':
            trips = trips.order_by('-tr_vehiclenumber')
        else:
            trips = trips.order_by('tr_vehiclenumber')
    else:
        if order_dir == 'desc':
            trips = trips.order_by(DMR_EFFECTIVE_DATE_EXPR.desc(nulls_last=True))
        else:
            trips = trips.order_by(DMR_EFFECTIVE_DATE_EXPR.asc(nulls_last=True))

    records_total = trips.order_by().values('id').distinct().count()

    # Search filtering across all rendered columns
    if search_value:
        matched_trips = _filter_trips_by_global_search(trips, search_value, headers, template_key, cust_name)
        records_filtered = len(matched_trips)
        if length != -1:
            paginated = matched_trips[start:start + length]
        else:
            paginated = matched_trips[start:]
    else:
        records_filtered = records_total
        if length != -1:
            paginated = list(trips[start:start + length])
        else:
            paginated = list(trips[start:])

    # Build rows for current page (consolidate_merged=True respects template merge_identical_cells toggle)
    data_rows = get_dmr_rows(paginated, headers, template_key, cust_name, start_idx=start + 1, consolidate_merged=True)

    # If client only requested headers (to validate column mapping), return headers without full payload
    if request.GET.get('header_only') in ('1', 'true', 'True'):
        return JsonResponse({
            'headers': headers,
            'recordsFiltered': records_filtered,
        })

    return JsonResponse({
        'draw': draw,
        'recordsTotal': records_total,
        'recordsFiltered': records_filtered,
        'data': data_rows,
        'headers': headers,
    })


@login_required(login_url='login_page')
def get_customer_templates_ajax(request):
    customer_id = request.GET.get('customer_id')
    if not customer_id:
        return JsonResponse({'templates': []})
    try:
        templates = list(DmrTemplateMaster.objects.filter(customer_id=customer_id, is_active=True).values('id', 'template_name'))
        return JsonResponse({'templates': templates})
    except Exception:
        return JsonResponse({'templates': []})


