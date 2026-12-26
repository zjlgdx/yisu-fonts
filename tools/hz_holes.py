#!/usr/bin/env python3
"""The gate on openings: a part whose insides fill in under the bold pens.

    tools/hz_holes.py REF                  every form changed since REF; exit 1 if a part got worse
    tools/hz_holes.py REF --chars 月日     these forms too, changed or not (after a change to the pens)
    tools/hz_holes.py REF --looked 瓊      forms whose parts changed, judged by eye on hz_diff's sheets
    tools/hz_holes.py --where 瓊           the openings of each part of these forms, in this tree
    tools/hz_holes.py --selftest           forms with their strokes in another order, and the verdicts

hz_ink sees ink between parts; nothing saw ink inside one. 0.9999's first try
cleared 瓊's 目 from 攵 and 墮's 月 from 左 by giving them smaller boxes, and in
Louhen Bold 目's three openings closed to one and 月's to none: solid blocks,
which every other gate passed.

Each part is drawn alone, in its place in the whole form and with the whole
form's pen width, in each bold pen, and its openings counted: white regions
its own ink closes in, at least MIN cells (a cell is two grid units square).
Only the smallest parts are judged, those with no part inside them; a larger
part's openings include the pockets between its parts, which open as they
come apart. A part is worse when, in any pen, an opening of BIG cells or more
is lost, or its openings lose a third of their area (when they had 20 cells or
more). Yinni's stroke corners close small pockets of their own, so in Yinni
only openings of BIG cells or more count.

It checks REF out beside this tree, as hz_diff.py does, and compares the forms
whose drawing changed (Taiwan's, and the mainland's of their own). It picks
them by their strokes: a change to the pens or to hanzi.py changes every
glyph and no drawing, so name the forms to measure with --chars. A form whose
parts are no longer the same strokes (their ranges changed, or two parts of
one size traded places, told by their strokes' kinds) can't be compared
part by part: it fails until it is named in --looked, once its hz_diff sheet
has been looked at. A form that only writes the same strokes in another order
is compared: each stroke is followed by its path (paired()), and a part by the
strokes it holds. A form new since REF is listed; a mainland form that REF did
not draw apart is compared with the default form there, which stood for both. When the drawing code
(hanzi.py, skeleton.py, outline.py, build.py past its VERSION) changed since
REF, it fails unless --chars names forms to measure.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import _memo

ROOT = Path(__file__).resolve().parent.parent
STYLES = ('yinni', 'huasha', 'louhen')
MIN = 3          # cells: smaller white specks are not openings
BIG = 300        # cells: an opening that must not close; in Yinni, the least that counts at all
LOSS = 2 / 3     # the share of the openings' area a part must keep


def siblings(item, lo=0):
    """(strokes, [[(lo, hi) of each sibling part] for every node]), as hz_ink.py reads a form."""
    if isinstance(item, list):
        return len(item), []
    kids = [item[1], item[2]] if item[0] in ('lr', 'tb') else [p for p, _ in item[1]]
    here, below, at = [], [], lo
    for k in kids:
        n, sub = siblings(k, at)
        here.append((at, at + n))
        below += sub
        at += n
    return at - lo, [here] + below


def leaves(item):
    """The parts with no part inside them; a form drawn as one list of strokes is one part."""
    n, nodes = siblings(item)
    parts = sorted({r for node in nodes for r in node}) or [(0, n)]
    return [(lo, hi) for lo, hi in parts if not any((l, h) != (lo, hi) and lo <= l and h <= hi for l, h in parts)]


def openings(m):
    """Sizes of the white regions that don't reach the edge, MIN cells or more.

    Each row's white runs are joined to the runs they touch in the row above (union-find), which
    gives the same regions as filling cell by cell at a fraction of the time."""
    import numpy as np
    h, w = m.shape
    parent, size, edge = [], [], []

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    above = []
    for y in range(h):
        d = np.diff(np.concatenate(([True], m[y], [True])).astype(np.int8))
        runs, at = [], 0
        for a, b in zip(np.flatnonzero(d == -1).tolist(), np.flatnonzero(d == 1).tolist()):
            i = len(parent)
            parent.append(i)
            size.append(b - a)
            edge.append(y in (0, h - 1) or a == 0 or b == w)
            while at < len(above) and above[at][1] <= a:
                at += 1
            k = at
            while k < len(above) and above[k][0] < b:
                r, q = root(above[k][2]), root(i)
                if r != q:
                    parent[q] = r
                    size[r] += size[q]
                    edge[r] = edge[r] or edge[q]
                k += 1
            runs.append((a, b, i))
        above = runs
    return sorted(size[i] for i in range(len(parent)) if parent[i] == i and not edge[i] and size[i] >= MIN)


def measure(keys):
    """{'C瓊': {'10-15': [[sizes] per pen], ...}} for (form, char) keys, in the tree at the cwd."""
    sys.path[:0] = [os.getcwd()]
    from unittest.mock import patch
    import numpy as np
    import build
    import hanzi
    import hanzi_strokes as H
    real, width = hanzi.placed, hanzi.density_scale
    cell = max(1, round(2 * build.S))
    out = {}
    for f, ch in keys:
        form = int(f == 'S')
        item = (H.C, H.ZHS)[form].get(ch)
        if item is None:
            continue
        here = out[f + ch] = {}
        kinds = ''.join(k for k, _ in hanzi.flatten(item))
        for lo, hi in leaves(item):
            # a part is its strokes' range and kinds: two parts of one size that trade places differ
            row = here[f'{lo}-{hi} {kinds[lo:hi]}'] = []
            for key in STYLES:
                st = build.STYLES[key](bold=True)
                drawn = []

                def some(*a, _lo=lo, _hi=hi, **kw):
                    strokes, warp, r = real(*a, **kw)
                    drawn[:] = strokes
                    return strokes[_lo:_hi], warp, r

                def pen(c, _strokes, *a):
                    # the build's own width: from the whole form as it is placed
                    return width(c, drawn, *a)
                with patch.object(hanzi, 'placed', some), patch.object(hanzi, 'density_scale', pen):
                    m = np.asarray(st.draw(ch, build.canvas(st, ch), form).reduce(cell)) > 64
                row.append(openings(m))
    return out


def measured(tree, keys, jobs, drawn):
    """measure() run in `tree`, the keys spread over processes. `drawn` is
    forms(tree): what each key is drawn from, so what was measured before is
    not measured again."""
    memo = _memo.Memo('holes', [__file__], tree, ROOT)
    known, left = {}, []
    for f, ch in keys:
        got = memo.get(f + ch, drawn['parts'].get(f + ch))
        if got is None:
            left.append((f, ch))
        else:
            known[f + ch] = got
    chunks = [left[i::jobs] for i in range(jobs) if left[i::jobs]]
    if chunks:
        with ProcessPoolExecutor(len(chunks)) as ex:
            for part in ex.map(_run, [(str(tree), c) for c in chunks]):
                known.update(part)
                for k, v in part.items():
                    memo.put(v, k, drawn['parts'].get(k))
    return {f + ch: known[f + ch] for f, ch in keys if f + ch in known}


def _run(job):
    tree, keys = job
    r = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--measure', json.dumps(keys)],
                       cwd=tree, check=True, capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    return json.loads(r.stdout)


def worse(was, now):
    """[(pen, (count, area) before, after)] where a part got worse."""
    out = []
    for pen, a, b in zip(STYLES, was, now):
        least = BIG if pen == 'yinni' else 0
        area = lambda v: sum(s for s in v if s >= least)
        big = lambda v: sum(1 for s in v if s >= BIG)
        if (area(a) >= 20 and area(b) < LOSS * area(a)) or big(b) < big(a):
            out.append((pen, (big(a), area(a)), (big(b), area(b))))
    return out


def paired(was, now):
    """Where each stroke of `now` was in `was`, two lists of strokes as written: [2, 0, 1]. None when they are
    not the same strokes. Of two strokes just alike, one that kept its place is that one."""
    if sorted(was) != sorted(now):
        return None
    out = [k if was[k] == s else None for k, s in enumerate(now)]
    left = [k for k in range(len(was)) if k not in out]
    for i, s in enumerate(now):
        if out[i] is None:
            out[i] = next(k for k in left if was[k] == s)
            left.remove(out[i])
    return out


def followed(was, now, order):
    """{a part's range now: its range before} from by_range() of both and paired()'s order, or None when some
    part no longer holds the strokes one had."""
    held = {frozenset(range(*map(int, r.split('-')))): r for r in was}
    out = {r: held.get(frozenset(order[slice(*map(int, r.split('-')))])) for r in now}
    return out if None not in out.values() and len(was) == len(now) else None


DUMP = ('import sys, json, hashlib; sys.path.insert(0, "."); import hanzi_strokes as h; from hanzi import flatten; '
        'd = lambda v: hashlib.md5(repr(flatten(v)).encode()).hexdigest(); '
        'print(json.dumps({"C": {k: d(v) for k, v in h.C.items()}, "S": {k: d(v) for k, v in h.ZHS.items()}, '
        # and as grouped into parts, which is what measure() reads
        '"parts": {f + k: hashlib.md5(repr(v).encode()).hexdigest() for f, t in (("C", h.C), ("S", h.ZHS)) for k, v in t.items()}, '
        # and stroke by stroke, to follow one that only changed its place in the order
        '"strokes": {f + k: [repr(s) for s in flatten(v)] for f, t in (("C", h.C), ("S", h.ZHS)) for k, v in t.items()}}))')


def by_range(parts):
    """{'4-8': (kinds, [[sizes] per pen])} from measure()'s {'4-8 PGEE': [...]}."""
    return {key.split(' ')[0]: (key.split(' ')[1], v) for key, v in parts.items()}


def moved(was, now):
    """Whether the parts are no longer the same strokes: their ranges changed, or two parts changed their
    kinds and one now has the other's (two parts of one size that traded places). A stroke whose kind
    changed in place is measured as before, even when a sibling already had the new kinds (林's two 木)."""
    if set(was) != set(now):
        return True
    changed = {q for q in was if now[q][0] != was[q][0]}
    return any(now[r][0] in {was[q][0] for q in changed - {r}} for r in changed)


DRAWING = ('hanzi.py', 'skeleton.py', 'outline.py', 'build.py')


def drawing_changed(ref):
    """The files of the drawing code that changed since ref, a release's VERSION line aside."""
    out = []
    for f in DRAWING:
        d = subprocess.run(['git', 'diff', ref, '--', f], cwd=ROOT, check=True, capture_output=True, text=True).stdout
        if any(l[:1] in '+-' and not l.startswith(('+++', '---')) and not l[1:].startswith('VERSION =')
               for l in d.splitlines()):
            out.append(f)
    return out


def forms(tree):
    return json.loads(subprocess.run([sys.executable, '-c', DUMP], cwd=tree, check=True, capture_output=True, text=True).stdout)


def changed(was, now, chars=''):
    """From forms() of two trees: the (form, char) keys drawn otherwise in `now`, and those `chars` names;
    the forms new in it, as shown; and what `chars` names that it doesn't draw."""
    unknown = [c for c in chars if not c.isspace() and c not in now['C'] and c not in now['S']]
    default = [k for k in now['C'] if len(k) == 1 and k in was['C'] and (was['C'][k] != now['C'][k] or k in chars)]
    mainland = [k for k in now['S'] if len(k) == 1 and k in was['S'] and (was['S'][k] != now['S'][k] or k in chars)
                and (now['S'][k] != now['C'].get(k) or was['S'][k] != was['C'].get(k))]
    new = [k for k in now['C'] if len(k) == 1 and k not in was['C']] + \
          [k + '(S)' for k in now['S'] if len(k) == 1 and k not in was['S'] and now['S'][k] != now['C'].get(k)]
    return [('C', k) for k in default] + [('S', k) for k in mainland], new, unknown


def judged(was, now, order):
    """[(range now, what worse() says)] for a form's parts, from by_range() of both; None when its parts can't be
    followed, so someone has to look: ranges with the same numbers may hold other strokes. `order` is paired()'s,
    or None when the strokes are not the same."""
    if order:
        to = followed(was, now, order)
    else:
        to = None if moved(was, now) else {r: r for r in now}
    if to is None:
        return None
    return [(r, w) for r in now for w in worse(was[to[r]][1], now[r][1])]


def selftest():
    bad = 0

    def check(label, got, want):
        nonlocal bad
        print(f'  {label}: {got}' + ('' if got == want else '  <- WRONG'))
        bad += got != want
    check('paired: the same, turned round, and one stroke other', [paired('abc', 'abc'), paired('abc', 'cab'), paired('abc', 'abd')], [[0, 1, 2], [2, 0, 1], None])
    check('paired: of two alike, the one that stayed', paired('xax', 'axx'), [1, 0, 2])
    open_, less = [[900], [900], [900]], [[900], [100], [900]]
    was = {'0-2': ('EP', open_), '2-4': ('EE', open_)}
    for label, now, order, want in (
            ('two strokes of a part traded', {'0-2': ('PE', open_), '2-4': ('EE', open_)}, [1, 0, 2, 3], []),
            ('and an opening closed', {'0-2': ('PE', less), '2-4': ('EE', open_)}, [1, 0, 2, 3], [('0-2', ('huasha', (1, 900), (0, 100)))]),
            ('two parts traded', {'0-2': ('EE', open_), '2-4': ('EP', less)}, [2, 3, 0, 1], [('2-4', ('huasha', (1, 900), (0, 100)))]),
            ('a stroke gone over to the other part', {'0-2': ('EE', open_), '2-4': ('PE', open_)}, [0, 2, 1, 3], None),
            ('two strokes of one kind that traded parts', {'0-2': ('EP', open_), '2-4': ('EE', open_)}, [2, 1, 0, 3], None),
            ('two parts traded, and a stroke redrawn', {'0-2': ('EE', open_), '2-4': ('EP', open_)}, None, None)):
        check(f'verdict, {label}', judged(was, now, order), want)
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ref', nargs='?')
    ap.add_argument('--where', help='print the openings of these forms, in this tree')
    ap.add_argument('--chars', default='', help='measure these forms too, changed or not')
    ap.add_argument('--looked', default='', help='forms whose parts changed, 瓊 or 瓊(S), judged by eye')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--measure', help=argparse.SUPPRESS)
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()
    if a.measure:
        print(json.dumps(measure(json.loads(a.measure)), ensure_ascii=False))
        return
    if a.selftest:
        sys.exit(1 if selftest() else 0)
    if a.where:
        got = measured(ROOT, [(f, ch) for ch in a.where for f in 'CS'], a.jobs, forms(ROOT))
        for k, parts in got.items():
            for r, row in parts.items():
                print(k, r, '  '.join(f'{p} {len([s for s in v if s >= BIG])} of {BIG}+ / {sum(v)} cells' for p, v in zip(STYLES, row)))
        return
    if not a.ref:
        ap.error('give REF, --where or --selftest')
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / 'base'
        try:
            subprocess.run(['git', 'worktree', 'add', '-q', '--detach', str(base), a.ref], cwd=ROOT, check=True)
            was, now = forms(base), forms(ROOT)
            keys, new, unknown = changed(was, now, a.chars)
            if unknown:
                ap.error(f'--chars names forms this tree doesn\'t draw: {"".join(unknown)}')
            # a mainland form new since REF: what text tagged Simplified showed there was the default one
            split = [('S', k) for k in now['S'] if k in was['C'] and k + '(S)' in new]
            new = [k for k in new if ('S', k[0]) not in split]
            old = measured(base, list(dict.fromkeys(keys + [('C', k) for _, k in split])), a.jobs, was)
            old |= {'S' + k: old['C' + k] for _, k in split}
            keys += split
            now_ = measured(ROOT, keys, a.jobs, now)
        finally:
            if base.exists() and subprocess.run(['git', 'worktree', 'remove', '--force', str(base)], cwd=ROOT).returncode:
                print(f'could not remove the worktree {base}: run `git worktree prune`', file=sys.stderr)
    code = drawing_changed(a.ref)
    named = [ch for _, ch in keys if ch in a.chars]   # forms --chars names that REF draws too
    waived = set(re.findall(r'\S\(S\)|\S', a.looked))
    bad, other, looked = [], [], []
    for f, ch in keys:
        k = f + ch
        o, n = by_range(old.get(k, {})), by_range(now_.get(k, {}))
        got = judged(o, n, paired(was['strokes']['C' + ch if (f, ch) in split else k], now['strokes'][k]))
        if got is None:
            shown = ch + ('(S)' if f == 'S' else '')
            (looked if shown in waived else other).append(shown)
            continue
        for r, (pen, x, y) in got:
            bad.append(k)
            print(f'  {ch}{"(S)" if f == "S" else ""} strokes {r} {n[r][0]}, {pen} bold: openings of {BIG}+ {x[0]} -> {y[0]}, area {x[1]} -> {y[1]} cells')
    print(f'measured {len(keys)} forms changed since {a.ref} in the three bold pens')
    if code and not named:
        print(f'FAIL the drawing code changed since {a.ref} ({", ".join(code)}), which changes forms without '
              'changing their strokes: name forms it touches, drawn in REF too, with --chars')
    if new:
        print(f'  new since {a.ref}, nothing to compare ({len(new)}): {"".join(new)}')
    if looked:
        print(f'  parts no longer the same strokes, judged by eye (--looked): {"".join(looked)}')
    if other:
        print(f'FAIL parts no longer the same strokes ({len(other)}): {"".join(other)}: look at their hz_diff sheets, '
              'then name them in --looked')
    print(f'{len(set(bad))} forms with a part whose openings closed or shrank' if bad else 'no part closed its openings')
    sys.exit(1 if bad or other or (code and not named) else 0)


if __name__ == '__main__':
    main()
