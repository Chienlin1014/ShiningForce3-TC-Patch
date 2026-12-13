"""Traditional-Chinese glyph sources.
font12: 12 rows x 16 bits (SC2 / SC3 / PD main font, prefix font rows)
font13: 13 rows x 16 bits (SC1)
Priority: Meng昕 TC glyphs -> original CN glyph when the character is identical in TC
          -> the other height's glyph (pad/trim) -> MingLiU embedded bitmap."""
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
# 12-row glyphs drawn as another character: 嚯=嚇  (健 沸 槳 are rebuilt in Fonts._compose)
F12_BAD = set('嚯')
# SC1 original CN glyphs that are not the labelled character either: 哇=嗤
SC1_CN_BAD = set('哇')
# Meng昕's SC1 TC font patch (third party, not in this repo): set SF3_MENG_PATCH_CSV to its patch.csv
SC1PATCH = os.environ.get('SF3_MENG_PATCH_CSV', r'H:\遊戲\SF3\SF3_JP\第一部王都漢化版繁中補丁\patch.csv')
s2tw = opencc.OpenCC('s2tw'); t2s = opencc.OpenCC('t2s')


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

        self._compose()

    def _compose(self):
        """Glyphs drawn wrong in every source, rebuilt from parts of correct glyphs of the same font:
        健 = 亻 of 件 + 建 of 鍵;  沸 = 氵 of 沖 + 弗 of 佛;  12-row 槳 from the 13-row one."""
        for f, src in ((self.f12, self.src12), (self.f13, self.src13)):
            g = self.g12 if f is self.f12 else self.g13
            left, right = g('件'), g('鍵')
            # 亻 = columns 0-3 of 件, without the row of its long horizontal stroke
            f['健'] = [((a & (0xE000 if bin(a).count('1') > 4 else 0xF000)) | (b & 0x07FF)) for a, b in zip(left, right)]
            f['沸'] = [(a & 0xF000) | (b & 0x0FFF) for a, b in zip(g('沖'), g('佛'))]
            src['健'] = src['沸'] = 'composed'
        if self.src12.get('槳') not in ('meng', 'cn'):         # 12-row 槳 = 13-row 槳 without its row 9
            r13 = self.f13['槳']
            self.f12['槳'] = r13[:9] + r13[10:]; self.src12['槳'] = 'composed'

    def g12(self, ch):
        if ch in self.f12:
            return self.f12[ch]
        g = _render(ch, 12, 12); self.f12[ch] = g; self.src12[ch] = 'render'; return g

    def g13(self, ch):
        if ch in self.f13:
            return self.f13[ch]
        if ch in self.f12 and self.src12[ch] in ('meng', 'cn'):
            g = [0] + self.f12[ch]; self.f13[ch] = g; self.src13[ch] = 'from12'; return g
        g = _render(ch, 13, 13); self.f13[ch] = g; self.src13[ch] = 'render'; return g


def to_bytes(rows):
    return b''.join(w.to_bytes(2, 'big') for w in rows)
