#!/usr/bin/env python3
"""The check on contacts: two strokes that touch in a bold pen and did not before.

    tools/hz_touch.py REF                  every form changed since REF; exit 1 on a new contact
    tools/hz_touch.py REF --chars 月日     these forms too, changed or not (after a change to the pens)
    tools/hz_touch.py REF --looked 短      forms judged by eye on hz_diff's sheets: listed, not failed
    tools/hz_touch.py --where 短           which strokes touch in these forms, in this tree
    tools/hz_touch.py --selftest           seeded contacts and gaps, and the verdicts; each must be told

hz_ink measures parts against parts and forgives a pair that had ink between
it already; counting a form's pieces of ink hides a stroke that closes behind
one that opens. In 1.045 to 1.047 both passed 窮's 身 with its third bar on the
long stroke, 寶's 缶 with its two 橫 joined, and four hairline contacts
(mainland 蜓, 籮, 篳, 箧) that a reviewer had to find.

So every stroke is followed by its number, whichever part it is in. In each
bold pen the form is drawn whole and each stroke alone, in the whole form's
place and pen width, as the black and white picture potrace is given: a gap
that shows in the font is a gap here, a hairline too. Two strokes touch when
their ink meets, corners included, or when ink that no stroke has alone runs
from one to the other (the pens blur the drawing before they cut it, so two
marks can close up though neither reaches the other). When that takes a third
stroke's help, as in the corners where two bars cross an upright, the pair is
said to close up with help: that is a step before touching, and a pair that
goes from one to the other is reported again. So is a pair that touched and
now shuts in one more opening, as when 鸟's hook comes down on the stroke it
hangs from; not in 印泥, whose worn edges open and shut openings with every
move, so look there too. Strokes that meet only under a third one's ink don't count, since
nothing of it shows.

Many contacts are right: a stroke meets the one it springs from, a dot rests
on 宀's roof. The tool can't tell those from a fault, so look at each on its
hz_diff sheet, beside another character with the same part, and name the form
in --looked once it is right (短 for Taiwan's form, 短(S) for the mainland's).
The number after a pair is the size of the contact in pixels, half a grid unit
each: a few are a hairline. 印泥's worn edges bring small contacts and part
others with every move. More ink where two strokes touched before is not
reported.

It checks REF out beside this tree and picks the forms by their strokes, as
hz_holes.py does. A form that writes the same strokes in another order is
compared too, each stroke followed by its path (hz_holes.paired()). Where the
strokes are not the same, they are followed by number: then a form with
another number of them, or where two seem to have traded places in the list
(reordered()), can't be compared pair by pair: it fails until --looked names
it. A form new since REF is listed; a
mainland form that REF did not draw apart is compared with the default form
there, which stood for both.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import _memo
import hz_holes

ROOT = hz_holes.ROOT
STYLES = ('yinni', 'huasha', 'louhen')
SLIT = 100       # pixels: a white region this large, 25 square grid units, is an opening
HOW = 'touch', 'close up with help', 'shut in another opening'
APART = 40       # grid units: strokes whose middles are nearer than this have no order to keep


def pieces(ink, marks, np, corners=True):
    """[(marks, pixels)] for every piece of ink: the `marks` (a bit for each stroke) found on it, or'd. Ink that
    meets at a corner is one piece; for white, which ink's corners part, say corners=False."""
    gap = 0 if corners else 1
    edge = np.diff(np.pad(ink, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    rows, starts = np.nonzero(edge == 1)
    ends = np.nonzero(edge == -1)[1]
    parent = list(range(len(rows)))
    runs = list(zip(rows.tolist(), starts.tolist(), ends.tolist()))
    has = [int(np.bitwise_or.reduce(marks[y, a:b])) for y, a, b in runs]
    size = [b - a for _, a, b in runs]

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    above = 0           # the first run of the row above that can still touch
    for i, (y, a, b) in enumerate(runs):
        while runs[above][0] < y - 1 or (runs[above][0] == y - 1 and runs[above][2] < a + gap):
            above += 1
        k = above
        while runs[k][0] == y - 1 and runs[k][1] <= b - gap:
            r, q = root(k), root(i)
            if r != q:
                parent[q] = r
                has[r] |= has[q]
                size[r] += size[q]
            k += 1
    return [(has[i], size[i]) for i in range(len(runs)) if parent[i] == i]


def black(img, radius, np):
    """What build.trace() hands to potrace, as a mask. Only the ink and what the blur can reach is blurred."""
    from PIL import ImageFilter
    out = np.zeros((img.height, img.width), bool)
    box = img.getbbox()
    if box:
        far = round(8 * radius)
        x, y = max(0, box[0] - far), max(0, box[1] - far)
        near = img.crop((x, y, min(img.width, box[2] + far), min(img.height, box[3] + far)))
        out[y:y + near.height, x:x + near.width] = np.asarray(near.filter(ImageFilter.GaussianBlur(radius))) > 127
    return out


def once(noise):
    """build.noise(), its result kept: every stroke of a form is drawn on the same worn ribbon."""
    kept = {}

    def same(rng, shape, cells):
        k = repr(rng.bit_generator.state), shape, cells
        if k in kept:
            rng.bit_generator.state = kept[k][1]
        else:
            kept[k] = noise(rng, shape, cells), rng.bit_generator.state
        return kept[k][0]
    return same


def painter(st, ch, form, noise, np):
    """picture(strokes): those strokes of a form as the build draws them, in the whole form's place and width."""
    from unittest.mock import patch
    import build
    import hanzi
    real, width = hanzi.placed, hanzi.density_scale

    def picture(strokes):
        drawn = []

        def some(*a, **kw):
            every, warp, r = real(*a, **kw)
            drawn[:] = every
            return [every[k] for k in strokes], warp, r

        def pen(c, _strokes, *a):
            # the build's own width: from the whole form as it is placed
            return width(c, drawn, *a)
        with patch.object(hanzi, 'placed', some), patch.object(hanzi, 'density_scale', pen), patch.object(build, 'noise', noise):
            return black(st.draw(ch, build.canvas(st, ch), form), st.smooth[0], np)
    return picture


def bits(mark):
    return [k for k in range(mark.bit_length()) if mark >> k & 1]


def shut(ink, least, np):
    """How many white regions of `least` pixels or more the ink closes in."""
    rows, cols = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0))
    white = np.pad(~ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1], 1, constant_values=True)
    outside = np.zeros(white.shape, np.uint8)
    outside[0, 0] = 1
    return sum(1 for m, size in pieces(white, outside, np, corners=False) if not m and size >= least)


def met(picture, n, np, count=True):
    """{(i, j): (pixels, helped, openings)} for the strokes of 0..n-1 that touch: `helped` when they do only with
    others' ink, and how many openings the two shut in (0 unless `count`)."""
    if n > 63:
        raise ValueError(f'a form of {n} strokes: the marks hold 63')
    whole = picture(range(n))
    rows, cols = np.flatnonzero(whole.any(1)), np.flatnonzero(whole.any(0))
    if not len(rows):
        return {}
    box = (slice(max(0, rows[0] - 1), rows[-1] + 2), slice(max(0, cols[0] - 1), cols[-1] + 2))
    whole = whole[box]
    alone = np.zeros(whole.shape, np.uint64)            # a bit for each stroke with ink there
    for k in range(n):
        alone |= picture([k])[box].astype(np.uint64) << np.uint64(k)
    beside = alone.copy()                               # and there or in a pixel next to it, corners included
    beside[1:] |= alone[:-1]
    beside[:-1] |= alone[1:]
    across = beside.copy()
    beside[:, 1:] |= across[:, :-1]
    beside[:, :-1] |= across[:, 1:]
    touch = {}
    at = (alone != 0) & (beside & (beside - np.uint64(1)) != 0)
    for (one, two), size in zip(*(v.tolist() for v in np.unique(np.stack([alone[at], beside[at]], 1), axis=0, return_counts=True))):
        here = bits(one)
        for i in here:
            for j in bits(two):
                # not under a third stroke's ink; a pixel they share counts once
                if set(here) <= {i, j} and (i < j or j not in here):
                    touch[min(i, j), max(i, j)] = touch.get((min(i, j), max(i, j)), 0) + size
    between = whole & (alone == 0)
    openings = lambda i, j: shut((alone & np.uint64(1 << i | 1 << j) != 0) | between, SLIT, np) if count else 0
    out = {(i, j): (size, False, openings(i, j)) for (i, j), size in touch.items()}
    # ink that no stroke has alone, and the strokes each piece of it runs between
    bridges = {}
    for mark, size in pieces(between, beside, np):
        ends = bits(mark)
        for a, i in enumerate(ends):
            for j in ends[a + 1:]:
                if (i, j) not in out:
                    bridges[i, j] = bridges.get((i, j), 0) + size
    for (i, j), size in bridges.items():
        both = np.uint64(1 << i | 1 << j)
        out[i, j] = size, not any(m == int(both) for m, _ in pieces(picture([i, j])[box], alone & both, np)), openings(i, j)
    return out


def points(d):
    """The points a path names, control points and all, relative ones (a dot's `l2 8`) added up."""
    out, now, command = [], (0.0, 0.0), 'M'
    for word, x, y in re.findall(r'([A-Za-z])|(-?\d+\.?\d*)[ ,]*(-?\d+\.?\d*)', d):
        if word:
            command, start = word, now
        else:
            x, y = float(x), float(y)
            now = (start[0] + x, start[1] + y) if command.islower() else (x, y)
            out.append(now)
            if command == 'l':
                start = now
    return out


def shapes(strokes):
    """Where each stroke is and how it lies, the same whichever end it is drawn from: its middle, its width and
    height, and which way it slants."""
    out = []
    for _, d in strokes:
        at = points(d)
        w, h = at[-1][0] - at[0][0], at[-1][1] - at[0][1]
        out.append([round(v) for v in (sum(x for x, _ in at) / len(at), sum(y for _, y in at) / len(at), abs(w), abs(h),
                                       w * h / (w * w + h * h or 1) ** .5)])
    return out


def contacts(ch, item, form):
    """[kinds, shapes(), {pen: {'4-11': [pixels, helped, openings]}}] for the strokes that touch, numbered from 1."""
    import numpy as np
    import build
    import hanzi
    strokes = hanzi.flatten(item)
    noise, out = once(build.noise), {}
    for key in STYLES:
        picture = painter(build.STYLES[key](bold=True), ch, form, noise, np)
        out[key] = {f'{i + 1}-{j + 1}': list(v) for (i, j), v in sorted(met(picture, len(strokes), np, key != 'yinni').items())}
    return [''.join(k for k, _ in strokes), shapes(strokes), out]


def measure(keys):
    """{'C短': contacts()} for (form, char) keys, in the tree at the cwd."""
    sys.path[:0] = [os.getcwd()]
    import hanzi_strokes as H
    out = {}
    for f, ch in keys:
        item = (H.C, H.ZHS)[f == 'S'].get(ch)
        if item is not None:
            out[f + ch] = contacts(ch, item, int(f == 'S'))
    return out


def measured(tree, keys, jobs, drawn):
    """measure() run in `tree`, the keys spread over processes; what was measured before is not measured again."""
    memo = _memo.Memo('touch', [__file__], tree, ROOT)
    known, left = {}, []
    for f, ch in keys:
        got = memo.get(f + ch, drawn['parts'].get(f + ch))
        if got is None:
            left.append((f, ch))
        else:
            known[f + ch] = got
    # small batches: a form of thirty strokes takes many times one of ten
    n = min(len(left), jobs * 4)
    if n:
        with ProcessPoolExecutor(min(jobs, n)) as ex:
            for part in ex.map(_run, [(str(tree), left[i::n]) for i in range(n)]):
                known.update(part)
                for k, v in part.items():
                    memo.put(v, k, drawn['parts'].get(k))
    return {f + ch: known[f + ch] for f, ch in keys if f + ch in known}


def _run(job):
    tree, keys = job
    r = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--measure', json.dumps(keys)],
                       cwd=tree, check=True, stdout=subprocess.PIPE, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    return json.loads(r.stdout)


def reordered(was, now):
    """Whether two strokes may have traded places in the list, from their shapes(): one is just where and how
    another was, or the way from one to the other points back on itself, in their middles alone or in all."""
    if any(a != b and a in was for a, b in zip(now, was)):
        return True
    for i in range(len(was)):
        for j in range(i + 1, len(was)):
            a, b = ([p - q for p, q in zip(at[i], at[j])] for at in (was, now))
            way = [p * q for p, q in zip(a, b)]
            clear = min(a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2) >= APART ** 2
            if sum(way) < 0 or (clear and way[0] + way[1] < 0):
                return True
    return False


def renumbered(pairs, order):
    """A pen's pairs as before, under the numbers their strokes have now: `order` is hz_holes.paired()'s."""
    at = {was + 1: now + 1 for now, was in enumerate(order)}
    return {'{}-{}'.format(*sorted(at[int(n)] for n in pair.split('-'))): v for pair, v in pairs.items()}


def compare(was, now, order=None):
    """([(pen, pair, pixels, how)] that is new, `how` one of HOW; how many pairs parted), or None when the strokes
    can't be followed. `order` says where each stroke was when the two forms hold the same ones (hz_holes.paired());
    without it they are followed by number."""
    if order:
        was = [was[0], was[1], {pen: renumbered(pairs, order) for pen, pairs in was[2].items()}]
    elif len(was[1]) != len(now[1]) or reordered(was[1], now[1]):
        return None
    new = []
    for pen in STYLES:
        for pair, (size, helped, openings) in now[2][pen].items():
            _, before, had = was[2][pen].get(pair, (0, None, 0))
            if before is None or (before and not helped):
                new.append((pen, pair, size, HOW[helped]))
            elif openings > had:
                new.append((pen, pair, size, HOW[2]))
    return new, sum(1 for pen in STYLES for pair in was[2][pen] if pair not in now[2][pen])


def told(kinds, pair):
    """'4 (E) and 11 (D)' for '4-11'."""
    return ' and '.join(f'{n} ({kinds[int(n) - 1]})' for n in pair.split('-'))


def selftest():
    sys.path[:0] = [str(ROOT)]
    from unittest.mock import patch
    import numpy as np
    from PIL import ImageFilter
    import build
    import hanzi
    bad = 0

    def check(label, got, want):
        nonlocal bad
        print(f'  {label}: {got}' + ('' if got == want else '  <- WRONG'))
        bad += got != want

    def held(*rows):
        """Which of the marks 1 and 2 lie on one piece of '#'."""
        ink = np.array([[c != '.' for c in r] for r in rows])
        marks = np.array([[{'a': 1, 'b': 2}.get(c, 0) for c in r] for r in rows], np.uint64)
        return sorted(m for m, _ in pieces(ink, marks, np))
    check('one white pixel between', held('aa.bb'), [1, 2])
    check('ink between', held('aa#bb'), [3])
    check('corner to corner', held('a..', '.b.'), [3])
    check('corner to corner, the other way', held('.a.', 'b..'), [3])
    check('a corner and a pixel apart', held('a...', '..b.'), [1, 2])
    check('joined the long way round', held('#####', '#...#', 'a...b'), [3])
    check('two arms that meet below', held('a.#.b', '#.#.#', '#####'), [3])
    check('openings: a ring shut at its corners, one open, one too small',
          [shut(np.array([[c == '#' for c in r] for r in rows]), 2, np) for rows in
           (('.##.', '#..#', '.##.'), ('.##.', '#...', '.##.'), ('###', '#.#', '###'))], [1, 0, 0])

    # what is saved while drawing changes no pixel
    fonts = {key: build.STYLES[key](bold=True) for key in STYLES}

    def plain(key, ch, form=0):
        img = fonts[key].draw(ch, build.canvas(fonts[key], ch), form)
        return img, np.asarray(img.filter(ImageFilter.GaussianBlur(fonts[key].smooth[0]))) > 127
    drawn = {(key, ch, form): plain(key, ch, form) for key in STYLES for ch, form in (('寶', 0), ('蜓', 1))}
    check('blurred in part as when blurred whole',
          all((black(img, fonts[key].smooth[0], np) == whole).all() for (key, _, _), (img, whole) in drawn.items()), True)
    with patch.object(build, 'noise', once(build.noise)):
        check('the worn ribbon kept is the ribbon drawn',
              [plain('yinni', '寶')[0].tobytes() == drawn['yinni', '寶', 0][0].tobytes() for _ in range(2)], [True] * 2)
    # a dense form, whose pen is narrower (some of its strokes), and a mainland one (all)
    for ch, form in (('寶', 0), ('蜓', 1)):
        n = len(hanzi.flatten((hanzi.C, hanzi.ZHS)[form][ch]))
        for key in STYLES:
            picture, whole = painter(fonts[key], ch, form, once(build.noise), np), drawn[key, ch, form][1]
            alone = [picture([k]) for k in range(0, n, 1 if form else 6)]
            check(f'{ch} {key}: all its strokes are the build\'s picture, and {len(alone)} drawn alone have ink, inside it',
                  [bool((picture(range(n)) == whole).all()), all(m.any() and not (m & ~whole).any() for m in alone)], [True, True])

    def touching(key, *paths, helped=False):
        """The pairs that touch in one pen, or that close up with help, in a form of these strokes drawn in 二's place."""
        with patch.dict(hanzi.C, {'二': [('E', d) for d in paths]}):
            got = met(painter(fonts[key], '二', 0, once(build.noise), np), len(paths), np)
        return sorted(f'{i + 1}-{j + 1}' for (i, j), v in got.items() if v[1] == helped)

    # 鸟's hook, 35 lower: strokes 2 and 4 touch at the left already, and shut in an opening at the right
    birds = []
    for hook in ('M240 100 L760 100 L760 480 L680 450', 'M240 100 L760 100 L760 515 L680 485'):
        item = hanzi.flatten(hanzi.C['鸟'])
        item[1] = item[1][0], hook
        with patch.dict(hanzi.C, {'鸟': item}):
            birds.append(contacts('鸟', item, 0))
    check('鸟, its hook come down on the stroke it hangs from', sorted({(pen, pair, how) for pen, pair, _, how in compare(*birds)[0] if pair == '2-4'}),
          [('huasha', '2-4', HOW[2]), ('louhen', '2-4', HOW[2])])

    def upright(x, y=150, z=850):
        return f'M{x} {y} L{x} {z}'
    check('two uprights 40 apart', [touching(key, upright(300), upright(340)) for key in STYLES], [['1-2']] * 3)
    check('two uprights 300 apart', [touching(key, upright(300), upright(600)) for key in STYLES], [[]] * 3)
    for key in STYLES[1:]:
        gaps = [bool(touching(key, upright(300), upright(300 + d))) for d in (40, 76, 112, 148, 184)]
        check(f'{key}: from touching to clear, once', gaps == sorted(gaps, reverse=True) and gaps[0] and not gaps[-1], True)
    # found in review: marks far apart alone, which 印泥 closes up when the two are drawn together
    check('印泥, two short uprights just clear and just not',
          [touching('yinni', upright(225, 405, 480), upright(x, 405, 480)) for x in (346, 344.5)], [[], ['1-2']])
    check('漏痕, two bars just clear of each other on one upright',
          touching('louhen', upright(300, 200, 800), 'M150 450 L450 450', 'M150 534 L450 534'), ['1-2', '1-3'])
    check('漏痕, two bars whose corners meet on one upright, and closer',
          [touching('louhen', upright(300, 200, 800), 'M150 450 L450 450', f'M150 {y} L450 {y}', helped=h) for y, h in ((534, True), (520, False))],
          [['2-3'], ['1-2', '1-3', '2-3']])
    check('a bar and a bar that meet under an upright, and past it',
          [[p for p in touching('huasha', 'M150 500 L470 500', f'M{x} 500 L850 500', upright(500)) if p == '1-2'] for x in (530, 420)], [[], ['1-2']])
    # and a third that only the other two together reach, whatever holds them elsewhere
    three = lambda x: (upright(460, 443, 448), upright(460, 457, 462), upright(x, 458, 463))
    round_top = lambda y: f'M400 445 L400 200 L635 200 L635 {y}'
    check('印泥, a third stroke clear of two, held by both, and with a fourth round the top',
          [[p for p in touching('yinni', *paths, helped=True) if p in ('1-3', '2-3')] for paths in
           (three(585.7), three(575.7), (*three(584.7), round_top(460)), (*three(574.7), round_top(460)), (*three(574.7), round_top(300)))],
          [[], ['1-3', '2-3'], [], ['1-3', '2-3'], ['1-3', '2-3']])
    with patch.dict(hanzi.C, {'二': [('E', upright(300)), ('E', upright(600))]}), patch.dict(hanzi.ZHS, {'二': [('E', upright(300)), ('E', upright(340))]}):
        check('the mainland\'s form, not Taiwan\'s', [sorted(contacts('二', t['二'], f)[2]['huasha']) for f, t in enumerate((hanzi.C, hanzi.ZHS))], [[], ['1-2']])
    try:
        met(lambda strokes: np.ones((1, 1), bool), 64, np)
        said = 'measured'
    except ValueError:
        said = 'refused'
    check('a form of 64 strokes', said, 'refused')
    check('a form with no ink', met(lambda strokes: np.zeros((3, 3), bool), 2, np), {})

    # found in review: strokes of one kind in another order, the last moved to the other upright
    with patch.dict(hanzi.C):
        listed = []
        for paths in ((upright(300), upright(650), 'M200 500 L400 500'), (upright(650), upright(300), 'M550 500 L750 500')):
            hanzi.C['二'] = [('E', d) for d in paths]
            listed.append(contacts('二', hanzi.C['二'], 0))
    check('the same pairs, of strokes listed in another order', [[sorted(p) for p in listed[0][2].values()] == [sorted(p) for p in listed[1][2].values()], compare(*listed)], [True, None])

    # the same strokes in another order are followed by their paths, whatever their numbers
    a, b, c = upright(300), upright(340), upright(600)
    with patch.dict(hanzi.C):
        ordered = {}
        for label, paths in (('was', (a, c, b)), ('turned', (b, a, c)), ('closer', (b, a, upright(380)))):
            hanzi.C['二'] = [('E', d) for d in paths]
            ordered[label] = contacts('二', hanzi.C['二'], 0), [repr(s) for s in hanzi.C['二']]
    turn = hz_holes.paired(ordered['was'][1], ordered['turned'][1])
    check('three uprights in another order: where each was, and the verdict', [turn, compare(ordered['was'][0], ordered['turned'][0], turn)], [[2, 0, 1], ([], 0)])
    check('one of them moved too: no longer the same strokes', hz_holes.paired(ordered['was'][1], ordered['closer'][1]), None)

    # 呈's third bar and the 撇 under it, once drawn as a bar from the left
    bar, low, falling = ('E', 'M332 340 L668 340'), ('E', 'M212 478 L788 472'), ('P', 'M732 471 C620 499 452 514 260 518')
    check('a bar redrawn as a 撇 from the right: as listed, and the two traded',
          [reordered(shapes([bar, low]), shapes(now)) for now in ([bar, falling], [falling, bar])], [False, True])
    cross, slants = [('E', 'M100 500 L900 500'), ('E', 'M500 100 L500 900')], [('P', 'M800 100 L200 900'), ('N', 'M200 100 L800 900')]
    check('two strokes that cross in the middle, traded: 十, 乂', [reordered(shapes(x), shapes(x[::-1])) for x in (cross, slants)], [True] * 2)
    check('the same, and moved a little', [reordered(shapes(x), [[v + 9 for v in at] for at in shapes(x[::-1])]) for x in (cross, slants)], [True] * 2)

    long, short, post = ('E', 'M275 410 L725 410'), ('E', 'M316 490 L684 490'), ('E', 'M775 200 L775 700')
    check('two bars traded, and their lengths with them',
          reordered(shapes([long, short, post]), shapes([('E', 'M275 500 L725 500'), ('E', 'M316 420 L684 420'), post])), True)
    check('a dot with a relative end', shapes([('D', 'M498 830 l2 8'), ('D', 'M498 830 L500 838')])[0], [499, 834, 2, 8, 2])
    ring = [[x, y, 100, 0, 0] for x, y in ((500, 100), (780, 220), (900, 500), (780, 780), (500, 900), (220, 780), (100, 500), (220, 220))]
    check('eight strokes in a ring, each listed as the next', reordered(ring, ring[1:] + ring[:1]), True)
    check('two strokes traded and moved a little', reordered(ring[:2], [[v + 9 for v in at] for at in ring[1::-1]]), True)

    def form(*at, **pairs):
        return ['E' * len(at), [[x, y, 100, 0, 0] for x, y in at],
                {pen: {k: v if isinstance(v, list) else [v, False, 1] for k, v in pairs.get(pen, {}).items()} for pen in STYLES}]
    spots = (0, 0), (0, 200), (300, 0), (300, 200)
    was = form(*spots, huasha={'1-2': 90}, louhen={'1-2': 80, '3-4': 5})
    moved = [(x + 400, y - 150) for x, y in spots]
    for label, now, want in (
            ('the same', was, ([], 0)),
            ('one pair parts and another closes', form(*spots, huasha={'2-3': 4}, louhen={'1-2': 80, '3-4': 5}), ([('huasha', '2-3', 4, HOW[0])], 1)),
            ('a contact in one pen more', form(*spots, huasha={'1-2': 90, '3-4': 5}, louhen={'1-2': 80, '3-4': 5}), ([('huasha', '3-4', 5, HOW[0])], 0)),
            ('more ink where they touched', form(*spots, huasha={'1-2': 300}, louhen={'1-2': 80, '3-4': 5}), ([], 0)),
            ('a pair closes up with help', form(*spots, huasha={'1-2': 90, '3-4': [5, True, 1]}, louhen={'1-2': 80, '3-4': 5}), ([('huasha', '3-4', 5, HOW[1])], 0)),
            ('a pair needs help where it touched', form(*spots, huasha={'1-2': [9, True, 1]}, louhen={'1-2': 80, '3-4': 5}), ([], 0)),
            ('a pair shuts in another opening', form(*spots, huasha={'1-2': [90, False, 2]}, louhen={'1-2': 80, '3-4': 5}), ([('huasha', '1-2', 90, HOW[2])], 0)),
            ('a pair shuts in one less', form(*spots, huasha={'1-2': [90, False, 0]}, louhen={'1-2': 80, '3-4': 5}), ([], 0)),
            ('all moved together', form(*moved, huasha={'1-2': 90}, louhen={'1-2': 80, '3-4': 5}), ([], 0)),
            ('a stroke more', form(*spots, (600, 0)), None),
            ('two strokes of a kind that traded places', form(spots[1], spots[0], *spots[2:], huasha={'1-2': 90}, louhen={'1-2': 80, '3-4': 5}), None),
            ('two parts that traded places', form(*spots[2:], *spots[:2], huasha={'1-2': 90}, louhen={'1-2': 80, '3-4': 5}), None)):
        check(f'verdict, {label}', compare(was, now), want)
    turned = form(spots[1], spots[0], *spots[2:], huasha={'1-2': 90, '1-3': 7}, louhen={'1-2': 80, '3-4': 5})
    check('verdict, two strokes traded, followed by path: a new contact told by its number now', compare(was, turned, [1, 0, 2, 3]), ([('huasha', '1-3', 7, HOW[0])], 0))
    check('verdict, the same pair under another number is no new contact',
          compare(form(*spots, huasha={'2-3': 7}), form(spots[1], spots[0], *spots[2:], huasha={'1-3': 7}), [1, 0, 2, 3]), ([], 0))
    check('verdict, a pair that closed up with help touches', compare(form(*spots, huasha={'1-2': [9, True, 1]}), form(*spots, huasha={'1-2': 9})),
          ([('huasha', '1-2', 9, HOW[0])], 0))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ref', nargs='?')
    ap.add_argument('--where', help='print the strokes that touch in these forms, in this tree')
    ap.add_argument('--chars', default='', help='measure these forms too, changed or not')
    ap.add_argument('--looked', default='', help='forms judged by eye, 短 or 短(S): listed, not failed')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--measure', help=argparse.SUPPRESS)
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()
    if a.jobs < 1:
        ap.error('--jobs takes 1 or more')
    if a.measure:
        print(json.dumps(measure(json.loads(a.measure)), ensure_ascii=False))
        return
    if a.selftest:
        sys.exit(1 if selftest() else 0)
    if a.where:
        have = hz_holes.forms(ROOT)
        unknown = [c for c in a.where if c not in have['C'] and c not in have['S']]
        if unknown:
            ap.error(f'--where names forms this tree doesn\'t draw: {"".join(unknown)}')
        for k, (kinds, _, pens) in measured(ROOT, [(f, ch) for ch in a.where for f in 'CS'], a.jobs, have).items():
            for pen, pairs in pens.items():
                print(f'{k} {pen}:', '; '.join(f'{told(kinds, p)}: {size}{" with help" if helped else ""}' for p, (size, helped, _) in pairs.items()) or 'none')
        return
    if not a.ref:
        ap.error('give REF, --where or --selftest')
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / 'base'
        try:
            subprocess.run(['git', 'worktree', 'add', '-q', '--detach', str(base), a.ref], cwd=ROOT, check=True)
            was, now = hz_holes.forms(base), hz_holes.forms(ROOT)
            keys, new, unknown = hz_holes.changed(was, now, a.chars)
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
    code = hz_holes.drawing_changed(a.ref)
    named = [ch for _, ch in keys if ch in a.chars]   # forms --chars names that REF draws too
    waived = set(re.findall(r'\S\(S\)|\S', a.looked))
    bad, other, looked, parted = [], [], [], 0
    for f, ch in keys:
        k = f + ch
        before = was['strokes']['C' + ch if (f, ch) in split else k]
        shown, got = ch + ('(S)' if f == 'S' else ''), compare(old[k], now_[k], hz_holes.paired(before, now['strokes'][k]))
        if got is None:
            (looked if shown in waived else other).append(shown)
            continue
        parted += got[1]
        if got[0]:
            (looked if shown in waived else bad).append(shown)
        for pen, pair, size, how in got[0]:
            print(f'  {shown} {pen} bold: strokes {told(now_[f + ch][0], pair)} {how} now, {size} pixels')
    print(f'measured {len(keys)} forms changed since {a.ref} in the three bold pens; {parted} pairs of strokes parted')
    if code and not named:
        print(f'FAIL the drawing code changed since {a.ref} ({", ".join(code)}), which changes forms without '
              'changing their strokes: name forms it touches, drawn in REF too, with --chars')
    if new:
        print(f'  new since {a.ref}, nothing to compare ({len(new)}): {"".join(new)}')
    if other:
        print(f'FAIL strokes added, taken out or perhaps in another order ({len(other)}): {"".join(other)}: look at their '
              'hz_diff sheets, then name them in --looked')
    if looked:
        print(f'  judged by eye (--looked): {"".join(looked)}')
    if bad:
        print(f'{len(bad)} forms with strokes that touch and did not: {"".join(bad)}: look at their hz_diff sheets, then part '
              'them or name them in --looked')
    elif other or (code and not named):
        print('not every form could be compared: see FAIL above')
    else:
        print('no strokes touch that did not' + (', but for the forms judged by eye' if looked else ''))
    sys.exit(1 if bad or other or (code and not named) else 0)


if __name__ == '__main__':
    main()
