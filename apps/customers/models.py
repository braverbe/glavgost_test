from django.db import models
from django.db.models import Q


class Customer(models.Model):
    """Покупатель. Естественный ключ — `external_id` (идентификатор во внешней системе).

    Email не уникален: у разных учётных записей может совпадать, идентичность — `external_id`.
    """

    external_id = models.CharField("внешний ID", max_length=64, unique=True)
    name = models.CharField("имя", max_length=255)
    email = models.EmailField("email", blank=True)
    city = models.CharField("город", max_length=255, blank=True)

    class Meta:
        verbose_name = "покупатель"
        verbose_name_plural = "покупатели"
        constraints = (
            models.CheckConstraint(
                condition=~Q(external_id=""), name="customers_customer_external_id_not_empty"
            ),
        )

    def __str__(self) -> str:
        return f"{self.name} ({self.external_id})"
