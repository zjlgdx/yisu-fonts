#!/usr/bin/env python3
"""Does the glyph cache hold what the pens draw?

    tools/hz_cache.py               draws 100 glyphs of each font again; exit 1 when one differs
    tools/hz_cache.py --each 400    more of them
    tools/hz_cache.py --seed 7      other ones (the seed is VERSION, so a release always checks its own)
    tools/hz_cache.py --only yinni  one family's two fonts

A release built from work/cache/ is as good as the cache. build.py keeps an outline under
a hash of everything that draws it, so an entry can be wrong only when the hash misses
something. This takes glyphs at random from every font's cache, only those whose hash is
today's, draws them from their strokes and compares outline and sides, number for number.
"""
import argparse
import os
import pickle
import random
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import _repo

_repo.load()
import build    # noqa: E402  (found through _repo)


def entries(style):
    """name -> (ch, variant, smooth) for every glyph a font may hold in the cache."""
    return {build.glyph_name(ch) + build.suffix(ch, v): (ch, v, style.smooth)
            for ch in build.charset(style.mono) + list(build.hanzi.C) for v in range(build.variants(style, ch) + 1)}


def same(a, b):
    if a is None or b is None:
        return a is b
    return np.array_equal(np.asarray(a), np.asarray(b), equal_nan=np.asarray(a).dtype.kind == 'f')


def check(key, bold, each, seed):
    style = build.STYLES[key](bold=bold)
    ps = f'{style.family.replace(" ", "")}-{style.weight}'
    path = build.CACHE_DIR / f'{ps}.pkl'
    if not path.exists():
        return ps, 0, 0, ['no cache']
    cache, bad = pickle.loads(path.read_bytes()), []
    known = entries(style)
    fresh = []
    for name, held in cache.items():
        if name not in known:
            continue
        ch, v, smooth = known[name]
        if held[0] == build.glyph_cache_key(style, ch, v, smooth):
            fresh.append(name)
    build._init_worker(key, bold)
    picked = random.Random(f'{seed}|{ps}').sample(sorted(fresh), min(each, len(fresh)))
    for name in picked:
        _ch, _v, _cut, rec, left, right = build._render_glyph(known[name])
        _key, rec0, left0, right0 = cache[name]
        if list(rec0) != rec or not same(left0, left) or not same(right0, right):
            bad.append(name)
    return ps, len(fresh), len(picked), bad


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--each', type=int, default=100)
    ap.add_argument('--seed', default=build.VERSION_TEXT)
    ap.add_argument('--only', choices=list(build.STYLES), help='one family')
    ap.add_argument('--jobs', type=int, default=min(6, int(os.environ.get('YISU_JOBS', 6))))
    a = ap.parse_args()
    failed = False
    with ProcessPoolExecutor(a.jobs) as pool:
        runs = [pool.submit(check, k, b, a.each, a.seed) for k in ([a.only] if a.only else build.STYLES) for b in (False, True)]
        for run in runs:
            ps, held, drawn, bad = run.result()
            print(f'{ps}: {held} in the cache, {drawn} drawn again, {len(bad)} differ' + (f': {" ".join(bad[:20])}' if bad else ''))
            failed |= bool(bad) or not drawn
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
