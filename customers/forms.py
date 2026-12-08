from django import forms
from django.core.exceptions import ValidationError

from customers.models import Customer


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
