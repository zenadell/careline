"""An ordinary Wednesday morning in every test, so that none of them passes or fails because of the hour or the holiday it runs on."""

from datetime import datetime

import pytest

from careline_voice import clock


@pytest.fixture(autouse=True)
def an_ordinary_morning(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 16, 10, 0, tzinfo=clock.LAGOS))
