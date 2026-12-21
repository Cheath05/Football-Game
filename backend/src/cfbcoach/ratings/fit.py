"""Fits our overall (ratings/overall.py) to EA's overalls, and the position profiles
(ratings/profiles.py) a ``--generated`` world is made from: ``cfbcoach fit-overall``.
Build-time only: it needs EA's ratings, which never leave this machine.

For each of our positions, from EA's players there:

1. For each number of styles K (1 to ``max_styles``) the best of K linear formulas is fitted.
   Starting from a random split of the players into K groups: fit each group's formula (least
   squares), move every player to the group whose formula rates him highest, and repeat until
   nobody moves. Then the same with the weights held at 0 or more (non-negative least squares),
   and once more with the weights under ``min_weight`` dropped. Of ``restarts`` random starts,
   the one closest to EA's overalls is kept. A style must be the best formula for at least
   ``min_style_players`` of the position's players (and ``min_style_share`` of them), so a
   style is never fitted to a handful of odd players.
2. K is chosen on players held out of that fit (``holdout``), by the one-standard-error rule:
   the fewest styles whose held-out overalls are within ``standard_errors`` standard errors of
   the best K's (more styles stop being tried once ``patience`` more fail to beat the best).
   Then the formulas are fitted again on everyone, starting from the held-out fit's.

Weights are rounded to ``weight_decimals`` places, and every number reported is the rounded
model's. Settings, and hand-made formulas for positions EA doesn't rate (long snappers), are in
``data/config/ratings/fit.yaml``. The random starts are drawn from ``core.rng`` streams, so a
fit is repeatable.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import chance, derive_random, randint
from cfbcoach.defs.common import DefModel, Label
from cfbcoach.defs.loader import load_yaml
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.ratings import overall as overall_module
from cfbcoach.ratings import profiles as profiles_module
from cfbcoach.ratings.overall import OverallDef, OverallModel, Rated, StyleDef
from cfbcoach.ratings.profiles import (
    Line,
    OverallSpread,
    PositionProfile,
    ProfilesDef,
    Spread,
    StyleProfile,
)

FIT_FILE = Path("ratings") / "fit.yaml"
# Each league's settings: college football's fits College Football 27, the NFL's Madden NFL 27.
FIT_FILES = {"ncaa": FIT_FILE, "nfl": Path("leagues") / "nfl" / "fit.yaml"}
GAMES = {"ncaa": "EA SPORTS College Football 27", "nfl": "EA SPORTS Madden NFL 27"}

_RIDGE = 1.0  # keeps the plain least-squares steps solvable when ratings don't vary in a group


class HandMade(DefModel):
    note: Label  # why, and what it rates on
    styles: tuple[StyleDef, ...]


class FitSettings(DefModel):
    max_styles: int = Field(ge=1, le=12)
    restarts: int = Field(ge=1)
    min_style_players: int = Field(ge=1)
    min_style_share: float = Field(ge=0.0, lt=1.0)
    holdout: float = Field(gt=0.0, lt=1.0)
    standard_errors: float = Field(ge=0.0)  # how far a simpler fit may trail the best one
    patience: int = Field(default=2, ge=1)  # more styles stop being tried after this many fail
    min_weight: float = Field(ge=0.0)
    weight_decimals: int = Field(ge=2, le=8)
    max_rounds: int = Field(default=60, ge=1)  # regroupings before a start is taken as it is
    seed: int
    hand_made: dict[str, HandMade] = Field(default_factory=dict)


def load_fit_settings(root: Path | None = None, league: str = "ncaa") -> FitSettings:
    return load_yaml((root or config_dir()) / FIT_FILES[league], FitSettings)


# --- Least squares ------------------------------------------------------------------------

Formula = tuple[float, np.ndarray]  # intercept, a weight for every rating
Fitter = Callable[[np.ndarray, np.ndarray, int], Formula]  # (ratings, overalls, group) -> formula


def nnls(gram: np.ndarray, rhs: np.ndarray, start: np.ndarray | None = None,
         tol: float = 1e-10) -> np.ndarray:
    """Non-negative least squares (Lawson and Hanson) from the normal equations: the x >= 0
    that minimises |Ax - b|, given ``gram`` = A'A and ``rhs`` = A'b. ``start``: the variables
    likely to be above 0 (a previous solution's), to begin from."""
    m = len(rhs)

    def solve(passive: np.ndarray) -> np.ndarray:
        idx = np.flatnonzero(passive)
        out = np.zeros(m)
        out[idx] = np.linalg.lstsq(gram[np.ix_(idx, idx)], rhs[idx], rcond=None)[0]
        return out

    x = np.zeros(m)
    passive = np.zeros(m, dtype=bool) if start is None else start.copy()
    while passive.any():  # a feasible start: the solution on ``start``, less what goes negative
        trial = solve(passive)
        if (trial[passive] > tol).all():
            x = trial
            break
        passive &= trial > tol
    steps = 0
    while steps < 30 * m:
        gradient = rhs - gram @ x
        free = ~passive & (gradient > tol)
        if not free.any():
            break
        passive[int(np.argmax(np.where(free, gradient, -np.inf)))] = True
        while steps < 30 * m:
            steps += 1
            trial = solve(passive)
            if (trial[passive] > tol).all():
                x = trial
                break
            bad = passive & (trial <= tol)
            gap = x[bad] - trial[bad]
            alpha = float(np.min(np.where(gap > 0, x[bad] / np.where(gap > 0, gap, 1.0), 0.0)))
            x = x + alpha * (trial - x)
            passive &= x > tol
            x[~passive] = 0.0
    return np.maximum(x, 0.0)


def _fit_formula(X: np.ndarray, y: np.ndarray, support: np.ndarray | None,
                 non_negative: bool, start: np.ndarray | None = None) -> Formula:
    """Least squares with an intercept: weights >= 0 (or any, for the first rough fit), on the
    ratings in ``support`` only (all, when None). ``start``: likely non-zero weights."""
    mean_x, mean_y = X.mean(axis=0), float(y.mean())
    centred = X - mean_x
    cols = np.arange(X.shape[1]) if support is None else np.flatnonzero(support)
    sub = centred[:, cols]
    gram, rhs = sub.T @ sub, sub.T @ (y - mean_y)
    weights = np.zeros(X.shape[1])
    if non_negative:
        weights[cols] = nnls(gram, rhs, None if start is None else start[cols])
    else:
        weights[cols] = np.linalg.solve(gram + _RIDGE * np.eye(len(cols)), rhs)
    return mean_y - float(mean_x @ weights), weights


def _rough(X: np.ndarray, y: np.ndarray, _group: int) -> Formula:
    return _fit_formula(X, y, None, non_negative=False)


def _non_negative(supports: Sequence[np.ndarray] | None = None) -> Fitter:
    """Non-negative fits of each group's formula (on its own ``supports`` only, if given), each
    starting from the group's previous solution."""
    previous: dict[int, np.ndarray] = {}

    def fit(X: np.ndarray, y: np.ndarray, group: int) -> Formula:
        formula = _fit_formula(X, y, None if supports is None else supports[group],
                               non_negative=True, start=previous.get(group))
        previous[group] = formula[1] > 0
        return formula
    return fit


def _values(formulas: Sequence[Formula], X: np.ndarray) -> np.ndarray:
    """Each formula's value for each player: players x formulas."""
    return np.stack([b + X @ w for b, w in formulas], axis=1)


def _settle(X: np.ndarray, y: np.ndarray, labels: np.ndarray, k: int, fit: Fitter,
            min_size: int, rounds: int) -> tuple[list[Formula], np.ndarray] | None:
    """Fit each group's formula and regroup players by their best formula until nobody moves
    (or ``rounds`` pass). None if a group empties, or ends smaller than ``min_size``."""
    formulas: list[Formula] = []
    for _ in range(rounds):
        if np.bincount(labels, minlength=k).min() < 2:
            return None
        formulas = [fit(X[labels == g], y[labels == g], g) for g in range(k)]
        moved = _values(formulas, X).argmax(axis=1)
        if np.array_equal(moved, labels):
            break
        labels = moved
    if k > 1 and np.bincount(labels, minlength=k).min() < min_size:
        return None
    return formulas, labels


def _round(formula: Formula, decimals: int) -> Formula:
    return round(formula[0], 3), np.round(formula[1], decimals)


@dataclass(frozen=True)
class _Candidate:
    formulas: list[Formula]
    labels: np.ndarray
    mae: float


def _mae(formulas: Sequence[Formula], X: np.ndarray, y: np.ndarray) -> float:
    """How far the formulas' unrounded values are from EA's overalls, on average."""
    return float(np.abs(_values(formulas, X).max(axis=1) - y).mean())


def _overall_errors(formulas: Sequence[Formula], X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """How far each overall the formulas give (rounded, 0-99) is from EA's."""
    overall = np.clip(np.floor(_values(formulas, X).max(axis=1) + 0.5), 0, 99)
    errors: np.ndarray = np.abs(overall - y)
    return errors


def _split_start(previous: _Candidate, X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """A start for one more style than ``previous`` has: of the group its formulas miss most,
    the players EA rates higher than they do (likely another archetype) form the new group."""
    residual = y - _values(previous.formulas, X).max(axis=1)
    labels = _values(previous.formulas, X).argmax(axis=1)
    k = len(previous.formulas)
    worst = int(np.argmax([np.abs(residual[labels == g]).sum() for g in range(k)]))
    labels[(labels == worst) & (residual > 0)] = k
    return labels


def _prune(X: np.ndarray, y: np.ndarray, settled: tuple[list[Formula], np.ndarray], k: int,
           settings: FitSettings, min_size: int) -> tuple[list[Formula], np.ndarray] | None:
    """Drop the weights under ``min_weight`` and fit again without them, until none is left
    (a few passes: refitting can push others under)."""
    floor = max(settings.min_weight, 1e-12)
    for _ in range(4):
        formulas = settled[0]
        if all(((w == 0) | (w >= floor)).all() for _b, w in formulas):
            return settled
        supports = []
        for _b, w in formulas:
            support = w >= floor
            if not support.any():
                support[int(np.argmax(w))] = True
            supports.append(support)
        refitted = _settle(X, y, settled[1], k, _non_negative(supports), min_size,
                           settings.max_rounds)
        if refitted is None:
            return None
        settled = refitted
    return settled


def _fit_styles(X: np.ndarray, y: np.ndarray, k: int, settings: FitSettings, min_size: int,
                stream: tuple[object, ...],
                starts: Sequence[np.ndarray] = ()) -> _Candidate | None:
    """The best fit of ``k`` styles from ``settings.restarts`` random starting splits plus
    ``starts`` (a single style needs no start). None if no start keeps every style above
    ``min_size`` players."""
    best: _Candidate | None = None
    rounds = settings.max_rounds
    tries: list[np.ndarray] = list(starts)
    for restart in range(settings.restarts if k > 1 else 1):
        rng = derive_random(settings.seed, "fit-overall", *stream, k, restart)
        tries.append(np.array([randint(rng, 0, k - 1) for _ in range(len(y))], dtype=np.int64))
    for labels in tries:
        settled = _settle(X, y, labels, k, _rough, min_size, rounds)
        if settled is not None:
            settled = _settle(X, y, settled[1], k, _non_negative(), min_size, rounds)
        if settled is None:
            continue
        final = _prune(X, y, settled, k, settings, min_size)
        if final is None:
            continue
        formulas = [_round(f, settings.weight_decimals) for f in final[0]]
        if not all((w > 0).any() for _b, w in formulas):
            continue
        assigned = _values(formulas, X).argmax(axis=1)
        if k > 1 and np.bincount(assigned, minlength=k).min() < min_size:
            continue
        candidate = _Candidate(formulas, assigned, _mae(formulas, X, y))
        if best is None or candidate.mae < best.mae:
            best = candidate
    return best


@dataclass(frozen=True)
class PositionFit:
    position: str
    players: int
    formulas: list[Formula]  # most-used style first
    shares: list[float]  # each style's share of the position's players
    tried: dict[int, float]  # number of styles -> the held-out players' overall MAE


def fit_position(position: str, X: np.ndarray, y: np.ndarray,
                 settings: FitSettings) -> PositionFit:
    """The styles for one position from its EA players' ratings ``X`` and overalls ``y``.

    The number of styles is chosen on held-out players by the one-standard-error rule: the
    fewest styles whose held-out overall MAE is within ``settings.standard_errors`` standard
    errors of the best number's."""
    n = len(y)
    min_size = max(settings.min_style_players, math.ceil(settings.min_style_share * n))
    rng = derive_random(settings.seed, "fit-overall", position, "holdout")
    held = np.array([chance(rng, settings.holdout) for _ in range(n)], dtype=bool)
    if n < 10 or held.all() or not held.any():  # too few to hold any out: judge on the fit
        held = np.zeros(n, dtype=bool)
    train = ~held
    judged = held if held.any() else train
    train_min = max(1, math.ceil(min_size * int(train.sum()) / n))
    errors: dict[int, np.ndarray] = {}
    trials: dict[int, _Candidate] = {}
    for k in range(1, settings.max_styles + 1):
        if k > 1 and k * train_min > int(train.sum()):
            break
        previous = trials.get(k - 1)
        fitted = _fit_styles(
            X[train], y[train], k, settings, train_min, (position, "trial"),
            starts=[] if previous is None else [_split_start(previous, X[train], y[train])])
        if fitted is None:
            continue
        trials[k] = fitted
        errors[k] = _overall_errors(fitted.formulas, X[judged], y[judged])
        best_k = min(errors, key=lambda j: (float(errors[j].mean()), j))
        if k - best_k >= settings.patience:
            break
    if not errors:
        raise ValueError(f"{position}: no formula could be fitted")
    best_k = min(errors, key=lambda j: (float(errors[j].mean()), j))
    spread = float(errors[best_k].std()) / math.sqrt(len(errors[best_k]))
    limit = float(errors[best_k].mean()) + settings.standard_errors * spread
    chosen = min(k for k, e in errors.items() if float(e.mean()) <= limit + 1e-12)
    final = None
    for k in range(chosen, 0, -1):  # on everyone, starting from the trial's styles too
        trial = trials.get(k)
        starts = [] if trial is None else [_values(trial.formulas, X).argmax(axis=1)]
        final = _fit_styles(X, y, k, settings, min_size, (position, "final"), starts=starts)
        if final is not None:
            break
    assert final is not None  # one style always fits
    counts = np.bincount(final.labels, minlength=len(final.formulas))
    order = sorted(range(len(final.formulas)), key=lambda g: (-counts[g], g))
    return PositionFit(position=position, players=n,
                       formulas=[final.formulas[g] for g in order],
                       shares=[float(counts[g]) / n for g in order],
                       tried={k: float(e.mean()) for k, e in errors.items()})


# --- The model and how close it gets ---------------------------------------------------------


@dataclass(frozen=True)
class Agreement:
    """Our overall against EA's."""

    players: int
    mae: float
    exact: float  # shares of players
    within1: float
    within2: float


def agreement(ours: Sequence[int], theirs: Sequence[int]) -> Agreement:
    if not ours:
        return Agreement(0, 0.0, 1.0, 1.0, 1.0)
    diff = np.abs(np.array(ours, dtype=float) - np.array(theirs, dtype=float))
    return Agreement(players=len(diff), mae=float(diff.mean()), exact=float((diff == 0).mean()),
                     within1=float((diff <= 1).mean()), within2=float((diff <= 2).mean()))


def compare(model: OverallModel, players: Sequence[Rated]) -> dict[str, Agreement]:
    """Our overall against EA's, by position and for everyone (``"all"``)."""
    ours: dict[str, list[int]] = defaultdict(list)
    theirs: dict[str, list[int]] = defaultdict(list)
    for p in players:
        ours[p.position].append(model.overall(p.position, p.ratings))
        theirs[p.position].append(p.ea_overall)
    result = {pos: agreement(ours[pos], theirs[pos]) for pos in POSITION_KEYS if pos in ours}
    result["all"] = agreement([v for pos in ours for v in ours[pos]],
                              [v for pos in ours for v in theirs[pos]])
    return result


@dataclass(frozen=True)
class OverallFit:
    definition: OverallDef
    fits: dict[str, PositionFit]
    agreement: dict[str, Agreement]


def _matrix(players: Sequence[Rated]) -> np.ndarray:
    return np.array([p.ratings for p in players], dtype=np.float64)


def _style(name: str, intercept: float, weights: dict[str, float], settings: FitSettings,
           hand_made: bool = False) -> StyleDef:
    """A style as overall.yaml writes it: numbers rounded as they are printed, weights that
    round to 0 left out."""
    decimals = settings.weight_decimals
    kept = {key: float(_number(w, decimals)) for key, w in weights.items()}
    return StyleDef(name=name, intercept=float(_number(intercept, 3)),
                    weights={key: w for key, w in kept.items() if w > 0}, hand_made=hand_made)


def fit_overall(players: Sequence[Rated], settings: FitSettings, iteration: str | None,
                log: Callable[[str], None] = print) -> OverallFit:
    """Every position's styles from EA's ``players``, plus fit.yaml's hand-made formulas for
    positions EA doesn't rate."""
    by_position: dict[str, list[Rated]] = defaultdict(list)
    for p in sorted(players, key=lambda p: p.ea_id):
        by_position[p.position].append(p)
    clash = sorted(set(settings.hand_made) & set(by_position))
    if clash:
        raise ValueError(f"fit.yaml has hand-made formulas for positions EA rates: {clash}")
    uncovered = sorted(set(POSITION_KEYS) - set(by_position) - set(settings.hand_made))
    if uncovered:
        raise ValueError(f"no EA players and no hand-made formula for {uncovered}")
    fits: dict[str, PositionFit] = {}
    positions: dict[str, tuple[StyleDef, ...]] = {}
    for position in POSITION_KEYS:
        if position in settings.hand_made:
            positions[position] = tuple(
                _style(s.name, s.intercept, s.weights, settings, hand_made=True)
                for s in settings.hand_made[position].styles)
            continue
        group = by_position[position]
        fit = fit_position(position, _matrix(group),
                           np.array([p.ea_overall for p in group], dtype=np.float64), settings)
        fits[position] = fit
        positions[position] = tuple(
            _style(f"{position.lower()}-{i + 1}", b,
                   {key: float(w[j]) for j, key in enumerate(ATTRIBUTE_KEYS)}, settings)
            for i, (b, w) in enumerate(fit.formulas))
        log(f"  {position:4} {len(group):5d} players: {len(fit.formulas)} "
            f"style{'s' if len(fit.formulas) > 1 else ''}")
    definition = OverallDef(iteration=iteration, players=len(players), positions=positions)
    return OverallFit(definition=definition, fits=fits,
                      agreement=compare(OverallModel(definition), players))


# --- Profiles ----------------------------------------------------------------------------------


def _line(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """y = a + b x by least squares, and the residuals' standard deviation."""
    if len(x) < 3 or float(np.ptp(x)) == 0.0:
        return float(y.mean()), 0.0, float(y.std())
    design = np.stack([np.ones_like(x), x], axis=1)
    (a, b), *_ = np.linalg.lstsq(design, y, rcond=None)
    residual = y - (a + b * x)
    return float(a), float(b), float(residual.std())


def fit_profiles(model: OverallModel, players: Sequence[Rated],
                 iteration: str | None) -> ProfilesDef:
    """Summary statistics of EA's players by position and style: no individual player."""
    by_position: dict[str, list[Rated]] = defaultdict(list)
    for p in sorted(players, key=lambda p: p.ea_id):
        by_position[p.position].append(p)
    positions: dict[str, PositionProfile] = {}
    for position in POSITION_KEYS:
        group = by_position.get(position)
        if not group:
            continue
        X = _matrix(group)
        ours = np.array([model.overall(position, p.ratings) for p in group], dtype=np.float64)
        best = [model.best_style(position, p.ratings) for p in group]
        heights = np.array([p.height_in for p in group], dtype=np.float64)
        weights = np.array([p.weight_lb for p in group], dtype=np.float64)
        q = [round(float(v), 2) for v in np.percentile(ours, [10, 25, 50, 75, 90])]
        wa, wb, wsd = _line(heights, weights)
        counts = Counter(best)
        styles: dict[str, StyleProfile] = {}
        for index, style in enumerate(model.styles(position)):
            mask = np.array([b == index for b in best], dtype=bool)
            use = mask if mask.sum() >= 5 else np.ones(len(group), dtype=bool)
            ratings = {}
            for j, key in enumerate(ATTRIBUTE_KEYS):
                a, b, sd = _line(ours[use], X[use, j])
                ratings[key] = (round(a, 3), round(b, 4), round(sd, 3))
            styles[style.name] = StyleProfile(share=round(counts[index] / len(group), 4),
                                              ratings=ratings)
        total = sum(s.share for s in styles.values())
        if styles and abs(total - 1.0) > 1e-9:  # rounding: give the difference to the biggest
            biggest = max(styles, key=lambda name: styles[name].share)
            styles[biggest] = styles[biggest].model_copy(
                update={"share": round(styles[biggest].share + 1.0 - total, 4)})
        positions[position] = PositionProfile(
            players=len(group),
            overall=OverallSpread(mean=round(float(ours.mean()), 2),
                                  sd=round(float(ours.std()), 2),
                                  p10=q[0], p25=q[1], p50=q[2], p75=q[3], p90=q[4]),
            height=Spread(mean=round(float(heights.mean()), 2),
                          sd=round(float(heights.std()), 2)),
            weight=Line(intercept=round(wa, 2), slope=round(wb, 3), sd=round(wsd, 2)),
            styles=styles)
    return ProfilesDef(iteration=iteration, players=len(players), positions=positions)


# --- Writing the files -------------------------------------------------------------------------


def _pct(share: float) -> str:
    return f"{100 * share:.1f}%"


def _stats(a: Agreement) -> str:
    return (f"MAE {a.mae:.2f}; exact {_pct(a.exact)}, within 1 {_pct(a.within1)}, "
            f"within 2 {_pct(a.within2)}")


def _number(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def _plain(value: float) -> str:
    """A number for YAML: never in exponent form (which YAML would read as text), without
    trailing zeros."""
    text = _number(value, 6).rstrip("0")
    return text + "0" if text.endswith(".") else text


def overall_yaml(fit: OverallFit, settings: FitSettings, league: str = "ncaa") -> str:
    d = fit.definition
    head = [
        "# Our overall (ratings/overall.py), fitted by `cfbcoach fit-overall` to EA SPORTS College",
        f"# Football 27's overalls ({d.iteration}, {d.players:,} players). Generated: don't edit",
    ] if league == "ncaa" else [
        "# The NFL's overall (ratings/overall.py), fitted by `cfbcoach fit-overall --league nfl`",
        f"# to {GAMES[league]}'s overalls ({d.iteration}, {d.players:,} players). Generated:",
        "# don't edit",
    ]
    lines = [
        *head,
        "# by hand (the fit's settings and the hand-made formulas are in fit.yaml).",
        "#",
        "# A position has one or more styles (EA's archetypes). A style's value is its intercept",
        "# plus the sum of weight x rating; a player's overall is his best style's, rounded",
        "# (halves up) and clamped to 0-99.",
        f"# Against EA's overall, all {fit.agreement['all'].players:,} players: "
        f"{_stats(fit.agreement['all'])}.",
        f"iteration: {d.iteration if d.iteration is not None else 'null'}",
        f"players: {d.players}",
        "positions:",
    ]
    for position in POSITION_KEYS:
        styles = d.positions[position]
        if position in settings.hand_made:
            lines.append(f"  {position}:  # hand-made (fit.yaml): "
                         f"{settings.hand_made[position].note}")
        else:
            pf = fit.fits[position]
            tried = ", ".join(f"{k}: {held:.3f}" for k, held in sorted(pf.tried.items()))
            lines.append(f"  {position}:  # {pf.players} players, {len(styles)} "
                         f"style{'s' if len(styles) > 1 else ''}: "
                         f"{_stats(fit.agreement[position])}")
            lines.append(f"    # MAE of players held out of the fit, by number of styles: {tried}")
        for i, style in enumerate(styles):
            top = sorted(style.weights.items(), key=lambda kv: (-kv[1], kv[0]))
            if not style.hand_made:
                share = fit.fits[position].shares[i]
                lines.append(f"    - name: {style.name}  # the best style for "
                             f"{_pct(share)} of them; leans on "
                             f"{', '.join(k for k, _w in top[:3])}")
            else:
                lines.append(f"    - name: {style.name}")
                lines.append("      hand_made: true")
            lines.append(f"      intercept: {_number(style.intercept, 3)}")
            lines.append("      weights:")
            lines.extend(f"        {key}: {_number(w, settings.weight_decimals)}"
                         for key, w in top)
    return "\n".join(lines) + "\n"


def profiles_yaml(profiles: ProfilesDef, league: str = "ncaa") -> str:
    head = [
        "# Position profiles for `cfbcoach build-world --generated` (ratings/profiles.py), written",
        "# by `cfbcoach fit-overall` from EA SPORTS College Football 27's players "
        f"({profiles.iteration}).",
    ] if league == "ncaa" else [
        "# The NFL's position profiles for a generated NFL (ratings/profiles.py, world/nfl.py),",
        f"# written by `cfbcoach fit-overall --league nfl` from {GAMES[league]}'s players "
        f"({profiles.iteration}).",
    ]
    lines = [
        *head,
        "# Summary statistics only: no individual player. Generated: don't edit by hand.",
        "#",
        "# Per position: the spread of our overall, height (inches), and weight (pounds) as a line",
        "# in height. Per style (overall.yaml's): its share of the position's players and, for",
        "# each rating, [a, b, sd]: rating = a + b x overall, give or take sd.",
        f"iteration: {profiles.iteration if profiles.iteration is not None else 'null'}",
        f"players: {profiles.players}",
        "positions:",
    ]
    for position, p in profiles.positions.items():
        o, n = p.overall, _plain
        lines += [
            f"  {position}:",
            f"    players: {p.players}",
            f"    overall: {{mean: {n(o.mean)}, sd: {n(o.sd)}, p10: {n(o.p10)}, "
            f"p25: {n(o.p25)}, p50: {n(o.p50)}, p75: {n(o.p75)}, p90: {n(o.p90)}}}",
            f"    height: {{mean: {n(p.height.mean)}, sd: {n(p.height.sd)}}}",
            f"    weight: {{intercept: {n(p.weight.intercept)}, slope: {n(p.weight.slope)}, "
            f"sd: {n(p.weight.sd)}}}",
            "    styles:",
        ]
        for name, style in p.styles.items():
            lines += [f"      {name}:", f"        share: {n(style.share)}", "        ratings:"]
            lines += [f"          {key}: [{n(a)}, {n(b)}, {n(sd)}]"
                      for key, (a, b, sd) in style.ratings.items()]
    return "\n".join(lines) + "\n"


def write_fit(fit: OverallFit, profiles: ProfilesDef, settings: FitSettings,
              root: Path | None = None, league: str = "ncaa") -> tuple[Path, Path]:
    """Write overall.yaml and profiles.yaml into the config folder's ratings/ (the NFL's into
    leagues/nfl/); check they read back as the same model."""
    model_path = overall_module.overall_path(root, league)
    profile_path = profiles_module.profiles_path(root, league)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_text(overall_yaml(fit, settings, league), encoding="utf-8")
    profile_path.write_text(profiles_yaml(profiles, league), encoding="utf-8")
    overall_module.forget_loaded()
    profiles_module.forget_loaded()
    if load_yaml(model_path, OverallDef) != fit.definition:
        raise AssertionError(f"{model_path} doesn't read back as the fitted model")
    if load_yaml(profile_path, ProfilesDef) != profiles:
        raise AssertionError(f"{profile_path} doesn't read back as the fitted profiles")
    return model_path, profile_path


ACCEPT_WITHIN = 2  # M1: our overall within 2 of EA's...
ACCEPT_SHARE = 0.90  # ...for at least this share of EA's players


def summary_lines(fit: OverallFit) -> list[str]:
    """The fit, position by position, and M1's acceptance line."""
    lines = [f"{'pos':4} {'players':>7} {'styles':>6} {'MAE':>5} {'exact':>6} {'±1':>6} "
             f"{'±2':>6}"]
    for position in POSITION_KEYS:
        a = fit.agreement.get(position)
        styles = len(fit.definition.positions[position])
        if a is None:
            lines.append(f"{position:4} {'-':>7} {styles:>6}  hand-made (EA doesn't rate it)")
            continue
        lines.append(f"{position:4} {a.players:>7} {styles:>6} {a.mae:5.2f} {_pct(a.exact):>6} "
                     f"{_pct(a.within1):>6} {_pct(a.within2):>6}")
    a = fit.agreement["all"]
    lines.append(f"{'all':4} {a.players:>7} {'':>6} {a.mae:5.2f} {_pct(a.exact):>6} "
                 f"{_pct(a.within1):>6} {_pct(a.within2):>6}")
    verdict = "PASS" if a.within2 >= ACCEPT_SHARE else "FAIL"
    lines.append(f"{verdict}  our overall within {ACCEPT_WITHIN} of EA's for {_pct(a.within2)} "
                 f"of EA's players (M1 needs {ACCEPT_SHARE:.0%})")
    return lines
