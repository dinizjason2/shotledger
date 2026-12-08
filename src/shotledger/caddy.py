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

from .sessions import FAIRWAY_HALF_WIDTH_YD, SessionLog, club_detail, grade_clubs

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
_ENCOURAGE = [
    "You ain't broke, you're just bent a little, and bent things straighten.",
    "One bad club don't make a bad golfer, any more than one bad tomato makes a bad garden.",
    "The problem's all in one spot. That's a weed, not a whole field of 'em.",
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
        p = self.profile
        if not self.log.session_dates():
            return self._no_data()
        lines = [
            f"Well, howdy, {self._you()}. Agent Caddy here. I'm your caddy for the "
            f"{p.city.split(',')[0]} winter, while the snow's on {p.spring_course} and "
            f"you're swingin' at a {p.winter_setup} screen instead.",
        ]
        last = self.log.last_session()
        lines.append(
            f"Last time out was {_when(last.session_date, self.log.today)}: {last.shots} balls "
            f"with {len(last.clubs)} clubs. Your {last.best['club']} was the belle of the ball "
            f"({_a(last.best['grade'])}). Your {last.worst['club']} was "
            f"{self._pick(_WILD)} ({_a(last.worst['grade'])}).")
        lines.append(self._memory_line())
        if with_questions:
            lines.append("Ask me anything. Here's a few to get you started:")
            lines.extend(f"  {i}. {q}" for i, q in enumerate(SAMPLE_QUESTIONS, 1))
            lines.append("Type 'bye' when you're done.")
        else:
            lines.append("Ask me anything, or tap one of them questions below.")
        return self._wrap(lines)

    def farewell(self) -> str:
        worst = self._worst()
        tip = f" And go hit that {worst['club']}." if worst else ""
        return self._wrap([f"Alright, {self._you()}. Keep your head down and your "
                      f"expectations reasonable.{tip}"])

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

    # -- answers ----------------------------------------------------------

    def _week(self) -> str:
        w = self.log.week()
        name = self._you()
        if not w.sessions:
            last = self.log.last_session()
            return self._wrap([
                f"This week? You ain't hit a single ball on that {self.profile.winter_setup} "
                f"in seven days, {name}. Last session was {_when(last.session_date, self.log.today)}. "
                "A swing's like a cast iron skillet: leave it sittin' and it rusts."])
        week_shots = self.log.shots_between(w.start, w.end)
        graded = w.grades[w.grades["graded"]]
        worst = graded.loc[graded["miss_score"].idxmax()]
        best = graded.loc[graded["miss_score"].idxmin()]
        good = graded[graded["grade"].isin(["A", "B"])]
        d = club_detail(week_shots, worst["club"])

        times = "once" if len(w.sessions) == 1 else ("twice" if len(w.sessions) == 2
                                                    else f"{len(w.sessions)} times")
        lines = [
            f"This week ({_short(w.start)} to {_short(w.end)}) you made it to the sim {times} "
            f"and hit {w.shots} balls. "
            + ("That's showin' up, and showin' up is half of it." if len(w.sessions) >= 2
               else "Once a week keeps the rust off, barely."),
        ]
        if len(good):
            names = _join(list(good["club"]))
            lines.append(
                f"Good news first. {names} all graded "
                f"{'A' if set(good['grade']) == {'A'} else 'A or B'}. Your {best['club']} was the "
                f"star: {best['avg']:.0f} yards average carry and only {best['side_stdev']:.1f} "
                f"yards of side-to-side spread. That's {self._pick(_TIGHT)}.")
        lines.append(
            f"Now the bad news, and you knew it was comin'. Your {worst['club']} got "
            f"{_a(worst['grade'])}. {d['shots']} swings, and {d['in_fairway']} would've found a "
            f"30-yard fairway. Average miss was {abs(worst['avg_side']):.0f} yards "
            f"{_side(worst['avg_side'])}, widest was {d['widest_miss']:.0f} "
            f"{d['widest_miss_side']}. That club's {self._pick(_WILD)}.")
        trend = self._trend_line(w.changes, worst["club"])
        if trend:
            lines.append(trend)
        if not w.rounds.empty:
            parts = [f"{r.course} {r.score} ({_to_par(r.to_par)}"
                     + (f", {int(r.fairways_hit)}/{int(r.fairways_total)} fairways"
                        if pd.notna(r.fairways_total) and pd.notna(r.fairways_hit) else "")
                     + ")" for r in w.rounds.itertuples()]
            lines.append(f"On the course: {_join(parts)}. Them irons kept you alive. The tee "
                         "box is where you're bleedin' strokes.")
        lines.append(f"Verdict: your irons are carryin' this team like a mule haulin' a piano. "
                     f"Fix the {worst['club']} and you're a different golfer.")
        return self._wrap(lines)

    def _practice(self) -> str:
        graded = self._graded()
        worst = graded.iloc[-1]
        d = self.log.club_detail(worst["club"])
        runner_up = graded.iloc[-2] if len(graded) > 1 else None
        best = graded.iloc[0]
        name = self._you()
        lines = [f"Here's your practice plan, {name}, and I don't want to hear no bellyachin'."]
        lines.append(f"1. {worst['club']}: two of every three balls you hit. It graded "
                     f"{_a(worst['grade'])} over the last 30 days with "
                     f"{worst['side_stdev']:.0f} yards of spread.")
        if worst["avg_side"] > 8:
            lines.append(
                f"  - The problem: your path is comin' {abs(d['club_path'] or 0):.1f} degrees "
                f"out-to-in and the face is {d['face_to_path'] or 0:.1f} degrees open to that "
                "path. That's a slice recipe, plain as day.")
            lines.append(
                "  - The drill: stick two alignment rods in the floor just wider than the "
                "clubhead and swing through 'em without touchin'. Feel like you're swingin' "
                "out toward right field.")
        elif worst["avg_side"] < -8:
            lines.append(
                f"  - The problem: you're closin' the face {abs(d['face_to_path'] or 0):.1f} "
                "degrees to your path and hookin' it.")
            lines.append("  - The drill: weaken that grip a hair and hold the finish facing "
                         "the target.")
        if worst["mishit_pct"] >= 10:
            lines.append(
                f"  - Contact: {worst['mishit_pct']:.0f}% of your swings came off the heel or "
                "got topped. Spray foot powder on the face so you can see where you hit it.")
        lines.append(
            f"  - The goal for the next two weeks: spread under "
            f"{FAIRWAY_HALF_WIDTH_YD:.0f} yards and 6 of every 10 inside a 30-yard fairway. "
            f"Right now you're at {d['in_fairway']} of {d['shots']}.")
        if runner_up is not None:
            lines.append(
                f"2. Your next weakest club is your {runner_up['club']}, and it's got "
                f"{_a(runner_up['grade'])}. It ain't broke. Ten balls a session keeps it honest.")
        lines.append(
            f"3. Quit hittin' {best['club']}s just because they feel good. You're already "
            f"{self._pick(_TIGHT)} with it. Polishin' a clean truck while the barn's on fire "
            "don't help nobody.")
        lines.append("Next session, 60 balls: 10 wedges to loosen up, 35 drivers in sets of "
                     "five with a full reset between each, and 15 irons to finish on a happy note.")
        lines.append(self._pick(_ENCOURAGE))
        return self._wrap(lines)

    def _worst(self) -> dict | None:
        graded = self._graded()
        return graded.iloc[-1].to_dict() if len(graded) else None

    def _worst_answer(self) -> str:
        graded = self._graded()
        worst = graded.iloc[-1]
        d = self.log.club_detail(worst["club"])
        name = self._you()
        lines = [f"Ain't no mystery here, {name}. It's your {worst['club']}, and it ain't close. "
                 f"{worst['grade']} grade.",
                 f"  - {d['shots']} swings in the last 30 days, {d['in_fairway']} inside a "
                 f"30-yard fairway ({_pct(d['in_fairway'], d['shots'])}).",
                 f"  - Average miss {abs(worst['avg_side']):.0f} yards {_side(worst['avg_side'])}. "
                 f"Widest was {d['widest_miss']:.0f} yards {d['widest_miss_side']}.",
                 f"  - {worst['side_stdev']:.0f} yards of side-to-side spread, and "
                 f"{worst['mishit_pct']:.0f}% mishits."]
        if len(graded) > 1:
            nxt = graded.iloc[-2]
            ratio = worst["side_stdev"] / max(nxt["side_stdev"], 0.1)
            lines.append(
                f"Your next worst club is your {nxt['club']} with {_a(nxt['grade'])}. Your "
                f"{worst['club']} sprays it {ratio:.0f} times wider. That's the difference "
                "between a porch light and a forest fire.")
        lines.append(self._pick(_ENCOURAGE))
        return self._wrap(lines)

    def _best(self) -> str:
        best = self._graded().iloc[0]
        return self._wrap([
            f"That'd be your {best['club']}, {best['grade']} grade. {best['avg']:.0f} yards "
            f"average carry, {best['side_stdev']:.1f} yards of spread, and "
            f"{best['shots']} shots to prove it. That club's {self._pick(_TIGHT)}. "
            "Don't go changin' a thing."])

    def _last_session(self) -> str:
        s = self.log.last_session()
        lines = [f"Last session was {_when(s.session_date, self.log.today)}. "
                 f"{s.shots} balls, {len(s.clubs)} clubs:"]
        for r in s.grades.sort_values("avg", ascending=False).itertuples():
            lines.append(f"  - {r.club}: {r.avg:.0f} yd carry, {r.side_stdev:.1f} yd spread, "
                         f"grade {r.grade}")
        lines.append(
            f"{s.best['club']} was {self._pick(_TIGHT)}. {s.worst['club']} was "
            f"{self._pick(_WILD)}, missin' {abs(s.worst['avg_side']):.0f} yards "
            f"{_side(s.worst['avg_side'])} on average. I remember it 'cause I had to watch it.")
        return self._wrap(lines)

    def _club(self, club: str) -> str:
        d = self.log.club_detail(club)
        if d is None:
            return self._wrap([f"You ain't hit your {club} in the last month. Can't grade a "
                          "horse that ain't left the barn."])
        sea_level = d["avg"] / (1 + ALTITUDE_GAIN_PER_1000_FT * self.profile.elevation_ft / 1000)
        lines = [
            f"Your {club}, last 30 days: {d['shots']} shots, {d['avg']:.0f} yards average "
            f"carry (middle 60%: {d['middle_60']:.0f}), longest {d['longest']:.0f}, shortest "
            f"{d['shortest']:.0f}. Spread is {d['side_stdev']:.1f} yards and the grade is "
            f"{d['grade']}.",
        ]
        if d["grade"] in ("A", "B"):
            lines.append(f"That club's {self._pick(_TIGHT)}. Trust it.")
        else:
            lines.append(f"That club's {self._pick(_WILD)}. Only {d['in_fairway']} of "
                         f"{d['shots']} would've found a 30-yard fairway.")
        lines.append(f"Mind you, that's Mile High air. At sea level, call it about "
                     f"{sea_level:.0f} yards, so don't go braggin' to your cousins in Georgia.")
        return self._wrap(lines)

    def _rounds(self) -> str:
        rounds = self.log.rounds()
        if rounds.empty:
            return self._wrap(["You ain't logged a round yet. Try: shotledger log-round "
                          "--course \"Pebble Beach (sim)\" --score 84 --fairways 5/14"])
        recent = rounds.tail(5)
        lines = ["Your last few rounds on the sim:"]
        for r in recent.itertuples():
            fw = (f", {int(r.fairways_hit)}/{int(r.fairways_total)} fairways"
                  if pd.notna(r.fairways_total) and pd.notna(r.fairways_hit) else "")
            lines.append(f"  - {_short(r.played_on)}: {r.course}, {r.score} ({_to_par(r.to_par)}{fw})")
        avg = recent["score"].mean()
        lines.append(f"You're averagin' {avg:.1f}.")
        with_fw = recent.dropna(subset=["fairways_total"])
        if not with_fw.empty and with_fw["fairways_total"].sum():
            hit = int(with_fw["fairways_hit"].sum())
            total = int(with_fw["fairways_total"].sum())
            lines[-1] += (f" Fairways hit: {hit} of {total} ({_pct(hit, total)}). Shootin' that "
                          "with your irons doin' all the work is like winnin' a pie contest with "
                          "one arm tied behind your back. Get the ball in the short grass.")
        return self._wrap(lines)

    def _denver(self) -> str:
        p = self.profile
        gain = ALTITUDE_GAIN_PER_1000_FT * p.elevation_ft / 1000 * 100
        return self._wrap([
            f"You're in {p.city}, {p.elevation_ft:,} feet up, and that thin air carries the ball "
            f"roughly {gain:.0f}% farther than at sea level. Your sim's set for Mile High, so "
            "every number I quote you has that free ride baked in.",
            f"Come spring at {p.spring_course}, the yardages will feel the same. Go play Myrtle "
            "Beach and you'll come up a club short all day, sure as the sun comes up."])

    def _christmas(self) -> str:
        worst = self._worst()
        if not worst:
            return self._no_data()
        if worst["club"] != "Driver":
            return self._wrap([f"Ask Santa for three lessons on your {worst['club']}. "
                          "It's the only thing in that bag on the naughty list."])
        d = self.log.club_detail("Driver")
        good = [g for g in self._graded().to_dict("records")
                if g["club"] != "Driver" and g["grade"] in ("A", "B")]
        best = good[0]["club"] if good else "irons"
        name = self._you()
        return self._wrap([
            f"Christmas? Shoot, {name}, that ain't even a question. You march right up to "
            "Santa and ask for a NEW DRIVER. Underline it twice. Put it above world peace.",
            "Here's what that old stick did for you the last 30 days, and I'm sorry you've "
            "gotta hear it this close to the holidays:",
            f"  - {d['shots']} drives, and only {d['in_fairway']} would've found a 30-yard "
            f"fairway. That's {_pct(d['in_fairway'], d['shots'])}. A blindfolded mule could "
            "do better, and he ain't even got thumbs.",
            f"  - {d['slices']} of 'em sliced more than 15 yards right. The widest one went "
            f"{d['widest_miss']:.0f} yards {d['widest_miss_side']}. That ball's seen more "
            "neighborhoods than the mailman.",
            f"  - {d['mishit_pct']:.0f}% of 'em came off the heel or got topped. You're "
            "hittin' a simulator in a warm room. There ain't even any wind to blame.",
            f"Meanwhile, your {best} is {self._pick(_TIGHT)}, and the rest of the bag is "
            "pullin' As. Then out comes the driver and it's like watchin' a hog try to waltz.",
            "Write the letter like this: \"Dear Santa, I've been good. My irons have been "
            "GREAT. My driver has been on the naughty list since Thanksgiving. Please take it "
            "back to the North Pole and let the elves use it to stir the cocoa.\"",
            "Good news is, Denver's already a mile closer to the sky, so it's a short trip "
            "for the sleigh.",
            f"Now, harsh but fair: your path's comin' {abs(d['club_path'] or 0):.0f} degrees "
            "out-to-in. A new driver with that swing is like a new saddle on a three-legged "
            "horse. So ask for a fitting and three lessons to go with it. And if Santa's "
            "fresh out of drivers? Ask for a lump of coal. At least it'd go straight."])

    def _help(self) -> str:
        lines = ["I know your sessions, your rounds and your bag. Ask me things like:"]
        lines.extend(f"  - {q}" for q in SAMPLE_QUESTIONS)
        lines += ["  - How far do I hit my 7 iron?", "  - How are my rounds going?",
                  "  - Does the Denver altitude matter?"]
        return self._wrap(lines)

    def _hello(self) -> str:
        return self._wrap([f"Howdy, {self._you()}. What's on your mind? "
                      "Ask me 'What should I practice?' if you're feelin' brave."])

    def _unknown(self) -> str:
        return self._wrap(["I'm just an old caddy, and that one went right over my head like a "
                      "Denver driver over the fence. Try one of these:"]
                     + [f"  - {q}" for q in SAMPLE_QUESTIONS])

    def _no_data(self) -> str:
        return self._wrap(["I ain't got a single session to look at. Load the sample data with "
                      "'shotledger seed-demo', or scrape a TrackMan report, and holler back."])

    # -- helpers ----------------------------------------------------------

    def _graded(self):
        """Clubs graded over the last 30 days, best first."""
        graded = grade_clubs(self.log.recent_shots(30))
        graded = graded[graded["graded"]] if not graded.empty else graded
        return graded.sort_values("miss_score").reset_index(drop=True)

    def _memory_line(self) -> str:
        m = self.memory
        if not m.get("last_chat"):
            return ("First time we're talkin', so I've been through your whole bag. "
                    "I'll remember where we left off.")
        seen = m.get("sessions_seen") or 0
        new = len(self.log.session_dates()) - seen
        parts = []
        if new > 0:
            parts.append(f"Since we last talked on {_short(m['last_chat'])}, you've put in {new} "
                         f"more session{'s' if new != 1 else ''}. Good. A dog don't learn to "
                         "hunt sittin' on the porch.")
        elif m["last_chat"] == self.log.today.isoformat():
            parts.append("Back again already? Ain't nothin' changed since we talked earlier "
                         "today, but I'll go over it again.")
        else:
            parts.append(f"You ain't been to the sim since we talked on {_short(m['last_chat'])}. "
                         "That screen ain't gonna swing itself.")
        old = m.get("driver_spread_yd")
        driver = self.log.club_detail("Driver") if "Driver" in self.log.clubs() else None
        if old and driver:
            now = driver["side_stdev"]
            if now <= old - 1.5:
                parts.append(f"Your driver spread's down from {old:.0f} yards to {now:.0f}. I see you.")
            elif now >= old + 1.5:
                parts.append(f"Your driver spread went from {old:.0f} yards to {now:.0f}. "
                             "Wrong direction, partner.")
            else:
                parts.append(f"Driver's still sprayin' it {now:.0f} yards either side, same as "
                             "last time. I ain't forgot.")
        return " ".join(parts)

    def _trend_line(self, changes, worst_club) -> str:
        if changes is None or changes.empty:
            return ""
        others = changes[changes["club"] != worst_club]
        bad = changes[changes["club"] == worst_club]
        parts = []
        if not others.empty:
            avg = others["spread_change"].mean()
            parts.append(f"Compared with the four weeks before, the rest of your bag got "
                         f"{abs(avg):.1f} yards {'tighter' if avg < 0 else 'looser'} on average")
        if not bad.empty:
            change = bad["spread_change"].iloc[0]
            word = "tighter" if change < 0 else "wider"
            parts.append(f"the {worst_club} got {abs(change):.1f} yards {word}"
                         + (", which is like bailin' a bass boat with a teaspoon" if change < 0 else ""))
        return (" and ".join(parts) + ".") if parts else ""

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


def _join(items) -> str:
    items = list(items)
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _short(iso: str) -> str:
    d = date.fromisoformat(str(iso)[:10])
    return f"{d:%b} {d.day}"


def _when(iso: str, today: date) -> str:
    d = date.fromisoformat(str(iso)[:10])
    days = (today - d).days
    if days == 0:
        return f"today, {d:%A}"
    if days == 1:
        return f"yesterday, {d:%A} {d:%B} {d.day}"
    return f"{d:%A}, {d:%B} {d.day}, {days} days ago"
