"""Decode CN X5 files of SC1/SC2/SC3 into simplified-Chinese token strings.
Token format: control codes <0x20 as {X}; {11} with its parameter as {11:XX};
glyph codes as characters."""
import os, sys, json, opencc
import x5
HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, '..', 'data')
PFX = (' ！。・无%攻击（）会+，-./0123456789：魔力教导？偷ABCDEFGHIJKLMNOPQRSTUVWXYZ盗物品防_御'
       'abcdefghijklmnopqrstuvwxyz识破回～避反属性运保护支援效果同伴友情关系信赖领神相印不能获得'
       '莎十丝太卫沃修伊樱尤羽月兹辛比奥斯丹塔雷玛玖玲克莉赫瓦特布莱艾朱利安希芭尔丽达卡恩努贾迪霍'
       '盼马尼皮弗兰钢村雨费丁格麦龙坎贝里多塞罗拉西亚\0\0埃昂巴兵伯草大道德狄顿方夫古哈吉加杰凯鲁洛纳妞诺帕佩琵普奇琪丘瑟')
assert len(PFX) == 224, len(PFX)
t2s = opencc.OpenCC('t2s')


def _load(name):
    return json.load(open(os.path.join(DATA, name), encoding='utf-8'))


def tokens(codes, glyph_char):
    out = []; i = 0
    while i < len(codes):
        c = codes[i]
        if c == 0x11 and i + 1 < len(codes):
            out.append('{11:%X}' % codes[i + 1]); i += 2; continue
        if c < 0x20:
            out.append('{%X}' % c)
        else:
            ch = glyph_char(c)
            out.append(ch if ch else '{?%X}' % c)
        i += 1
    return ''.join(out)


def decode_disc(srcdir, disc):
    if disc == 'sc1':
        M = _load('glyph_sc1cn.json')
    else:
        M = _load('glyph_sc2cn_to_tc.json'); M.update(_load('glyph_sc3cn_extra.json'))
    db = {}
    for f in sorted(os.listdir(srcdir)):
        if not f.startswith('X5'):
            continue
        a = x5.parse(open(os.path.join(srcdir, f), 'rb').read())
        main = a['main']; pre = a['prefix']

        def gc(c):
            if c < 0x100:
                ch = PFX[c - 0x20]
                return ch if ch != '\0' else None
            j = c - 0x100
            if j >= len(main):
                return None
            h = main[j].hex()
            return M.get(h)
        banks = []
        for bank in a['banks']:
            msgs = []
            for codes in bank:
                s = tokens(codes, gc)
                if disc != 'sc1':
                    s = t2s.convert(s)
                msgs.append(s)
            banks.append(msgs)
        db[f] = banks
    return db


if __name__ == '__main__':
    S = sys.argv[1]
    for disc in ('sc1', 'sc2', 'sc3'):
        db = decode_disc(os.path.join(S, disc + 'cn'), disc)
        json.dump(db, open(os.path.join(DATA, f'text_{disc}_zhs.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        bad = sum(m.count('{?') for f in db.values() for b in f for m in b)
        print(disc, len(db), 'files', sum(len(b) for f in db.values() for b in f), 'msgs, unknown tokens', bad)
