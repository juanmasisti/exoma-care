"""Importes de pago: USD contables y ARS de cobro, sin aritmética binaria."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MAX_CENTS = 9_000_000_000_000


def validate_rate(value) -> Decimal:
    try:
        rate = Decimal(str(value))
        if not rate.is_finite() or not 0 < rate <= 1_000_000 or rate.as_tuple().exponent < -6:
            raise ValueError('La cotización debe ser positiva, hasta 1000000 y con hasta 6 decimales.')
        return rate
    except (InvalidOperation, TypeError) as exc:
        raise ValueError('La cotización no es válida.') from exc


def convert_usd_cents(cents: int, rate) -> int:
    if type(cents) is not int or not 0 <= cents <= MAX_CENTS:
        raise ValueError('El importe no es válido.')
    result = int((Decimal(cents) * validate_rate(rate)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    if result > MAX_CENTS:
        raise ValueError('El importe convertido supera el límite permitido.')
    return result


class PaymentConflict(ValueError):
    pass
