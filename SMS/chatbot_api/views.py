
import requests
import json

from sms_app.models import User_extInfo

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

# All supported domains
DOMAIN_NAMES = {
    "fms": "Fleet Management System",
    "pms": "Project Management System",
    "sms": "Sales Management System",
    "tms": "Transport Management System",
    "wms": "Warehouse Management System",
    "fleet": "Fleet Management",
    "customer": "Customer Services",
}


# Domain-wise questions and answers
DOMAIN_FAQS = {
    "fms": {
        "vehicle": "FMS helps manage vehicles, vehicle details, vehicle availability and vehicle operations.",
        "driver": "FMS helps manage driver details, driver assignments and driver information.",
        "fuel": "Fuel management helps monitor fuel consumption and fuel expenses.",
        "maintenance": "Vehicle maintenance helps track service schedules, repairs and maintenance records.",
        "trip": "Trip management helps track vehicle trips, routes and trip details.",
        "report": "FMS reports help monitor vehicle usage, fuel expenses and fleet performance.",
    },

    "pms": {
        "project": "PMS helps create, manage and monitor projects.",
        "task": "Task management helps assign tasks, track progress and manage deadlines.",
        "team": "Team management helps organize team members and assign project responsibilities.",
        "deadline": "Project deadlines help teams complete tasks within the planned time.",
        "report": "Project reports help track project progress, completed tasks and pending work.",
    },

    "sms": {
        "shipment": "SMS helps manage sales activities, sales records and sales performance.",
        "customer": "Customer management helps maintain customer details and customer records.",
        "order": "Order management helps track customer orders and order status.",
        "payment": "Payment management helps monitor payment details and transaction records.",
        "report": "Sales reports help analyze sales performance and business transactions.",
    },

    "tms": {
        "transport": "TMS helps manage transportation operations and transport activities.",
        "route": "Route management helps plan and manage transportation routes.",
        "vehicle": "TMS helps manage transport vehicles and vehicle assignments.",
        "delivery": "Delivery tracking helps monitor delivery status and transportation progress.",
        "driver": "TMS helps manage driver information and driver assignments.",
        "report": "Transport reports help monitor trips, deliveries and transport performance.",
    },

    "wms": {
        "warehouse": "WMS helps manage warehouse operations and inventory.",
        "stock": "Stock management helps monitor available stock and stock movements.",
        "inventory": "Inventory management helps track products and inventory quantities.",
        "product": "WMS helps manage product information and warehouse products.",
        "order": "Warehouse order management helps track incoming and outgoing orders.",
        "report": "Warehouse reports help monitor stock levels and warehouse activities.",
    },

    "fleet": {
        "vehicle": "Fleet Management helps manage vehicles and fleet operations.",
        "driver": "Fleet Management helps manage driver details and assignments.",
        "fuel": "Fleet Management helps monitor fuel usage and fuel expenses.",
        "maintenance": "Fleet maintenance helps track vehicle servicing and repair records.",
        "tracking": "Vehicle tracking helps monitor vehicle locations and fleet movements.",
    },

    "customer": {
        "customer": "Customer Services helps manage customer information and customer requests.",
        "booking": "Booking management helps maintain and track customer bookings.",
        "delivery": "Delivery status helps customers check delivery progress.",
        "complaint": "Customer support helps manage complaints and customer service requests.",
        "payment": "Payment support helps customers understand payment-related information.",
    },
}


# Ollama AI response with conversation memory
def get_ollama_reply(message, domain, history=None):

    prompt = f"""
    You are the official AI assistant for BVM Management System.

    BVM is a Business Management System.

    Modules:
    1. FMS - Fleet Management System:
       Vehicles, drivers, fuel and maintenance.

    2. PMS - Project Management System:
       Projects, tasks, teams and progress.

    3. SMS - Shipment Management System:
       Sales, customers, orders and payments.

    4. TMS - Transport Management System:
       Transportation, routes, vehicles and deliveries.

    5. WMS - Warehouse Management System:
       Warehouses, stock and inventory.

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
            "http://localhost:11434/api/chat",

            json={
                "model": "qwen2.5:1.5b",
                "messages": messages,
                "stream": False,
                "keep_alive": "10m",

                "options": {
                    "num_predict": 180,
                    "num_ctx": 2048,
                    "temperature": 0.3
                }
            },

            timeout=120
        )

        response.raise_for_status()

        result = response.json()

        return result["message"]["content"].strip()

    except requests.exceptions.Timeout:

        print("Ollama Timeout Error")

        return "The AI assistant is taking longer than expected. Please try again."

    except requests.exceptions.ConnectionError:

        print("Ollama Connection Error")

        return "Unable to connect to Ollama. Please check whether it is running."

    except requests.exceptions.RequestException as error:

        print("Ollama Error:", error)

        return "The AI assistant encountered an error. Please try again."


# Normalize domain names
def normalize_domain(domain):

    domain = domain.lower().strip()

    aliases = {
        "fms": "fms",
        "fleet management system": "fms",
        "pms": "pms",
        "project management system": "pms",
        "sms": "sms",
        "shipment management system": "sms",
        "tms": "tms",
        "transport management system": "tms",
        "wms": "wms",
        "warehouse management system": "wms",
        "fleet": "fleet",
        "fleet management": "fleet",
        "customer": "customer",
        "customer service": "customer",
        "customer services": "customer",
    }

    return aliases.get(domain, domain)


# Domain-based responses


def get_domain_reply(domain, message, is_staff=False):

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


    # 3. General tracking
    if "track" in message or "tracking" in message:
        return (
            "You can track your shipment using your shipment "
            "tracking ID. Please enter your tracking number "
            "in the tracking section."
        )

    # 4. General booking
    if "book" in message or "booking" in message:
        return (
            "To book a shipment, enter your pickup address, "
            "delivery address and package details in the "
            "shipment booking section."
        )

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
            is_staff=is_staff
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

    if domain == "sms" or any(
        keyword in message for keyword in sms_keywords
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
            is_staff=is_staff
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
    if is_employee_count_question(message):
        return get_employee_count_reply(message)

    if is_employee_search_question(message):
        if not is_staff:
            return (
                "Access restricted. Only admin or staff users "
                "can search individual employee details."
            )

        return search_employee(message, is_staff)

    if "employee" in message or "employees" in message:
        return (
            "Employee Management helps manage employee details, "
            "attendance and employee information. "
            "You can also ask for the total employee count."
        )

    return None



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
@csrf_exempt
@require_POST
def chatbot_response(request):

    try:

        # Authentication check
        if not request.user.is_authenticated:

            return JsonResponse({
                "reply": "Please log in to use the chatbot."
            }, status=401)

        data = json.loads(request.body)

        message = data.get("message", "").strip()
        domain = data.get("domain", "").strip()

        domain = normalize_domain(domain)

        if not message:

            return JsonResponse({
                "reply": "Please enter a message."
            }, status=400)

        if domain not in DOMAIN_NAMES:

            return JsonResponse({
                "reply": "Invalid domain. Please select a valid domain."
            }, status=400)

        # Django + BVM Admin permission
        is_staff = get_user_admin_permission(request.user)

        reply = get_domain_reply(
            domain,
            message,
            is_staff=is_staff
        )

        # Layer 2: Dynamic AI Text-to-ORM pipeline (Nomic + Gemma + query_validator)
        if reply is None and is_staff:
            try:
                from sms_app.chatbot.chatbot_views import chatbot_response as ai_chatbot_response
                ai_http_resp = ai_chatbot_response(request)
                if ai_http_resp.status_code == 200:
                    ai_payload = json.loads(ai_http_resp.content.decode("utf-8"))
                    ai_answer = ai_payload.get("answer", "")
                    if ai_answer and not ai_answer.startswith((
                        "I'm sorry, I couldn't understand",
                        "Something went wrong.",
                    )):
                        reply = ai_answer
            except Exception as ai_error:
                print("AI Query Pipeline Fallback Error:", ai_error)

        # Layer 3: General Ollama response with session conversation memory
        if reply is None:

            history = request.session.get(
                "bvm_chat_history",
                []
            )

            if not isinstance(history, list):
                history = []

            reply = get_ollama_reply(
                message,
                domain,
                history
            )

            if not reply.startswith(
                (
                    "I'm unable to connect",
                    "Unable to connect",
                    "The AI assistant is taking longer",
                    "The AI assistant encountered"
                )
            ):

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

        return JsonResponse({
            "reply": reply,
            "domain": domain,
            "domain_name": DOMAIN_NAMES[domain]
        })

    except json.JSONDecodeError:

        return JsonResponse({
            "reply": "Invalid JSON request."
        }, status=400)

    except Exception as error:

        print("Chatbot Error:", error)

        return JsonResponse({
            "reply": "Something went wrong. Please try again."
        }, status=500)
