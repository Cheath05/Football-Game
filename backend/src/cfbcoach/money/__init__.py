"""Money (M8): players' pay and the revenue-share cap (``pay``), and programs' books, the NIL
collective and facilities (``finance``). Recruiting reads ``facility_level`` and
``nil_available``."""

from cfbcoach.money.finance import facility_level, nil_available

__all__ = ["facility_level", "nil_available"]
