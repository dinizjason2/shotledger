"""Agent Caddy, the session log behind him, and the sample data he talks about."""
import json
import random
from datetime import date

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from shotledger.api import create_app
from shotledger.caddy import NICKNAMES, SAMPLE_QUESTIONS, AgentCaddy, Profile, load_profile
from shotledger.cli import main
from shotledger.demo_data import ROUNDS, SESSIONS, build_report, seed_demo
from shotledger.parser import parse_report
from shotledger.sessions import SessionLog, grade_clubs
from shotledger.store import Store

TODAY = date(2026, 12, 8)


@pytest.fixture
def data_dir(tmp_path):
    seed_demo(tmp_path, today=TODAY)
    return tmp_path


@pytest.fixture
def caddy(data_dir):
    return AgentCaddy.from_data_dir(data_dir, today=TODAY, rng=random.Random(1))


def _flat(text):
    """Answers are wrapped for an 80-column terminal; compare without line breaks."""
    return " ".join(text.split())


def _add_session(data_dir, day):
    rows = parse_report(build_report(99, day, {"Driver": 10, "7Iron": 10}, random.Random(2)))
    store = Store(data_dir / "shotledger.db")
    store.upsert_report(rows[0]["report_id"], session_date=day.isoformat(),
                        shot_count=len(rows))
    store.append_shots(rows)


# -- sample data -----------------------------------------------------------

def test_seed_is_idempotent(data_dir):
    first = SessionLog(data_dir, today=TODAY)
    shots, rounds = len(first.shots()), len(first.rounds())
    seed_demo(data_dir, today=TODAY)
    again = SessionLog(data_dir, today=TODAY)
    assert len(again.shots()) == shots == sum(sum(p.values()) for _, p in SESSIONS)
    assert len(again.rounds()) == rounds == len(ROUNDS)


def test_seed_dates_follow_today(tmp_path):
    seed_demo(tmp_path, today=date(2027, 1, 20))
    log = SessionLog(tmp_path, today=date(2027, 1, 20))
    assert log.session_dates()[-1] == "2027-01-19"
    assert len(log.week().sessions) == 2


def test_driver_is_the_only_bad_club(data_dir):
    grades = grade_clubs(SessionLog(data_dir, today=TODAY).recent_shots(30)).set_index("club")
    assert grades.loc["Driver", "grade"] == "F"
    others = grades.drop("Driver")
    assert set(others["grade"]) == {"A"}
    assert grades.loc["Driver", "miss_score"] > 4 * others["miss_score"].max()


def test_seed_is_visible_to_rebuild_and_list(data_dir):
    runner = CliRunner()
    out = runner.invoke(main, ["--data-dir", str(data_dir), "rebuild"])
    assert out.exit_code == 0, out.output
    assert f"{sum(sum(p.values()) for _, p in SESSIONS)} shots" in out.output


# -- session log -----------------------------------------------------------

def test_log_round_round_trip(tmp_path):
    log = SessionLog(tmp_path)
    log.log_round("2026-12-01", "Kennedy (sim)", 79, par=72, fairways_hit=9, fairways_total=14)
    df = log.rounds()
    assert df.iloc[0][["course", "score", "to_par", "fairways_hit"]].tolist() == \
        ["Kennedy (sim)", 79, 7, 9]


@pytest.mark.parametrize("kwargs", [
    {"played_on": "12/01/2026"},
    {"fairways_hit": 15, "fairways_total": 14},
])
def test_log_round_rejects_bad_input(tmp_path, kwargs):
    args = {"played_on": "2026-12-01", "course": "X", "score": 80, **kwargs}
    with pytest.raises(ValueError):
        SessionLog(tmp_path).log_round(**args)


def test_week_and_last_session(data_dir):
    log = SessionLog(data_dir, today=TODAY)
    week = log.week()
    assert week.sessions == ["2026-12-03", "2026-12-07"]
    assert list(week.rounds["course"]) == ["Torrey Pines South (sim)"]
    last = log.last_session()
    assert last.session_date == "2026-12-07"
    assert last.worst["club"] == "Driver"


# -- Agent Caddy -----------------------------------------------------------

@pytest.mark.parametrize("question, intent", [
    ("How did I do this week?", "week"),
    ("What should I practice?", "practice"),
    ("What's my worst club?", "worst_answer"),
    ("How did my last session go?", "last_session"),
    ("What should I ask for Christmas?", "christmas"),
    ("what should i ask santa for", "christmas"),
    ("How far do I hit my seven iron", "club"),
    ("how's my PW", "club"),
    ("How are my rounds going?", "rounds"),
    ("does the mile high air matter", "denver"),
    ("tell me about bowling", "unknown"),
])
def test_routing(caddy, question, intent):
    assert caddy.route(question)[0] == intent


def test_sample_questions_all_answer(caddy):
    assert len(SAMPLE_QUESTIONS) == 5
    for q in SAMPLE_QUESTIONS:
        assert caddy.route(q)[0] != "unknown"
        assert len(caddy.ask(q).split()) > 10


@pytest.mark.parametrize("question", SAMPLE_QUESTIONS + [
    "How far do I hit my 7 iron?", "How are my rounds going?", "Does the altitude matter?",
    "What's my best club?", "help", "hello", "tell me about bowling"])
def test_answers_stay_short(caddy, question):
    assert len(caddy.ask(question).split()) <= 50


def test_greeting_stays_short(caddy):
    assert len(caddy.greeting(with_questions=False).split()) <= 40


def test_answers_quote_real_numbers(caddy, data_dir):
    d = SessionLog(data_dir, today=TODAY).club_detail("Driver")
    worst = _flat(caddy.ask("What's my worst club?"))
    assert "Driver" in worst and "F grade" in worst
    assert f"{d['in_fairway']} of {d['shots']} swings found the fairway" in worst
    practice = _flat(caddy.ask("What should I practice?"))
    assert practice.index("1. Driver") < practice.index("2.")
    assert f"{d['in_fairway']} of {d['shots']}" in practice


def test_christmas_wants_a_new_driver(caddy, data_dir):
    d = SessionLog(data_dir, today=TODAY).club_detail("Driver")
    answer = _flat(caddy.ask("What should I ask for Christmas?"))
    assert "NEW DRIVER" in answer and "Santa" in answer
    assert f"Only {d['in_fairway']} of {d['shots']} drives" in answer
    assert "lump of coal" in answer


def test_club_answer_mentions_altitude(caddy):
    answer = _flat(caddy.ask("How far do I hit my 7 iron?"))
    assert "7 Iron" in answer and "Mile High" in answer


def test_greeting_knows_denver_and_lists_questions(caddy):
    hello = _flat(caddy.greeting())
    assert "Denver" in hello
    assert "yesterday" in hello
    for q in SAMPLE_QUESTIONS:
        assert q in hello


def test_memory_carries_between_chats(data_dir):
    first = AgentCaddy.from_data_dir(data_dir, today=TODAY, rng=random.Random(1))
    assert "I'll remember where we left off" in _flat(first.greeting())
    first.remember()
    memory = json.loads((data_dir / "caddy_memory.json").read_text())
    assert memory["last_session"] == "2026-12-07" and memory["worst_club"] == "Driver"

    later = date(2026, 12, 12)
    _add_session(data_dir, date(2026, 12, 11))
    second = AgentCaddy.from_data_dir(data_dir, today=later, rng=random.Random(1))
    hello = _flat(second.greeting())
    assert "1 new session since Dec 8." in hello
    assert "Driver's still sprayin' 24 yards." in hello

    same_day = AgentCaddy.from_data_dir(data_dir, today=TODAY, rng=random.Random(1))
    assert "Back again already?" not in _flat(same_day.greeting())
    second.remember()
    again = AgentCaddy.from_data_dir(data_dir, today=later, rng=random.Random(1))
    assert "Back again already?" in _flat(again.greeting())


def test_no_data_is_friendly(tmp_path):
    caddy = AgentCaddy.from_data_dir(tmp_path)
    assert "seed-demo" in caddy.ask("How did I do this week?")


def test_nicknames_rotate(data_dir):
    caddy = AgentCaddy.from_data_dir(data_dir, today=TODAY, rng=random.Random(3))
    used = set()
    for _ in range(40):
        answer = caddy.ask("hello")
        used |= {n for n in NICKNAMES if f"Howdy, {n}." in answer}
    assert len(used) >= 5


def test_call_me_pins_and_unpins_a_nickname(tmp_path):
    runner = CliRunner()
    seed_demo(tmp_path)
    base = ["--data-dir", str(tmp_path), "caddy"]
    out = runner.invoke(main, base + ["--call-me", "Ace", "hello"])
    assert out.exit_code == 0, out.output
    assert "Howdy, Ace" in _flat(out.output)
    assert load_profile(tmp_path) == Profile(nicknames=["Ace"])
    runner.invoke(main, base + ["--call-me", "mix", "hello"])
    assert load_profile(tmp_path).nicknames == NICKNAMES


def test_unwrapped_answers_for_the_browser(data_dir):
    caddy = AgentCaddy.from_data_dir(data_dir, today=TODAY, width=None)
    answer = caddy.ask("What should I ask for Christmas?")
    assert "\n" not in answer and len(answer) > 100


# -- dashboard -------------------------------------------------------------

@pytest.fixture
def client(data_dir):
    return TestClient(create_app(data_dir))


def test_api_greeting_and_questions(client, data_dir):
    res = client.get("/api/caddy")
    assert res.status_code == 200
    body = res.json()
    assert body["questions"] == SAMPLE_QUESTIONS
    assert "Denver" in body["greeting"] and "What's on your mind?" in body["greeting"]
    assert "Type 'bye'" not in body["greeting"]
    assert (data_dir / "caddy_memory.json").exists()


def test_api_ask(client):
    res = client.post("/api/caddy/ask", json={"question": "What should I ask for Christmas?"})
    assert res.status_code == 200
    assert "NEW DRIVER" in res.json()["answer"]
    assert client.post("/api/caddy/ask", json={"question": ""}).status_code == 422


def test_api_ask_rejects_other_sites(client):
    res = client.post("/api/caddy/ask", json={"question": "hi"},
                      headers={"origin": "https://evil.example"})
    assert res.status_code == 403


def test_api_without_data_is_friendly(tmp_path):
    body = TestClient(create_app(tmp_path)).get("/api/caddy").json()
    assert "seed-demo" in body["greeting"]
    assert not (tmp_path / "caddy_memory.json").exists()


@pytest.mark.parametrize("page", ["/", "/trends", "/shots", "/dispersion", "/scrape"])
def test_every_page_has_the_floating_caddy(client, page):
    html = client.get(page).text
    assert 'id="agent-caddy"' in html and "/api/caddy/ask" in html
    assert 'id="ac-clear"' in html
    for move in ("ac-towel", "ac-swing", "ac-flag"):
        assert move in html


def test_cli_conversation(tmp_path):
    runner = CliRunner()
    assert runner.invoke(main, ["--data-dir", str(tmp_path), "seed-demo"]).exit_code == 0
    out = runner.invoke(main, ["--data-dir", str(tmp_path), "caddy"],
                        input="What should I ask for Christmas?\n\nbye\n")
    assert out.exit_code == 0, out.output
    assert out.output.count("Agent Caddy:") == 3
    assert "NEW DRIVER" in _flat(out.output)
    assert "Keep your head down" in _flat(out.output)


def test_cli_log_round_and_rounds(tmp_path):
    runner = CliRunner()
    base = ["--data-dir", str(tmp_path)]
    out = runner.invoke(main, base + ["log-round", "--course", "Wellshire (sim)",
                                      "--score", "88", "--fairways", "6/14",
                                      "--date", "2026-12-06"])
    assert out.exit_code == 0, out.output
    assert "88 (+16)" in out.output
    bad = runner.invoke(main, base + ["log-round", "--course", "X", "--score", "80",
                                      "--fairways", "six"])
    assert bad.exit_code != 0 and "6/14" in bad.output
    listing = runner.invoke(main, base + ["rounds"])
    assert "Wellshire (sim)" in listing.output
