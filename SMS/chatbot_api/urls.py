from django.urls import path
from . import views

urlpatterns = [
    path("chat/", views.chatbot_response, name="chatbot_response"),
    path(
    "reports/pod/<int:trip_id>/",
    views.chatbot_download_pod,
    name="chatbot_download_pod"
    ),
    path(
    "reports/dmr/<int:trip_id>/",
    views.chatbot_download_dmr,
    name="chatbot_download_dmr"
    ),
    path(
    "reports/invoice/pdf/<str:trip_num>/",
    views.chatbot_download_invoice_pdf,
    name="chatbot_download_invoice_pdf"
    ),
    path(
    "reports/invoice/excel/<str:trip_num>/",
    views.chatbot_download_invoice_excel,
    name="chatbot_download_invoice_excel"
    ),
    path(
    "reports/dmr/<int:trip_id>/",
    views.chatbot_download_dmr,
    name="chatbot_download_dmr"
    ),
    path(
    "reports/dmr/date-range/",
    views.chatbot_download_dmr_by_date,
    name="chatbot_download_dmr_by_date"
    ),
    path(
    "history/",
    views.chatbot_chat_history,
    name="chatbot_chat_history"
    ),


]
