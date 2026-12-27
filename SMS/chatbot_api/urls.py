
from django.urls import path
from . import views
from . import report_views

urlpatterns = [
    path(
        "chat/",
        views.chatbot_response,
        name="chatbot_response"
    ),

    path(
        "reports/pod/<int:trip_id>/",
        report_views.chatbot_download_pod,
        name="chatbot_download_pod"
    ),

    path(
        "reports/dmr/<int:trip_id>/",
        report_views.chatbot_download_dmr,
        name="chatbot_download_dmr"
    ),

    path(
        "reports/dmr/date-range/",
        report_views.chatbot_download_dmr_by_date,
        name="chatbot_download_dmr_by_date"
    ),

    path(
        "reports/invoice/pdf/<str:trip_num>/",
        report_views.chatbot_download_invoice_pdf,
        name="chatbot_download_invoice_pdf"
    ),

    path(
        "reports/invoice/excel/<str:trip_num>/",
        report_views.chatbot_download_invoice_excel,
        name="chatbot_download_invoice_excel"
    ),

    path(
        "history/",
        views.chatbot_chat_history,
        name="chatbot_chat_history"
    ),
]
