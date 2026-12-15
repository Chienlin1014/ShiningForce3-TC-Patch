"""Generate Traditional-Chinese X5*.BIN files for SC1 / SC2 / SC3 from text_<disc>_zht.json.

python build_x5.py <cn_x5_srcroot> <outroot>
   cn_x5_srcroot/<disc>cn/X5*.BIN   original simplified-Chinese files (layout + ASCII glyphs)
   outroot/<disc>/X5*.BIN          generated files
"""
import os, sys, re, json, collections
import x5, tcfont, opencc

HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, '..', 'data')
s2tw = opencc.OpenCC('s2tw')
TOK = re.compile(r'\{([0-9A-F]+)(?::([0-9A-F]+))?\}|(.)', re.S)
MAXSIZE = 0x10000

# Fixed prefix region 0x20-0x99 (engine strings use these codes).  '\0' = keep glyph as is.
FIXED = (' ！。・無%攻擊（）會+，-./0123456789：魔力教導？偷ABCDEFGHIJKLMNOPQRSTUVWXYZ盜物品防_禦'
         'abcdefghijklmnopqrstuvwxyz識破回～避反屬性運保護支援效果同伴友情關係信賴領神相印不能獲得')
assert len(FIXED) == 0x9A - 0x20, len(FIXED)
OLD_NAMES = ('莎十絲太衛沃修伊櫻尤羽月茲辛比奧斯丹塔雷瑪玖玲克莉赫瓦特布萊艾朱利安希芭爾麗達卡恩努賈迪霍'
             '盼馬尼皮弗蘭鋼村雨費丁格麥龍坎貝里多塞羅拉西亞\0\0埃昂巴兵伯草大道德狄頓方夫古哈吉加傑凱魯洛納妞諾帕佩琵普奇琪丘瑟')
assert len(OLD_NAMES) == 0x100 - 0x9A, len(OLD_NAMES)
# 0xDE / 0xDF are the half-width kana voicing marks: the engine draws them over the previous character
# without advancing, so they must stay empty (the Chinese release left them blank too)
VOICING = (0xDE, 0xDF)
SIMPL_PFX = None  # filled lazily from textdb.PFX


def name_chars():
    nm = json.load(open(os.path.join(DATA, 'names.json'), encoding='utf-8'))
    return sorted(set(''.join(nm['new'])))


def prefix_table():
    """Return list of 224 chars (index code-0x20).  Name region keeps old codes where possible."""
    need = [c for c in name_chars() if c not in FIXED]
    table = list(FIXED) + [None] * (0x100 - 0x9A)
    free = []
    for i, c in enumerate(OLD_NAMES):
        code = 0x9A + i
        if c != '\0' and c in need:
            table[code - 0x20] = c; need.remove(c)
        else:
            free.append(code)
    extra = [0x7A, 0x79, 0x78]          # lower-case z,y,x: unused by game text, borrowed if needed
    for c in need:
        code = free.pop(0) if free else extra.pop(0)
        table[code - 0x20] = c
    for code in VOICING:                # move off the voicing marks, keeping every other code where it was
        if table[code - 0x20] is not None:
            table[extra.pop(0) - 0x20] = table[code - 0x20]; table[code - 0x20] = None
    return table, [c for c in range(0x20, 0x100) if table[c - 0x20] is None]


def tokenize(s):
    out = []
    for m in TOK.finditer(s):
        if m.group(3) is not None:
            out.append(m.group(3))
        else:
            out.append(int(m.group(1), 16))
            if m.group(2):
                out.append(('raw', int(m.group(2), 16)))
    return out


class Builder:
    def __init__(self, disc, cnroot):
        self.disc = disc; self.cnroot = cnroot
        self.fonts = tcfont.Fonts()
        self.table, self.unused = prefix_table()
        self.char2pre = {}
        for i, c in enumerate(self.table):
            if c and c not in self.char2pre:
                self.char2pre[c] = 0x20 + i
        if 'z' in self.char2pre and self.table[0x7A - 0x20] != 'z':
            del self.char2pre['z']
        for code in (0x79, 0x78):
            if self.table[code - 0x20] not in ('x', 'y'):
                self.char2pre.pop({0x79: 'y', 0x78: 'x'}[code], None)
        self.sc1 = disc == 'sc1'

    def prefix_entries(self, orig):
        """orig: list of 224 original CN prefix entries."""
        import textdb
        out = []
        for i, c in enumerate(self.table):
            e = orig[i]
            oldc = textdb.PFX[i]
            oldt = s2tw.convert(oldc) if oldc != '\0' else None
            if tcfont.is_hanzi(c or ''):           # every hanzi from the one TC font (no original CN glyphs left)
                pass
            elif c is None or c == oldt or c == oldc:
                out.append(e); continue
            rows = self.fonts.g13(c) if self.sc1 else self.fonts.g12(c)
            out.append(b'\x00\x0e' + tcfont.to_bytes(rows))
        return out

    def ascii_glyph(self, orig_prefix, ch):
        code = 0x20 + list(__import__('textdb').PFX).index(ch) if ch in __import__('textdb').PFX else None
        if code is None:
            return None
        e = orig_prefix[code - 0x20]
        return e[2:] if not self.sc1 else e

    def build_file(self, fname, banks_txt, report):
        p = os.path.join(self.cnroot, self.disc + 'cn', fname)
        if not os.path.exists(p):            # premium disc: no Chinese original, use a SC3 file as template
            p = os.path.join(self.cnroot, 'sc3cn', 'X5ASPI_H.BIN')
        src = open(p, 'rb').read()
        orig = x5.parse(src)
        pre = self.prefix_entries(orig['prefix'])
        main_chars = collections.Counter(); seqs = []
        for bank in banks_txt:
            bs = []
            for m in bank:
                t = tokenize(m); bs.append(t)
                for x in t:
                    if isinstance(x, str) and x not in self.char2pre:
                        main_chars[x] += 1
            seqs.append(bs)
        order = [c for c, _ in main_chars.most_common()]
        c2m = {c: 0x100 + i for i, c in enumerate(order)}
        main = []
        for c in order:
            g = None
            if c.isascii():
                g = self.ascii_glyph(orig['prefix'], c)
            if g is None:
                rows = self.fonts.g13(c) if self.sc1 else self.fonts.g12(c)
                g = tcfont.to_bytes(rows)
                if self.sc1:
                    g = b'\x00\x0e' + g
            elif self.sc1 and len(g) == 26:
                g = b'\x00\x0e' + g
            main.append(g)
        banks = []
        for bs in seqs:
            nb = []
            for t in bs:
                codes = []
                for x in t:
                    if isinstance(x, tuple):
                        codes.append(x[1])
                    elif isinstance(x, int):
                        codes.append(x)
                    else:
                        codes.append(self.char2pre.get(x) or c2m[x])
                nb.append(codes)
            banks.append(nb)
        data = x5.build(orig['layout'], banks, pre, main)
        chk = x5.parse(data)
        assert chk['banks'] == banks, f'{fname}: decode mismatch'
        assert chk['main'] == main and chk['prefix'] == pre, f'{fname}: font mismatch'
        report.append((fname, len(src), len(data), len(main)))
        if len(data) > MAXSIZE:
            print(f'!! {self.disc}/{fname} too large: {len(data)}')
        return data


def main(cnroot, outroot, discs=('sc1', 'sc2', 'sc3')):
    for disc in discs:
        db = json.load(open(os.path.join(DATA, f'text_{disc}_zht.json'), encoding='utf-8'))
        b = Builder(disc, cnroot); rep = []
        od = os.path.join(outroot, disc); os.makedirs(od, exist_ok=True)
        for f in sorted(db):
            data = b.build_file(f, db[f], rep)
            open(os.path.join(od, f), 'wb').write(data)
        if disc == 'sc2':
            # V2.000 adds 10 battle messages at the end of X5BTL218's last bank (same text as X52BAL2 bank 8 #46-55)
            v2 = [list(bk) for bk in db['X5BTL218.BIN']]
            v2[-1] = v2[-1] + db['X52BAL2.BIN'][8][46:56]
            data = b.build_file('X5BTL218.BIN', v2, rep)
            open(os.path.join(od, 'X5BTL218.V2000'), 'wb').write(data)
        big = max(rep, key=lambda r: r[2])
        print(disc, len(rep), 'files; largest', big[0], big[2], '; size delta range',
              min(r[2] - r[1] for r in rep), max(r[2] - r[1] for r in rep))
        json.dump(b.table, open(os.path.join(outroot, 'prefix_table.json'), 'w', encoding='utf-8'), ensure_ascii=False)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], tuple(sys.argv[3:]) or ('sc1', 'sc2', 'sc3'))
