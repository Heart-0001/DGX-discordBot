import pytest


@pytest.fixture(autouse=True)
def quick_autopilot(monkeypatch):
    """代打正式一步想兩三秒，測試不用等那麼久。"""
    from games import best
    monkeypatch.setattr(best, 'SECONDS', 0.05)
    monkeypatch.setattr(best, 'FULL', {})
