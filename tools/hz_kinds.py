#!/usr/bin/env python3
"""How many strokes of each kind a form has, against the standard's count.

    tools/hz_kinds.py                     how many forms, and what their kinds are read as
    tools/hz_kinds.py --show '遇遇(S)'     the kinds, stroke by stroke
    tools/hz_kinds.py --digits FILE       compare; exit 1 when a form's counts differ
    tools/hz_kinds.py --digits FILE --form C   the default forms, where there is no mainland form of their own
    tools/hz_kinds.py --against REF       the forms this file and REF's read differently: after any change to a rule
    tools/hz_kinds.py --selftest

hz_diff.py and the stroke counts pass a character whose total is right and
whose part is wrong: 禺 drew its last three strokes as 豎, 撇折 and 點 where
the standard has 豎, 提 and 點, nine either way. This counts each kind apart:
1 橫 and 提, 2 豎 and 豎鉤, 3 撇, 4 點 and 捺, 5 折, as the stroke-order
standards number them.

FILE holds a line a character, the character and its digits, as in 甲 123.
A line of any other shape, two different lists for one character, and a list that
matches no character drawn here are errors, and so is a file that is not UTF-8.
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
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import _repo                                                             # noqa: E402

NUMBER = re.compile(r'-?\d+(?:\.\d+)?')
LEAN = 0.35         # a straight stroke further from upright than this, falling left, is a 撇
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
    if pen == 'N' and len(p) > 2 and y1 < p[-2][1] - 0.1 * (max(x for x, _ in p) - min(x for x, _ in p)):
        return 5                # 臥鉤, as in a 心 inside 门: a 捺 does not turn up at its end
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


def crown(st, out, i):
    """Whether strokes i and i + 1, a short left one and a roof with a drop, start 冖, 宀 or
    the 雨 over a part, whose left one is a 點, and not 冂, whose left one is a 豎.

    All of it is measured by the left stroke's own length, so squashing a part into a box
    changes nothing: a 點 is a small share of the part under the roof, a 豎 a large one."""
    p, q = ends(st[i][1]), ends(st[i + 1][1])
    wide, deep, top, foot = max(x for x, _ in q) - q[0][0], p[-1][1] - p[0][1], q[0][1], p[-1][1]
    if (out[i] not in (2, 3) or out[i + 1] != 5 or len(q) > 4 or wide <= 0 or deep <= 0
            or abs(p[0][0] - q[0][0]) >= 0.1 * wide or abs(p[0][1] - q[0][1]) >= 0.15 * max(wide, deep)
            or max(y for _, y in q) - top >= 1.6 * deep):
        return False
    left, right = q[0][0], q[0][0] + wide
    under = [(k, every(d)) for k, (_, d) in zip(out[i + 2:], st[i + 2:])]
    under = [(k, v) for k, v in under if left - 0.15 * wide <= sum(x for x, _ in v) / len(v) <= right + 0.15 * wide]
    if not under:
        return False
    low = [(max(y for _, y in v) - top) / deep for _, v in under]        # how far down each reaches, in left strokes
    high = [(min(y for _, y in v) - top) / deep for _, v in under]       # and where it starts
    if [k for k, _ in under[:5]] == [2, 4, 4, 4, 4] and i and out[i - 1] == 1:
        return len(under) > 5 and high[5] > max(high[1:5])               # 雨: a part comes under it
    if any(k == 1 and v[0][0] < left + 0.06 * wide and abs(v[0][1] - foot) < 0.08 * deep for k, v in under[:12]):
        return False                                                     # shut below, as 口, 日, 黽 and 罒, whatever stands above it
    dot = ends(st[i - 1][1])[-1] if i and st[i - 1][0] == 'D' else None
    if dot and left + 0.25 * wide < dot[0] < right - 0.25 * wide and dot[1] < top + 0.1 * wide:
        return max(low) > 3.5 or high[0] > 1.2                           # 宀
    if i > 1 and out[i - 2:i] == [3, 5] and left < ends(st[i - 1][1])[0][0] < right:
        return False                                                     # ⺈ over 冂, as in 奐 and 敻
    through = [every(d) for k, (_, d) in zip(out[max(0, i - 3):i], st[max(0, i - 3):i]) if k == 2]
    if (any(left < v[0][0] < right and v[0][1] < top and v[-1][1] > foot for v in through)
            or under[0][0] == 2 and high[0] < -0.25 and low[0] > 1):
        return False                                                     # a 豎 through it, as in 朿 and 巾
    if any(k in (3, 4) and v < 1 for (k, _), v in zip(under[:3], low)):
        return False                                                     # a stroke wholly inside, as in 敝
    return max(low) > 4.2 or high[0] > 0.85 and max(low) > 3.4           # 冖


def kinds(item, flatten):
    st = flatten(item)
    out = [kind(k, d) for k, d in st]
    for i in range(len(st) - 2):
        if crown(st, out, i):
            out[i] = 4
    return ''.join(map(str, out))


def read(path):
    """The characters and their digits; a line it can't read, or two lists for one, stops it."""
    out, wrong = {}, []
    try:
        text = Path(path).read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as e:
        sys.exit(f'FAIL {path}: not UTF-8 (byte {e.start}); save it as UTF-8')
    except OSError as e:
        sys.exit(f'FAIL {path}: {e.strerror}')
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        m = re.fullmatch(r'\s*(\S)\s+([1-5]+)\s*', line)
        if not m:
            wrong.append(f'line {n}: not a character and its digits')
        elif out.setdefault(m[1], m[2]) != m[2]:
            wrong.append(f'line {n}: a second, different list for {m[1]}')
    if wrong:
        sys.exit(f'FAIL {path}: ' + '; '.join(wrong[:20]))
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
        ('捺', ('N', 'M500 400 C600 600 760 800 930 930'), 4),
        # in several runs, its foot a little higher than the lowest point: still no 臥鉤
        ('捺 with a lifted foot', ('N', 'M200 300 C330 420 450 560 560 700 C640 800 740 862 830 880 L930 872'), 4),
        ('橫折', ('E', 'M200 40 L800 40 L800 330'), 5),
        ('撇折 of 厶', ('P', 'M500 60 C420 300 320 500 200 700 L780 640'), 5),
        ('橫折鉤', ('G', 'M100 440 L900 440 L900 900 L800 860'), 5),
        ('豎彎鉤', ('G', 'M560 60 L560 820 C560 910 600 930 720 930 L880 925 L920 830'), 5),
        ('彎鉤 of 豸', ('G', 'M470 400 C600 490 660 640 630 800 C612 905 540 945 420 890'), 5)]
    bad = 0
    for name, stroke, want in cases:
        got = kind(*stroke)
        bad += got != want
        print(f'  {name}: {got}' + ('' if got == want else f', not {want}: FAIL'))
    got = said('1255', '1125')        # the same total, one 折 for a 橫
    bad += got != '橫提 1 for 2, 折 2 for 1'
    print(f'  four strokes either way: {got}')
    for name, st, want in [
            ('宀, tall and narrow', [('D', 'M240 20 L250 90'), ('E', 'M100 100 L100 250'), ('G', 'M100 100 L400 100 L380 250'), ('E', 'M150 220 L350 216'), ('E', 'M250 220 L250 860')], '44512'),
            ('冂, flat', [('E', 'M100 500 L100 800'), ('G', 'M100 500 L900 500 L900 800 L840 780'), ('E', 'M300 600 L300 740')], '252')]:
        got = kinds(st, lambda x: x)
        bad += got != want
        print(f'  {name}: {got}' + ('' if got == want else f', not {want}: FAIL'))
    # drawn characters, and what single strokes of them are read as, by their place: a roof's left stroke is a 點 and
    # no other stroke in the character is taken for one. They were misread once, squashed in a box.
    h = _repo.load()
    from hanzi import flatten
    for name, want in [
            ('冖, the left stroke a 點', '豪6 壕9 嚎9 濠9 蠔12 睿3 濬6 璿7 軍1'),
            ('宀, the left stroke a 點', '害2 割2 喧5 暄6 宣2 寒2'),
            ('雨 over a part, the left stroke a 點', '需2 儒4 懦5 濡5 霉2'),
            ('冂 or a frame shut below, the left stroke a 豎',
             '尚4 尚6 倘6 倘8 淌7 淌9 惝7 惝9 绱7 绱9 奂3 痪8 瓊7 瓊11 同1 同4 帛2 帛6 黽1 雨2 覽10 覽15 攬13 攬18 欖14 欖19 纜16 纜21')]:
        roofs = 'the left stroke a 點' in name
        named = {}
        for t in want.split():
            named.setdefault(t[0], []).append(int(t[1:]))
        for ch, places in named.items():
            st = flatten(h.C[ch])
            plain = [kind(k, d) for k, d in st]
            read_as = kinds(h.C[ch], flatten)
            taken = [n for n, (a, b) in enumerate(zip(plain, read_as), 1) if str(a) != b]     # as a roof's left stroke
            if taken != (places if roofs else []) or any(read_as[n - 1] != ('4' if roofs else '2') for n in places):
                bad += 1
                print(f'  {ch}: strokes {taken} read as a roof\'s 點; {places} should be ' + ('that' if roofs else '豎') + ': FAIL')
        print(f'  {name}: {want}')
    for ch, n, want in [('闷', 5, '5'), ('焖', 9, '5'), ('悶', 10, '5'), ('大', 3, '4'), ('之', 4, '4')]:
        got = kinds(h.C[ch], flatten)[n - 1]
        bad += got != want
        print(f'  {ch}, stroke {n}: {got}' + ('' if got == want else f', not {want}: FAIL'))
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in [('a line it cannot read', '甲 12x\n'), ('two lists for one character', '甲 12\n甲 21\n'), ('a file in Big5', '甲 12\n')]:
            f = Path(tmp) / 'digits.txt'
            f.write_text(text, encoding='big5' if 'Big5' in name else 'utf-8')
            try:
                read(f)
                bad += 1
                print(f'  {name}: read, FAIL')
            except SystemExit:
                print(f'  {name}: refused')
    return int(bool(bad))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--digits', help='a file of characters and their stroke digits, kept outside the repository')
    ap.add_argument('--form', choices='SC', default='S', help='S: the mainland forms (default); C: the default forms')
    ap.add_argument('--chars', default='', help='only these')
    ap.add_argument('--show', default='', help='print the kinds of these, 遇 or 遇(S)')
    ap.add_argument('--against', metavar='REF', help='list what this file reads differently from the one at REF, in the drawings as they are')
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
    if a.against:
        old, moved = {'__name__': 'old', '__file__': __file__}, {}
        text = subprocess.run(['git', 'show', f'{a.against}:tools/hz_kinds.py'], capture_output=True, check=True,
                              cwd=Path(__file__).resolve().parent.parent).stdout.decode()
        exec(compile(text, a.against, 'exec'), old)
        for tag, forms in (('', h.C), ('(S)', h.ZHS)):
            for ch, item in forms.items():
                for x, y in zip(old['kinds'](item, flatten), kinds(item, flatten)):
                    if x != y:
                        moved.setdefault(f'{x} -> {y}', []).append(ch + tag)
        for k, v in sorted(moved.items()):
            print(f'  {k}: {len(v)}', ''.join(v))
        print(f'{sum(map(len, moved.values()))} strokes read differently from {a.against}')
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
    if not n:
        sys.exit('FAIL no character of the list was compared')
    print(f'{n} characters compared, {bad} with other counts')
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
