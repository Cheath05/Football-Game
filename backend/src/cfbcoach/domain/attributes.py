"""The 53 player ratings, as EA SPORTS College Football 27 rates them (0-99), in groups for
the player page.

EA's own field names are camelCase (``bCVision``); the game uses snake_case. EA also sends
``overall`` (we work our own out: ratings/overall.py) and ``runningStyle`` (an animation style,
not a rating), which aren't attributes here.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Attribute:
    key: str  # snake_case column name
    ea: str  # EA's field name
    abbr: str  # three letters, as on a ratings card
    label: str
    group: str


GROUPS: tuple[tuple[str, str], ...] = (
    ("physical", "Physical"),
    ("mental", "Mental"),
    ("passing", "Passing"),
    ("carrying", "Ball carrying"),
    ("receiving", "Receiving"),
    ("blocking", "Blocking"),
    ("defense", "Defense"),
    ("kicking", "Kicking and returns"),
)

_DEFS: tuple[tuple[str, str, str, str, str], ...] = (
    # key, EA field, abbr, label, group
    ("speed", "speed", "SPD", "Speed", "physical"),
    ("acceleration", "acceleration", "ACC", "Acceleration", "physical"),
    ("agility", "agility", "AGI", "Agility", "physical"),
    ("change_of_direction", "changeOfDirection", "COD", "Change of direction", "physical"),
    ("strength", "strength", "STR", "Strength", "physical"),
    ("jumping", "jumping", "JMP", "Jumping", "physical"),
    ("stamina", "stamina", "STA", "Stamina", "physical"),
    ("injury", "injury", "INJ", "Injury", "physical"),
    ("toughness", "toughness", "TGH", "Toughness", "physical"),
    ("awareness", "awareness", "AWR", "Awareness", "mental"),
    ("play_recognition", "playRecognition", "PRC", "Play recognition", "mental"),
    ("throw_power", "throwPower", "THP", "Throw power", "passing"),
    ("throw_accuracy_short", "throwAccuracyShort", "SAC", "Short accuracy", "passing"),
    ("throw_accuracy_mid", "throwAccuracyMid", "MAC", "Medium accuracy", "passing"),
    ("throw_accuracy_deep", "throwAccuracyDeep", "DAC", "Deep accuracy", "passing"),
    ("throw_on_the_run", "throwOnTheRun", "RUN", "Throw on the run", "passing"),
    ("throw_under_pressure", "throwUnderPressure", "TUP", "Throw under pressure", "passing"),
    ("play_action", "playAction", "PAC", "Play action", "passing"),
    ("break_sack", "breakSack", "BSK", "Break sack", "passing"),
    ("carrying", "carrying", "CAR", "Carrying", "carrying"),
    ("bc_vision", "bCVision", "BCV", "Ball-carrier vision", "carrying"),
    ("break_tackle", "breakTackle", "BTK", "Break tackle", "carrying"),
    ("trucking", "trucking", "TRK", "Trucking", "carrying"),
    ("stiff_arm", "stiffArm", "SFA", "Stiff arm", "carrying"),
    ("juke_move", "jukeMove", "JKM", "Juke move", "carrying"),
    ("spin_move", "spinMove", "SPM", "Spin move", "carrying"),
    ("catching", "catching", "CTH", "Catching", "receiving"),
    ("catch_in_traffic", "catchInTraffic", "CIT", "Catch in traffic", "receiving"),
    ("spectacular_catch", "spectacularCatch", "SPC", "Spectacular catch", "receiving"),
    ("short_route_running", "shortRouteRunning", "SRR", "Short route running", "receiving"),
    ("medium_route_running", "mediumRouteRunning", "MRR", "Medium route running", "receiving"),
    ("deep_route_running", "deepRouteRunning", "DRR", "Deep route running", "receiving"),
    ("release", "release", "RLS", "Release", "receiving"),
    ("pass_block", "passBlock", "PBK", "Pass block", "blocking"),
    ("pass_block_power", "passBlockPower", "PBP", "Pass block power", "blocking"),
    ("pass_block_finesse", "passBlockFinesse", "PBF", "Pass block finesse", "blocking"),
    ("run_block", "runBlock", "RBK", "Run block", "blocking"),
    ("run_block_power", "runBlockPower", "RBP", "Run block power", "blocking"),
    ("run_block_finesse", "runBlockFinesse", "RBF", "Run block finesse", "blocking"),
    ("impact_blocking", "impactBlocking", "IBL", "Impact blocking", "blocking"),
    ("lead_block", "leadBlock", "LBK", "Lead block", "blocking"),
    ("tackle", "tackle", "TAK", "Tackle", "defense"),
    ("hit_power", "hitPower", "POW", "Hit power", "defense"),
    ("pursuit", "pursuit", "PUR", "Pursuit", "defense"),
    ("block_shedding", "blockShedding", "BSH", "Block shedding", "defense"),
    ("power_moves", "powerMoves", "PMV", "Power moves", "defense"),
    ("finesse_moves", "finesseMoves", "FMV", "Finesse moves", "defense"),
    ("man_coverage", "manCoverage", "MCV", "Man coverage", "defense"),
    ("zone_coverage", "zoneCoverage", "ZCV", "Zone coverage", "defense"),
    ("press", "press", "PRS", "Press", "defense"),
    ("kick_power", "kickPower", "KPW", "Kick power", "kicking"),
    ("kick_accuracy", "kickAccuracy", "KAC", "Kick accuracy", "kicking"),
    ("kick_return", "kickReturn", "RET", "Kick return", "kicking"),
)

ATTRIBUTES: tuple[Attribute, ...] = tuple(Attribute(*d) for d in _DEFS)
ATTRIBUTE_KEYS: tuple[str, ...] = tuple(a.key for a in ATTRIBUTES)
BY_KEY: dict[str, Attribute] = {a.key: a for a in ATTRIBUTES}
BY_EA: dict[str, Attribute] = {a.ea: a for a in ATTRIBUTES}
EA_NOT_ATTRIBUTES = frozenset({"overall", "runningStyle"})

assert len(ATTRIBUTES) == 53 and len(BY_KEY) == 53 and len(BY_EA) == 53
assert {a.group for a in ATTRIBUTES} == {g for g, _ in GROUPS}
