#!/usr/bin/env python3
"""Move all the parts of many forms at once until the bold pens part them.

    tools/hz_relax.py 差幫優熟 [S:祟 ...]        try; print what would move and what it gains
    tools/hz_relax.py --rows 1-1500 --write      every joined form in those rows, written into hanzi_strokes.py
    tools/hz_relax.py K:襄 C:有                  a named part, judged in the forms that hold it
    tools/hz_relax.py --parts 80 --write         the 80 named parts that carry the most joined ink

hz_fit.py answers one question: which move takes this part off that one. In a
form of four or five parts the room for one move has to come from the others,
and hz_fit is then run pair by pair, by hand. This searches them together: it
tries each part's box a little (a shift, or one edge, 12 or 24 units), keeps
the one that helps most, and goes on until none helps.

What it lowers, summed over the three bold pens:

  - the ink between sibling parts that stand apart on paper (hz_ink.py's
    debt), and a little for parts that nearly touch, so it leaves a gap;
  - any ink it adds between parts drawn touching;
  - white lost inside a part (hz_holes.py's trap: a box shrunk until it fills);
  - how far each edge has gone from where the drawing had it.

No edge goes further than --reach units, no part gets smaller than --least of
its size, and the form stays inside the box its ink filled.

A named part is one drawing in many forms: 襄 joins inside 嚷 壤 鑲 because of
襄's own box. It is moved once, and judged in several of the forms that hold
it at once (the commonest, and those that set it smallest), so what helps one
does not close another. Half the ink hz_ink counts is inside named parts.

The search draws at half scale and without the ribbon. What it finds is then
measured as the gates measure it (hz_ink, hz_holes, the canvas edge), and a
form is moved only if it gains and nothing in it got worse. It proposes; the
gates and a reader of the hz_diff sheets still decide.
"""
import argparse
import ast
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

import _repo
import hz_fit

STEPS = (24, 12)
NEAR = 0.15         # what a cell between two parts that nearly touch counts, against one of joined ink
LOST = 0.6          # what a cell of white lost inside a part counts
FAR = 1.5           # cells a unit moved must gain
HARD = 1e9


def kids_of(item):
    """[(part, rect)] of a box, or None for a list of strokes."""
    return item[1] if hz_fit.is_box(item) else None


def own_boxes(name, item, named=True):
    """The paths of the boxes a name's own statement writes out (`named`: or, for a named part, the statement it stands for)."""
    tree = getattr(own_boxes, 'tree', None)
    if tree is None:
        tree = own_boxes.tree = ast.parse(hz_fit.SRC.read_bytes())
        own_boxes.binds = hz_fit.bindings(tree)
    binds = own_boxes.binds
    if name not in binds:
        return []
    out = []

    def walk(expr, item, path):
        ps, ks = hz_fit.parts_of(expr), kids_of(item)
        if ps is None or ks is None or len(ps) != len(ks):
            return
        out.append(path)
        for k, ((p, _r, _d), (sub, _rect)) in enumerate(zip(ps, ks)):
            walk(p, sub, path + (k,))
    if name[:2] == 'C[' and isinstance(binds[name].value, ast.Subscript) and not named:
        return []               # C['x'] = K['y'] is y's to move
    walk(hz_fit.follow(binds[name].value, binds, name)[0], item, ())
    return out


def table(H, f):
    return H.ZHS if f == 'S' else H.C


def still(strokes):
    """The strokes as if they began at 0, 0: a part only shifted keeps its white."""
    at = None
    out = []
    for kind, d in strokes:
        n = [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', d)]
        at = at or n[:2]
        out.append((kind, tuple(round(v - at[i % 2]) for i, v in enumerate(n))))
    return repr(out)


class Bench:
    """One form drawn part by part in the three bold pens, at half scale."""

    def __init__(self, H, f, ch):
        import numpy as np
        from unittest.mock import patch
        import build
        import hanzi
        import hz_ink
        self.np, self.patch, self.build, self.hanzi, self.ink = np, patch, build, hanzi, hz_ink
        self.H, self.f, self.ch, self.form = H, f, ch, int(f == 'S')
        self.item = table(H, f)[ch]
        self.seen = {}
        self.frame = None
        self.width = {}
        self.whites = {}
        real = hanzi.placed
        for key in hz_ink.STYLES:
            st = build.STYLES[key](bold=True)
            strokes, _w, _r = real(ch, key, hanzi.CUTS[key]['em'] / build.K, build.K, build.seed_for(st.seed, ch), form=self.form)
            self.width[key] = hanzi.density_scale(ch, strokes, True, key)
        self.leaves = self._leaves(self.item)
        import hz_gate
        self.far, self.near = hz_ink.apart(self.item, hanzi, hz_gate)

    def _frame(self, key, item):
        """The cells the form can reach: where it stands now, and a margin."""
        np, build = self.np, self.build
        self.frame = self.frame or {}
        st = build.STYLES[key](bold=True)
        with self.patch.dict(self.hanzi.CUTS, {key: dict(self.hanzi.CUTS[key], inked=0)}):
            m = np.asarray(st.draw(self.ch, build.canvas(st, self.ch), self.form).reduce(2)) > 64
        r, c = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
        self.frame[key] = (slice(max(0, r[0] - 16), r[-1] + 17), slice(max(0, c[0] - 16), c[-1] + 17))

    def _leaves(self, item, lo=0):
        if not isinstance(item, tuple):
            return [(lo, lo + len(item))]
        ks = [item[1], item[2]] if item[0] in ('lr', 'tb') else [p for p, _ in item[1]]
        out = []
        for k in ks:
            got = self._leaves(k, lo)
            out += got
            lo = got[-1][1]
        return out

    def masks(self, item):
        """{leaf: [mask per pen]}; a leaf drawn at the same place before is not drawn again."""
        np, build, hanzi = self.np, self.build, self.hanzi
        flat = hanzi.flatten(item)
        t = table(self.H, self.f)
        old, t[self.ch] = t[self.ch], item
        scale, build.S = build.S, 1.0
        real = hanzi.placed
        out = {}
        try:
            for lo, hi in self.leaves:
                k = (lo, repr(flat[lo:hi]))
                if k not in self.seen:
                    row = []
                    for key in self.ink.STYLES:
                        st = build.STYLES[key](bold=True)

                        def some(*a, **kw):
                            strokes, warp, r = real(*a, **kw)
                            return strokes[lo:hi], warp, r
                        cut = dict(hanzi.CUTS[key], inked=0)
                        with self.patch.object(hanzi, 'placed', some), \
                                self.patch.object(hanzi, 'density_scale', lambda *a, key=key: self.width[key]), \
                                self.patch.dict(hanzi.CUTS, {key: cut}):
                            m = np.asarray(st.draw(self.ch, build.canvas(st, self.ch), self.form).reduce(2)) > 64
                        if self.frame is None or key not in self.frame:
                            self._frame(key, item)
                        m = m[self.frame[key]]
                        if key == 'yinni':      # its ribbon spreads
                            m = self.ink.grow(m, np)
                        row.append(m)
                    self.seen[k] = row
                out[lo, hi] = self.seen[k]
        finally:
            t[self.ch] = old
            build.S = scale
        return out

    def score(self, item):
        """(cells of joined ink between parts apart, cells nearly touching, between parts drawn touching, white in each part)."""
        import hz_holes
        np, grow = self.np, self.ink.grow
        ms = self.masks(item)
        joined = close = touch = 0
        grown = {}
        self.busy = set()       # the ranges of strokes with something to part

        def part(r, pen, n):
            if (r, pen, n) not in grown:
                if n:
                    grown[r, pen, n] = grow(part(r, pen, n - 1), np)
                else:
                    m = None
                    for leaf in self.leaves:
                        if r[0] <= leaf[0] and leaf[1] <= r[1]:
                            m = ms[leaf][pen] if m is None else m | ms[leaf][pen]
                    grown[r, pen, n] = m
            return grown[r, pen, n]
        for pen in range(3):
            for pairs, far in ((self.far, True), (self.near, False)):
                for p, q in pairs:
                    a1 = part(p, pen, 1)
                    if (a1 & part(q, pen, 0)).any():
                        ink = part(p, pen, 0) | part(q, pen, 0)
                        n = int(np.count_nonzero(ink & part(p, pen, self.ink.REACH) & part(q, pen, self.ink.REACH)))
                        if far:
                            joined += n
                            self.busy |= {p, q}
                        else:
                            touch += n
                    elif far:
                        n = int(np.count_nonzero(part(p, pen, 3) & part(q, pen, 3)))
                        close += n
                        if n:
                            self.busy |= {p, q}
        white = []
        flat = self.hanzi.flatten(item)
        for lo, hi in self.leaves:
            k = (lo, still(flat[lo:hi]))
            if k not in self.whites:
                self.whites[k] = [hz_holes.openings(m) for m in ms[lo, hi]]
            white.append(self.whites[k])
        return joined, close, touch, white

    def extent(self, item):
        xs, ys = [], []
        for leaf in self.masks(item).values():
            for m in leaf:
                r, c = self.np.flatnonzero(m.any(1)), self.np.flatnonzero(m.any(0))
                if len(r):
                    ys += [r[0], r[-1]]
                    xs += [c[0], c[-1]]
        return min(xs), min(ys), max(xs), max(ys)


def cost(bench, item, base):
    """What the form costs now, against how it was."""
    import hz_holes
    joined, close, touch, white = bench.score(item)
    c = joined + NEAR * close + max(0, touch - base[2])
    big = lambda v: sum(1 for s in v if s >= 1.3 * hz_holes.BIG)      # the ribbon takes some
    for was, now in zip(base[3], white):
        for a, b in zip(was, now):
            if big(b) < big(a) or sum(b) < 0.86 * sum(a) - 10:
                return HARD
            c += LOST * max(0, sum(a) - sum(b))
    x0, y0, x1, y1 = bench.extent(item)
    a0, b0, a1, b1 = base[4]
    if x0 < a0 - 4 or y0 < b0 - 4 or x1 > a1 + 4 or y1 > b1 + 4:
        return HARD
    return c


def gone(start, item, reach, least, paths):
    """How far the edges have gone, or HARD where one went too far or a part got too small."""
    c = 0
    for path in paths:
        old, new = hz_fit.node_at(start, path)[0], hz_fit.node_at(item, path)[0]
        for (_p, r), (_q, s) in zip(old[1], new[1]):
            if any(abs(x - y) > reach for x, y in zip(r, s)) or s[2] - s[0] < least * (r[2] - r[0]) or s[3] - s[1] < least * (r[3] - r[1]):
                return HARD
            c += FAR * sum(abs(x - y) for x, y in zip(r, s)) / 2
    return c


def put(item, path, k, rect):
    """item with child k of the box at path in another rect."""
    if not path:
        parts = list(item[1])
        parts[k] = (parts[k][0], rect)
        return ('box', parts)
    parts = list(item[1])
    p, r = parts[path[0]]
    parts[path[0]] = (put(p, path[1:], k, rect), r)
    return ('box', parts)


def holds(item, part):
    return item is part or (isinstance(item, tuple) and any(
        holds(k, part) for k in ((item[1], item[2]) if item[0] in ('lr', 'tb') else [p for p, _ in item[1]])))


def spots(item, box, k, lo=0):
    """The strokes' ranges of the box's part k, wherever the box stands in item."""
    import hanzi
    if not isinstance(item, tuple):
        return []
    out = []
    for i, p in enumerate([item[1], item[2]] if item[0] in ('lr', 'tb') else [p for p, _ in item[1]]):
        n = len(hanzi.flatten(p))
        if item is box and i == k:
            out.append((lo, lo + n))
        out += spots(p, box, k, lo)
        lo += n
    return out


def size_of(item, part, w=1.0, h=1.0):
    """The part's (width, height) in item, as shares of the grid, at its smallest."""
    if item is part:
        return w, h
    if not isinstance(item, tuple):
        return None
    if item[0] == 'box':
        kids = [(p, (r[2] - r[0]) / 1000, (r[3] - r[1]) / 1000) for p, r in item[1]]
    else:
        kids = [(p, 0.5, 1.0) if item[0] == 'lr' else (p, 1.0, 0.5) for p in item[1:3]]
    got = [g for p, a, b in kids if (g := size_of(p, part, w * a, h * b))]
    return min(got, key=lambda s: s[0] * s[1]) if got else None


def views_of(H, key, most=4):
    """(the name, its drawing, [(form, char)] to judge it in, every form that holds it)."""
    if key[:2] not in ('K:', 'L:', 'C:'):
        f, ch = hz_fit.form_of(key)
        return f"{'ZHS' if f == 'S' else 'C'}['{ch}']", table(H, f)[ch], [(f, ch)], [(f, ch)]
    name = f"{key[0]}['{key[2:]}']"
    part = getattr(H, key[0])[key[2:]]
    rank = {}
    for r in _repo.rows():
        for c in r[2] + r[3]:
            rank.setdefault(c, int(r[0]))
    users = [(f, c) for f, t in (('C', H.C), ('S', H.ZHS)) for c, item in t.items() if len(c) == 1 and holds(item, part)]
    users.sort(key=lambda u: (u[0] == 'S', rank.get(u[1], 99999)))
    first = [u for u in users if u[0] == 'C'] or users
    small = sorted(first, key=lambda u: (lambda s: s[0] * s[1])(size_of(table(H, u[0])[u[1]], part)))
    judge = first[:most // 2]
    judge += [u for u in small if u not in judge][:most - len(judge)]
    return name, part, judge, users


def relax(job):
    """(key, ink before, after, {path: rects}, note) for one form or named part."""
    key, reach, least = job
    H = _repo.load()
    import hz_holes
    import hz_ink
    name, start, judge, users = views_of(H, key)
    paths = own_boxes(name, start, key[1:2] == ':' and key[0] in 'KLC')
    if not paths:
        return key, 0, 0, {}, 'its parts are placed elsewhere'
    if not judge:
        return key, 0, 0, {}, 'no form holds it'
    forms = {u: table(H, u[0])[u[1]] for u in users}
    make = lambda u, item: hz_fit.swapped(forms[u], start, item)
    benches = []
    for u in judge:
        b = Bench(H, *u)
        s = b.score(forms[u])
        benches.append((u, b, (*s, b.extent(forms[u]))))
    first = sum(b[2][0] for b in benches)
    now, at = start, sum(b[2][0] + NEAR * b[2][1] for b in benches)
    trail, tried = [], {}
    size = 0                    # the longer step first; the shorter once it no longer helps
    for _ in range(18):
        best = None
        for u, b, _base in benches:
            b.score(make(u, now))       # marks which parts have something to part
        for path in paths:
            node = hz_fit.node_at(now, path)[0]
            for k, (_p, r) in enumerate(node[1]):
                if not any(rng in b.busy for (u, b, _base) in benches for rng in spots(make(u, now), hz_fit.node_at(now, path)[0], k)):
                    continue
                for st in STEPS[size:size + 1]:
                    for d in ((-st, 0, -st, 0), (st, 0, st, 0), (0, -st, 0, -st), (0, st, 0, st),
                              (st, 0, 0, 0), (0, st, 0, 0), (0, 0, -st, 0), (0, 0, 0, -st),
                              (-st, 0, 0, 0), (0, -st, 0, 0), (0, 0, st, 0), (0, 0, 0, st)):
                        new = put(now, path, k, tuple(x + y for x, y in zip(r, d)))
                        sig = repr([[r for _p, r in hz_fit.node_at(new, q)[0][1]] for q in paths])
                        if sig not in tried:
                            c = len(benches) * gone(start, new, reach, least, paths)
                            for u, b, base in benches:
                                if c >= HARD or (best is not None and c > best[0]):
                                    break       # already dearer than another move
                                c += cost(b, make(u, new), base)
                            tried[sig] = c
                        c = tried[sig]
                        if best is None or c < best[0]:
                            best = (c, new)
        if best is None or best[0] >= at - 5:
            size += 1
            if size == len(STEPS):
                break
            continue
        at, now = best
        trail.append(now)
    if not trail:
        return key, first, first, {}, 'no move helps'
    # as the gates measure it, in the forms judged and a few more (the gates see to the rest): the last step
    # first, then the ones before it
    check = judge + [u for u in users if u not in judge][:4]

    def real(u, item):
        t = table(H, u[0])
        old, t[u[1]] = t[u[1]], item
        try:
            g = hz_ink.work(('', [u]))[u]
            return (g[1], g[2]), hz_holes.measure([u]).get(u[0] + u[1], {})
        finally:
            t[u[1]] = old
    was = {}
    why = ''
    n = len(trail)
    for item in [trail[i] for i in sorted({n - 1, n - 2, n - 3, n // 2, n // 4} & set(range(n)), reverse=True)]:
        ink0 = ink1 = 0
        bad, also = [], []
        for u in check:
            if u not in was:
                was[u] = real(u, forms[u])
            (g0, h0), (g1, h1) = was[u], real(u, make(u, item))
            ink0 += sum(sum(v) for v in g0[0].values())
            ink1 += sum(sum(v) for v in g1[0].values())
            more = hz_fit.rose(g0, g1)
            if more and len(users) > 1 and not any('APART' in x for x in more):
                up = sum(sum(v) for v in g1[0].values()) - sum(sum(v) for v in g0[0].values())
                also.append((max(up, 0), u[1]))
                more = []
            bad += [f'{u[1]}: {x}' for x in more]
            bad += [f'{u[1]}: openings of {p} {w}' for p in h0 if p in h1 for w in shut(h0[p], h1[p])]
            bad += [f'{u[1]}: cut in {c}' for c in cuts(H, *u, make(u, item))] if not bad else []
            if bad:
                break
        if not bad and sum(n for n, _c in also) > 0.15 * (ink0 - ink1):
            bad = ['joins more in ' + ''.join(c for _n, c in also)]
        if not bad and ink1 > 0.8 * ink0:
            bad = [f'{ink0} -> {ink1} is no gain']
        if not bad:
            rects = {}
            for q in paths:
                a, z = hz_fit.node_at(start, q)[0], hz_fit.node_at(item, q)[0]
                if any(x[1] != y[1] for x, y in zip(a[1], z[1])):
                    rects['/'.join(map(str, q))] = [list(r) for _p, r in z[1]]
            return key, ink0, ink1, rects, 'then: ' + ''.join(c for _n, c in also) if also else ''
        why = why or '; '.join(bad[:3])
    return key, first, first, {}, why


def shut(was, now):
    """hz_holes.worse, but for one thing: Yinni's ribbon falls elsewhere when a part only moves, so an opening of
    its near the least that counts may come or go. There the area decides, and one lone pocket is not a part's white."""
    import hz_holes
    return [w for w in hz_holes.worse(was, now)
            if not (w[0] == 'yinni' and (w[2][1] >= 0.85 * w[1][1] or w[1][1] < 2 * hz_holes.BIG))]


def cuts(H, f, ch, item):
    import numpy as np
    import build
    t = table(H, f)
    old, t[ch] = t[ch], item
    out = []
    try:
        for style in hz_fit.PENS:
            for bold in (False, True):
                st = build.STYLES[style](bold=bold)
                e = np.asarray(st.draw(ch, build.canvas(st, ch), int(f == 'S')))
                if e[:2].any() or e[-2:].any() or e[:, :2].any() or e[:, -2:].any():
                    out.append(f'{style}-{"bold" if bold else "regular"}')
    finally:
        t[ch] = old
    return out


def write(H, found):
    """Put every rect found into hanzi_strokes.py: only the rects, where they stand."""
    src = hz_fit.SRC.read_bytes()
    tree = ast.parse(src)
    binds = hz_fit.bindings(tree)
    starts = [0]
    for line in src.split(b'\n'):
        starts.append(starts[-1] + len(line) + 1)
    lo = lambda e: starts[e.lineno - 1] + e.col_offset
    hi = lambda e: starts[e.end_lineno - 1] + e.end_col_offset
    text = lambda r: '(' + ', '.join(map(str, r)) + ')'
    edits = {}
    for key, nodes in found.items():
        top, item, _judge, _users = views_of(H, key)
        for q, rects in nodes.items():
            path = [int(x) for x in q.split('/') if x]
            call = hz_fit.follow(binds[top].value, binds, top)[0]
            for k in path:
                call = hz_fit.parts_of(call)[k][0]
            ps, old = hz_fit.parts_of(call), hz_fit.node_at(item, path)[0]
            if call.func.id == 'box':
                for (_p, r, _d), new, (_i, was) in zip(ps, rects, old[1]):
                    if tuple(new) != tuple(was):
                        edits[lo(r), hi(r)] = text(new)
            else:
                (a, _r, _d), (b, _s, _e) = ps
                same = tuple(rects[0]) == tuple(old[1][0][1])
                if same:
                    edits[hi(b), hi(call)] = f', {text(rects[1])})'
                else:
                    # a part in its own brackets keeps them: the edits stop at the parts, so nested ones stand
                    edits[lo(call), lo(a)] = 'box(('
                    edits[hi(a), lo(b)] = f', {text(rects[0])}), ('
                    edits[hi(b), hi(call)] = f', {text(rects[1])}))'
    for (a, z), new in sorted(edits.items(), reverse=True):
        src = src[:a] + new.encode('utf-8') + src[z:]
    ast.parse(src)
    hz_fit.SRC.write_bytes(src)
    return len(edits)


def carriers(n):
    """The n named parts whose own boxes hold the most joined ink, by hz_ink's baseline, over the forms that hold them."""
    import collections
    import hz_ink
    H = _repo.load()
    name = {id(v): f'{t}:{k}' for t in 'CLK' for k, v in getattr(H, t).items()}
    ink = {}
    for line in hz_ink.BASE.read_text(encoding='utf-8').splitlines():
        if line.startswith('#'):
            continue
        f, ch, _n, *pairs = line.split('\t')
        ink[f, ch] = {q.split('=')[0]: sum(map(int, q.split('=')[1].split(','))) for q in pairs if not q.startswith('~')}
    total, forms = collections.Counter(), collections.defaultdict(set)

    def walk(item, lo, owner, u):
        if not isinstance(item, tuple):
            return lo + len(item)
        owner = name.get(id(item), owner)
        at = []
        for k in ([item[1], item[2]] if item[0] in ('lr', 'tb') else [p for p, _ in item[1]]):
            hi = walk(k, lo, owner, u)
            at.append(f'{lo}-{hi}')
            lo = hi
        for i, p in enumerate(at):
            for q in at[i + 1:]:
                v = ink[u].get(f'{p}:{q}', 0)
                if v and owner:
                    total[owner] += v
                    forms[owner].add(u)
        return lo
    for u in ink:
        if u[1] in table(H, u[0]):
            walk(table(H, u[0])[u[1]], 0, None, u)
    return [k for k, _v in total.most_common() if k[0] in 'KL' or len(forms[k]) > 1][:n]


def joined_in(lo, hi):
    """The forms of rows lo..hi with parts that join, by hz_ink's baseline, the most ink first."""
    import hz_ink
    want = {}
    for r in _repo.rows():
        if lo <= int(r[0]) <= hi:
            for ch in r[2] + r[3]:
                want.setdefault(ch, int(r[0]))
    out = []
    for line in hz_ink.BASE.read_text(encoding='utf-8').splitlines():
        if line.startswith('#'):
            continue
        f, ch, _n, *pairs = line.split('\t')
        ink = sum(sum(map(int, p.rsplit('=', 1)[1].split(','))) for p in pairs if not p.startswith('~'))
        if ch in want and ink:
            out.append((ink, ('S:' if f == 'S' else '') + ch))
    return [k for _i, k in sorted(out, reverse=True)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('forms', nargs='*', help='characters, S:字 for a mainland form, K:襄 or C:有 for a named part')
    ap.add_argument('--rows', help='every joined form in these rows of hanzi_order.tsv: 1-1500')
    ap.add_argument('--parts', type=int, default=0, help='the N named parts that carry the most joined ink')
    ap.add_argument('--reach', type=int, default=48, help='the furthest an edge may go')
    ap.add_argument('--least', type=float, default=0.86, help='the least share of its size a part keeps')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--found', help='also write what was found to this JSON file')
    ap.add_argument('--apply', help='write what an earlier run put in this --found file, and nothing else')
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 4))
    a = ap.parse_args()
    H = _repo.load()
    if a.apply:
        with open(a.apply, encoding='utf-8') as fh:
            print(f'{write(H, json.load(fh))} places written in hanzi_strokes.py')
        return
    keys = [k for arg in a.forms for k in ([arg] if arg[1:2] == ':' else list(arg))]
    if a.rows:
        keys += joined_in(*map(int, a.rows.split('-')))
    keys = list(dict.fromkeys(keys))
    keys += carriers(a.parts)
    keys = list(dict.fromkeys(keys))
    where = lambda k: getattr(H, k[0]) if k[:2] in ('K:', 'L:', 'C:') else table(H, hz_fit.form_of(k)[0])
    missing = [k for k in keys if (k[2:] if k[1:2] == ':' else k) not in where(k)]
    if missing or not keys:
        ap.error(f'not drawn: {" ".join(missing)}' if missing else 'name forms, or --rows')
    found, before, after = {}, 0, 0
    with ProcessPoolExecutor(min(a.jobs, len(keys))) as ex:
        for job in as_completed([ex.submit(relax, (k, a.reach, a.least)) for k in keys]):
            key, x, y, rects, why = job.result()
            before, after = before + x, after + y
            print(f'{key} {x} -> {y}' + (f'  ({why})' if why else '') + ('  ' + json.dumps(rects) if rects else ''), flush=True)
            if rects:
                found[key] = rects
    print(f'{len(found)} of {len(keys)} forms move; ink between their parts {before} -> {after}')
    if a.found:
        with open(a.found, 'w', encoding='utf-8') as fh:
            json.dump(found, fh, ensure_ascii=False)
    if a.write and found:
        print(f'{write(H, found)} places written in hanzi_strokes.py')


if __name__ == '__main__':
    main()
