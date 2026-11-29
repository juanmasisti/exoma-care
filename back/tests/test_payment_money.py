from decimal import Decimal
import pytest
from app.domain.entities.payment import convert_usd_cents, validate_rate


def test_converts_net_patient_amount_after_coverage_and_coupon():
    from app.domain.entities.budget import split_amounts
    split = split_amounts(50000, 50, 20)
    assert convert_usd_cents(split.patient_cents, '1000') == 20000000


def test_rounding_zero_and_rate_validation():
    assert convert_usd_cents(1, '1000.125') == 1000
    assert convert_usd_cents(1, '1.5') == 2
    assert convert_usd_cents(0, '1000') == 0
    assert validate_rate('1000.123456') == Decimal('1000.123456')
    for rate in ['NaN', 'Infinity', '0', '-1', '', '1.1234567', '1000001']:
        with pytest.raises(ValueError): validate_rate(rate)
    for amount in [-1, True, 1.5, 10**16]:
        with pytest.raises(ValueError): convert_usd_cents(amount, '1000')
