#!/usr/bin/env python3
"""The check on blots: a place in a bold pen where the ink is thicker than a stroke, grown since REF.

    tools/hz_blots.py REF                  every form changed since REF; exit 1 if a blot grew
    tools/hz_blots.py REF --chars 青日     these forms too, changed or not (after a change to the pens)
    tools/hz_blots.py REF --looked 林      forms judged by eye on hz_diff's sheets: listed, not failed
    tools/hz_blots.py --rows 2800          the largest in the first 2,800 rows of hanzi_order.tsv, in this tree
    tools/hz_blots.py --where 青           the blots of these forms, in this tree
    tools/hz_blots.py --selftest           seeded blots, and plain strokes; each must be told

hz_touch says that two strokes meet and hz_holes that an opening closed; neither
says how black the place is. 青's third 橫 lies on 月's top bar, one bar twice as
thick, and passed both, since the two had always touched.

Each form is drawn whole in each bold pen, blurred and cut as the build does,
and made a quarter the size. Layers are taken off the ink all round, a square
and a cross in turn, and what is left once more than DEEP times the half width
of a plain stroke is gone is the blot: its size is counted in spots (a pixel of
the small picture). The half width is that of 十 川 干 in the same pen. Spots that
touch are one patch.

Where 木 and 禾 gather their 撇 and 捺 at the 豎 (林 程 税) the ink is as thick and
is right, so a size alone fails nothing: only growth does. Over 1,000 spots can
be seen at text size, and under SEEN it is mostly a join as it should be, so a
form fails when, in some pen, a patch is SEEN or more now and more than NOISE
larger than the one at REF with its middle near the same place (NEAR of the
form's size). Each old patch answers for one new one: as many as can be are
matched, the way with the least distance in all. So a patch where there was none
fails though another went away: 竊's, where 卜 met the box, came as larger ones
left. All the form's patches
together are a second figure, printed where a form is named; a total that grew
with no such patch is listed, not failed.
A form new since REF is listed; a mainland form that REF did not draw apart is compared
with the default form there, which stood for both.
"""
import argparse
import functools
import json
import math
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
DEEP = 1.45      # times a plain stroke's half width: ink that lies deeper is a blot
SEEN = 300       # spots: a smaller blot is mostly a join as it should be
NOISE = 20       # spots: 印泥's worn edges change this much with any move
NEAR = 0.08      # of the form's width and height: patches whose middles are nearer are the same one
SLACK = 0.15     # per cent of it: middles are kept to one decimal, so a distance can be this much off at the limit


def depth(ink):
    """How many layers lie over each spot of ink: a square and a cross in turn, which makes an octagon."""
    import numpy as np
    d = np.zeros(ink.shape, np.int16)
    a, n = np.pad(ink, 1), 0
    while a.any():
        d += a[1:-1, 1:-1]
        n += 1
        b = a.copy()
        b[1:] &= a[:-1]
        b[:-1] &= a[1:]
        b[:, 1:] &= a[:, :-1]
        b[:, :-1] &= a[:, 1:]
        if n % 2:
            b[1:, 1:] &= a[:-1, :-1]
            b[:-1, :-1] &= a[1:, 1:]
            b[1:, :-1] &= a[:-1, 1:]
            b[:-1, 1:] &= a[1:, :-1]
        a = b
    return d


def small(st, ch, form=0):
    """The form as the build cuts it, a quarter the size, as a mask of its ink."""
    import numpy as np
    from PIL import Image, ImageFilter
    import build
    im = st.draw(ch, build.canvas(st, ch), form)
    im = im.filter(ImageFilter.GaussianBlur(st.smooth[0])).point(lambda v: 0 if v > 127 else 255).convert('L')
    ink = np.asarray(im.resize((im.width // 4, im.height // 4), Image.BOX)) < 128
    rows, cols = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0))
    return ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1] if len(rows) else ink[:1, :1]


def half(st):
    """Half the width of a plain stroke, in layers."""
    import numpy as np
    return float(np.mean([np.percentile(d[d > 0], 97) for d in (depth(small(st, c)) for c in '十川干')]))


def blot(st, ch, form, h):
    """[spots, % across, % down] of each patch of ink deeper than DEEP times `h`, the half width of a plain stroke,
    the largest first."""
    return patches(depth(small(st, ch, form)) > DEEP * h)


def patches(deep):
    import numpy as np
    high, wide = deep.shape
    left, out = deep.copy(), []
    while left.any():
        at = np.unravel_index(int(left.argmax()), left.shape)
        one = np.zeros_like(left)
        one[at] = True
        while True:                 # grown by a spot all round, inside the ink, until nothing is added
            y, x = np.nonzero(one)
            t, b, l, r = max(y.min() - 1, 0), y.max() + 2, max(x.min() - 1, 0), x.max() + 2
            a = np.pad(one[t:b, l:r], 1)
            a = a[:-2] | a[1:-1] | a[2:]
            a = (a[:, :-2] | a[:, 1:-1] | a[:, 2:]) & left[t:b, l:r]
            if a.sum() == len(y):
                break
            one[t:b, l:r] = a
        out.append([len(y), round(100 * float(x.mean()) / wide, 1), round(100 * float(y.mean()) / high, 1)])
        left &= ~one
    return sorted(out, reverse=True)


def total(spots):
    return sum(n for n, _, _ in spots)


def measure(keys):
    """{'C青': [blot() per pen]} for (form, char) keys, in the tree at the cwd."""
    sys.path[:0] = [os.getcwd()]
    import build
    import hanzi_strokes as H
    fonts = [build.STYLES[key](bold=True) for key in STYLES]
    plain = [half(st) for st in fonts]
    return {f + ch: [blot(st, ch, int(f == 'S'), h) for st, h in zip(fonts, plain)]
            for f, ch in keys if ch in (H.C, H.ZHS)[f == 'S']}


def measured(tree, keys, jobs, drawn):
    """measure() run in `tree`, the keys spread over processes; what was measured before is not measured again."""
    memo = _memo.Memo('blots', [__file__], tree, ROOT)
    plain = [drawn['parts'].get('C' + c) for c in '十川干']     # what a stroke's width is told by
    known, left = {}, []
    for f, ch in keys:
        got = memo.get(f + ch, drawn['parts'].get(f + ch), plain)
        if got is None:
            left.append((f, ch))
        else:
            known[f + ch] = got
    # batches of about forty, each kept as it is done: a run that is stopped goes on from there
    n = max(min(len(left), jobs), len(left) // 40)
    if n:
        with ProcessPoolExecutor(jobs) as ex:
            for part in ex.map(_run, [(str(tree), left[i::n]) for i in range(n)]):
                known.update(part)
                for k, v in part.items():
                    memo.put(v, k, drawn['parts'].get(k), plain)
    return {f + ch: known[f + ch] for f, ch in keys if f + ch in known}


def _run(job):
    tree, keys = job
    r = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--measure', '-'], input=json.dumps(keys),
                       cwd=tree, check=True, stdout=subprocess.PIPE, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    return json.loads(r.stdout)


def groups(near):
    """near[j] is the old patches near new patch j: the new ones that hang together through them, each with its old ones."""
    out = []
    for j, old in enumerate(near):
        new, old = [j], set(old)
        for g in [g for g in out if g[1] & old]:
            out.remove(g)
            new, old = g[0] + new, g[1] | old
        out.append((sorted(new), old))
    return out


def grew(was, now):
    """[(pen, before, after, % across, % down)] for each patch larger now than the one that stood near its place, by
    more than the pen's own noise. An old patch answers for one patch only, a near one: a new one beside it is new.
    Of the ways to match the most, the one with the least distance in all, and at the same distance the one whose
    patches are nearest in size. Both are whole numbers (thousandths of a per cent, spots), so no rounding decides."""
    out = []
    for pen, a, b in zip(STYLES, was, now):
        far = lambda i, j: round(1000 * math.hypot(a[i][1] - b[j][1], a[i][2] - b[j][2]))
        near = [[i for i in range(len(a)) if far(i, j) <= round(1000 * (100 * NEAR + SLACK))] for j in range(len(b))]
        stood = {}
        for new, old in groups(near):       # patches with none near them in common can't change each other's match
            @functools.cache
            def match(k, used):     # (patches from new[k] on left without an old one, distance, difference in size, {j: i}): the least
                if k == len(new):
                    return 0, 0, 0, ()
                n, d, s, m = match(k + 1, used)
                out = [(n + 1, d, s, m)]
                for i in near[new[k]]:
                    if i not in used:
                        n, d, s, m = match(k + 1, used | {i})
                        out.append((n, d + far(i, new[k]), s + abs(a[i][0] - b[new[k]][0]), ((new[k], i), *m)))
                return min(out)
            stood.update({j: a[i][0] for j, i in match(0, frozenset())[3]})
        for j, (n, x, y) in enumerate(b):
            before = stood.get(j, 0)
            if n > before + NOISE:
                out.append((pen, before, n, x, y))
    return out


def more(was, now):
    """[(pen, before, after)] where all the patches together are larger."""
    return [(pen, total(a), total(b)) for pen, a, b in zip(STYLES, was, now) if total(b) > total(a) + NOISE]


def shown(k):
    return k[1:] + ('(S)' if k[0] == 'S' else '')


def selftest():
    sys.path[:0] = [str(ROOT)]
    from unittest.mock import patch
    import numpy as np
    import build
    import hanzi
    bad = 0

    def check(label, got, want):
        nonlocal bad
        print(f'  {label}: {got}' + ('' if got == want else '  <- WRONG'))
        bad += got != want
    check('layers of a bar 5 thick, and of one 9 thick', [int(depth(np.ones((n, 60), bool)).max()) for n in (5, 9)], [3, 5])
    check('layers of a ring one thick', int(depth(np.array([[c == '#' for c in r] for r in ('###', '#.#', '###')])).max()), 1)
    fonts = [build.STYLES[key](bold=True) for key in STYLES]
    plain = [half(st) for st in fonts]

    def spots(*paths):
        with patch.dict(hanzi.C, {'二': [('E', d) for d in paths]}):
            return [blot(st, '二', 0, h) for st, h in zip(fonts, plain)]
    two = hanzi.C['二']
    bar = lambda y: f'M150 {y} L850 {y}'
    upright = lambda x: f'M{x} 150 L{x} 850'
    told = lambda v: ['blot' if total(n) >= SEEN else 'none' for n in v]
    check('one bar', told(spots(bar(500))), ['none'] * 3)
    check('two bars well apart', told(spots(bar(300), bar(700))), ['none'] * 3)
    # as far apart as makes one of them, twice as thick, in each pen: 畫沙's strokes are the thinnest
    twice = [blot(st, '二', 0, h) for st, h, gap in zip(fonts, plain, (75, 50, 80))
             for _ in [hanzi.C.__setitem__('二', [('E', upright(480)), ('E', upright(480 + gap))])]]
    hanzi.C['二'] = two
    check('two uprights side by side in one', told(twice), ['blot'] * 3)
    check('畫沙, a bar on another', told(spots(bar(480), bar(550)))[1], 'blot')
    check('a bar across an upright', told(spots(bar(500), upright(500))), ['none'] * 3)
    with patch.dict(hanzi.C, {'二': hanzi.C['十']}), patch.dict(hanzi.ZHS, {'二': [('E', bar(480)), ('E', bar(550))]}):
        check('畫沙, the mainland\'s form, not Taiwan\'s', told(blot(fonts[1], '二', f, plain[1]) for f in (0, 1)), ['none', 'blot'])
    for label, was, now, want in (
            ('the same', [[], [[400, 50, 50]], []], [[], [[400, 52, 47]], []], []),
            ('grown in one pen', [[], [[400, 50, 50]], []], [[], [[900, 50, 50]], []], [('huasha', 400, 900, 50, 50)]),
            ('a little, as the worn edges do', [[[500, 50, 50]], [], []], [[[515, 50, 50]], [], []], []),
            ('smaller in one, larger in another', [[], [[900, 50, 50]], []], [[], [[300, 50, 50]], [[400, 20, 20]]], [('louhen', 0, 400, 20, 20)]),
            ('one blot swapped for another, and less in all, as in 竊', [[], [[541, 60, 30], [375, 30, 70]], []], [[], [[375, 81, 43]], []],
             [('huasha', 0, 375, 81, 43)]),
            ('a new blot beside one that is still there', [[], [[400, 50, 50]], []], [[], [[400, 50, 50], [380, 55, 54]], []],
             [('huasha', 0, 380, 55, 54)]),
            ('two that moved the same way', [[], [[400, 50, 50], [400, 58, 50]], []], [[], [[400, 46, 50], [400, 53, 50]], []], []),
            ('one that grew where it stood, beside one that shrank', [[], [[600, 50, 50], [100, 58, 50]], []],
             [[], [[420, 58, 50], [100, 55, 50]], []], [('huasha', 100, 420, 58, 50)]),
            ('two at the same distance: the one nearest in size', [[], [[550, 18.3, 50], [290, 7.7, 50], [210, 90, 90]], []],
             [[], [[500, 13.0, 50], [220, 83, 90]], []], []),
            ('the same, the other way round', [[], [[290, 18.3, 50], [550, 7.7, 50]], []], [[], [[500, 13.0, 50]], []], []),
            ('one that moved as far as may be', [[], [[500, 24.2, 50]], []], [[], [[500, 32.2, 50]], []], []),
            ('one that moved a little further', [[], [[500, 24.2, 50]], []], [[], [[500, 32.5, 50]], []], [('huasha', 0, 500, 32.5, 50)])):
        check(f'verdict, {label}', grew(was, now), want)
    many = [[400, 5 + 20 * x, 5 + 20 * y] for x in range(5) for y in range(5)]
    check('verdict, 25 far from each other', grew([[], many, []], [[], [[410, x + 1, y] for _, x, y in many], []]), [])
    check('groups', groups([[0], [1], [1, 2], []]), [([0], {0}), ([1, 2], {1, 2}), ([3], set())])
    # as 襻: more in all, the largest patch smaller
    was, now = [[], [[211, 30, 20], [36, 70, 20]], []], [[], [[194, 30, 20], [90, 70, 20], [69, 50, 60]], []]
    check('verdict, several small ones that add up', ([g for g in grew(was, now) if g[2] >= SEEN], more(was, now)), ([], [('huasha', 247, 353)]))
    check('patches, two bars and a spot at a corner of one', patches(np.array([[c == '#' for c in r] for r in ('##....', '##....', '..#...', '......', '....##')])),
          [[5, 13.3, 16.0], [2, 75.0, 80.0]])
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ref', nargs='?')
    ap.add_argument('--rows', type=int, help='list the largest in the first ROWS rows, in this tree')
    ap.add_argument('--top', type=int, default=150, help='how many --rows lists')
    ap.add_argument('--where', help='print the blots of these forms, in this tree')
    ap.add_argument('--chars', default='', help='measure these forms too, changed or not')
    ap.add_argument('--looked', default='', help='forms judged by eye, 林 or 林(S): listed, not failed')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--measure', help=argparse.SUPPRESS)
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()
    if a.jobs < 1:
        ap.error('--jobs takes 1 or more')
    if a.measure:
        print(json.dumps(measure(json.loads(sys.stdin.read())), ensure_ascii=False))
        return
    if a.selftest:
        sys.exit(1 if selftest() else 0)
    most = lambda v: max((s[0] for pen in v for s in pen), default=0)        # the largest patch in any pen
    line = lambda k, v: f'{shown(k)} ' + '  '.join(f'{pen} {total(s)}' + (f' ({", ".join(f"{n} at {x:.0f},{y:.0f}" for n, x, y in s if n >= NOISE)})'
                                                   if a.where and s else '') for pen, s in zip(STYLES, v))
    if a.where or a.rows:
        have = hz_holes.forms(ROOT)
        if a.where:
            chars = a.where
        else:
            import _repo
            chars = _repo.chars_of(1, a.rows)
        unknown = [c for c in chars if c not in have['C'] and c not in have['S']]
        if a.where and unknown:
            ap.error(f'--where names forms this tree doesn\'t draw: {"".join(unknown)}')
        keys = [(f, ch) for ch in chars for f in 'CS' if ch in have[f] and (f == 'C' or have['S'][ch] != have['C'].get(ch))]
        got = list(measured(ROOT, keys, a.jobs, have).items())
        if a.rows:
            got = sorted(got, key=lambda kv: -max(map(total, kv[1])))
            print(f'{len(got)} forms in the first {a.rows} rows: {sum(max(map(total, v)) >= 1000 for _, v in got)} with blots of 1000 spots or more in all, '
                  f'{sum(max(map(total, v)) >= SEEN for _, v in got)} of {SEEN} or more; the largest {min(a.top, len(got))}:')
            got = got[:a.top]
        for k, v in got:
            print(' ', line(k, v))
        return
    if not a.ref:
        ap.error('give REF, --rows, --where or --selftest')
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
    bad, looked, little, less = [], [], [], 0
    for k in (f + ch for f, ch in keys):
        less += most(now_[k]) < most(old[k]) - NOISE
        up, sums = grew(old[k], now_[k]), more(old[k], now_[k])
        seen = [g for g in up if g[2] >= SEEN]
        if seen:
            (looked if shown(k) in waived else bad).append(shown(k))
            print(f'  {shown(k)}: ' + '; '.join(f'{pen} bold, {x:.0f}% across and {y:.0f}% down: {m} -> {n}, in all '
                                                f'{total(old[k][STYLES.index(pen)])} -> {total(now_[k][STYLES.index(pen)])}' for pen, m, n, x, y in seen))
        elif sums:
            little.append(shown(k))
    print(f'measured {len(keys)} forms changed since {a.ref} in the three bold pens; the largest patch is smaller in {less}')
    if code and not named:
        print(f'FAIL the drawing code changed since {a.ref} ({", ".join(code)}), which changes forms without '
              'changing their strokes: name forms it touches, drawn in REF too, with --chars')
    if new:
        print(f'  new since {a.ref}, nothing to compare ({len(new)}): {"".join(new)}')
    if little:
        print(f'  more in all, and no patch of {SEEN} spots grew ({len(little)}): {"".join(little)}')
    if looked:
        print(f'  judged by eye (--looked): {"".join(looked)}')
    if bad:
        print(f'{len(bad)} forms with a blot that grew: {"".join(bad)}: look at their hz_diff sheets, then open them or name '
              'them in --looked')
    elif not (code and not named):
        print('no blot grew' + (', but for the forms judged by eye' if looked else ''))
    sys.exit(1 if bad or (code and not named) else 0)


if __name__ == '__main__':
    main()
