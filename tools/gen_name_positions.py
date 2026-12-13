"""Positions of the enemy and special names (by Japanese name) -> data/name_positions.json.
Enemy entries are counted from the list's first entry (サラバンド兵), specials from 會心の一撃.
usage: python -X utf8 gen_name_positions.py <scratch>"""
import sys, os, json, csv, re, pickle, unicodedata
import x5
from jpkana import jchar
S = sys.argv[1].rstrip('/') + '/'
CSVP = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'names', '建議譯名_必殺技敵人.csv')
ocr = pickle.load(open(S + 'jpocr.pkl', 'rb')); man = pickle.load(open(S + 'jp_glyphmap.pkl', 'rb'))
GM = {h: (v[1][0][1] if v[1] else '■') for h, v in ocr.items()}; GM.update(man)
TOK = re.compile(r'\{[^}]*\}')


def jpstr(d, m):
    out = ''
    for c in m:
        if c < 0x20: continue
        out += (jchar(c) or '') if c < 0x100 else GM.get(d['main'][c - 0x100][:24].hex(), '■')
    out = out.replace('゛', '\u3099').replace('゜', '\u309a').replace('゙', '\u3099').replace('゚', '\u309a')
    return unicodedata.normalize('NFC', out).strip()


want = {}
for r in list(csv.reader(open(CSVP, encoding='utf-8-sig')))[1:]:
    if r[5]:
        want[(r[0], r[1])] = ([t for t in r[3].split(' / ')], r[4])
res = {}
for disc in ('sc1', 'sc2', 'sc3', 'pd'):
    d = x5.parse(open(S + disc + 'jp/X5SHOP_T.BIN', 'rb').read()); J = [jpstr(d, m) for b in d['banks'] for m in b]
    T = [TOK.sub('', m).strip() for b in json.load(open(f'../data/text_{disc}_zht.json', encoding='utf-8'))['X5SHOP_T.BIN'] for m in b]
    cls = T.index('劍士'); sp = T.index('會心一擊')
    en0 = J.index('サラバンド兵', cls) if 'サラバンド兵' in J[cls:sp] else \
        max(i for i in range(cls, sp) if J[i] == '???' and J[i - 1] == 'はずす') + 1
    out = dict(enemy=[], special=[], enemy_from_class=en0 - cls, special_from_class=sp - cls)
    for i in range(en0, sp - 1):
        w = want.get(('敵人', J[i]))
        if w: out['enemy'].append([i - en0, w[0], w[1]])
    for i in range(sp, min(sp + 260, len(J))):
        w = want.get(('必殺技', J[i]))
        if w: out['special'].append([i - sp, w[0], w[1]])
    res[disc] = out
    print(disc, {k: (len(v) if isinstance(v, list) else v) for k, v in out.items()})
json.dump(res, open('../data/name_positions.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
