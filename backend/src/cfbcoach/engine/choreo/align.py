"""Where the 22 line up at the snap: the offense by its formation (shotgun, pistol, under center;
wide receivers, tight ends and backs where they play), the defense by its front's roles over them,
the corners on the wideouts (pressed or off), man defenders over their men, zone players at
their depth, and the safeties by the coverage's shell."""

from cfbcoach.engine.config import ROLES, Formation, Play
from cfbcoach.engine.coordinator import DefCall
from cfbcoach.engine.lineup import Man

OFF_ROLES = ("QB", "LT", "LG", "C", "RG", "RT")
DEF_LABELS = {"E1": "DE", "E2": "DE", "T1": "DT", "T2": "DT", "T3": "NT", "M": "MIKE",
              "W": "WILL", "S": "SAM", "NB": "NB", "DB": "DIME", "C1": "CB1", "C2": "CB2",
              "FS": "FS", "SS": "SS"}
SHOTGUN, PISTOL, UNDER_CENTER = 0, 1, 2

# Zone landmarks (x from the left sideline, depth past the line) for the left side; the right
# side mirrors them. ZONES order: short_out, short_in, mid_out, mid_in, deep_out, deep_mid.
ZONE_MARKS = ((9.0, 5.0), (19.0, 6.5), (10.0, 12.0), (20.0, 11.0), (9.5, 18.0), (21.0, 19.0))


def _clip(x: float) -> float:
    return max(1.5, min(51.8, x))


def offense(formation: Formation, men: list[Man], los: float,
            bx: float) -> tuple[list[tuple[float, float]], list[str]]:
    """The eleven's spots (QB, LT, LG, C, RG, RT, X, Z, SLOT, Y, RB) and their labels."""
    fam = formation.family
    pos = [(bx, los - (5.0 if fam == SHOTGUN else 4.0 if fam == PISTOL else 1.0)),
           (bx - 3.2, los - 0.8), (bx - 1.6, los - 0.7), (bx, los - 0.6),
           (bx + 1.6, los - 0.7), (bx + 3.2, los - 0.8)]
    labels = list(OFF_ROLES)
    key = formation.key
    trips = "trips" in key or "bunch" in key
    roles = [men[6 + i].pos for i in range(5)]  # X Z SLOT Y RB as played
    x_pos, z_pos, slot_pos, y_pos, rb_pos = roles
    left_inline = bx - 4.8
    right_inline = bx + 4.8
    # X: the split end on the left (or a tight end on the left in heavy sets)
    if x_pos == "TE":
        x = (bx - 6.4, los - 1.6) if y_pos == "TE" and not trips else (left_inline, los - 0.8)
        lx = "TE"
    else:
        x = (_clip(bx - 19.0), los - 0.9)
        lx = "X"
    # Z: the flanker on the right
    z = (_clip(bx + 18.0), los - 1.6)
    lz = "Z" if z_pos != "TE" else "TE"
    flex = key == "flexbone"  # two slotbacks on the wings, the B-back close behind
    # Y: an inline tight end (left, or right in trips), or a second slot (10 personnel)
    if flex:
        y = (left_inline, los - 1.8)
        ly = "SB"
    elif y_pos == "TE":
        y = (right_inline, los - 0.8) if trips else (left_inline, los - 0.8)
        ly = "TE"
    elif y_pos == "FB":
        y = (bx, los - 4.2)
        ly = "FB"
    else:
        y = (_clip(bx - 11.0), los - 1.4)
        ly = "Y"
    # SLOT: a slot receiver, a second tight end on the right, or the fullback
    if slot_pos == "FB":
        slot = (bx, los - 4.3) if fam == UNDER_CENTER else (bx - 1.7, los - 4.6)
        lslot = "FB"
    elif slot_pos == "TE":
        slot = (right_inline, los - 0.8) if not (trips and y_pos == "TE") \
            else (bx + 6.2, los - 1.6)
        lslot = "TE"
    elif flex:
        slot = (right_inline, los - 1.8)
        lslot = "SB"
    elif "bunch" in key:
        slot = (_clip(bx + 9.5), los - 2.0)
        lslot = "SLOT"
        z = (_clip(bx + 11.0), los - 1.0)
    else:
        slot = (_clip(bx + (8.5 if trips else 10.5)), los - 1.4)
        lslot = "SLOT"
    # RB: beside the quarterback in the gun, behind him otherwise; an empty set splits him out
    if formation.backs == 0:
        rb = (_clip(bx - 6.5), los - 1.4)
    elif fam == SHOTGUN:
        rb = (bx - 1.6 if trips else bx + 1.6, los - 5.0)
    elif fam == PISTOL:
        rb = (bx, los - 7.0)
    elif flex:
        rb = (bx, los - 4.5)
    else:
        rb = (bx, los - 7.0 if formation.backs >= 1 else los - 5.0)
    lrb = "WR" if rb_pos != "RB" and formation.backs == 0 else "RB"
    pos += [x, z, slot, y, rb]
    labels += [lx, lz, lslot, ly, lrb]
    return [(_clip(px), py) for px, py in pos], labels


def defense(call: DefCall, men: list[Man], off: list[tuple[float, float]], los: float,
            bx: float, press: bool) -> tuple[list[tuple[float, float]], list[str]]:
    """The defense's eleven spots, in its front's slot order, and their labels."""
    front, cov = call.front, call.coverage
    roles = [ROLES[r] for r, _, _ in front.slots]
    # who covers whom, man for man: the receiver spot (6-10) each defender has
    man: dict[int, int] = {}
    if cov.is_man:
        for spot in range(6, 11):
            slot = call.cover[(spot - 6) * 6]
            if slot >= 0 and slot not in man:
                man[slot] = spot
    lt, rt = off[1][0], off[5][0]
    left_te = any(abs(off[i][0] - (bx - 4.8)) < 0.5 for i in (6, 8, 9))
    right_te = any(abs(off[i][0] - (bx + 4.8)) < 0.5 for i in (6, 8, 9))
    tackles = [r for r in roles if r in ("T1", "T2", "T3")]
    deep = min(12.5, max(6.0, 99.5 - los))  # the safeties' depth, squeezed by the end zone
    out: list[tuple[float, float]] = []
    for slot, role in enumerate(roles):
        on_line = men[slot].pos in ("EDGE", "DT") or role in ("E1", "E2", "T1", "T2", "T3")
        if role == "E1":
            p = ((bx - 6.4 if left_te else lt - 1.4), los + 1.0)
        elif role == "E2":
            p = ((bx + 6.4 if right_te else rt + 1.4), los + 1.0)
        elif role in ("T1", "T2", "T3"):
            if len(tackles) >= 3:
                p = ({"T1": bx - 2.6, "T2": bx + 2.6, "T3": bx}[role], los + 1.0)
            else:
                p = ({"T1": bx - 1.0, "T2": bx + 2.4, "T3": bx}[role], los + 1.0)
        elif role == "S":
            p = (rt + 3.0, los + (1.0 if on_line else 4.5))
        elif role == "M":
            p = (bx + 0.5, los + 4.5)
        elif role == "W":
            p = (bx - 3.5, los + 4.5)
        elif role == "NB":
            p = (off[8][0] - 1.0, los + 4.0)
        elif role == "DB":
            p = (off[9][0] + 1.0, los + 4.5)
        elif role == "C1":
            p = (off[6][0] + 0.8, los + (1.2 if press else 6.0))
        elif role == "C2":
            p = (off[7][0] - 0.8, los + (1.2 if press else 6.0))
        elif role == "FS":
            p = ((17.5 if cov.shell == 2 else bx), los + (deep if cov.shell else 8.0))
        else:  # SS
            p = ((35.8 if cov.shell == 2 else bx + 6.5),
                 los + (deep if cov.shell == 2 else min(deep, 7.5)))
        if slot in man and role not in ("E1", "E2", "T1", "T2", "T3"):
            rx, ry = off[man[slot]]
            depth = 1.2 if press and role in ("C1", "C2", "NB") else \
                4.0 if role in ("M", "W", "S") else 5.5
            inside = 0.8 if rx < bx else -0.8
            p = (rx + inside, los + depth)
        out.append((_clip(p[0]), min(109.0, p[1])))
    labels = [DEF_LABELS[r] if not (r == "S" and men[i].pos == "EDGE") else "OLB"
              for i, r in enumerate(roles)]
    return out, labels


def zone_marks(call: DefCall, los: float) -> dict[int, tuple[float, float]]:
    """Each zone defender's landmark: the middle of the zones he's listed for."""
    if call.coverage.is_man:
        return {}
    rushers = {slot for slot, _ in call.rushers}
    zones: dict[int, list[tuple[float, float]]] = {}
    for z in range(6):
        for side, spot in ((0, 6), (1, 7)):
            slot = call.cover[(spot - 6) * 6 + z]
            if slot >= 0 and slot not in rushers:
                mx, my = ZONE_MARKS[z]
                zones.setdefault(slot, []).append((mx if side == 0 else 53.3 - mx, my))
    out = {}
    for slot, marks in zones.items():
        x = sum(m[0] for m in marks) / len(marks)
        y = sum(m[1] for m in marks) / len(marks)
        out[slot] = (x, min(109.0, los + y))
    return out


def man_marks(call: DefCall) -> dict[int, int]:
    """The receiver spot each man defender has (slot -> spot)."""
    out: dict[int, int] = {}
    if not call.coverage.is_man:
        return out
    rushers = {slot for slot, _ in call.rushers}
    for spot in range(6, 11):
        slot = call.cover[(spot - 6) * 6]
        if slot >= 0 and slot not in rushers and slot not in out:
            out[slot] = spot
    return out


def blockers_for(play: Play | None) -> set[int]:
    """The skill spots that stay in to block on a pass (a back or tight end kept in)."""
    if play is None or play.kind not in ("pass", "rpo"):
        return set()
    spots = {r.spot for r in play.reads}
    keep = set()
    if play.protect >= 6 and 10 not in spots:
        keep.add(10)
    if play.protect >= 7 and 9 not in spots:
        keep.add(9)
    return keep
