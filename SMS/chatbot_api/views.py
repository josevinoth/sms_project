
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
import logging
logger = logging.getLogger(__name__)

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

# Ollama AI response with conversation memory
def get_ollama_reply(message, domain, history=None):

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
        return result["message"]["content"].strip()

    except requests.exceptions.Timeout:

        logger.warning("Ollama Timeout Error")

        return get_ollama_fallback(domain)

    except requests.exceptions.ConnectionError:

        logger.warning("Ollama Connection Error")

        return get_ollama_fallback(domain)

    except requests.exceptions.RequestException:

        logger.exception("Ollama Request Error")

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
            "tms" in message_lower
            and any(word in message_lower for word in ["enquiry", "enquiries"])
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
    except Exception:
        logger.exception("Chatbot Usage Logging Error")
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

            except Exception:
                logger.exception("AI Query Pipeline Fallback Error")

        # Layer 3: Ollama tool-calling agent, then plain Ollama fallback
        if reply is None:
            history = request.session.get("bvm_chat_history", [])

            if not isinstance(history, list):
                history = []

            from .services.llm_agent import run_agent

            reply = run_agent(
                message,
                user=request.user,
                history=history,
            )
            if reply is None:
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

    except Exception:
        logger.exception("Chatbot Error")


        return JsonResponse(
            {"reply": "Something went wrong. Please try again."},
            status=500
        )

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

