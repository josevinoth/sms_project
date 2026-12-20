
import re

from django.db.models import Q,Count,Sum

from sms_app.models import (
    AssetInfo,
    Assign_asset_info,
    Service_Info,
    Vendor_info,
    CustomerInfo,
    CustomerClaimsInfo,
    Location_info,
)


def get_asset_queryset():
    return AssetInfo.objects.select_related(
        "asset_product",
        "asset_unit",
        "asset_location",
        "asset_vendor",
        "asset_assign_status",
        "asset_assignedto",
    )



def is_ams_query(message):
    keywords = [
        # Asset keywords
        "asset",
        "assets",
        "asset management",
        "asset assignment",
        "asset service",
        "asset maintenance",

        # Vendor keywords
        "vendor",
        "vendors",
        "vendor management",
        "vendor details",
        "vendor list",
        "vendor code",
        "vendor status",
        "vendor summary",
        "vendor branch",
        "vendor service",
        "vendor expiry",
        "expired vendors",

        "customer",
        "customers",
        "customer management",
        "customer details",
        "registered customers",
        "customer count",
        "branch",
        "branches",
        "customer claims",
        "claims summary",
        "claim summary",
        "awaiting approval",
        "pending approval",
        "approved claims",
        "claim amount",
        "total claims",
        "completed claims",
        "claims",
        "claim",
        "bvm maa",
        "bvm blr",
        "mc maa",


    ]

    return any(word in message.lower() for word in keywords)


def get_ams_count_reply(message):
    message = message.lower()

    if "service" in message and any(
        word in message for word in ["count", "how many", "total"]
    ):
        return (
            f"Total asset service records: "
            f"{Service_Info.objects.count()}."
        )

    if "assignment" in message and any(
        word in message for word in ["count", "how many", "total"]
    ):
        return (
            f"Total asset assignment records: "
            f"{Assign_asset_info.objects.count()}."
        )

    if "unassigned" in message:
        count = get_asset_queryset().filter(
            asset_assignedto__isnull=True
        ).count()

        return f"Total unassigned assets: {count}."

    if "assigned" in message:
        count = get_asset_queryset().filter(
            asset_assignedto__isnull=False
        ).count()

        return f"Total assigned assets: {count}."

    if any(word in message for word in [
        "how many",
        "total",
        "count",
    ]):
        return f"Total assets available: {AssetInfo.objects.count()}."

    return None


def search_asset(message):
    match = re.search(
        r"\b(?:for|number|no|id)\s*[:#-]?\s*([A-Za-z0-9_-]+)",
        message,
        re.IGNORECASE,
    )

    if not match:
        return None

    asset_number = match.group(1)

    asset = get_asset_queryset().filter(
        Q(asset_number__iexact=asset_number)
        | Q(asset_Id__iexact=asset_number)
    ).first()

    if not asset:
        return f"No asset found with number {asset_number}."

    return (
        f"Asset Number: {asset.asset_number or 'Not available'}\n"
        f"Asset ID: {asset.asset_Id or 'Not available'}\n"
        f"Product: {asset.asset_product or 'Not available'}\n"
        f"Model: {asset.asset_model or 'Not available'}\n"
        f"Make: {asset.asset_make or 'Not available'}\n"
        f"Serial Number: {asset.asset_serial_num1 or 'Not available'}\n"
        f"Location: {asset.asset_location or 'Not available'}\n"
        f"Purchase Date: {asset.asset_purchase_date or 'Not available'}\n"
        f"Assignment Status: {asset.asset_assign_status or 'Not available'}\n"
        f"Remarks: {asset.asset_remarks or 'Not available'}"
    )





def handle_ams_query(message, is_staff=False):

    message_lower = message.lower().strip()

    print("AMS HANDLER HIT:", message_lower)
    print("IS AMS QUERY:", is_ams_query(message_lower))

    if not is_ams_query(message_lower):
        return None

    if any(phrase in message_lower for phrase in [
        "show all branches",
        "list all branches",
        "show branches",
        "list branches",
        "branch list",
        "what are the branches",
    ]):
        return get_branch_list()

    print("CUSTOMER HANDLER HIT")

    if "customer" in message_lower or "claim" in message_lower:

        # Customer claims
        if "claim" in message_lower:

            branches = Location_info.objects.filter(
                loc_name__isnull=False
            ).exclude(loc_name__exact="")

            branch_requested = any(
                item.loc_name.lower() in message_lower
                for item in branches
            )

            # Branch-wise claims summary
            if branch_requested and any(word in message_lower for word in [
                "summary", "approved", "awaiting approval",
                "pending approval", "completed", "amount"
            ]):
                return get_branch_claims_summary(message)

            # Branch-wise customer claims
            if branch_requested:
                return get_customer_claims_reply(message)

            # Overall claims summary
            return get_customer_claims_summary(message)

        # Registered customer questions
        return get_registered_customer_reply(
            message,
            is_staff=is_staff
        )

    print("VENDOR DEBUG:", message_lower)
    print("IS STAFF:", is_staff)

    # Vendor list
    if any(phrase in message_lower for phrase in [
        "show all vendors",
        "show vendors",
        "list vendors",
        "vendor list",
    ]):
        print("VENDOR LIST MATCHED")

        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual vendor records."
            )

        return get_vendor_list()

    # Vendor count
    if "vendor" in message_lower and any(
            word in message_lower
            for word in ["how many", "total", "count", "number", "registered"]
    ):
        print("VENDOR COUNT MATCHED")
        reply = get_vendor_count_reply(message_lower)
        print("VENDOR REPLY:", reply)
        return reply

    # Active / inactive vendor count
    if "active vendor" in message_lower or "inactive vendor" in message_lower:
        print("VENDOR STATUS MATCHED")
        return get_vendor_count_reply(message_lower)


    # Vendor list / individual details
    if "vendor" in message_lower and any(
        word in message_lower
        for word in [
            "show", "list", "display",
            "details", "all", "individual"
        ]
    ):
        print("VENDOR LIST MATCHED")

        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual vendor records."
            )

        return get_vendor_list()


    # Assigned and unassigned asset summary - PRIORITY
    if "show assigned and unassigned assets" in message_lower:
        total = get_ams_count_reply("total assets")
        assigned = get_ams_count_reply("assigned assets")
        unassigned = get_ams_count_reply("unassigned assets")

        return "\n".join([total, assigned, unassigned])

    # Asset count by location
    if any(word in message_lower for word in [
        "assets by location",
        "asset count by location",
        "location wise assets",
        "location-wise assets",
        "assets in each location",
        "asset summary by location",
        "show asset summary by location",
        "location-wise asset summary",
        "assets are in each location",
        "show asset summary",
    ]):
        return get_asset_location_summary()


    # Assigned / Unassigned asset lists - Admin only
    if any(phrase in message_lower for phrase in [
        "what are the assigned assets",
        "what are assigned assets",
        "show assigned assets",
        "list assigned assets",
        "what are the unassigned assets",
        "what are unassigned assets",
        "show unassigned assets",
        "list unassigned assets",
    ]):
        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual asset records."
            )

        return get_asset_assignment_list(message_lower)


    # Individual asset records - Admin only
    if any(word in message_lower for word in [
        "asset details",
        "show asset",
        "find asset",
        "search asset",
    ]):
        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual asset records."
            )

        reply = search_asset(message)

        if reply:
            return reply

    # General asset counts
    count_reply = get_ams_count_reply(message_lower)

    if count_reply:
        return count_reply

    # General asset list queries - allow dynamic database pipeline
    if "asset" in message_lower and any(
            word in message_lower
            for word in ["show", "list", "display", "latest", "recent"]
    ):
        if not is_staff:
            return (
                "Sorry, you do not have permission to view "
                "individual asset records."
            )

        return None
    return (
        "AMS (Asset Management System) manages asset records, "
        "asset assignments and servicing information."
    )



def get_asset_location_summary():

    assets = get_asset_queryset().select_related("asset_location")

    summary = {}

    for asset in assets:
        location = (
            str(asset.asset_location)
            if asset.asset_location
            else "Not assigned"
        )

        summary[location] = summary.get(location, 0) + 1

    result = ["Asset count by location:"]

    for location, total in sorted(summary.items()):
        result.append(f"{location}: {total}")

    result.append(f"Total assets: {assets.count()}")

    return "\n".join(result)



def get_asset_assignment_list(message):
    message = message.lower()

    if "unassigned" in message:
        assets = get_asset_queryset().filter(
            asset_assignedto__isnull=True
        ).order_by("asset_number")

        title = "UNASSIGNED ASSETS"

    elif "assigned" in message:
        assets = get_asset_queryset().filter(
            asset_assignedto__isnull=False
        ).order_by("asset_number")

        title = "ASSIGNED ASSETS"

    else:
        return None

    total = assets.count()

    if total == 0:
        return f"No {title.lower()} found."

    result = [
        f"{title}",
        "=" * 35,
        f"Total assets: {total}",
        ""
    ]

    for index, asset in enumerate(assets[:10], start=1):

        product = (
            str(asset.asset_product)
            if asset.asset_product else "N/A"
        )

        result.append(
            f"{index}. Asset Number: {asset.asset_number or 'N/A'}\n"
            f"   Asset ID: {asset.asset_Id or 'N/A'}\n"
            f"   Product: {product}\n"
            f"   Model: {asset.asset_model or 'N/A'}\n"
            f"   Make: {asset.asset_make or 'N/A'}\n"
        )

    result.append(
        f"Showing {min(total, 10)} of {total} assets."
    )

    return "\n".join(result)


def get_vendor_count_reply(message):
    message = message.lower()

    if "inactive vendor" in message or "inactive vendors" in message:
        count = Vendor_info.objects.filter(
            vend_status__active_inactive="Inactive"
        ).count()
        return f"Total inactive vendors: {count}."

    if "active vendor" in message or "active vendors" in message:
        count = Vendor_info.objects.filter(
            vend_status__active_inactive="Active"
        ).count()
        return f"Total active vendors: {count}."

    total = Vendor_info.objects.count()
    return f"Total registered vendors: {total}."

def get_vendor_list():
    vendors = Vendor_info.objects.all().order_by("vend_name")
    total = vendors.count()

    if total == 0:
        return "No registered vendors found."

    result = [
        "REGISTERED VENDORS",
        "=" * 35,
        f"Total vendors: {total}",
        ""
    ]

    for index, vendor in enumerate(vendors[:10], start=1):
        branch = str(vendor.vend_branch) if vendor.vend_branch else "N/A"
        service = (
            str(vendor.vend_service_type)
            if vendor.vend_service_type else "N/A"
        )
        status = (
            str(vendor.vend_status)
            if vendor.vend_status else "N/A"
        )

        result.append(
            f"{index}. Vendor Name: {vendor.vend_name or 'N/A'}\n"
            f"   Vendor Code: {vendor.vend_code or 'N/A'}\n"
            f"   Branch: {branch}\n"
            f"   Service Type: {service}\n"
            f"   Status: {status}\n"
        )

    result.append(f"Showing {min(total, 10)} of {total} vendors.")
    return "\n".join(result)

def get_customer_claims_reply(message):

    message_lower = message.lower().strip()

    # Get branch names dynamically from database
    branches = Location_info.objects.filter(
        loc_name__isnull=False
    ).exclude(
        loc_name__exact=""
    ).order_by("loc_name")

    # Identify requested branch from user message
    branch = next(
        (
            item.loc_name
            for item in branches
            if item.loc_name.lower() in message_lower
        ),
        None
    )

    if not branch:
        return "Sorry, I couldn't identify the requested branch."

    # Get distinct customers linked to claims in selected branch
    customers = CustomerClaimsInfo.objects.filter(
        cc_branch__loc_name__iexact=branch
    ).values(
        "cc_customer__cu_name",
        "cc_customer__cu_customercode"
    ).distinct().order_by(
        "cc_customer__cu_name"
    )

    count = customers.count()

    # Customer count
    if any(word in message_lower for word in [
        "how many",
        "count",
        "total",
        "number of"
    ]):
        return (
            f"Total customers with claims in {branch}: {count}."
        )

    # Customer list
    if any(word in message_lower for word in [
        "show",
        "list",
        "display",
        "details"
    ]):

        if count == 0:
            return f"No customers with claims found in {branch}."

        reply = (
            f"Customers with claims in {branch}: "
            f"{count}\n"
        )

        for index, customer in enumerate(customers, start=1):
            reply += (
                f"\n{index}. {customer['cc_customer__cu_name']}"
                f" - {customer['cc_customer__cu_customercode']}"
            )

        return reply

    return (
        f"There are {count} customers with claims in {branch}."
    )

def get_branch_list():

    branches = Location_info.objects.filter(
        loc_name__isnull=False
    ).exclude(
        loc_name__exact=""
    ).values_list(
        "loc_name", flat=True
    ).distinct().order_by("loc_name")

    if not branches:
        return "No branches found."

    reply = f"Total branches: {len(branches)}\n"

    for index, branch in enumerate(branches, start=1):
        reply += f"\n{index}. {branch}"

    return reply


def get_registered_customer_reply(message, is_staff=False):

    message_lower = message.lower().strip()

    LocationmasterInfo = CustomerInfo._meta.get_field(
        "locationmasterinfo"
    ).related_model

    # Identify branch dynamically
    branches = Location_info.objects.filter(
        loc_name__isnull=False
    ).exclude(
        loc_name__exact=""
    ).order_by("loc_name")

    branch = next(
        (
            item.loc_name
            for item in branches
            if item.loc_name.lower() in message_lower
        ),
        None
    )

    # Customers without warehouse location
    if any(phrase in message_lower for phrase in [
        "without location",
        "no location",
        "unassigned customers",
    ]):

        customers = CustomerInfo.objects.filter(
            locationmasterinfo__isnull=True
        ).distinct()

        count = customers.count()

        if any(word in message_lower for word in [
            "show", "list", "display"
        ]):
            if not is_staff:
                return "Sorry, you do not have permission to view individual customer records."

            if count == 0:
                return "No customers without warehouse location found."

            reply = f"Customers without warehouse location: {count} (showing first 10)\n"

            for index, customer in enumerate(customers[:10], start=1):
                reply += (
                    f"\n{index}. {customer.cu_name}"
                    f" - {customer.cu_customercode}"
                )

            return reply

        return f"Customers without warehouse location: {count}."

    # Branch-wise customer records
    if branch:

        customers = LocationmasterInfo.objects.filter(
            lm_wh_location__loc_name__iexact=branch,
            lm_customer_name__isnull=False
        ).values(
            "lm_customer_name__cu_name",
            "lm_customer_name__cu_customercode"
        ).distinct().order_by(
            "lm_customer_name__cu_name"
        )

        count = customers.count()

        if any(word in message_lower for word in [
            "show", "list", "display"
        ]):
            if not is_staff:
                return "Sorry, you do not have permission to view individual customer records."

            if count == 0:
                return f"No registered customers found in {branch}."

            reply = f"Registered customers in {branch}: {count} (showing first 10)\n"

            for index, customer in enumerate(customers[:10], start=1):
                reply += (
                    f"\n{index}. {customer['lm_customer_name__cu_name']}"
                    f" - {customer['lm_customer_name__cu_customercode']}"
                )

            return reply

        return f"Total registered customers in {branch}: {count}."

    # All registered customer list - BEFORE count
    if any(phrase in message_lower for phrase in [
        "show all",
        "list all",
        "display all",
        "show registered customers",
        "list registered customers",
        "display registered customers",
    ]):

        if not is_staff:
            return "Sorry, you do not have permission to view individual customer records."

        customers = CustomerInfo.objects.all().order_by("cu_name")
        count = customers.count()

        if count == 0:
            return "No registered customers found."

        reply = f"Registered customers: {count} (showing first 10)\n"

        for index, customer in enumerate(customers[:10], start=1):
            reply += (
                f"\n{index}. {customer.cu_name}"
                f" - {customer.cu_customercode}"
            )

        return reply

    # Total registered customer count
    if any(word in message_lower for word in [
        "how many", "count", "total", "number", "registered"
    ]):
        return f"Total registered customers: {CustomerInfo.objects.count()}."

    return f"Total registered customers: {CustomerInfo.objects.count()}."




def get_customer_claims_summary(message):

    message_lower = message.lower().strip()

    claims = CustomerClaimsInfo.objects.all()

    total_claims = claims.count()

    approved = claims.filter(
        cc_approval_status__approval_name__iexact="Approved"
    ).count()

    awaiting = claims.filter(
        cc_approval_status__approval_name__iexact="Awaiting Approval"
    ).count()

    total_amount = claims.aggregate(
        total=Sum("cc_amount")
    )["total"] or 0

    completed = claims.filter(
        cc_status__status_title__iexact="Completed"
    ).count()

    # Awaiting approval count
    if "awaiting approval" in message_lower or "pending approval" in message_lower:
        return f"Claims awaiting approval: {awaiting}."

    # Approved claims count
    if "approved" in message_lower:
        return f"Approved claims: {approved}."

    # Total claim amount
    if "amount" in message_lower:
        return f"Total customer claim amount: ₹{total_amount:.2f}."

    # Completed claims
    if "completed" in message_lower:
        return f"Completed claims: {completed}."

    # Overall summary
    return (
        f"Customer Claims Summary\n"
        f"Total claims: {total_claims}\n"
        f"Completed claims: {completed}\n"
        f"Approved claims: {approved}\n"
        f"Awaiting approval: {awaiting}\n"
        f"Total claim amount: ₹{total_amount:.2f}"
    )



def get_branch_claims_summary(message):

    message_lower = message.lower().strip()

    # Identify branch dynamically
    branches = Location_info.objects.filter(
        loc_name__isnull=False
    ).exclude(
        loc_name__exact=""
    ).order_by("loc_name")

    branch = next(
        (
            item.loc_name
            for item in branches
            if item.loc_name.lower() in message_lower
        ),
        None
    )

    if not branch:
        return "Sorry, I couldn't identify the requested branch."

    # Get claims for selected branch
    claims = CustomerClaimsInfo.objects.filter(
        cc_branch__loc_name__iexact=branch
    )

    total = claims.count()

    approved = claims.filter(
        cc_approval_status__approval_name__iexact="Approved"
    ).count()

    awaiting = claims.filter(
        cc_approval_status__approval_name__iexact="Awaiting Approval"
    ).count()

    completed = claims.filter(
        cc_status__status_title__iexact="Completed"
    ).count()

    amount = claims.aggregate(
        total_amount=Sum("cc_amount")
    )["total_amount"] or 0

    # Specific claim questions
    if "awaiting approval" in message_lower or "pending approval" in message_lower:
        return f"Claims awaiting approval in {branch}: {awaiting}."

    if "approved" in message_lower:
        return f"Approved claims in {branch}: {approved}."

    if "completed" in message_lower:
        return f"Completed claims in {branch}: {completed}."

    if "amount" in message_lower:
        return f"Total claim amount in {branch}: ₹{amount:.2f}."

    # Overall branch summary
    return (
        f"Customer Claims Summary - {branch}\n"
        f"Total claims: {total}\n"
        f"Completed claims: {completed}\n"
        f"Approved claims: {approved}\n"
        f"Awaiting approval: {awaiting}\n"
        f"Total claim amount: ₹{amount:.2f}"
    )
