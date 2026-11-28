import re

import pytest

from progress import VALID_PROGRESS_PERIODS


def _is_selected(html, name, value):
    select = re.search(
        rf'<select(?=[^>]*\bname="{re.escape(name)}")[^>]*>(.*?)</select>',
        html,
        re.DOTALL,
    )
    assert select is not None
    return (
        re.search(
            rf'<option(?=[^>]*\bvalue="{re.escape(str(value))}")(?=[^>]*\bselected\b)[^>]*>',
            select.group(1),
        )
        is not None
    )


def test_overall_progress_and_period_selector_are_on_dashboard(authenticated_client):
    dashboard_html = authenticated_client.get("/dashboard").get_data(as_text=True)
    settings_html = authenticated_client.get("/settings").get_data(as_text=True)

    assert "Overall Progress" in dashboard_html
    assert 'name="period"' in dashboard_html
    assert _is_selected(dashboard_html, "period", 7)
    assert 'name="overall_progress_enabled"' not in settings_html
    assert 'name="overall_progress_days"' not in settings_html


@pytest.mark.parametrize("period", VALID_PROGRESS_PERIODS)
def test_dashboard_period_selector_uses_requested_period(authenticated_client, period):
    dashboard_html = authenticated_client.get(f"/dashboard?period={period}").get_data(as_text=True)

    assert _is_selected(dashboard_html, "period", period)
    assert f"Last {period} days" in dashboard_html


@pytest.mark.parametrize("period", ["invalid", "999"])
def test_dashboard_period_selector_falls_back_to_seven_days(authenticated_client, period):
    dashboard_html = authenticated_client.get(f"/dashboard?period={period}").get_data(as_text=True)

    assert _is_selected(dashboard_html, "period", 7)
