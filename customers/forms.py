from typing import Any

from django import forms
from django.core.exceptions import ValidationError

from customers.models import Customer, CustomerPhone


class CustomerForm(forms.ModelForm[Customer]):
    class Meta:
        model = Customer
        fields = ("name", "notes", "birth_day", "birth_month", "birth_year")

    def clean_name(self) -> str:
        name: str = self.cleaned_data["name"]
        matches = Customer.objects.filter(name_normalized=Customer._normalize(name))
        if self.instance.pk:
            matches = matches.exclude(pk=self.instance.pk)
        if matches.exists():
            raise ValidationError(
                "This customer already exists - open the record instead of creating a second one."
            )
        return name


class CustomerPhoneFormSet(forms.models.BaseInlineFormSet[CustomerPhone, Customer]):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        A customer must keep at least one phone number.
        """
        super().__init__(*args, **kwargs)
        self.min_num = 1
        self.validate_min = True
