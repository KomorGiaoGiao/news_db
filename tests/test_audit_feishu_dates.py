from types import SimpleNamespace

from tools.audit_feishu_dates import _is_target_date


def test_audit_accepts_metadata_target_date():
    assert _is_target_date(SimpleNamespace(date_published="2026-07-08", visible_date_text=None), "2026-07-08")


def test_audit_accepts_visible_target_date_only():
    assert _is_target_date(SimpleNamespace(date_published=None, visible_date_text="Wednesday July 8 2026"), "2026-07-08")


def test_audit_does_not_accept_a_nearby_date():
    assert not _is_target_date(SimpleNamespace(date_published="2026-07-07", visible_date_text="July 7, 2026"), "2026-07-08")
