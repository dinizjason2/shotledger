"""Agent Caddy: a personal golf caddy that reads your ShotLedger sessions.

He knows you're a Denver golfer who winters on a simulator, remembers what
your bag looked like the last time you talked, and tells it to you straight
in an old Southern drawl. Every number he quotes comes from ``sessions.py``;
nothing is made up and no network or AI service is involved.
"""

import json
import random
import re
import textwrap
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from .sessions import SessionLog, club_detail, grade_clubs

SAMPLE_QUESTIONS = [
    "How did I do this week?",
    "What should I practice?",
    "What's my worst club?",
    "How did my last session go?",
    "What should I ask for Christmas?",
]
EXIT_WORDS = {"bye", "goodbye", "quit", "exit", "q", "see ya", "later"}

# Mile High air carries the ball roughly 2% farther per 1,000 ft of elevation.
ALTITUDE_GAIN_PER_1000_FT = 0.02
WIDTH = 76

_TIGHT = [
    "fine as frog hair split four ways",
    "steadier than a church pew on Sunday",
    "tighter than a tick on a hound dog",
    "straight as a preacher's part",
]
_WILD = [
    "wilder than a june bug on a string",
    "crooked as a dog's hind leg",
    "all over the place like a blind dog in a meat house",
    "lost as a goose in a snowstorm",
]
_NUMBER_WORDS = {"three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                 "eight": "8", "nine": "9", "fifty": "50", "fifty six": "56",
                 "fifty-six": "56"}


NICKNAMES = ["hoss", "slick", "partner", "big dog", "bubba", "son", "young'un",
             "cowboy", "sugar"]


@dataclass
class Profile:
    nicknames: list = field(default_factory=lambda: list(NICKNAMES))
    city: str = "Denver, Colorado"
    elevation_ft: int = 5280
    winter_setup: str = "golf simulator"
    spring_course: str = "City Park Golf Course"


def load_profile(data_dir: Path) -> Profile:
    path = Path(data_dir) / "caddy_profile.json"
    if path.exists():
        known = Profile.__dataclass_fields__
        data = {k: v for k, v in json.loads(path.read_text()).items() if k in known}
        return Profile(**data)
    return Profile()


def save_profile(data_dir: Path, profile: Profile) -> None:
    path = Path(data_dir) / "caddy_profile.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(profile), indent=2))


class AgentCaddy:
    def __init__(self, log: SessionLog, profile: Profile | None = None,
                 rng: random.Random | None = None, width: int | None = WIDTH):
        self.log = log
        self.width = width
        self.profile = profile or Profile()
        self.rng = rng or random.Random()
        self.memory_path = log.data_dir / "caddy_memory.json"
        self.memory = json.loads(self.memory_path.read_text()) if self.memory_path.exists() else {}

    @classmethod
    def from_data_dir(cls, data_dir: Path, today: date | None = None,
                      rng: random.Random | None = None,
                      width: int | None = WIDTH) -> "AgentCaddy":
        return cls(SessionLog(data_dir, today=today), load_profile(data_dir), rng, width)

    # -- conversation -----------------------------------------------------

    def ask(self, question: str) -> str:
        if not self.log.session_dates():
            return self._no_data()
        intent, club = self.route(question)
        handler = getattr(self, f"_{intent}")
        return handler(club) if intent == "club" else handler()

    def route(self, question: str) -> tuple:
        q = _normalize(question)
        words = set(q.split())
        club = self._find_club(q)
        if re.search(r"christmas|xmas|santa|stocking|present|gift|wish ?list", q):
            return "christmas", None
        if re.search(r"practi[cs]e|work on|drill|improve|get better|fix", q):
            return "practice", None
        if re.search(r"worst|weakest|weak club|bad club|hate", q):
            return "worst_answer", None
        if re.search(r"\bbest\b|strongest|favorite|most consistent", q):
            return "best", None
        if re.search(r"last session|last time|latest|yesterday|last night|last range", q):
            return "last_session", None
        if club:
            return "club", club
        if re.search(r"week|lately|how did i do|how am i doing|how m i doing", q):
            return "week", None
        if re.search(r"round|score|course|shoot|shot a\b", q):
            return "rounds", None
        if re.search(r"altitude|denver|mile high|thin air|elevation", q):
            return "denver", None
        if re.search(r"help|what can you|questions|what do you know", q):
            return "help", None
        if words & {"hi", "hello", "hey", "howdy", "yo"}:
            return "hello", None
        return "unknown", None

    def greeting(self, with_questions: bool = True) -> str:
        if not self.log.session_dates():
            return self._no_data()
        last = self.log.last_session()
        lines = [
            f"Howdy, {self._you()}. Agent Caddy, your Denver sim caddy. "
            f"Last session ({_when(last.session_date, self.log.today)}): your "
            f"{last.best['club']} was {_a(last.best['grade'])}, your {last.worst['club']} "
            f"{_a(last.worst['grade'])}. {self._memory_line()}",
        ]
        if with_questions:
            lines.append("Try one of these:")
            lines.extend(f"  {i}. {q}" for i, q in enumerate(SAMPLE_QUESTIONS, 1))
            lines.append("Type 'bye' when you're done.")
        else:
            lines[0] += " What's on your mind?"
        return self._wrap(lines)

    def farewell(self) -> str:
        worst = self._worst()
        tip = f" And go hit that {worst['club']}." if worst else ""
        return self._wrap([f"Keep your head down, {self._you()}.{tip}"])

    def remember(self) -> None:
        """Save what the bag looks like today so next time can compare."""
        last = self.log.last_session()
        worst = self._worst()
        driver = self.log.club_detail("Driver") if "Driver" in self.log.clubs() else None
        self.memory = {
            "last_chat": self.log.today.isoformat(),
            "last_session": last.session_date if last else None,
            "sessions_seen": len(self.log.session_dates()),
            "worst_club": worst["club"] if worst else None,
            "worst_grade": worst["grade"] if worst else None,
            "driver_spread_yd": driver["side_stdev"] if driver else None,
        }
        self.memory_path.parent.mkdir(parents=True, exist_ok=True)
        self.memory_path.write_text(json.dumps(self.memory, indent=2))

    # -- answers (kept to a few sentences: a caddy, not a lecture) ---------

    def _week(self) -> str:
        w = self.log.week()
        if not w.sessions:
            return self._wrap([f"Not one ball this week, {self._you()}. A swing left sittin' "
                               "rusts like a skillet."])
        week_shots = self.log.shots_between(w.start, w.end)
        graded = w.grades[w.grades["graded"]]
        worst = graded.loc[graded["miss_score"].idxmax()]
        best = graded.loc[graded["miss_score"].idxmin()]
        d = club_detail(week_shots, worst["club"])
        n = len(w.sessions)
        line = (f"{n} session{'s' if n != 1 else ''}, {w.shots} balls. Your {best['club']} was "
                f"the star ({best['grade']}). Your {worst['club']} got {_a(worst['grade'])}: "
                f"{d['in_fairway']} of {d['shots']} in the fairway.")
        if not w.rounds.empty:
            r = w.rounds.iloc[-1]
            line += f" Shot {r['score']} at {r['course']}."
        return self._wrap([line + f" Fix the {worst['club']} and you're a new golfer."])

    def _practice(self) -> str:
        graded = self._graded()
        worst = graded.iloc[-1]
        d = self.log.club_detail(worst["club"])
        if worst["avg_side"] > 8:
            fix = "You're slicin' it. Swing out toward right field through two alignment rods."
        elif worst["avg_side"] < -8:
            fix = "You're hookin' it. Weaken that grip a hair and hold your finish."
        else:
            fix = "Slow down and find the middle of the face."
        lines = [f"No bellyachin', {self._you()}:",
                 f"  1. {worst['club']}: two of every three balls. {fix}"]
        if len(graded) > 1:
            lines.append(f"  2. {graded.iloc[-2]['club']}: ten balls to keep it honest.")
        lines.append(f"Goal: 6 of 10 in the fairway. You're at {d['in_fairway']} of {d['shots']}.")
        return self._wrap(lines)

    def _worst(self) -> dict | None:
        graded = self._graded()
        return graded.iloc[-1].to_dict() if len(graded) else None

    def _worst_answer(self) -> str:
        worst = self._worst()
        d = self.log.club_detail(worst["club"])
        return self._wrap([
            f"Your {worst['club']}, {worst['grade']} grade, and it ain't close. "
            f"{d['in_fairway']} of {d['shots']} swings found the fairway, missin' "
            f"{abs(worst['avg_side']):.0f} yards {_side(worst['avg_side'])} on average."])

    def _best(self) -> str:
        best = self._graded().iloc[0]
        return self._wrap([
            f"Your {best['club']}, {best['grade']} grade: {best['avg']:.0f} yards and "
            f"{best['side_stdev']:.1f} yards of spread. {self._pick(_TIGHT).capitalize()}."])

    def _last_session(self) -> str:
        s = self.log.last_session()
        return self._wrap([
            f"{_when(s.session_date, self.log.today).capitalize()}: {s.shots} balls. "
            f"{s.best['club']} was {self._pick(_TIGHT)}. {s.worst['club']} was "
            f"{self._pick(_WILD)}, missin' {abs(s.worst['avg_side']):.0f} yards "
            f"{_side(s.worst['avg_side'])}."])

    def _club(self, club: str) -> str:
        d = self.log.club_detail(club)
        if d is None:
            return self._wrap([f"You ain't hit your {club} in a month, {self._you()}."])
        sea_level = d["avg"] / (1 + ALTITUDE_GAIN_PER_1000_FT * self.profile.elevation_ft / 1000)
        return self._wrap([
            f"Your {club}: {d['avg']:.0f} yards, {d['side_stdev']:.1f} yards of spread, grade "
            f"{d['grade']}. That's Mile High air. Call it {sea_level:.0f} at sea level."])

    def _rounds(self) -> str:
        rounds = self.log.rounds()
        if rounds.empty:
            return self._wrap(["No rounds yet. Log one with: shotledger log-round "
                               "--course \"Pebble Beach (sim)\" --score 84 --fairways 5/14"])
        recent = rounds.tail(5)
        line = (f"Last {len(recent)} rounds: {recent['score'].mean():.1f} average, best "
                f"{recent['score'].min()}.")
        with_fw = recent.dropna(subset=["fairways_total"])
        if not with_fw.empty and with_fw["fairways_total"].sum():
            hit, total = int(with_fw["fairways_hit"].sum()), int(with_fw["fairways_total"].sum())
            line += f" Only {hit} of {total} fairways. Get it in the short grass."
        return self._wrap([line])

    def _denver(self) -> str:
        p = self.profile
        gain = ALTITUDE_GAIN_PER_1000_FT * p.elevation_ft / 1000 * 100
        return self._wrap([
            f"At {p.elevation_ft:,} feet the ball flies about {gain:.0f}% farther. "
            "Play at sea level and you'll come up a club short."])

    def _christmas(self) -> str:
        worst = self._worst()
        if not worst:
            return self._no_data()
        if worst["club"] != "Driver":
            return self._wrap([f"Ask Santa for three lessons on your {worst['club']}. "
                               "It's the only thing in that bag on the naughty list."])
        d = self.log.club_detail("Driver")
        return self._wrap([
            f"A NEW DRIVER, {self._you()}. Tell Santa to underline it twice. Only "
            f"{d['in_fairway']} of {d['shots']} drives found the fairway. If he's fresh out, "
            "ask for a lump of coal. At least it'd go straight."])

    def _help(self) -> str:
        return self._wrap(["Ask me about your week, what to practice, your worst club, your "
                           "last session, a club (\"How far's my 7 iron?\"), your rounds, or "
                           "Christmas."])

    def _hello(self) -> str:
        return self._wrap([f"Howdy, {self._you()}. What's on your mind?"])

    def _unknown(self) -> str:
        return self._wrap([f"Went right over my head, {self._you()}. Try \"What should I "
                           "practice?\""])

    def _no_data(self) -> str:
        return self._wrap(["No sessions yet. Run 'shotledger seed-demo' or scrape a TrackMan "
                           "report."])

    # -- helpers ----------------------------------------------------------

    def _graded(self):
        """Clubs graded over the last 30 days, best first."""
        graded = grade_clubs(self.log.recent_shots(30))
        graded = graded[graded["graded"]] if not graded.empty else graded
        return graded.sort_values("miss_score").reset_index(drop=True)

    def _memory_line(self) -> str:
        m = self.memory
        if not m.get("last_chat"):
            return "I'll remember where we left off."
        new = len(self.log.session_dates()) - (m.get("sessions_seen") or 0)
        if new > 0:
            line = f"{new} new session{'s' if new != 1 else ''} since {_short(m['last_chat'])}. Good."
        elif m["last_chat"] == self.log.today.isoformat():
            line = "Back again already?"
        else:
            line = f"No sim time since {_short(m['last_chat'])}."
        old = m.get("driver_spread_yd")
        driver = self.log.club_detail("Driver") if "Driver" in self.log.clubs() else None
        if old and driver:
            now = driver["side_stdev"]
            if now <= old - 1.5:
                line += f" Driver spread's down to {now:.0f} yards. I see you."
            elif now >= old + 1.5:
                line += f" Driver spread's up to {now:.0f} yards. Wrong way."
            else:
                line += f" Driver's still sprayin' {now:.0f} yards."
        return line

    def _find_club(self, q: str) -> str | None:
        for word, digit in _NUMBER_WORDS.items():
            q = re.sub(rf"\b{word}\b", digit, q)
        for club in self.log.clubs():
            if any(re.search(rf"\b{re.escape(alias)}\b", q) for alias in _aliases(club)):
                return club
        return None

    def _pick(self, options):
        return self.rng.choice(options)

    def _you(self) -> str:
        return self._pick(self.profile.nicknames or NICKNAMES)

    def _wrap(self, lines) -> str:
        return _wrap(lines, self.width)


def _aliases(club: str) -> list:
    low = club.lower()
    aliases = [low, low.replace(" ", "")]
    num = re.match(r"(\d+) (iron|wood|hybrid|wedge)", low)
    if num:
        n, kind = num.groups()
        aliases.append(f"{n}{kind[0]}")
        if kind == "wedge":
            aliases.append(n)
    if low == "pitching wedge":
        aliases += ["pw", "pitching"]
    if low == "56 wedge":
        aliases += ["sand wedge", "sw"]
    if low == "driver":
        aliases += ["big stick", "big dog", "1 wood"]
    return aliases


def _normalize(text: str) -> str:
    text = text.lower().replace("\u2019", "'")
    text = re.sub(r"[^a-z0-9' -]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _wrap(lines, width: int | None = WIDTH) -> str:
    out = []
    for line in lines:
        if not line:
            continue
        if line.startswith("  "):
            marker = line[:line.index(" ", 2) + 1]
            out.append(textwrap.fill(line, width, subsequent_indent=" " * len(marker))
                       if width else line)
        else:
            out.append(textwrap.fill(line, width) if width else line)
    joined, prev_bullet = [], False
    for block in out:
        bullet = block.startswith("  ")
        joined.append(("\n" if bullet and prev_bullet else "\n\n") + block if joined else block)
        prev_bullet = bullet
    return "".join(joined)


def _a(grade: str) -> str:
    return f"{'an' if grade in ('A', 'E', 'F') else 'a'} {grade}"


def _side(value: float) -> str:
    return "right" if value > 0 else "left"


def _pct(n, total) -> str:
    return f"{(n / total * 100 if total else 0):.0f}%"


def _to_par(value) -> str:
    value = int(value)
    return "even" if value == 0 else (f"+{value}" if value > 0 else str(value))


def _short(iso: str) -> str:
    d = date.fromisoformat(str(iso)[:10])
    return f"{d:%b} {d.day}"


def _when(iso: str, today: date) -> str:
    d = date.fromisoformat(str(iso)[:10])
    days = (today - d).days
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    return f"{d:%A}, {days} days ago"
