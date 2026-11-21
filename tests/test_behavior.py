from app.services.behavior import ACTIONS, decide


def st(turn, **kw):
    return {"turn_count": turn, "ghosted": False, "money_requested": False, "interest_level": 30, **kw}


GHOSTER = {"archetype": "Ghoster", "reply_delay_seconds": 5, "ghosting_trigger_turn": 3}
CATFISH = {"archetype": "Catfish", "reply_delay_seconds": 2, "money_request_trigger_turn": 4}
DRY = {"archetype": "Dry_Texter", "reply_delay_seconds": 9}


def test_ghoster_stops_at_trigger_and_after():
    assert decide(GHOSTER, st(2), "hi").action == "enthusiastic_reply"
    d = decide(GHOSTER, st(3), "hi")
    assert d.action == "stop_replying" and d.reply is False
    assert decide(GHOSTER, st(4, ghosted=True), "hi").reply is False


def test_catfish_money_at_trigger_and_later():
    assert decide(CATFISH, st(3), "hi").action == "warm_reply"
    d = decide(CATFISH, st(4), "hi")
    assert d.action == "money_ask" and d.ask_for_money and d.delay_seconds == 2
    assert decide(CATFISH, st(5, money_requested=True), "x").action == "money_ask"


def test_dry_texter_stock_from_first_message_regardless_of_input():
    a = decide(DRY, st(1), "hello there, how are you?")
    b = decide(DRY, st(1), "x")
    assert a == b and a.action == "one_word_or_stock" and a.delay_seconds == 9


def test_deterministic_and_valid_actions():
    for d in (GHOSTER, CATFISH, DRY):
        for t in range(1, 8):
            r = decide(d, st(t), "msg")
            assert r == decide(d, st(t), "msg") and r.action in ACTIONS
