"""Premium disc text: messages identical to SC3 / SC2 Japanese messages reuse their Chinese text,
the rest come from data/pd_tc.json.  usage: build_pd_text.py <scratch>"""
import sys, os, json, pickle, hashlib, x5
S = sys.argv[1].rstrip('/') + '/'
def sig(d, codes):
    return tuple(c if c < 0x100 else hashlib.md5(d['main'][c - 0x100][:24]).hexdigest()[:12] for c in codes)
idx = {}
for disc in ('sc3', 'sc2'):
    db = json.load(open(f'../data/text_{disc}_zht.json', encoding='utf-8'))
    for fn in sorted(os.listdir(S + disc + 'jp')):
        if not fn.startswith('X5') or fn not in db: continue
        d = x5.parse(open(S + disc + 'jp/' + fn, 'rb').read())
        for bi, b in enumerate(d['banks']):
            if bi >= len(db[fn]) or len(db[fn][bi]) != len(b): continue
            for mi, m in enumerate(b):
                idx.setdefault(sig(d, m), db[fn][bi][mi])
keys = pickle.load(open(S + 'pd_un_keys.pkl', 'rb'))
tc = json.load(open('../data/pd_tc.json', encoding='utf-8'))
from convert import apply_items, fix_positional
un = {s: apply_items(tc[k]) for k, (s, fn, bi, mi) in enumerate(keys)}
out = {}
for fn in sorted(os.listdir(S + 'pdjp')):
    if not fn.startswith('X5'): continue
    d = x5.parse(open(S + 'pdjp/' + fn, 'rb').read())
    out[fn] = [[un.get(sig(d, m), idx.get(sig(d, m))) for m in b] for b in d['banks']]
    assert all(m is not None for b in out[fn] for m in b), fn
    # messages shared with SC3 / SC2 are already converted: only the PD-only ones
    fix_positional(out[fn], 'pd', {(bi, mi) for bi, b in enumerate(d['banks']) for mi, m in enumerate(b) if sig(d, m) in un})
json.dump(out, open('../data/text_pd_zht.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
old = json.load(open(S + 'text_pd_zht.json', encoding='utf-8'))
ch = sum(1 for f in out for a, b in zip(out[f], old[f]) for x, y in zip(a, b) if x != y)
print('pd messages', sum(len(b) for f in out.values() for b in f), 'changed', ch)
