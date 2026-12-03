"""Rankings: the power rating, the simulated polls (preseason and weekly) and the committee, on
a small league of plain inputs, plus the priors built from the real world."""

import pytest

from cfbcoach.defs.loader import load_world
from cfbcoach.defs.season import RankingsDef, load_season_config
from cfbcoach.season.rankings import (
    Ranking,
    TeamPrior,
    committee_rankings,
    poll,
    power_ratings,
    preseason_poll,
    prior_points,
    team_priors,
)
from cfbcoach.season.results import GameResult

SEASON = 2026
FBS = [f"t{i:02d}" for i in range(36)]


@pytest.fixture(scope="module")
def config() -> RankingsDef:
    return load_season_config().rankings


def _priors() -> list[TeamPrior]:
    """36 FBS teams in three conferences, best first, and six FCS teams."""
    priors = [TeamPrior(key, f"c{i % 3}", "FBS", 87.0 - 0.4 * i, 90.0 - 2 * i)
              for i, key in enumerate(FBS)]
    priors += [TeamPrior(f"f{i}", "fcs", "FCS", 50.0, 50.0) for i in range(6)]
    return priors


def _week(week: int, upsets: dict[str, str] | None = None,
          resting: tuple[str, ...] = ()) -> list[GameResult]:
    """One week: each team plays the team ``week + 1`` places down the list (wrapping), and
    the better team wins by a margin that grows with the gap, unless ``upsets`` says the
    underdog (key) beats the favourite (value). Teams in ``resting`` have a bye."""
    upsets = upsets or {}
    order = [t for t in FBS if t not in resting]
    games = []
    used: set[str] = set()
    step = week % (len(order) // 2) + 1
    for i, team in enumerate(order):
        rival = order[(i + step) % len(order)]
        if team in used or rival in used:
            continue
        used.update((team, rival))
        better, worse = sorted((team, rival))
        margin = 3 + abs(FBS.index(team) - FBS.index(rival))
        if upsets.get(worse) == better:
            better, worse, margin = worse, better, 3
        games.append(GameResult(better, worse, 20 + margin, 20, week=week, neutral=True))
    return games


def test_priors_put_fcs_teams_well_below(config: RankingsDef) -> None:
    prior = prior_points(_priors(), config.power)
    assert prior["t00"] > prior["t20"] > prior["t35"] > prior["f0"]
    assert prior["f0"] == pytest.approx(config.power.fcs_offset)


def test_power_ratings_follow_results(config: RankingsDef) -> None:
    priors = _priors()
    before = power_ratings(priors, [], config.power)
    assert before == prior_points(priors, config.power)
    rout = [GameResult("t30", "t05", 45, 10, week=w, neutral=True) for w in range(3)]
    after = power_ratings(priors, rout, config.power)
    assert after["t30"] > before["t30"] and after["t05"] < before["t05"]
    # Home field: the same score is worth less to the home team than on a neutral field.
    home = power_ratings(priors, [GameResult("t30", "t05", 30, 20, week=1)], config.power)
    neutral = power_ratings(priors, [GameResult("t30", "t05", 30, 20, week=1, neutral=True)],
                            config.power)
    assert home["t30"] < neutral["t30"]
    with pytest.raises(ValueError, match="no prior"):
        power_ratings(priors, [GameResult("t00", "nobody", 30, 20)], config.power)


def _check_ballots(ranking: Ranking, voters: int, ballot: int = 25) -> None:
    teams = [e.team for e in ranking.entries]
    assert len(teams) == len(set(teams)) == ballot
    assert all(t in FBS for t in teams)  # FCS teams are never ranked
    assert [e.rank for e in ranking.entries] == list(range(1, ballot + 1))
    points = [e.points for e in ranking.entries]
    assert points == sorted(points, reverse=True)
    total = sum(points) + sum(p for _, p in ranking.others)
    assert total == voters * ballot * (ballot + 1) // 2
    assert sum(e.first_place_votes for e in ranking.entries) == voters


def test_preseason_polls_follow_the_prior(config: RankingsDef) -> None:
    ap = preseason_poll("ap", _priors(), config, seed=1, season=SEASON)
    _check_ballots(ap, config.polls["ap"].voters)
    assert ap.week is None and ap.name == "AP Top 25"
    assert ap.entries[0].team in ("t00", "t01")
    assert {e.team for e in ap.entries[:10]} <= set(FBS[:14])
    coaches = preseason_poll("coaches", _priors(), config, seed=1, season=SEASON)
    _check_ballots(coaches, config.polls["coaches"].voters)
    assert coaches.entries[0].first_place_votes > 0


def test_polls_are_seeded(config: RankingsDef) -> None:
    priors = _priors()
    results = _week(0) + _week(1)
    one = poll("ap", priors, results, config, seed=5, season=SEASON, week=1)
    assert poll("ap", priors, results, config, seed=5, season=SEASON, week=1) == one
    other = poll("ap", priors, results, config, seed=6, season=SEASON, week=1)
    assert [e.points for e in other.entries] != [e.points for e in one.entries]


def _season(config: RankingsDef, weeks: int, seed: int = 3,
            upsets: dict[int, dict[str, str]] | None = None,
            byes: dict[int, tuple[str, ...]] | None = None) -> list[Ranking]:
    priors = _priors()
    results: list[GameResult] = []
    polls = [preseason_poll("ap", priors, config, seed=seed, season=SEASON)]
    for week in range(weeks):
        results += _week(week, (upsets or {}).get(week), (byes or {}).get(week, ()))
        polls.append(poll("ap", priors, results, config, seed=seed, season=SEASON, week=week,
                          previous=polls[-1]))
    return polls


def test_a_strong_unbeaten_team_stays_near_the_top(config: RankingsDef) -> None:
    for ranking in _season(config, 10)[1:]:
        _check_ballots(ranking, config.polls["ap"].voters)
        top = ranking.entries[0]
        assert ranking.rank_of("t00") is not None and ranking.rank_of("t00") <= 2  # type: ignore[operator]
        assert top.losses == 0


def test_a_loss_drops_a_team(config: RankingsDef) -> None:
    # Week 1 pairs t00 (first after week 0) with t02; in the shocked season t02 wins.
    calm = _season(config, 2)
    shocked = _season(config, 2, upsets={1: {"t02": "t00"}})
    assert calm[1].rank_of("t00") == shocked[1].rank_of("t00") == 1
    assert calm[2].rank_of("t00") == 1
    after = shocked[2].rank_of("t00")
    assert after is None or after >= 3
    entry = next(e for e in shocked[2].entries if e.team == "t00")
    assert (entry.wins, entry.losses, entry.previous_rank) == (1, 1, 1)
    assert (shocked[2].rank_of("t02") or 99) < (calm[2].rank_of("t02") or 99)  # the winner climbs


def test_a_bye_roughly_holds(config: RankingsDef) -> None:
    calm = _season(config, 6)
    resting = calm[5].entries[4].team  # fifth after week 4's games
    rested = _season(config, 6, byes={5: (resting,)})
    before, after = rested[5].rank_of(resting), rested[6].rank_of(resting)
    assert before is not None and after is not None
    assert abs(after - before) <= 3


def test_the_committee_ranks_resumes(config: RankingsDef) -> None:
    priors = _priors()
    results = [g for w in range(10) for g in _week(w)]
    final = committee_rankings(priors, results, config, season=SEASON, week=9)
    assert final.key == "cfp" and len(final.entries) == config.committee.ballot
    assert [e.rank for e in final.entries] == list(range(1, 26))
    assert final.entries[0].team == "t00" and final.entries[0].losses == 0
    # Conference titles count in the final ranking (a big bonus here, to see it move).
    tenth = final.entries[9].team
    generous = config.model_copy(update={
        "committee": config.committee.model_copy(update={"champion_bonus": 15.0})})
    crowned = committee_rankings(priors, results, generous, season=SEASON, week=9,
                                 champions=(tenth,))
    assert (crowned.rank_of(tenth) or 99) < 10


def test_the_committee_honours_head_to_head(config: RankingsDef) -> None:
    priors = _priors()
    results = [g for w in range(10) for g in _week(w)]
    base = committee_rankings(priors, results, config, season=SEASON, week=9)
    high, low = base.entries[5].team, base.entries[7].team  # two places apart
    # The lower team beats the higher one (and both then have the same record against the
    # rest): the committee puts the winner just above.
    extra = GameResult(low, high, 24, 21, week=10, neutral=True)
    after = committee_rankings(priors, [*results, extra], config, season=SEASON, week=10)
    low_rank, high_rank = after.rank_of(low), after.rank_of(high)
    assert low_rank is not None and high_rank is not None and low_rank < high_rank


def test_team_priors_from_the_world() -> None:
    world = load_world()
    ratings = {t.key: 78.0 for t in world.fbs}
    priors = {p.key: p for p in team_priors(world, ratings)}
    assert len(priors) == len(world.fbs) + len(world.fcs)
    assert priors["notre-dame"].conference is None  # an independent
    assert priors["ohio-state"].conference == "big-ten" and priors["ohio-state"].level == "FBS"
    assert priors["montana"].level == "FCS"
