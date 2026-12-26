#!/usr/bin/env python3
"""How many strokes of each kind a form has, against the standard's count.

    tools/hz_kinds.py                     how many forms, and what their kinds are read as
    tools/hz_kinds.py --show 遇遇(S)       the kinds, stroke by stroke
    tools/hz_kinds.py --digits FILE       compare; exit 1 when a form's counts differ
    tools/hz_kinds.py --digits FILE --form C   the default forms, where there is no mainland form of their own
    tools/hz_kinds.py --selftest

hz_diff.py and the stroke counts pass a character whose total is right and
whose part is wrong: 禺 drew its last three strokes as 豎, 撇折 and 點 where
the standard has 豎, 提 and 點, nine either way. This counts each kind apart:
1 橫 and 提, 2 豎 and 豎鉤, 3 撇, 4 點 and 捺, 5 折, as the stroke-order
standards number them.

FILE holds a line a character, the character and its digits (遇 251125214454).
It is yours to bring: the standards' digit lists are not in this repository
and must not be added. A list for the mainland (GB13000.1) is compared with
the mainland forms (the default form where a character has no other); one for
Taiwan with --form C. Order is not compared, only how many of each.

A kind is read from the drawing: a 提 is a stroke that rises to the right,
a 撇 one that falls to the left. What the drawing can't say (a bent hook, 豎彎
in 豸 and 犭, is 5 in the lists; 亅 is 2) is told by how far it bends.
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import _repo                                                             # noqa: E402

NUMBER = re.compile(r'-?\d+(?:\.\d+)?')
LEAN = 0.35         # a straight stroke further from upright than this, falling left, is a 撇
ROOF = 0.45         # a 冖 is this much lower than it is wide, or lower still
BENT = 0.12         # a hook's shaft that swings out by this much of its length is a 折, as in 豸


def ends(d):
    """The points a path passes through: its start, and the end of each line and curve."""
    out = []
    for cmd, args in re.findall(r'([MLC])([^MLC]*)', d):
        n = [float(v) for v in NUMBER.findall(args)]
        step = 6 if cmd == 'C' else 2
        out += [(n[i + step - 2], n[i + step - 1]) for i in range(0, len(n), step)]
    return out


def every(d):
    n = [float(v) for v in NUMBER.findall(d)]
    return list(zip(n[::2], n[1::2]))


def kind(pen, d):
    """1 to 5, of one stroke: its pen and its path."""
    p = ends(d)
    (x0, y0), (x1, y1) = p[0], p[-1]
    if pen in 'DN':
        return 4
    if pen == 'P':
        left = min(range(len(p)), key=lambda i: p[i][0])
        if 0 < left < len(p) - 1 and p[-1][0] > p[left][0] + 60:
            return 5            # 撇折, as in 厶 and 幺
        return 1 if x1 > x0 and y1 < y0 else 3
    if pen == 'G':
        # 亅: straight down, then the hook. Anything that turns or swings out first is a 折.
        q = every(d)
        turn = max(range(len(p)), key=lambda i: p[i][1])
        foot = p[turn][1]
        shaft = [v for v in q if v[1] <= foot]
        wide = max(x for x, _ in shaft) - x0
        return 2 if len(p) > 1 and foot - y0 > 0 and wide < BENT * (foot - y0) and x1 < x0 + 1 else 5
    fall = all(b[1] > a[1] and b[0] <= a[0] + 1 for a, b in zip(p, p[1:]))
    if 'C' in d and fall and x1 < x0 - 20:
        return 3                # 豎撇, as in 方, 后 and 虍
    if len(p) > 2:
        return 5
    dx, dy = x1 - x0, y1 - y0
    if abs(dx) >= abs(dy):
        return 1
    return 3 if dx < -LEAN * abs(dy) else 2


def kinds(item, flatten):
    st = flatten(item)
    out = [kind(k, d) for k, d in st]
    for i, (pen, d) in enumerate(st[:-1]):
        # 冖 and 宀 start with a 點, drawn as a short 豎 under the roof's left end; 冂's
        # is long, and a flat 口 is shut below
        p, q = ends(d), ends(st[i + 1][1])
        roof = q[1][0] - q[0][0]
        shut = any(k == 1 and ends(e)[0][0] < p[-1][0] + 0.1 * roof and ends(e)[-1][0] > q[1][0] - 0.12 * roof
                   and abs(ends(e)[0][1] - p[-1][1]) < 0.12 * roof
                   for k, (_, e) in zip(out[i + 2:i + 7], st[i + 2:i + 7]))
        if (not shut and out[i] in (2, 3) and out[i + 1] == 5 and roof > 0 and abs(p[0][0] - q[0][0]) < 0.1 * roof
                and abs(p[0][1] - q[0][1]) < 0.1 * roof and p[-1][1] - p[0][1] < ROOF * roof and q[-1][1] - q[0][1] < ROOF * roof
                and len(q) < 5):
            out[i] = 4
    return ''.join(map(str, out))


def read(path):
    out = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        m = re.match(r'\s*(\S)\s+([1-5]+)\s*$', line)
        if m:
            out[m[1]] = m[2]
    return out


def said(have, want):
    names = {'1': '橫提', '2': '豎', '3': '撇', '4': '點捺', '5': '折'}
    a, b = Counter(have), Counter(want)
    return ', '.join(f'{names[k]} {a[k]} for {b[k]}' for k in '12345' if a[k] != b[k])


def selftest():
    cases = [
        ('橫', ('E', 'M100 200 L900 190'), 1), ('提, rising', ('P', 'M250 790 L640 732'), 1),
        ('豎', ('E', 'M500 40 L500 960'), 2), ('豎鉤', ('G', 'M500 40 L500 900 L400 860'), 2),
        ('撇', ('P', 'M500 40 C460 400 300 700 90 950'), 3), ('點', ('D', 'M300 40 C330 80 350 120 360 160'), 4),
        ('捺', ('N', 'M500 400 C600 600 760 800 930 930'), 4), ('橫折', ('E', 'M200 40 L800 40 L800 330'), 5),
        ('撇折 of 厶', ('P', 'M500 60 C420 300 320 500 200 700 L780 640'), 5),
        ('橫折鉤', ('G', 'M100 440 L900 440 L900 900 L800 860'), 5),
        ('豎彎鉤', ('G', 'M560 60 L560 820 C560 910 600 930 720 930 L880 925 L920 830'), 5),
        ('彎鉤 of 豸', ('G', 'M470 400 C600 490 660 640 630 800 C612 905 540 945 420 890'), 5)]
    bad = 0
    for name, stroke, want in cases:
        got = kind(*stroke)
        bad += got != want
        print(f'  {name}: {got}' + ('' if got == want else f', not {want}: FAIL'))
    got = said('251125254', '251125214')        # 禺 with a 撇折 for its 提
    print(f'  nine strokes either way: {got}')
    return int(bool(bad) or got != '橫提 2 for 3, 折 3 for 2')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--digits', help='a file of characters and their stroke digits, kept outside the repository')
    ap.add_argument('--form', choices='SC', default='S', help='S: the mainland forms (default); C: the default forms')
    ap.add_argument('--chars', default='', help='only these')
    ap.add_argument('--show', default='', help='print the kinds of these, 遇 or 遇(S)')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    h = _repo.load()
    from hanzi import flatten
    if a.show:
        for t in re.findall(r'\S\(S\)|\S', a.show):
            item = (h.ZHS if t.endswith('(S)') else h.C).get(t[0])
            print(t, kinds(item, flatten) if item is not None else 'not drawn')
        return
    if not a.digits:
        n = Counter(''.join(kinds(v, flatten) for v in h.C.values()))
        print(f'{len(h.C)} forms, {sum(n.values())} strokes:', ', '.join(f'{k} {n[k]}' for k in '12345'))
        return
    want, bad, n = read(a.digits), 0, 0
    for ch, digits in want.items():
        if ch not in h.C or a.chars and ch not in a.chars:
            continue
        n += 1
        have = kinds(h.ZHS.get(ch, h.C[ch]) if a.form == 'S' else h.C[ch], flatten)
        if Counter(have) != Counter(digits):
            bad += 1
            print(f'  {ch}: {said(have, digits)}')
    print(f'{n} characters compared, {bad} with other counts')
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
