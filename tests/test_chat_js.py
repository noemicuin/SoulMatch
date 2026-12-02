"""chat.js is served-by-path, included from chat.html, and uses textContent only."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_chat_template_includes_script():
    assert "/static/js/chat.js" in (ROOT / "app/templates/chat.html").read_text()


def test_chat_js_safe_and_wired():
    js = (ROOT / "app/static/js/chat.js").read_text()
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js
    for needle in ("/ws/bot-chat/", "/couple/share-excerpt", "/matches/"):
        assert needle in js


def test_chat_js_sends_the_browser_timezone():
    js = (ROOT / "app/static/js/chat.js").read_text()
    assert "resolvedOptions().timeZone" in js and "tz: tz" in js


def test_hidden_attribute_wins_over_display_rules():
    css = (ROOT / "app/static/css/app.css").read_text()
    assert "[hidden] { display: none !important; }" in css
