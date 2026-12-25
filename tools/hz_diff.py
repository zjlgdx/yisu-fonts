#!/usr/bin/env python3
"""Every form a change touched, before and after, large enough to judge.

    tools/hz_diff.py REF OUT_PREFIX [--per 6] [--size 220] [--list-only]
                     [--recounted CHARS] [--rekinded CHARS] [--reordered CHARS] [--gone CHARS]
    tools/hz_diff.py --selftest            seeded strokes; each must be told

Editing one part redraws every character that holds it, and the ones nobody
meant to change are where the damage is: 0.980 lifted 又 for 侵 and pushed it
onto 冖 in 寢. This draws all of them, not the ones the change was for.

It checks REF out beside this tree, compares every drawing in both (Taiwan's
and the mainland's), and writes OUT_PREFIX-NN.jpg: twelve changed characters a
sheet, REF's drawing in the upper half and this tree's in the lower, each from
its own tree's code. A mainland form that is its own drawing and changed gets
the same on OUT_PREFIX-s-NN.jpg. OUT_PREFIX.txt lists the characters, and any
drawn at REF that are gone now. A sheet of twelve
keeps a character about 300 pixels wide when the sheet is read at 2,000 across;
at forty-eight a sheet, two strokes run together look the same as two apart.

It exits 1 when a form is drawn in fewer or more strokes than at REF: a redraw that
opens a character up by leaving one out (厥 without 屰's 橫, 裹 without 果's
撇 and 捺, 誓 without 言's 點) passes every gate that measures ink. Two strokes
now drawn as one path count as fewer too, and one stroke cut in two counts as
more (匋's and 御's turns in 1.034: a count off the standard, and no ink to show
it). Check them against the standard, and name the ones that are right in
--recounted.

It exits 1 too when a form has as many strokes as at REF and their kinds, in the
order they are listed, are others: 藝 lost 云's 撇折 to a 撇 and a 橫 twice in
1.048, and no gate that measures ink saw it. A stroke redrawn as another kind and
two strokes that traded places both show here. Check the form or the order
against the standard, and name the forms that are right in --rekinded (短 for the
default form, 短(S) for the mainland's own).

Two strokes of the same kind that trade places leave the kinds as they were: 青
wrote its 豎 after two 橫 and then after three. So it exits 1 as well when a
form's strokes are the ones it had, in another order, or, where they moved too,
when two seem to have traded places (hz_touch.py's reordered()); --reordered
names the ones that are right. And when a form drawn at REF is gone, a mainland
form taken out included, unless --gone names it.

The reviewer is someone who did not make the change (a fresh agent with the
sheets and the checklist in the hanzi-round skill, no account of what was
intended).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

import hz_touch

ROOT = Path(__file__).resolve().parent.parent
DUMP = ('import sys, json; sys.path.insert(0, "."); import hanzi_strokes as h; from hanzi import flatten; '
        'd = lambda v: "".join(k for k, _ in flatten(v)) + " " + json.dumps([list(s) for s in flatten(v)]); '
        'print(json.dumps({"C": {k: d(v) for k, v in h.C.items()}, "S": {k: d(v) for k, v in h.ZHS.items()}}))')

MAINLAND = ('import sys, runpy; sys.path.insert(0, "tools"); import _repo; h = _repo.load(); h.C.update(h.ZHS); '
            'sys.argv = ["hz_sheet.py"] + sys.argv[1:]; runpy.run_path("tools/hz_sheet.py", run_name="__main__")')


def forms(tree):
    return json.loads(subprocess.run([sys.executable, '-c', DUMP], cwd=tree, check=True, capture_output=True, text=True).stdout)


def told(was, now):
    """What a form's strokes became, from forms()' '<kinds> <strokes>' at REF and here: ('count', text) when there are
    more or fewer, ('kind', text) when a kind changed, ('order', text) when the same strokes stand in another order or
    two seem to have traded places, or None."""
    a, b = was.split()[0], now.split()[0]
    if len(a) != len(b):
        return 'count', f'{len(a)} -> {len(b)}'
    off = [f'{n} {x} -> {y}' for n, (x, y) in enumerate(zip(a, b), 1) if x != y]
    if off:
        return 'kind', 'stroke ' + ', '.join(off)
    old, new = (json.loads(v.split(' ', 1)[1]) for v in (was, now))
    if old == new:
        return None
    if sorted(old) == sorted(new):
        return 'order', 'the same strokes: ' + ' '.join(str(old.index(s) + 1) for s in new)
    return ('order', 'two strokes seem to have traded places') if hz_touch.reordered(hz_touch.shapes(old), hz_touch.shapes(new)) else None


def selftest():
    sys.path.insert(0, str(ROOT))
    import hanzi_strokes as h
    from hanzi import flatten
    bad = 0

    def check(label, got, want):
        nonlocal bad
        print(f'  {label}: {got}' + ('' if got == want else '  <- WRONG'))
        bad += got != want
    d = lambda strokes: ''.join(k for k, _ in strokes) + ' ' + json.dumps([list(s) for s in strokes])
    yi = flatten(h.C['藝'])
    n = len(yi) - 2         # 云 ends 橫 橫 撇折 點: its third
    check('藝, as it is', told(d(yi), d(yi)), None)
    check('藝, 云\'s third stroke is a 撇折, drawn as one path that turns', (yi[n][0], yi[n][1].count('L') > 0), ('E', True))
    check('藝, 云\'s third stroke as a 撇', told(d(yi), d([*yi[:n], ('P', yi[n][1]), *yi[n + 1:]])), ('kind', f'stroke {n + 1} E -> P'))
    check('藝 without its last 點', told(d(yi), d(yi[:-1])), ('count', f'{len(yi)} -> {len(yi) - 1}'))
    check('two strokes of two kinds that traded places', told(d(yi[:3]), d([yi[1], yi[0], yi[2]])) and
          told('EPD []', 'PED []'), ('kind', 'stroke 1 E -> P, 2 P -> E'))
    qing = [('E', 'M120 120 L880 112'), ('E', 'M200 250 L800 245'), ('E', 'M80 380 L920 372'), ('E', 'M500 40 L500 380')]
    check('青\'s 豎 after two 橫, not three', told(d(qing), d([*qing[:2], qing[3], qing[2]])), ('order', 'the same strokes: 1 2 4 3'))
    moved = [('E', 'M120 104 L880 96'), ('E', 'M200 222 L800 217'), ('E', 'M500 30 L500 342'), ('E', 'M80 344 L920 336')]
    check('the same, and moved too', told(d(qing), d(moved)), ('order', 'two strokes seem to have traded places'))
    check('moved, in the same order', told(d(qing), d([*moved[:2], moved[3], moved[2]])), None)
    return bad


def sheet(tree, out, chars, per, size, mainland):
    argv = ['tools/hz_sheet.py', str(out), chars, '--per', str(per), '--size', str(size)]
    # the ref's hz_sheet.py may be older than --mainland, so the forms are swapped in before it runs
    run = [sys.executable, '-c', MAINLAND, *argv[1:]] if mainland else [sys.executable, *argv]
    subprocess.run(run, cwd=tree, check=True, capture_output=True)
    return Image.open(out).convert('RGB')


def sheets(base, tmp, prefix, old, new, per, size, mainland):
    """Before above the band and after below for `old`; `new` as it is now. Drawn several at once."""
    step = per * 2
    rows = [''.join(old[i:i + step]) for i in range(0, len(old), step)]
    added = [''.join(new[i:i + step * 2]) for i in range(0, len(new), step * 2)]
    mark = 's' if mainland else 't'
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) * 2 // 3)) as ex:      # each draws in a process of its own
        tops = [ex.submit(sheet, base, tmp / f'{mark}a{n}.jpg', c, per, size, mainland) for n, c in enumerate(rows)]
        bottoms = [ex.submit(sheet, ROOT, tmp / f'{mark}b{n}.jpg', c, per, size, mainland) for n, c in enumerate(rows)]
        alone = [ex.submit(sheet, ROOT, Path(f'{prefix}-{len(rows) + n + 1:02d}.jpg'), c, per, size, mainland)
                 for n, c in enumerate(added)]
        for n, (t, b) in enumerate(zip(tops, bottoms), 1):
            top, bottom = t.result(), b.result()
            img = Image.new('RGB', (max(top.width, bottom.width), top.height + bottom.height + 28), (40, 58, 90))
            img.paste(top, (0, 0))
            img.paste(bottom, (0, top.height + 28))
            img.save(f'{prefix}-{n:02d}.jpg', quality=88)
        for x in alone:
            x.result()
    return len(rows) + len(added)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ref', nargs='?')
    ap.add_argument('out', nargs='?')
    ap.add_argument('--per', type=int, default=6)
    ap.add_argument('--size', type=int, default=220)
    ap.add_argument('--list-only', action='store_true')
    ap.add_argument('--recounted', default='', help='characters whose new stroke count was checked against the standard')
    ap.add_argument('--rekinded', default='', help='forms whose new kinds or order were checked against the standard, 短 or 短(S)')
    ap.add_argument('--reordered', default='', help='forms whose new order was checked against the standard, 短 or 短(S)')
    ap.add_argument('--gone', default='', help='forms that are meant to be drawn no more, 短 or 短(S)')
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest:
        return bool(selftest())
    if not a.ref or not a.out:
        ap.error('give REF and OUT, or --selftest')
    out = str(Path(a.out).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / 'base'
        try:
            subprocess.run(['git', 'worktree', 'add', '-q', '--detach', str(base), a.ref], cwd=ROOT, check=True)
            was, now = forms(base), forms(ROOT)
            default = [k for k in now['C'] if len(k) == 1 and was['C'].get(k) != now['C'][k]]
            # a mainland form is drawn when it changed and is, or was, its own drawing
            mainland = [k for k in now['S'] if len(k) == 1 and was['S'].get(k) != now['S'][k]
                        and (k not in default or now['S'][k] != now['C'].get(k) or was['S'].get(k) != was['C'].get(k))]
            gone = [k for k in was['C'] if len(k) == 1 and k not in now['C']] + [f'{k}(S)' for k in was['S'] if len(k) == 1 and k not in now['S']]
            Path(out + '.txt').write_text(''.join(default) + '\n' + ''.join(f'{k}(S)' for k in mainland) + '\n'
                                          + ('gone: ' + ''.join(gone) + '\n' if gone else ''), encoding='utf-8')
            print(f"{len(default)} default forms changed ({len([k for k in default if k not in was['C']])} new), "
                  f'{len(mainland)} mainland forms of their own changed, {len(gone)} gone, since {a.ref}')
            if gone:
                print('GONE (drawn at', a.ref, 'and not now):', ''.join(gone))
            shown = lambda v: set(re.findall(r'\S\(S\)|\S', v))
            lost = [k for k in gone if k not in shown(a.gone)]
            if lost:
                print('FAIL taken out, and not named in --gone:', ''.join(lost))
            other = {'count': [], 'kind': [], 'order': []}
            named = {'count': set(a.recounted), 'kind': shown(a.rekinded), 'order': shown(a.reordered)}
            for t, mark, ks in (('C', '', default), ('S', '(S)', mainland)):
                for k in ks:
                    # a mainland form new since REF: before, the mainland's was the default one
                    old = was[t].get(k) or was['C'].get(k)
                    got = told(old, now[t][k]) if old else None
                    if got and (k if got[0] == 'count' else k + mark) not in named[got[0]]:
                        other[got[0]].append(f'{k}{mark} {got[1]}')
            if other['count']:
                print('FAIL not in the strokes it had at', f'{a.ref}:', ', '.join(other['count']))
            if other['kind']:
                print('FAIL not of the kinds, or in the order, it had at', f'{a.ref}:', '; '.join(other['kind']))
            if other['order']:
                print('FAIL the kinds it had, in another order than at', f'{a.ref}:', '; '.join(other['order']))
            recount = other['count'] + other['kind'] + other['order'] + lost
            if a.list_only:
                return bool(recount)
            n = sheets(base, Path(tmp), out, [k for k in default if k in was['C']], [k for k in default if k not in was['C']],
                       a.per, a.size, False)
            m = sheets(base, Path(tmp), out + '-s', [k for k in mainland if k in was['S']], [k for k in mainland if k not in was['S']],
                       a.per, a.size, True)
            print(f'{n} sheets {out}-01.jpg ... and {m} of mainland forms {out}-s-01.jpg ...: before above the band, after below; list in {out}.txt')
            return bool(recount)
        finally:
            if base.exists() and subprocess.run(['git', 'worktree', 'remove', '--force', str(base)], cwd=ROOT).returncode:
                print(f'could not remove the worktree {base}: run `git worktree prune`', file=sys.stderr)


if __name__ == '__main__':
    sys.exit(main())
