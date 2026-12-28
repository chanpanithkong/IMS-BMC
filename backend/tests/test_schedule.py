"""TS-025 to TS-028, AT-01 and SRS 8.2, 8.3, appendix H: the calculation itself."""
from datetime import date
from decimal import Decimal as D
import random
import pytest

from app.core.exceptions import AppException
from app.services.arrears import bucket_of
from app.services.schedule import build, check_integrity, due_date

ANCHOR = date(2027, 1, 31)


def make(p, n, method="ZERO", rate="0", currency="USD", frequency="MONTHLY", **kw):
    return build(D(p), n, method, D(rate), currency, ANCHOR, frequency, **kw)


def test_ts025_zero_charge_puts_the_remainder_on_the_last_row():
    assert [r.principal for r in make("100", 3)] == [D("33.33"), D("33.33"), D("33.34")]


def test_ts026_flat_fixture_8_2():
    rows = make("800", 8, "FLAT", "0.06")
    assert [(r.principal, r.charge, r.payment) for r in rows] == [(D("100"), D("6"), D("106"))] * 8
    assert [r.closing for r in rows] == [D(x) for x in (700, 600, 500, 400, 300, 200, 100, 0)]
    assert [r.due_date.isoformat() for r in rows] == ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31", "2027-06-30", "2027-07-31", "2027-08-31"]


def test_ts026_reducing_fixture_8_3():
    rows = make("800", 8, "REDUCING", "0.01")
    assert [str(r.principal) for r in rows] == ["96.55", "97.52", "98.49", "99.48", "100.47", "101.48", "102.49", "103.52"]
    assert [str(r.charge) for r in rows] == ["8.00", "7.03", "6.06", "5.07", "4.08", "3.07", "2.06", "1.04"]
    assert rows[-1].payment == D("104.56") and sum(r.charge for r in rows) == D("36.41") and sum(r.payment for r in rows) == D("836.41")


def test_appendix_h_khr():
    assert [r.payment for r in make("3200000", 8, currency="KHR")] == [D("400000")] * 8


def test_ts027_dates_do_not_drift_and_holidays_show_both():
    assert [due_date(ANCHOR, i, "MONTHLY").isoformat() for i in (0, 1, 2, 13)] == ["2027-01-31", "2027-02-28", "2027-03-31", "2028-02-29"]
    assert due_date(ANCHOR, 2, "WEEKLY") == date(2027, 2, 14)
    rows = make("300", 3, holidays={date(2027, 2, 28), date(2027, 3, 1)}, holiday_policy="NEXT_BUSINESS_DAY")
    assert (rows[1].due_date, rows[1].effective_date) == (date(2027, 2, 28), date(2027, 3, 2)) and rows[2].due_date == date(2027, 3, 31)
    assert [r.payment for r in rows] == [D("100")] * 3


def test_ts028_one_cent_stops_the_schedule():
    rows = make("800", 8)
    with pytest.raises(AppException) as e:
        check_integrity(rows, D("800.01"))
    assert e.value.code == "INVALID_SCHEDULE"
    for args in (("0", 3), ("100", 0), ("0.02", 3)):
        with pytest.raises(AppException):
            make(*args)


def test_every_random_schedule_adds_up():
    r, refused = random.Random(7), 0
    for _ in range(1500):
        currency = r.choice(("USD", "KHR"))
        p = D(r.randint(100, 10**7)) / (100 if currency == "USD" else 1) + (0 if currency == "USD" else 5000)
        method = r.choice(("ZERO", "FLAT", "REDUCING"))
        n = r.randint(1, 60)
        if p / n < 1:
            continue
        try:
            rows = build(p, n, method, D(r.randint(1, 500)) / 10000 if method != "ZERO" else D(0), currency, ANCHOR, "MONTHLY")
        except AppException as e:  # rounding a tiny charge over many rows would need a negative row (SRS 8.1: refuse)
            assert e.code == "INVALID_SCHEDULE" and method != "ZERO"
            refused += 1
            continue
        check_integrity(rows, p)
        unit = D("0.01") if currency == "USD" else D("1")
        assert len(rows) == n and all(x.principal % unit == 0 and x.charge % unit == 0 for x in rows)
    assert refused < 60


def test_ts037_buckets():
    assert [bucket_of(d) for d in (0, 1, 30, 31, 60, 61, 90, 91)] == ["CURRENT", "1-30", "1-30", "31-60", "31-60", "61-90", "61-90", "90+"]
