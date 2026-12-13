"""Pair Japanese and Traditional Chinese messages and flag likely translation problems.
usage: review.py <scratch> <out_dir>"""
import sys, os, re, json, csv, pickle, collections, unicodedata, x5, opencc
from jpkana import jchar
S = sys.argv[1].rstrip('/') + '/'; OUT = sys.argv[2]
ocr = pickle.load(open(S + 'jpocr.pkl', 'rb')); man = pickle.load(open(S + 'jp_glyphmap.pkl', 'rb'))
GM = {h: (v[1][0][1] if v[1] else '■') for h, v in ocr.items()}; GM.update(man)
s2tw = opencc.OpenCC('s2tw')
def jp_text(d, m):
    out = []; skip = False
    for k, c in enumerate(m):
        if skip: skip = False; continue
        if c == 0x11 and k + 1 < len(m): out.append('{11:%X}' % m[k + 1]); skip = True
        elif c < 0x20: out.append('{%X}' % c)
        elif c < 0x100: out.append(jchar(c) or '・')
        else: out.append(GM.get(d['main'][c - 0x100][:24].hex(), '■'))
    t = ''.join(out).replace('゙', '\u3099').replace('゚', '\u309a')
    return unicodedata.normalize('NFC', t)
rows = []; seen = set()
for disc in ('sc1', 'sc2', 'sc3', 'pd'):
    db = json.load(open(f'../data/text_{disc}_zht.json', encoding='utf-8'))
    for fn in sorted(os.listdir(S + disc + 'jp')):
        if not fn.startswith('X5') or fn not in db: continue
        d = x5.parse(open(S + disc + 'jp/' + fn, 'rb').read())
        for bi, b in enumerate(d['banks']):
            if bi >= len(db[fn]) or len(db[fn][bi]) != len(b): continue
            for mi, m in enumerate(b):
                key = tuple(c if c < 0x100 else d['main'][c - 0x100][:24].hex() for c in m)
                tc = db[fn][bi][mi]
                if (key, tc) in seen: continue
                seen.add((key, tc))
                rows.append(dict(disc=disc, file=fn, bank=bi, msg=mi, jp=jp_text(d, m), tc=tc))
print('unique pairs', len(rows))
names = [r for r in csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'names', '人名地名對照_全三部.csv'), encoding='utf-8-sig'))]
CTRL = re.compile(r'\{[0-9A-F:]+\}')
flags = collections.defaultdict(list)
for r in rows:
    jp, tc = r['jp'], r['tc']
    jc, tcc = CTRL.findall(jp), CTRL.findall(tc)
    if collections.Counter(x for x in jc if x not in ('{A}', '{1E}', '{D}')) != collections.Counter(x for x in tcc if x not in ('{A}', '{1E}', '{D}')):
        flags['控制碼不一致'].append(r)
    jb, tb = CTRL.sub('', jp), CTRL.sub('', tc)
    for n in names:
        if n['日文原名'] and n['日文原名'] in jb and n['建議台灣譯名'] and n['建議台灣譯名'] not in tb:
            r = dict(r, note=f"{n['日文原名']}→{n['建議台灣譯名']}"); flags['人名地名未出現'].append(r); break
    dj = re.findall(r'\d+', unicodedata.normalize('NFKC', jb)); dt = re.findall(r'\d+', unicodedata.normalize('NFKC', tb))
    if sorted(dj) != sorted(dt): flags['數字不一致'].append(r)
    if len(jb) >= 24 and len(tb) < len(jb) * 0.3: flags['譯文過短'].append(r)
    if re.search(r'[ぁ-んァ-ヶ]', tb): flags['譯文含假名'].append(r)
    if s2tw.convert(tb) != tb: flags['疑似簡體字'].append(dict(r, note=''.join(a for a, b in zip(tb, s2tw.convert(tb)) if a != b)))
    if jb.strip() and not tb.strip(): flags['譯文空白'].append(r)
    pj = sorted(re.findall(r'\{11:([0-9A-F]+)\}', jp)); pt = sorted(re.findall(r'\{11:([0-9A-F]+)\}', tc))
    if tb.strip() and pj != pt: flags['人物代碼不一致'].append(dict(r, note=f'{pj}->{pt}'))
    if tb.strip() and re.search(r'(ない|ません|なかった|ねえ|ぬ[^い]|ず[にとも]|無理|ダメ|だめ)', jb) and not re.search(r'[不沒別無未非莫勿免禁拒否難]', tb):
        flags['否定語意存疑'].append(r)
os.makedirs(OUT, exist_ok=True)
json.dump(rows, open(OUT + '/pairs.json', 'w', encoding='utf-8'), ensure_ascii=False)
for k, v in flags.items():
    print(k, len(v))
    with open(f'{OUT}/flag_{k}.tsv', 'w', encoding='utf-8') as f:
        for r in v: f.write(f"{r['disc']}\t{r['file']}\t{r['bank']}\t{r['msg']}\t{r.get('note','')}\t{r['jp']}\t{r['tc']}\n")
