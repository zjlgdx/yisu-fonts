"""python tools/edges.py [--batch A.py,B.py] [--chars CHARS] [STYLE-WEIGHT ...]

Draws each character in each pen, on the same canvas the build uses
(build.canvas), and lists the ones whose ink reaches the canvas edge: the
build would cut them off. Run it before a build; the build says the same, but
an hour later. With no STYLE-WEIGHT, all six fonts, in parallel. With no
--chars, the characters the batches define, or with no batch every
character in hanzi_strokes. A character
with a mainland form of its own has both drawn; a cut one is marked (S).
--chars takes any text and keeps the characters that are drawn, so
"$(cat OUT.txt)" from hz_diff.py works; an empty one fails.

Common causes: a component that is drawn in place on the full 1000 grid
(爫 雨 宀 冖 罒 ...) squeezed into a flat rect, or a stroke that starts on the
grid's top edge (y < 30). The pens' jitter depends on the canvas, which is a
cell wider in Yinni, so only this canvas tells.
"""
import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
import _memo
import _repo

ALL = [f'{s}-{w}' for s in ('yinni', 'huasha', 'louhen') for w in ('regular', 'bold')]


def check(job):
    key, batch, chars = job
    _repo.load(batch)
    import numpy as np
    import build
    import hanzi
    style, weight = key.split('-')
    st = build.STYLES[style](bold=weight == 'bold')
    bad = []
    memo = _memo.Memo('edges', [__file__], _repo.ROOT, _repo.ROOT)
    chars = [ch for ch in dict.fromkeys(chars) if ch in hanzi.C or ch in hanzi.ZHS] if chars is not None else list(hanzi.C)
    for ch in chars:
        # form 0 is Taiwan's or the shared drawing, 1 the mainland's own
        for form, table, mark in ((0, hanzi.C, ''), (1, hanzi.ZHS, '(S)')):
            if ch in table:
                cut = memo.get(key, ch, form, table[ch])
                if cut is None:
                    e = np.asarray(st.draw(ch, build.canvas(st, ch), form))
                    cut = bool(e[:2].any() or e[-2:].any() or e[:, :2].any() or e[:, -2:].any())
                    memo.put(cut, key, ch, form, table[ch])
                if cut:
                    bad.append(ch + mark)
    return key, len(chars), ''.join(bad)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('styles', nargs='*', default=ALL)
    ap.add_argument('--batch', default='')
    ap.add_argument('--chars', default=None)
    a = ap.parse_args()
    if a.chars is None and a.batch:     # a round's drafts: the characters they define, not all nine thousand
        import re
        from pathlib import Path
        a.chars = ''.join(re.findall(r"^C\['(.)'\]\s*=", ''.join(Path(f).read_text(encoding='utf-8') for f in a.batch.split(',') if f), re.M))
    cut = False
    with ProcessPoolExecutor(len(a.styles)) as ex:
        for key, n, bad in ex.map(check, [(s, a.batch, a.chars) for s in a.styles]):
            print(f'{key}: {n} drawn, cut: {bad or "none"}')
            cut |= bool(bad)
            # --chars that draw nothing (mangled by a shell pipe, say) must
            # not pass as clean
            if a.chars is not None and not n:
                print(f'{key}: none of --chars is a character in C')
                cut = True
    sys.exit(1 if cut else 0)
