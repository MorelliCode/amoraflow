from django.contrib import admin

from customers.forms import CustomerForm, CustomerPhoneFormSet
from customers.models import Customer, CustomerPhone


class CustomerPhoneInline(admin.TabularInline[CustomerPhone, Customer]):
    model = CustomerPhone
    formset = CustomerPhoneFormSet
    extra = 1


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin[Customer]):
    form = CustomerForm
    list_display = ("name", "first_phone", "created_at")
    search_fields = ("name", "name_normalized")
    readonly_fields = ("name_normalized", "created_at")
    inlines = (CustomerPhoneInline,)

    @admin.display(description="Phone")
    def first_phone(self, obj: Customer) -> str:
        phone = obj.phones.first()
        return str(phone) if phone else "-"
