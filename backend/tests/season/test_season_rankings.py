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
    season_share,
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


def test_a_ranked_team_that_hasnt_played_holds_its_place(config: RankingsDef) -> None:
    # Week 0's games: a few teams play, most are idle. No idle ranked team slips (a team
    # behind it passes it only with a win over a good team), whatever the seed.
    priors = _priors()
    early = ("t05", "t20", "t30", "t33")
    games = [GameResult("t05", "t30", 45, 3, week=0, neutral=True),
             GameResult("t20", "t33", 38, 10, week=0, neutral=True)]
    for seed in range(1, 9):
        pre = preseason_poll("ap", priors, config, seed=seed, season=SEASON)
        week1 = poll("ap", priors, games, config, seed=seed, season=SEASON, week=0,
                     previous=pre, since=-1)
        for e in pre.entries:
            if e.team not in early:
                assert (week1.rank_of(e.team) or 99) <= e.rank, (seed, e.team)
    # A win over a good team earns the move: an upset of the #2 lifts the winner past idle
    # teams that were ahead of it.
    pre = preseason_poll("ap", priors, config, seed=3, season=SEASON)
    second, low = pre.entries[1].team, pre.entries[14].team
    upset = [GameResult(low, second, 31, 28, week=0, neutral=True)]
    week1 = poll("ap", priors, upset, config, seed=3, season=SEASON, week=0, previous=pre,
                 since=-1)
    assert (week1.rank_of(low) or 99) < 15
    assert (week1.rank_of(second) or 99) > 2


def test_by_the_seasons_end_a_record_beats_a_brand(config: RankingsDef) -> None:
    # A blue blood that went 9-3 and a small program that went 11-1, otherwise alike: early on
    # the brand leads; by the end the record does (and less so with the season weights off).
    priors = [TeamPrior(key, f"c{i % 3}", "FBS", 80.0, 50.0) for i, key in enumerate(FBS)]
    priors[0] = TeamPrior("t00", "c0", "FBS", 80.0, 99.0)  # the brand
    priors[1] = TeamPrior("t01", "c1", "FBS", 80.0, 30.0)  # the upstart
    results: list[GameResult] = []
    for week in range(12):
        a, b = FBS[2 + 2 * week], FBS[3 + 2 * week]
        results.append(GameResult("t00", a, 20, 23, week=week, neutral=True) if week in (3, 6, 9)
                       else GameResult("t00", a, 27, 20, week=week, neutral=True))
        results.append(GameResult("t01", b, 20, 23, week=week, neutral=True) if week == 6
                       else GameResult("t01", b, 27, 20, week=week, neutral=True))
    start = preseason_poll("ap", priors, config, seed=4, season=SEASON)
    assert (start.rank_of("t00") or 99) < (start.rank_of("t01") or 99)
    final = poll("ap", priors, results, config, seed=4, season=SEASON, week=11)
    assert (final.rank_of("t01") or 99) < (final.rank_of("t00") or 99)
    off = config.model_copy(update={"voters_season": config.voters_season.model_copy(update={
        "brand_fade": 0.0, "record_growth": 0.0, "record_points": 0.0, "inertia_fade": 0.0})})
    plain = poll("ap", priors, results, off, seed=4, season=SEASON, week=11)
    gap = (final.rank_of("t00") or 99) - (final.rank_of("t01") or 99)
    assert gap >= (plain.rank_of("t00") or 99) - (plain.rank_of("t01") or 99)
    assert season_share([p for p in priors if p.level == "FBS"], results,
                        config.voters_season) == pytest.approx(2 * 24 / (36 * 12))


def test_a_loss_between_polls_counts_in_the_next(config: RankingsDef) -> None:
    # The final poll comes weeks after the last one (bowls and the playoff between): a team that
    # lost in any of them isn't held to its old place, only one that lost in the last week was.
    priors = _priors()
    polls = _season(config, 4)
    assert polls[-1].rank_of("t00") == 1
    results = [g for w in range(4) for g in _week(w)]
    # t00 is routed in week 4 (a bye otherwise); week 5 is calm.
    results += [*_week(4, resting=("t00", "t30")), GameResult("t30", "t00", 41, 10, week=4,
                                                              neutral=True), *_week(5)]
    held = poll("ap", priors, results, config, seed=3, season=SEASON, week=5, previous=polls[-1])
    after = poll("ap", priors, results, config, seed=3, season=SEASON, week=5,
                 previous=polls[-1], since=3)
    assert (after.rank_of("t00") or 99) > (held.rank_of("t00") or 99)
    assert (after.rank_of("t00") or 99) >= 3


def test_the_national_champion_tops_the_final_poll(config: RankingsDef) -> None:
    priors = _priors()
    results = [g for w in range(6) for g in _week(w)]
    final = poll("ap", priors, results, config, seed=3, season=SEASON, week=5, champion="t09")
    _check_ballots(final, config.polls["ap"].voters)
    assert final.entries[0].team == "t09"
    assert final.entries[0].first_place_votes == config.polls["ap"].voters
    plain = poll("ap", priors, results, config, seed=3, season=SEASON, week=5)
    assert plain.entries[0].team != "t09"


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
