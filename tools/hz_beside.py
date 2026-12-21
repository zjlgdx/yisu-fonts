#!/usr/bin/env python3
"""Every basic part, large, beside a Kai font on this machine: is it the right form?

    tools/hz_beside.py OUT_PREFIX --tw FONT[#INDEX] --cn FONT[#INDEX] [--top 500] [CHARS]

The other checks compare a drawing with its own past, or count its strokes. A
form that is well made and wrong passes them all: until 1.031 那 had a 豎 for
one of its 橫, 凤 held 风's ㄨ, 追 read as 迫 and 烏 was drawn as 鳥, each with
the right number of strokes, in the first five hundred characters.

A part is drawn once and shared, so this shows each list of strokes in
hanzi_strokes.py once, in the commonest character that holds it large, and
every form in the first --top rows of hanzi_order.tsv. OUT_PREFIX-NN.png holds
thirty, ours black and the font's beside it in brown; OUT_PREFIX.txt names them
(S: the mainland's form). Read every pair, asking of each stroke: is it there,
does it start, turn and end where the standard has it, does it touch or cross
what it should.

The font is only looked at. Nothing here measures or saves its outlines, and
nothing drawn may be traced from it (AGENTS.md). It says what to look up, not
who is right: check a doubt against 教育部's 筆順學習網 (Taiwan) or
通用规范汉字表 (mainland) before redrawing. The sheets go in work/, never in git.
--tw takes a font that follows Taiwan's standard, --cn the mainland's; both are
paths to fonts already on the machine.
"""
import argparse
import os
from concurrent.futures import ProcessPoolExecutor
import _repo

PER, ROW, Z = 6, 5, 125


def leaves(item, out, share=1.0):
    if isinstance(item, list):
        n, best = out.get(id(item), (len(item), 0))
        out[id(item)] = (n, max(best, share))
        return
    if item[0] in ('lr', 'tb'):
        kids = [(item[1], .5), (item[2], .5)]
    else:
        kids = [(p, min(1, (r[2] - r[0]) * (r[3] - r[1]) / 1e6)) for p, r in item[1]]
    for k, s in kids:
        leaves(k, out, share * s)


def pick(H, top):
    """The forms to look at: one for every list of two strokes or more, and the first `top` rows."""
    rank = {}
    for r in _repo.rows():
        for c in r[2] + r[3]:
            rank.setdefault(c, int(r[0]))
    best = {}
    for f, table in (('C', H.C), ('S', H.ZHS)):
        for ch, item in table.items():
            here = {}
            leaves(item, here)
            for i, (n, share) in here.items():
                r = rank.get(ch, 9999)
                score = (r > 3000, -share if share > .3 else 0, r)
                if n > 1 and (i not in best or score < best[i][0]):
                    best[i] = (score, f, ch)
    got = dict.fromkeys((f, c) for _, f, c in best.values())
    got.update({(f, c): None for c, r in rank.items() if r <= top for f, t in (('C', H.C), ('S', H.ZHS)) if c in t})
    return sorted(got, key=lambda k: (rank.get(k[1], 9999), k[1], k[0]))


def tile(job):
    from PIL import Image
    _repo.load()
    import build
    import hanzi
    f, ch = job
    st = build.STYLES['huasha'](bold=False)
    img = build.canvas(st, ch)
    st.draw(ch, img, int(f == 'S'))
    w = hanzi.CUTS[st.key]['em'] / build.K * build.S
    x, y = -build.X0 * build.S, (400 - build.Y0) * build.S
    return img.crop((int(x), int(y - w / 2), int(x + w), int(y + w / 2))).resize((Z, Z), Image.LANCZOS)


def main():
    from PIL import Image, ImageDraw, ImageFont
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('chars', nargs='?', default='')
    ap.add_argument('--tw', required=True)
    ap.add_argument('--cn', required=True)
    ap.add_argument('--top', type=int, default=500)
    a = ap.parse_args()
    H = _repo.load()
    keys = [(f, c) for c in dict.fromkeys(a.chars) for f, t in (('C', H.C), ('S', H.ZHS)) if c in t] if a.chars else pick(H, a.top)

    def font(spec):
        path, _, i = spec.partition('#')
        return ImageFont.truetype(path, Z - 14, index=int(i or 0))
    tw, cn, label = font(a.tw), font(a.cn), ImageFont.load_default()
    simplified = {r[2] for r in _repo.rows() if r[2] != r[3]}
    n = PER * ROW
    with open(a.out + '.txt', 'w', encoding='utf-8') as t:
        for i in range(0, len(keys), n):
            t.write(' '.join(('S:' if f == 'S' else '') + c for f, c in keys[i:i + n]) + '\n')
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as ex:
        tiles = list(ex.map(tile, keys, chunksize=8))
    for s in range(0, len(keys), n):
        im = Image.new('RGB', (PER * (2 * Z + 12), ROW * (Z + 14)), 'white')
        d = ImageDraw.Draw(im)
        for i, (f, c) in enumerate(keys[s:s + n]):
            x, y = i % PER * (2 * Z + 12), i // PER * (Z + 14)
            im.paste((0, 0, 0), (x, y + 10, x + Z, y + 10 + Z), tiles[s + i])
            d.text((x + Z, y + 12), c, font=cn if f == 'S' or c in simplified else tw, fill=(150, 90, 60))
            d.text((x + 2, y), f'{i + 1}{"S" if f == "S" else ""}', font=label, fill=(200, 0, 0))
        im.save(f'{a.out}-{s // n + 1:02d}.png')
    print(f'{len(keys)} forms on {-(-len(keys) // n)} sheets, {a.out}-01.png ...; list in {a.out}.txt')


if __name__ == '__main__':
    main()
