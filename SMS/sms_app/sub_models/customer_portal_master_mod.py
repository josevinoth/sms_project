from django.db import models
from .customer_mod import CustomerInfo


class CustomerBuyerMaster(models.Model):
    """Master list of Buyer names scoped to a customer (parent customer)."""
    customer = models.ForeignKey(
        CustomerInfo,
        on_delete=models.CASCADE,
        related_name='portal_buyers',
    )
    buyer_name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'customer_buyer_master'
        ordering = ['buyer_name']
        unique_together = ('customer', 'buyer_name')

    def __str__(self):
        return f"{self.buyer_name} ({self.customer.cu_name})"


class CustomerContactMaster(models.Model):
    """Master list of Pickup / Delivery contact persons scoped to a customer (parent customer)."""
    CONTACT_TYPE_CHOICES = [
        ('pickup', 'Pickup Contact'),
        ('delivery', 'Delivery Contact'),
        ('both', 'Both'),
    ]

    customer = models.ForeignKey(
        CustomerInfo,
        on_delete=models.CASCADE,
        related_name='portal_contacts',
    )
    contact_type = models.CharField(max_length=20, choices=CONTACT_TYPE_CHOICES, default='both')
    contact_name = models.CharField(max_length=150)
    mobile_no = models.CharField(max_length=30)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'customer_contact_master'
        ordering = ['contact_name']
        unique_together = ('customer', 'contact_type', 'contact_name', 'mobile_no')

    def __str__(self):
        return f"{self.contact_name} ({self.mobile_no}) [{self.contact_type}]"


class CustomerSupportTicket(models.Model):
    """Support tickets raised by Customer Portal users."""
    customer = models.ForeignKey(CustomerInfo, on_delete=models.CASCADE, related_name='support_tickets')
    created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True)
    ticket_no = models.CharField(max_length=30, unique=True)
    subject = models.CharField(max_length=200)
    reference_no = models.CharField(max_length=80, blank=True, default='')
    category = models.CharField(max_length=60, default='General')
    priority = models.CharField(max_length=20, default='Normal')
    description = models.TextField()
    status = models.CharField(max_length=30, default='Open')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.ticket_no} - {self.subject}"
