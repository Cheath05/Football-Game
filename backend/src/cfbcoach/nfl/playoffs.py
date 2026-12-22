"""The NFL playoffs: seven seeds a conference (four division winners, three wild cards), only the
#1 seed has a bye, and the bracket is reseeded after the Wild Card round: the #1 seed meets the
lowest seed left, the other two winners meet, the better seed at home. The conference champions
meet in the Super Bowl at a neutral site (calendar.yaml names the designated home team).

Pure: from the seeds and the winners so far, the next round's games. The career's side
(nfl/season.py) creates each round's games once the round before is over.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

CONFERENCES = ("afc", "nfc")
ROUNDS = ("wild-card", "divisional", "conference", "super-bowl")
WILD_CARD_PAIRS = ((4, 5), (3, 6), (2, 7))  # in the order they are played (the best last)


@dataclass(frozen=True)
class Matchup:
    round: str
    conference: str | None  # None: the Super Bowl
    number: int  # its place in the round, by when it's played (1 first)
    home: str  # the better seed (in the Super Bowl, the designated home team)
    away: str
    home_seed: int
    away_seed: int

    def key(self, season: int) -> str:
        where = self.conference or "nfl"
        return f"nfl-{season}-{self.round}-{where}-{self.number}"


def _seed(seeds: Sequence[str], team: str) -> int:
    return seeds.index(team) + 1


def next_round(round_key: str, seeds: Mapping[str, Sequence[str]],
               winners: Mapping[str, Sequence[str]], *, nfc_home: bool = True) -> list[Matchup]:
    """The games of ``round_key``. ``winners``: each conference's teams still alive after the
    round before (for the Super Bowl, the conference champions), any order."""
    out: list[Matchup] = []
    if round_key == "wild-card":
        raw = []
        for pair in WILD_CARD_PAIRS:
            for conf in CONFERENCES:
                s = seeds[conf]
                raw.append((conf, s[pair[0] - 1], s[pair[1] - 1], pair[0], pair[1]))
        return [Matchup(round_key, c, i, h, a, hs, as_)
                for i, (c, h, a, hs, as_) in enumerate(raw, start=1)]
    if round_key == "divisional":
        pairs: list[tuple[str, str, str]] = []
        top: list[tuple[str, str, str]] = []
        for conf in CONFERENCES:
            alive = sorted(winners[conf], key=lambda t: _seed(seeds[conf], t))
            if len(alive) != 4:
                raise ValueError(f"{conf}: the Divisional round needs 4 teams, not {len(alive)}")
            # Reseeded: #1 (the best left) meets the lowest left; the other two meet.
            top.append((conf, alive[0], alive[3]))
            pairs.append((conf, alive[1], alive[2]))
        return [Matchup(round_key, c, i, h, a, _seed(seeds[c], h), _seed(seeds[c], a))
                for i, (c, h, a) in enumerate(pairs + top, start=1)]
    if round_key == "conference":
        for i, conf in enumerate(CONFERENCES, start=1):
            alive = sorted(winners[conf], key=lambda t: _seed(seeds[conf], t))
            if len(alive) != 2:
                raise ValueError(f"{conf}: the Championship needs 2 teams, not {len(alive)}")
            out.append(Matchup(round_key, conf, i, alive[0], alive[1],
                               _seed(seeds[conf], alive[0]), _seed(seeds[conf], alive[1])))
        return out
    if round_key == "super-bowl":
        afc, nfc = winners["afc"][0], winners["nfc"][0]
        home, away = (nfc, afc) if nfc_home else (afc, nfc)
        hc, ac = ("nfc", "afc") if nfc_home else ("afc", "nfc")
        return [Matchup(round_key, None, 1, home, away, _seed(seeds[hc], home),
                        _seed(seeds[ac], away))]
    raise ValueError(f"no playoff round {round_key!r}")


def round_name(round_key: str, conference: str | None, super_bowl: str) -> str:
    """"AFC Wild Card", "NFC Divisional Round", "AFC Championship", "Super Bowl LXI"."""
    names = {"wild-card": "Wild Card", "divisional": "Divisional Round",
             "conference": "Championship"}
    if round_key == "super-bowl" or conference is None:
        return super_bowl
    return f"{conference.upper()} {names[round_key]}"
