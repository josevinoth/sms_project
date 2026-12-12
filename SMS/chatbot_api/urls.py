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
]
