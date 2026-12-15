"""Traditional-Chinese glyph sources.
font12: 12 rows x 16 bits (SC2 / SC3 / PD main font, prefix font rows)
font13: 13 rows x 16 bits (SC1)
Hanzi: Fusion Pixel 12px (zh_TW, OFL 1.1, fonts/fusion-pixel/) so every character has one size and style;
       the few it lacks are assembled from parts of its own glyphs (FUSION_PARTS).
Other characters (punctuation, kana, full-width letters): Meng昕 glyphs -> original CN glyph when the
       character is identical in TC -> the other height's glyph (pad/trim) -> MingLiU embedded bitmap."""
import os, json, csv, opencc
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, '..', 'data')
# Meng昕 SC1 glyphs that are still the simplified shape (checked visually): not used
SC1_BAD = set('华胁够肴讪洒着鸟绵参编啬妩狭')
# Meng昕 SC1 glyphs drawn as another character (OCR + visual check of all 2284):
# 待=恃 技=枝 刺=剽 凝=擬 份=仳 揚=楊 臭=奧 嗅=噢 哇=嗤 嘖=口奇 覆=覃 岔=盆 撫=憮 毋=母 鏖=塵 晴=睛
SC1_BAD_TC = set('待技刺凝份揚臭嗅哇嘖覆岔撫毋鏖晴')
# Meng昕 SC1 glyphs that are a correct drawing of another character: labelled 漿 drawn 槳, labelled 沸 drawn 涕
SC1_RELABEL = {'漿': '槳', '沸': '涕'}
# 12-row glyphs drawn as another character: 嚯=嚇
F12_BAD = set('嚯')
# SC1 original CN glyphs that are not the labelled character either: 哇=嗤
SC1_CN_BAD = set('哇')
# Meng昕's SC1 TC font patch (third party, not in this repo): set SF3_MENG_PATCH_CSV to its patch.csv
SC1PATCH = os.environ.get('SF3_MENG_PATCH_CSV', r'H:\遊戲\SF3\SF3_JP\第一部王都漢化版繁中補丁\patch.csv')
s2tw = opencc.OpenCC('s2tw'); t2s = opencc.OpenCC('t2s')
FUSION = os.path.join(HERE, '..', 'fonts', 'fusion-pixel', 'fusion-pixel-12px-monospaced-zh_tw.bdf')
# hanzi Fusion Pixel does not have: (source character, first column, width, target column), in its 12px cell
FUSION_PARTS = {'噝': [('吵', 0, 3, 0), ('紗', 0, 3, 4), ('紗', 0, 3, 8)]}     # 口 + 糸 + 糸


def is_hanzi(c):
    return len(c) == 1 and ('\u3400' <= c <= '\u4dbf' or '\u4e00' <= c <= '\u9fff' or '\uf900' <= c <= '\ufaff')


def load_bdf(path):
    """BDF bitmap font -> {char: 12 rows of 16-bit words}, each glyph placed in the font's own cell"""
    out = {}; asc = 10; enc = -1; w = h = xo = yo = 0
    lines = [l.strip() for l in open(path, encoding='utf-8').read().splitlines()]; i = 0
    while i < len(lines):
        k = lines[i].split(' ', 1)[0]
        if k == 'FONT_ASCENT':
            asc = int(lines[i].split()[1])
        elif k == 'ENCODING':
            enc = int(lines[i].split()[1])
        elif k == 'BBX':
            w, h, xo, yo = map(int, lines[i].split()[1:])
        elif k == 'BITMAP':
            rows = [0] * 12
            for j in range(h):
                hexrow = lines[i + 1 + j]; bits = int(hexrow, 16); nb = len(hexrow) * 4
                y = asc - (yo + h) + j
                for x in range(w):
                    if bits >> (nb - 1 - x) & 1 and 0 <= y < 12 and 0 <= xo + x < 16:
                        rows[y] |= 0x8000 >> (xo + x)
            if enc >= 0:
                out[chr(enc)] = rows
            i += h
        i += 1
    return out


def _j(n):
    return json.load(open(os.path.join(DATA, n), encoding='utf-8'))


def rows_of(h, n, skip=0):
    return [int(h[skip * 4 + i * 4: skip * 4 + i * 4 + 4], 16) for i in range(n)]


def _render(ch, size, nrows):
    f = ImageFont.truetype('C:/Windows/Fonts/mingliu.ttc', size)
    im = Image.new('1', (20, 20), 0); ImageDraw.Draw(im).text((1, 0), ch, font=f, fill=1)
    a = np.array(im)
    # MingLiU bitmaps: place glyph rows so the em box maps onto nrows
    ref = Image.new('1', (20, 20), 0); ImageDraw.Draw(ref).text((1, 0), '國', font=f, fill=1)
    r = np.array(ref); ys = np.nonzero(r.any(1))[0]
    top = max(0, ys.min() - (0 if nrows == 12 else 0))
    out = []
    for y in range(top, top + nrows):
        w = 0
        for x in range(16):
            if y < 20 and a[y, x]:
                w |= 0x8000 >> x
        out.append(w)
    return out


class Fonts:
    def __init__(self):
        self.f12 = {}; self.f13 = {}; self.src12 = {}; self.src13 = {}
        tc2 = _j('glyph_sc2tc_to_char.json')
        for h, c in tc2.items():
            if c and c not in self.f12 and c not in F12_BAD:
                self.f12[c] = rows_of(h, 12); self.src12[c] = 'meng'
        G = _j('glyph_sc2cn_to_tc.json'); E = _j('glyph_sc3cn_extra.json')
        for h, c in list(G.items()) + list(E.items()):
            if not c:
                continue
            s = t2s.convert(c)
            if s2tw.convert(s) == s and s not in self.f12 and s not in F12_BAD:      # same character in TC
                self.f12[s] = rows_of(h, 12); self.src12[s] = 'cn'
        # SC1
        pt = {r[1]: r[2] for r in csv.reader(open(SC1PATCH, encoding='utf-8-sig'))}
        s1 = _j('glyph_sc1cn.json')
        amb = {}
        p = os.path.join(DATA, 'sc1_amb_labels.json')
        if os.path.exists(p):
            amb = _j('sc1_amb_labels.json')
        for h, c in s1.items():
            if h in pt and c not in SC1_BAD:
                t = amb.get(h) or s2tw.convert(c)
                t = SC1_RELABEL.get(t, t)
                if len(t) == 1 and t not in self.f13 and t not in SC1_BAD_TC:
                    self.f13[t] = rows_of(pt[h], 13, skip=1); self.src13[t] = 'meng'
        for h, c in s1.items():
            if s2tw.convert(c) == c and c not in self.f13 and c not in SC1_CN_BAD:
                self.f13[c] = rows_of(h, 13, skip=1); self.src13[c] = 'cn'

        self.fusion = load_bdf(FUSION)

    def hanzi(self, ch):
        """12 rows from Fusion Pixel (glyph in rows 1-11, columns 0-10)"""
        if ch in self.fusion:
            return list(self.fusion[ch])
        if ch in FUSION_PARTS:
            rows = [0] * 12
            for src, x0, wd, x1 in FUSION_PARTS[ch]:
                m = ((1 << wd) - 1) << (16 - x0 - wd)
                for y, r in enumerate(self.fusion[src]):
                    rows[y] |= ((r & m) << x0) >> x1
            return rows
        raise KeyError(f'{ch} (U+{ord(ch):04X}) is not in Fusion Pixel: add it to FUSION_PARTS or change the text')

    def g12(self, ch):
        if is_hanzi(ch):
            self.src12[ch] = 'fusion'; return self.hanzi(ch)
        if ch in self.f12:
            return self.f12[ch]
        g = _render(ch, 12, 12); self.f12[ch] = g; self.src12[ch] = 'render'; return g

    def g13(self, ch):
        if is_hanzi(ch):                     # 13-row font: one empty row below keeps the glyph centred
            self.src13[ch] = 'fusion'; return self.hanzi(ch) + [0]
        if ch in self.f13:
            return self.f13[ch]
        if ch in self.f12 and self.src12[ch] in ('meng', 'cn'):
            g = [0] + self.f12[ch]; self.f13[ch] = g; self.src13[ch] = 'from12'; return g
        g = _render(ch, 13, 13); self.f13[ch] = g; self.src13[ch] = 'render'; return g


def to_bytes(rows):
    return b''.join(w.to_bytes(2, 'big') for w in rows)
