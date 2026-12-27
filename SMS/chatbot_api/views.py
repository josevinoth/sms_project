from django.core.cache import cache
import hashlib
import requests
import json

from sms_app.models import (
    User_extInfo,
    TripdetailInfo,
    Trip_closure_files_Info,
    TransInvoiceInfo,
)
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt

# Employee Management Handler
from .domain_handlers.employee_handler import (
    get_employee_count_reply,
    is_employee_count_question,
    is_employee_search_question,
    search_employee,
)


# Warehouse Management Handler
from .domain_handlers.wms_handler import handle_wms_query

# PMS Handler
from .domain_handlers.pms_handler import handle_pms_query
from .domain_handlers.tms_handler import handle_tms_query
# ams

from .domain_handlers.ams_handler import handle_ams_query
# SMS Handler
from .domain_handlers.sms_handler import handle_sms_query

#report

from .domain_handlers.report_handler import (is_report_query,handle_report_query,)
from django.http import HttpResponse, HttpResponseNotFound, Http404
from django.contrib.auth.decorators import login_required
from io import BytesIO

from .domain_handlers.fms_handler import (
    handle_fms_query,
    is_fms_query,
)

import openpyxl
from openpyxl.styles import Font

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404

from sms_app.models import CustomerInfo
from sms_app.sub_views.customer_enquiry_view import get_customer_context

from sms_app.sub_views.dmr_report_view import (
    BASE_DMR_Q,
    DMR_EFFECTIVE_DATE_EXPR,
    apply_dmr_date_filter,
    build_dmr_excel_workbook,
)
from chatbot_api.models import ChatHistory
from django.views.decorators.http import require_GET
from .models import ChatHistory, ChatConversation, ChatbotUsageLog

import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from the project root .env file
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")
OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "60"))
# All supported domains
DOMAIN_NAMES = {
    "ams": "Asset Management System",
    "ems": "Employee Management System",
    "fms": "Finance Management System",
    "pms": "Packaging Management System",
    "wms": "Warehouse Management System",
    "sms": "Sales Management System",
    "tms": "Transport Management System",
    "reports": "Reports",
}
# Domain-wise questions and answers
DOMAIN_FAQS = {
    "ams": {
        "asset": "Ask me about assets, vendors, customers and branches.",
    },
    "ems": {
        "employee": "Ask me about employee information and departments.",
    },
    "fms": {
        "finance": "Ask me about finance-related information.",
    },
    "pms": {
        "project": "Ask me about packaging management information.",
    },
    "wms": {
        "warehouse": "Ask me about warehouse goods, gate-in and dispatch.",
    },
    "sms": {
        "sales": "Ask me about sales management information.",
    },
    "tms": {
        "transport": "Ask me about trips, vehicles, drivers, allocations and settlements.",
},
}

def get_ollama_fallback(domain):
    """
    Return module-specific help when Ollama is unavailable.
    """

    fallback_messages = {
        "ams": (
            "I can help you with the Asset Management System.\n\n"
            "You can ask questions such as:\n"
            "• How many assets are available?\n"
            "• Show vendor information.\n"
            "• How many customers are registered?"
        ),

        "ems": (
            "I can help you with the Employee Management System.\n\n"
            "You can ask questions such as:\n"
            "• How many employees are there?\n"
            "• Search for an employee.\n"
            "• Show department-wise employee counts."
        ),

        "fms": (
            "I can help you with the Finance Management System.\n\n"
            "You can ask questions about finance-related operations."
        ),

        "pms": (
            "I can help you with the Packaging Management System.\n\n"
            "You can ask questions about packaging management operations."
        ),

        "tms": (
            "I can help you with the Transport Management System.\n\n"
            "You can ask questions such as:\n"
            "• Show the latest trips.\n"
            "• Find vehicle information.\n"
            "• Show pending PODs."
        ),

        "wms": (
            "I can help you with the Warehouse Management System.\n\n"
            "You can ask questions such as:\n"
            "• How many warehouse goods are available?\n"
            "• Show gate-in records.\n"
            "• Show dispatch information."
        ),

        "sms": (
            "I can help you with the Sales Management System.\n\n"
            "You can ask questions such as:\n"
            "• How many sales records are there?\n"
            "• Show sales status summary.\n"
            "• How many customers are registered?"
        )
    }

    return fallback_messages.get(
        domain,
        "The AI assistant is temporarily unavailable. "
        "Please try again later."
    )

# Ollama AI response with conversation memory and caching
def get_ollama_reply(message, domain, history=None):
    print("CACHE MESSAGE:", repr(message))
    print("CACHE HISTORY:", repr(history))
    # Create a unique cache key using model, domain, question and history
    cache_data = {
        "model": OLLAMA_MODEL,
        "domain": domain,
        "message": message.strip().lower(),
        "history": (history or [])[-4:],
    }

    cache_string = json.dumps(
        cache_data,
        sort_keys=True,
        default=str
    )

    cache_hash = hashlib.md5(
        cache_string.encode("utf-8")
    ).hexdigest()

    cache_key = f"bvm_ollama_{cache_hash}"

    # Check whether a response already exists in cache
    cached_reply = cache.get(cache_key)

    if cached_reply is not None:
        print("CHATBOT CACHE HIT:", cache_key)
        return cached_reply

    print("CHATBOT CACHE MISS:", cache_key)

    prompt = f"""
    You are the official AI assistant for BVM Management System.

    BVM is a Business Management System.

    Modules:
    1. AMS - Asset Management System:
    Assets, vendors, customers and branches.

    2. EMS - Employee Management System:
    Employees and departments.

    3. FMS - Finance Management System:
    Finance-related operations.

    4. PMS - Packaging Management System:
    Packaging management operations.

    5. TMS - Transport Management System:
    Trips, vehicles, drivers and settlements.

    6. WMS - Warehouse Management System:
    Warehouse goods, gate-in and dispatch.

    7. SMS - Sales Management System:
    Sales management operations.

    Instructions:
    - Answer in simple English.
    - Keep answers short and useful.
    - Prefer 3-5 bullet points.
    - Avoid unnecessary explanations.
    - Use previous conversation to understand follow-up questions.
    - Never invent actual company data.
    - Do not claim features that are not established.
    - If the user asks about benefits, explain relevant benefits.

    Current domain: {DOMAIN_NAMES[domain]}
    """

    messages = [
        {
            "role": "system",
            "content": prompt
        }
    ]

    if history:
        messages.extend(history[-4:])

    messages.append({
        "role": "user",
        "content": message
    })

    try:

        response = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "keep_alive": "10m",

                "options": {
                    "num_predict": 180,
                    "num_ctx": 2048,
                    "temperature": 0.3
                }
            },

            timeout=OLLAMA_TIMEOUT
        )

        response.raise_for_status()

        result = response.json()

        reply = result["message"]["content"].strip()

        # Cache successful responses for 30 minutes
        if reply:
            cache.set(
                cache_key,
                reply,
                timeout=1800
            )

        return reply

    except requests.exceptions.Timeout:
        print("Ollama Timeout Error")
        return get_ollama_fallback(domain)

    except requests.exceptions.ConnectionError:
        print("Ollama Connection Error")
        return get_ollama_fallback(domain)

    except requests.exceptions.RequestException as error:
        print("Ollama Request Error:", error)
        return get_ollama_fallback(domain)

# Normalize domain names
def normalize_domain(domain):

    domain = domain.lower().strip()

    aliases = {
        "ams": "ams",
        "asset management system": "ams",

        "ems": "ems",
        "employee management system": "ems",

        "fms": "fms",
        "finance management system": "fms",

        "pms": "pms",
        "packaging management system": "pms",

        "wms": "wms",
        "warehouse management system": "wms",

        "sms": "sms",
        "sales management system": "sms",

        "tms": "tms",
        "transport management system": "tms",
    }

    return aliases.get(domain, domain)


# Domain-based responses
def get_domain_reply(
            domain,
            message,
            is_staff=False,
            request=None,
            conversation=None,
            export_data=None
    ):

    message = message.lower().strip()

    if domain not in DOMAIN_NAMES:
        return "Sorry, this domain is not configured yet."

    if not message:
        return "Please enter a message."

    # 1. Greetings
    greetings = [
        "hi", "hello", "hey",
        "good morning", "good afternoon", "good evening"
    ]

    if message in greetings or message.split()[0] in greetings:
        return (
            f"Hello! Welcome to {DOMAIN_NAMES[domain]} Support. "
            "How can I help you today?"
        )

    # 2. Help
    if message in ["help", "what can you do"] or message.startswith("help me"):
        topics = list(DOMAIN_FAQS[domain].keys())
        return (
            f"Welcome to {DOMAIN_NAMES[domain]} Support! "
            f"I can help you with: {', '.join(topics)}. "
            "Please ask your question."
        )


    # REPORTS - PRIORITY ROUTING
    # Must execute before AMS/TMS because report queries can be asked from any tab.
    if domain != "reports" and is_report_query(message):
        return handle_report_query(
            message,
            request,
            is_admin=is_staff
        )

    if domain == "reports":
        print("REPORTS PRIORITY HIT:", message)

        if is_report_query(message):
            return handle_report_query(
                message,
                request,
                is_admin=is_staff
            )

        return (
            "Welcome to Reports! You can ask for "
            "POD, Customer Invoice and Goods Movement / DMR reports."
        )

    # TMS customer ranking - PRIORITY ROUTING
    if (
            "top" in message
            and "customer" in message
            and "trip" in message
            and "month" in message
    ):
        tms_reply = handle_tms_query(
            message,
            is_staff=is_staff,
            export_data=export_data
        )

        if tms_reply is not None:
            return tms_reply

    # TMS branch-wise pending POD ranking - PRIORITY ROUTING
    if (
            "branch" in message
            and "pod" in message
            and any(
        word in message
        for word in ["pending", "most", "highest"]
    )
    ):
        tms_reply = handle_tms_query(
            message,
            is_staff=is_staff,
            export_data=export_data
        )

        if tms_reply is not None:
            return tms_reply

    # 5. AMS - Asset Management System
    ams_keywords = [
        "asset",
        "assets",
        "asset management",
        "vendor",
        "vendors",
        "vendor management",
        "customer",
        "customers",
        "customer claims",
        "customer management",
        "branch",
        "branches",
    ]

    if domain == "ams" or any(
            keyword in message.lower()
            for keyword in ams_keywords
    ):
        ams_reply = handle_ams_query(message, is_staff=is_staff)

        if ams_reply is not None:
            return ams_reply

    # TMS individual enquiry search - PRIORITY ROUTING
    tms_individual_enquiry_keywords = [
        "enquiry details",
        "show enquiry",
        "find enquiry",
        "search enquiry",
    ]

    if any(keyword in message for keyword in tms_individual_enquiry_keywords):
        print("TMS INDIVIDUAL ENQUIRY PRIORITY HIT:", message)

        tms_reply = handle_tms_query(
            message,
            is_staff=is_staff,
            export_data=export_data
        )

        if tms_reply is not None:
            return tms_reply

    # TMS enquiry count and status - PRIORITY ROUTING
    tms_enquiry_keywords = [
        "show enquiries by status",
        "show enquiry by status",
        "enquiries by status",
        "enquiry status",
        "status wise enquiries",
        "status-wise enquiries",
        "how many enquiries",
        "total enquiries",
        "enquiry count",
        "enquiries are there",
        "enquiry details",
        "show enquiry",
        "find enquiry",
        "search enquiry",
        "vehicle allocation details",
        "show vehicle allocation",
        "find vehicle allocation",
        "vehicle allotment details",
        "show vehicle allotment",
        "find vehicle allotment",
    ]

    if any(keyword in message for keyword in tms_enquiry_keywords):

        tms_reply = handle_tms_query(
            message,
            is_staff=is_staff
        )

        if tms_reply is not None:
            return tms_reply

    # Explicit TMS enquiry queries should not be handled by SMS
    message_lower = message.lower()

    is_tms_enquiry = (
            domain == "tms"
            and any(
        word in message_lower
        for word in ["enquiry", "enquiries"]
    )
    )

    is_tms_enquiry_followup = (
            request.session.get("chatbot_last_model") == "sms_app.EnquirynoteInfo"
            and any(
        word in message_lower.split()
        for word in ["their", "them", "those", "these"]
    )
    )

    # 6. SMS - Shipment Management System
    sms_keywords = [
        "consignment goods",
        "goods details",
        "goods information",
        "find goods",
        "shipment goods",
        "consignments for customer",
        "consignments belong",
        "consignments for",
        "shipment details for customer",
        "consignments of",
        "consignments by status",
        "consignment status summary",
        "status wise consignments",
        "how many consignments are completed",
        "how many consignments are in progress",
        "enquiry",
        "enquiries",
        "consignment goods records",
        "how many consignment goods",
    ]

    if not (is_tms_enquiry or is_tms_enquiry_followup) and (
            domain == "sms" or any(
        keyword in message for keyword in sms_keywords
    )
    ):
        sms_reply = handle_sms_query(message, is_staff=is_staff)

        if sms_reply is not None:
            return sms_reply

    # 7. TMS - Transport Management System
    tms_keywords = [
        "trip",
        "vehicle",
        "vehicle allotment",
        "vehicle allocation",
        "consignment",
        "driver",
        "driving licence",
        "driving license",
        "licence expiry",
        "license expiry",
        "transportation",
        "tms",
        "available vehicle",
        "available vehicles",
        "which vehicles are available",
        "vehicle availability",
        "active trips",
        "ongoing trips",
        "active vehicles",
        "inactive vehicles",
        "vehicles by status",
        "vehicle status",
        "how many active vehicles",
        "how many inactive vehicles",
        "enquiry",
        "enquiries",
    ]

    if domain == "tms" or any(
        keyword in message
        for keyword in tms_keywords
    ):
        tms_reply = handle_tms_query(
            message,
            is_staff=is_staff,
            export_data=export_data
        )

        if tms_reply is not None:
            return tms_reply

    # 8. WMS - Warehouse Management System
    wms_keywords = [
        "warehouse",
        "goods",
        "stock",
        "gate-in",
        "gate in",
        "gatein",
        "dispatch",
        "inventory",
    ]

    if domain == "wms" or any(
        keyword in message for keyword in wms_keywords
    ):
        wms_reply = handle_wms_query(message, is_staff=is_staff)

        if wms_reply is not None:
            return wms_reply

    # 9. PMS - Project Management System
    pms_keywords = [
        "pms",
        "application",
        "task",
        "timesheet",
        "petty cash",
        "expense",
    ]

    if domain == "pms" or any(
        keyword in message for keyword in pms_keywords
    ):
        pms_reply = handle_pms_query(message, is_staff=is_staff)

        if pms_reply is not None:
            return pms_reply

    # FMS - Finance Management System
    if domain == "fms" or is_fms_query(message):

        fms_reply = handle_fms_query(
            message,
            is_staff=is_staff
        )

        if fms_reply is not None:
            return fms_reply

    # 10. Employee Management
    if domain == "ems" and is_employee_count_question(message):
        return get_employee_count_reply(message)

    if domain == "ems" and is_employee_search_question(message):
        if not is_staff:
            return (
                "Access restricted. Only admin or staff users "
                "can search individual employee details."
            )

        return search_employee(message, is_staff)

    if domain == "ems" and ( "employee" in message or "employees" in message
        ):
        return (
            "Employee Management helps manage employee details, "
            "attendance and employee information. "
            "You can also ask for the total employee count."
        )





# Check BVM Admin permission
def get_user_admin_permission(user):

    # Django staff and superuser permissions
    if user.is_staff or user.is_superuser:
        return True

    # Check BVM application role
    user_info = User_extInfo.objects.select_related(
        "emp_role"
    ).filter(
        user=user
    ).first()

    if user_info and user_info.emp_role:

        role_name = str(user_info.emp_role).strip().lower()

        if role_name == "admin":
            return True

    return False


# Chatbot API
def log_chatbot_usage(user, question, domain, reply, status):
    try:
        ChatbotUsageLog.objects.create(
            user=user,
            question=question,
            domain=domain,
            bot_response=reply,
            status=status
        )
    except Exception as error:
        print("Chatbot Usage Logging Error:", error)

@csrf_exempt
@require_POST
def chatbot_response(request):
    try:
        if not request.user.is_authenticated:
            return JsonResponse(
                {"reply": "Please log in to use the chatbot."},
                status=401
            )

        data = json.loads(request.body)

        message = data.get("message", "").strip()
        domain = data.get("domain", "").strip()
        conversation_id = data.get("conversation_id")

        domain = normalize_domain(domain)

        if not message:
            return JsonResponse(
                {"reply": "Please enter a message."},
                status=400
            )

        if domain not in DOMAIN_NAMES:
            return JsonResponse(
                {"reply": "Invalid domain. Please select a valid domain."},
                status=400
            )

        # Get existing conversation, if provided
        conversation = None

        if conversation_id not in (None, ""):
            try:
                conversation = ChatConversation.objects.filter(
                    id=conversation_id,
                    user=request.user
                ).first()
            except (ValueError, TypeError):
                conversation = None

            if not conversation:
                return JsonResponse(
                    {"reply": "Conversation not found."},
                    status=404
                )

        is_staff = get_user_admin_permission(request.user)
        if conversation is None:
            conversation = ChatConversation.objects.create(
                user=request.user,
                title=message[:60] or "New Chat"
            )

        export_data = {}

        reply = get_domain_reply(
            domain,
            message,
            is_staff=is_staff,
            request=request,
            conversation=conversation,
            export_data=export_data
        )
        # Track chatbot response status
        if reply is None:
            usage_status = None

        elif reply in [
            (
                    "AMS (Asset Management System) manages asset records, "
                    "asset assignments and servicing information."
            ),
            (
                    "Employee Management helps manage employee details, "
                    "attendance and employee information. "
                    "You can also ask for the total employee count."
            )
        ]:
            usage_status = "fallback"

        else:
            usage_status = "answered"

        # Layer 2: Dynamic AI pipeline fallback
        if reply is None and is_staff:
            try:
                from sms_app.chatbot.chatbot_views import (
                    chatbot_response as ai_chatbot_response
                )

                ai_http_resp = ai_chatbot_response(request)

                if ai_http_resp.status_code == 200:
                    ai_payload = json.loads(
                        ai_http_resp.content.decode("utf-8")
                    )

                    ai_answer = ai_payload.get("answer", "")

                    if ai_answer and not ai_answer.startswith((
                        "I'm sorry, I couldn't understand",
                        "Something went wrong.",
                    )):
                        reply = ai_answer
                        usage_status = "answered"
                        ai_export_data = ai_payload.get("export_data")

                        if isinstance(ai_export_data, dict) and ai_export_data.get("rows"):
                            export_data.update(ai_export_data)

            except Exception as ai_error:
                print("AI Query Pipeline Fallback Error:", ai_error)

        # Layer 3: Ollama fallback with session memory
        if reply is None:
            history = request.session.get("bvm_chat_history", [])

            if not isinstance(history, list):
                history = []

            reply = get_ollama_reply(
                message,
                domain,
                history
            )
            if reply.startswith((
                    "I'm unable to connect",
                    "Unable to connect",
                    "The AI assistant is taking longer",
                    "The AI assistant encountered"
            )):
                usage_status = "unanswered"
            else:
                usage_status = "fallback"

            if not reply.startswith((
                "I'm unable to connect",
                "Unable to connect",
                "The AI assistant is taking longer",
                "The AI assistant encountered"
            )):
                history.append({
                    "role": "user",
                    "content": message
                })

                history.append({
                    "role": "assistant",
                    "content": reply
                })

                request.session["bvm_chat_history"] = history[-10:]
                request.session.modified = True

        print("========== FINAL CHATBOT REPLY ==========")
        print(reply)
        print("==========================================")

        # Create a new conversation if no existing conversation
        if conversation is None:
            conversation = ChatConversation.objects.create(
                user=request.user,
                title=message[:60] or "New Chat"
            )

        # Save chatbot usage log
        if usage_status is None:
            usage_status = "unanswered"

        log_chatbot_usage(
            user=request.user,
            question=message,
            domain=domain,
            reply=reply,
            status=usage_status
        )

        # Save the message pair under the conversation
        ChatHistory.objects.create(
            conversation=conversation,
            user=request.user,
            user_message=message,
            bot_reply=reply
        )

        # Update conversation's latest activity time
        conversation.save()

        return JsonResponse({
            "reply": reply,
            "domain": domain,
            "domain_name": DOMAIN_NAMES[domain],
            "conversation_id": conversation.id,
            "export_data": export_data if export_data.get("rows") else None
        })

    except json.JSONDecodeError:
        return JsonResponse(
            {"reply": "Invalid JSON request."},
            status=400
        )

    except Exception as error:
        print("Chatbot Error:", error)

        return JsonResponse(
            {"reply": "Something went wrong. Please try again."},
            status=500
        )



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


# Chat History API
@require_GET
def chatbot_chat_history(request):

    if not request.user.is_authenticated:
        return JsonResponse({
            "reply": "Please log in to view chat history."
        }, status=401)

    conversation_id = request.GET.get("conversation_id")

    # Mode 1: Load messages from one selected conversation
    if conversation_id:

        try:
            conversation = ChatConversation.objects.get(
                id=conversation_id,
                user=request.user
            )
        except (ChatConversation.DoesNotExist, ValueError, TypeError):
            return JsonResponse({
                "reply": "Conversation not found."
            }, status=404)

        chats = ChatHistory.objects.filter(
            user=request.user,
            conversation=conversation
        ).order_by("created_at")

        history = [
            {
                "user_message": chat.user_message,
                "bot_reply": chat.bot_reply,
                "created_at": chat.created_at.isoformat()
            }
            for chat in chats
        ]

        return JsonResponse({
            "conversation_id": conversation.id,
            "title": conversation.title,
            "history": history
        })

    # Mode 2: Load conversation list
    conversations = ChatConversation.objects.filter(
        user=request.user
    ).order_by("-updated_at")

    conversation_list = [
        {
            "id": conversation.id,
            "title": conversation.title,
            "created_at": conversation.created_at.isoformat(),
            "updated_at": conversation.updated_at.isoformat()
        }
        for conversation in conversations
    ]

    return JsonResponse({
        "conversations": conversation_list
    })
