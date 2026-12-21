"""What a tool measured before, kept in work/cache/measure (not committed).

The checks before a build draw each form in each pen, and most forms are the
same from one run to the next. A result is kept under a hash of everything it
came from: the drawing code (its VERSION line aside), the tool's own code,
Pillow's and numpy's versions, and the form's strokes and boxes as written.
Change any of them and the form is measured again. YISU_NO_CACHE=1 measures
everything.
"""
import hashlib
import json
import os
import re
from pathlib import Path

DRAWING = ('build.py', 'cells.py', 'hanzi.py', 'outline.py', 'skeleton.py', 'spacing.py')


class Memo:
    def __init__(self, name, tools, tree, keep):
        """`tools`: the tool files the result depends on; `tree`: the checkout
        that draws; `keep`: the one whose work/ holds the results."""
        import numpy
        import PIL
        h = hashlib.sha256(f'{name}|{PIL.__version__}|{numpy.__version__}'.encode())
        for f in [Path(tree) / f for f in DRAWING] + [Path(f) for f in tools]:
            h.update(f.name.encode() + b'\0' + re.sub(rb'(?m)^VERSION = .*$', b'', f.read_bytes()))
        self.mark = h.hexdigest()
        self.dir = None if os.environ.get('YISU_NO_CACHE') else Path(keep) / 'work' / 'cache' / 'measure'

    def _path(self, *what):
        k = hashlib.sha256(repr((self.mark, what)).encode()).hexdigest()
        return self.dir / k[:2] / k[2:34]

    def get(self, *what):
        """The kept result, or None."""
        if self.dir is None:
            return None
        try:
            return json.loads(self._path(*what).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None

    def put(self, value, *what):
        if self.dir is None:
            return
        p = self._path(*what)
        p.parent.mkdir(parents=True, exist_ok=True)
        t = p.with_suffix(f'.{os.getpid()}')
        t.write_text(json.dumps(value), encoding='utf-8')
        t.replace(p)        # whole or not at all: two runs can share the folder
