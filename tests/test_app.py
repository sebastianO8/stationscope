"""Every page opens without an error, and responds to the main controls."""

import pytest
from streamlit.testing.v1 import AppTest

from conftest import ROOT

PAGES = ["map", "county", "review", "what_if", "method"]


def open_page(name: str, **settings) -> AppTest:
    app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=60)
    for key, value in settings.items():
        app.session_state[key] = value
    app.run()
    if name != "map":
        app.switch_page(f"views/{name}.py").run()
    return app


@pytest.mark.parametrize("page", PAGES)
def test_page_opens(page):
    app = open_page(page)
    assert not app.exception, app.exception
    assert app.markdown, "page is empty"


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("settings", [
    {"cutoff": 10, "trust": "Confirmed only"},
    {"cutoff": 45, "neighbours": True},
])
def test_page_survives_extreme_settings(page, settings):
    app = open_page(page, **settings)
    assert not app.exception, app.exception


def test_a_review_decision_changes_the_front_page():
    """Reject the station with the most people depending on it, then look at the map page."""
    app = open_page("review")
    before = app.session_state["decisions"] if "decisions" in app.session_state else {}
    assert not before
    station = app.selectbox(key="review_item").value
    app.radio(key=f"answer_{station}").set_value("reject").run()
    app.selectbox(key=f"reason_{station}").set_value("Closed").run()
    next(b for b in app.button if b.label.startswith("Save")).click().run()
    assert not app.exception, app.exception
    assert app.session_state["decisions"][station]["decision"] == "reject"
    assert app.selectbox(key="review_item").value != station
    moved = app.success[0].value
    assert "moved the estimate from" in moved


@pytest.mark.parametrize("scenario", [0, 1, 2])
def test_every_what_if_scenario_runs(scenario):
    app = open_page("what_if")
    choice = app.segmented_control[0] if len(app.get("segmented_control")) else app.button_group[0]
    choice.set_value(choice.options[scenario]).run()
    assert not app.exception, app.exception
