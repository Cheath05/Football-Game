"""Rankings: a power rating, the AP and coaches polls as simulated voters, and the CFP committee.

Everything is on one scale, points of margin. The power rating is margins against opponents
(SRS) pulled toward a prior from the team's rating and prestige, the prior fading as games are
played. Voters see more than margins: a loss costs a set amount (less against a top team or by
a score), a win over a top team earns a little, a strong conference gets some credit, and each
voter adds a pull toward big brands, a lift for the conference they follow and weekly noise.
With last week's poll given, teams that didn't lose are pulled back toward their old place, so
the poll is sticky the way real ones are: winners hold or climb, losers drop. A ranked team that
hasn't played since the last poll holds its place on every ballot: only a team that beat a good
one since then can pass it (and it moves up when teams above it lose). As the season goes the
brand pull and the stickiness fade and the résumé counts for more, so by its end a record beats
a reputation.

The committee ranks résumés: the same losses and quality wins, strength of schedule and bad
losses, less of the eye test, head-to-head between close teams, and conference titles at the end.

Pure and seeded: the same inputs and seed give the same polls. FBS teams only are ranked; FCS
teams count as opponents.
"""

import statistics
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from cfbcoach.core.rng import derive_random, normal, randint
from cfbcoach.defs.season import (
    CommitteeDef,
    PowerDef,
    RankingsDef,
    ResumeDef,
    SeasonWeightDef,
    VoterPollDef,
)
from cfbcoach.defs.world import WorldDefs
from cfbcoach.season.results import GameResult


@dataclass(frozen=True)
class TeamPrior:
    key: str
    conference: str | None  # None for an independent
    level: Literal["FBS", "FCS"]
    rating: float  # team overall (FBS from the roster, FCS its stored rating)
    prestige: float  # 1-100


def team_priors(world: WorldDefs, fbs_ratings: Mapping[str, float]) -> tuple[TeamPrior, ...]:
    """Every team's prior from the world: FBS teams' ratings come from their rosters (the
    season loop passes ``world.team_ratings``' overalls), FCS teams' from the world files.
    FCS prestige isn't stored, so it stands at 50."""
    independent = {c.key for c in world.conferences if c.tier == "IND"}
    fbs = (TeamPrior(t.key, None if t.conference in independent else t.conference, "FBS",
                     float(fbs_ratings[t.key]), float(t.prestige)) for t in world.fbs)
    fcs = (TeamPrior(t.key, t.conference, "FCS", float(t.rating), 50.0) for t in world.fcs)
    return (*fbs, *fcs)


@dataclass(frozen=True)
class RankEntry:
    rank: int
    team: str
    points: int  # poll points (0 in the committee's ranking)
    first_place_votes: int
    previous_rank: int | None
    wins: int
    losses: int


@dataclass(frozen=True)
class Ranking:
    key: str  # "ap", "coaches", "cfp"
    name: str
    season: int
    week: int | None  # after this week's games; None for the preseason
    entries: tuple[RankEntry, ...]
    others: tuple[tuple[str, int], ...]  # others receiving votes: (team, points)

    def rank_of(self, team: str) -> int | None:
        for entry in self.entries:
            if entry.team == team:
                return entry.rank
        return None


# ---------------------------------------------------------------------------- power rating


def prior_points(priors: Sequence[TeamPrior], params: PowerDef) -> dict[str, float]:
    """Each team's expected margin against an average FBS team, before any games."""
    fbs = [p.rating for p in priors if p.level == "FBS"]
    fcs = [p.rating for p in priors if p.level == "FCS"]
    fbs_mean = statistics.fmean(fbs) if fbs else 0.0
    fcs_mean = statistics.fmean(fcs) if fcs else 0.0
    out: dict[str, float] = {}
    for p in priors:
        if p.level == "FBS":
            out[p.key] = (params.points_per_rating * (p.rating - fbs_mean)
                          + params.points_per_prestige * (p.prestige - 50.0))
        else:
            out[p.key] = params.fcs_offset + params.fcs_points_per_rating * (p.rating - fcs_mean)
    return out


def power_ratings(priors: Sequence[TeamPrior], results: Sequence[GameResult],
                  params: PowerDef) -> dict[str, float]:
    """The power rating of every team in ``priors``: a margin against an average FBS team."""
    prior = prior_points(priors, params)
    games: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in results:
        if r.home not in prior or r.away not in prior:
            raise ValueError(f"no prior for a team in {r.home}-{r.away}")
        edge = 0.0 if r.neutral else params.home_field
        diff = r.home_points - r.away_points - edge  # the home margin beyond home field
        capped = max(-params.margin_cap, min(params.margin_cap, diff))
        games[r.home].append((r.away, capped))
        games[r.away].append((r.home, -capped))
    rating = dict(prior)
    keys = sorted(prior)
    k = params.prior_games
    for _ in range(params.iterations):
        for t in keys:
            played = games.get(t)
            if played:
                total = sum(rating[o] + m for o, m in played)
                rating[t] = (k * prior[t] + total) / (k + len(played))
    return rating


def _power_ranks(power: Mapping[str, float], fbs: Sequence[str]) -> dict[str, int]:
    """FBS teams' places by power (1 = best); FCS teams aren't ranked."""
    ordered = sorted(fbs, key=lambda t: (-power[t], t))
    return {t: i for i, t in enumerate(ordered, start=1)}


def _quality(rank: int | None, cut: int) -> float:
    """1 for the best FBS team, falling to 0 at ``cut`` (and for FCS teams)."""
    if rank is None or rank > cut:
        return 0.0
    return 1.0 - (rank - 1) / cut


def _record(team: str, results: Sequence[GameResult]) -> tuple[int, int]:
    wins = sum(1 for r in results if r.winner == team)
    losses = sum(1 for r in results if r.loser == team)
    return wins, losses


def resume_points(team: str, results: Sequence[GameResult], ranks: Mapping[str, int],
                  fcs: Collection[str], params: ResumeDef) -> float:
    """What a team's results are worth to a voter beyond margins: losses cost, quality wins
    earn."""
    total = 0.0
    for r in results:
        if not r.involves(team):
            continue
        opponent = r.opponent(team)
        quality = _quality(ranks.get(opponent), params.quality_cut)
        if r.winner == team:
            total += params.quality_win * quality
            continue
        penalty = params.loss_penalty * (1.0 - params.top_loss_relief * quality)
        if -r.margin(team) <= params.close_margin:
            penalty *= 1.0 - params.close_loss_relief
        if opponent in fcs:
            penalty += params.fcs_loss_penalty
        total -= penalty
    return total


def _conference_credit(priors: Sequence[TeamPrior], power: Mapping[str, float],
                       share: float) -> dict[str, float]:
    """Credit for playing in a strong conference: a share of its average power above the FBS's.
    Independents have no conference schedule to credit."""
    fbs = [p for p in priors if p.level == "FBS"]
    members: dict[str, list[float]] = defaultdict(list)
    for p in fbs:
        if p.conference is not None:
            members[p.conference].append(power[p.key])
    overall = statistics.fmean(power[p.key] for p in fbs) if fbs else 0.0
    return {p.key: 0.0 if p.conference is None
            else share * (statistics.fmean(members[p.conference]) - overall) for p in fbs}


# ---------------------------------------------------------------------------- polls


@dataclass(frozen=True)
class _Voter:
    conference: str | None  # the one they follow
    prestige_pull: float  # their multiplier on the poll's brand pull


def _voters(key: str, params: VoterPollDef, fbs: Sequence[TeamPrior], seed: int,
            season: int) -> list[_Voter]:
    """The season's panel: the conference each voter follows (that of a random conference
    team, so big leagues have more followers) and how much brands pull them."""
    pool = [p for p in fbs if p.conference is not None] or list(fbs)
    voters = []
    for v in range(params.voters):
        rng = derive_random(seed, "poll-voter", key, season, v)
        follows = pool[randint(rng, 0, len(pool) - 1)].conference
        pull = max(0.0, normal(rng, 1.0, params.prestige_spread))
        voters.append(_Voter(follows, pull))
    return voters


def season_share(fbs: Sequence[TeamPrior], results: Sequence[GameResult],
                 params: SeasonWeightDef) -> float:
    """How much of a season has been played: the FBS teams' average games over a full season's
    (0 in the preseason, 1 by its end)."""
    keys = {p.key for p in fbs}
    games = sum((r.home in keys) + (r.away in keys) for r in results)
    return min(1.0, games / (len(keys) * params.games)) if keys else 0.0


def _earned(results: Sequence[GameResult], after: int, ranks: Mapping[str, int],
            cut: int) -> set[str]:
    """Teams with a win since poll week ``after`` over one at most ``cut`` in power."""
    return {r.winner for r in results
            if r.week > after and ranks.get(r.loser, cut + 1) <= cut}


def _hold(order: list[str], held: Sequence[tuple[str, int]], earned: Collection[str],
          before: Mapping[str, int]) -> list[str]:
    """A ballot with each held team (one that hasn't played since the last poll; ``held`` in its
    old order) back above everyone who was behind it then (``before``: last poll's places,
    unranked teams behind them all) and hasn't ``earned`` the move: they go just below it, in
    their order."""
    last = len(order) + 1
    for team, place in held:
        at = order.index(team)
        passed = [t for t in order[:at] if t not in earned and before.get(t, last) > place]
        if passed:
            gone = set(passed)
            order = [t for t in order[:at] if t not in gone] + [team] + passed + order[at + 1:]
    return order


def poll(key: str, priors: Sequence[TeamPrior], results: Sequence[GameResult],
         config: RankingsDef, *, seed: int, season: int, week: int | None,
         previous: Ranking | None = None, since: int | None = None,
         champion: str | None = None) -> Ranking:
    """A voters' poll (``key`` names it in config.polls: "ap" or "coaches") after ``week``'s
    games (``results``: every game so far), or the preseason poll with ``week=None`` and no
    results. ``previous`` is last week's poll: it gives each team's previous rank and makes the
    poll sticky. A team that lost since then isn't held to its old place: by default a loss in
    ``week`` itself; with ``since``, a loss in any week after it (the final poll comes weeks
    after the last one, with the bowls and the playoff between). ``champion``, for the final
    poll: the national champion, first on every ballot, as real voters put the playoff's
    winner."""
    params = config.polls[key]
    fbs = sorted((p for p in priors if p.level == "FBS"), key=lambda p: p.key)
    if len(fbs) < params.ballot:
        raise ValueError(f"{len(fbs)} FBS teams can't fill a {params.ballot}-team ballot")
    fcs = {p.key for p in priors if p.level == "FCS"}
    power = power_ratings(priors, results, config.power)
    ranks = _power_ranks(power, [p.key for p in fbs])
    credit = _conference_credit(priors, power, config.resume.conference_strength)
    weights = config.voters_season
    share = season_share(fbs, results, weights)
    brand = params.prestige_weight * (1.0 - weights.brand_fade * share)
    record = 1.0 + weights.record_growth * share
    late = max(0.0, share - weights.record_from) / (1.0 - weights.record_from)
    over: dict[str, int] = defaultdict(int)  # games over .500
    for r in results:
        over[r.winner] += 1
        over[r.loser] -= 1
    consensus = {
        p.key: power[p.key] + credit[p.key]
        + record * resume_points(p.key, results, ranks, fcs, config.resume)
        + weights.record_points * late * over[p.key]
        + brand * (p.prestige - 50.0)
        for p in fbs
    }
    after = since if since is not None else (week - 1 if week is not None else None)
    held: list[tuple[str, int]] = []
    earned: set[str] = set()
    before: dict[str, int] = {}
    if previous is not None and after is not None:
        lost_now = {r.loser for r in results if r.week > after}
        inertia = params.inertia * (1.0 - weights.inertia_fade * share)
        by_value = sorted(consensus.values(), reverse=True)
        for entry in previous.entries:
            if entry.team in consensus and entry.team not in lost_now:
                anchor = by_value[entry.rank - 1]
                consensus[entry.team] += inertia * (anchor - consensus[entry.team])
        played = {t for r in results if r.week > after for t in (r.home, r.away)}
        before = {e.team: e.rank for e in previous.entries}
        held = [(e.team, e.rank) for e in previous.entries
                if e.team in consensus and e.team not in played]
        earned = _earned(results, after, ranks, config.resume.earned_cut)
        if champion is not None:
            earned.add(champion)

    points: dict[str, int] = defaultdict(int)
    firsts: dict[str, int] = defaultdict(int)
    when = "preseason" if week is None else week
    for v, voter in enumerate(_voters(key, params, fbs, seed, season)):
        rng = derive_random(seed, "poll-ballot", key, season, when, v)
        values = {}
        for p in fbs:  # one draw per team, in key order, whatever the values
            value = consensus[p.key] + normal(rng, 0.0, params.noise)
            value += brand * (voter.prestige_pull - 1.0) * (p.prestige - 50.0)
            if p.conference is not None and p.conference == voter.conference:
                value += params.conference_bias
            values[p.key] = value
        if champion in values:
            values[champion] = max(values.values()) + 1.0
        ballot = sorted(values, key=lambda t: (-values[t], t))
        if held:
            ballot = _hold(ballot, held, earned, before)
        ballot = ballot[:params.ballot]
        for place, team in enumerate(ballot):
            points[team] += params.ballot - place
        firsts[ballot[0]] += 1

    order = sorted(points, key=lambda t: (-points[t], -firsts[t], -consensus[t], t))
    return Ranking(
        key=key,
        name=params.name,
        season=season,
        week=week,
        entries=_entries(order[:params.ballot], points, firsts, previous, results),
        others=tuple((t, points[t]) for t in order[params.ballot:]),
    )


def preseason_poll(key: str, priors: Sequence[TeamPrior], config: RankingsDef, *, seed: int,
                   season: int) -> Ranking:
    """The preseason poll: the priors (team rating and prestige) as the voters see them."""
    return poll(key, priors, (), config, seed=seed, season=season, week=None)


def _entries(order: Sequence[str], points: Mapping[str, int], firsts: Mapping[str, int],
             previous: Ranking | None, results: Sequence[GameResult]) -> tuple[RankEntry, ...]:
    entries = []
    for rank, team in enumerate(order, start=1):
        wins, losses = _record(team, results)
        entries.append(RankEntry(
            rank=rank, team=team, points=points.get(team, 0),
            first_place_votes=firsts.get(team, 0),
            previous_rank=previous.rank_of(team) if previous is not None else None,
            wins=wins, losses=losses))
    return tuple(entries)


# ---------------------------------------------------------------------------- the committee


def committee_rankings(priors: Sequence[TeamPrior], results: Sequence[GameResult],
                       config: RankingsDef, *, season: int, week: int,
                       champions: Collection[str] = (),
                       previous: Ranking | None = None) -> Ranking:
    """The CFP committee's top 25 after ``week``'s games. ``champions`` are conference
    champions, for the final ranking (Selection Day)."""
    params: CommitteeDef = config.committee
    fbs = sorted(p.key for p in priors if p.level == "FBS")
    fcs = {p.key for p in priors if p.level == "FCS"}
    power = power_ratings(priors, results, config.power)
    ranks = _power_ranks(power, fbs)
    opponents: dict[str, list[str]] = defaultdict(list)
    for r in results:
        opponents[r.home].append(r.away)
        opponents[r.away].append(r.home)
    fbs_power = statistics.fmean(power[t] for t in fbs)

    value: dict[str, float] = {}
    for t in fbs:
        played = opponents.get(t, [])
        sos = statistics.fmean(power[o] for o in played) - fbs_power if played else 0.0
        bad = sum(1 for r in results if r.loser == t
                  and (r.winner in fcs or ranks.get(r.winner, 0) > params.bad_loss_cut))
        value[t] = (params.power_weight * power[t]
                    + resume_points(t, results, ranks, fcs, config.resume)
                    + params.sos_weight * sos - params.bad_loss_penalty * bad
                    + (params.champion_bonus if t in champions else 0.0))
    order = sorted(fbs, key=lambda t: (-value[t], t))
    order = _head_to_head(order, results, params.head_to_head_places, params.ballot + 10)
    return Ranking(key="cfp", name=params.name, season=season, week=week,
                   entries=_entries(order[:params.ballot], {}, {}, previous, results),
                   others=())


def _head_to_head(order: list[str], results: Sequence[GameResult], places: int,
                  depth: int) -> list[str]:
    """A team that beat one ranked at most ``places`` above it, with no more losses, moves just
    above it. Passes repeat until nothing moves (bounded, for circles of results)."""
    if places == 0:
        return order
    beat = {(r.winner, r.loser) for r in results}
    losses: dict[str, int] = defaultdict(int)
    for r in results:
        losses[r.loser] += 1
    order = list(order)
    for _ in range(depth):
        moved = False
        for j in range(1, min(depth, len(order))):
            low = order[j]
            for i in range(max(0, j - places), j):
                high = order[i]
                if (low, high) in beat and (high, low) not in beat \
                        and losses[low] <= losses[high]:
                    order.insert(i, order.pop(j))
                    moved = True
                    break
        if not moved:
            break
    return order
