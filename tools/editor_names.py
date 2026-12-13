"""Generate JP / TC name tables for the save editor from the game text.
usage: python -X utf8 editor_names.py <scratch> <out_json>"""
import sys, os, json, pickle, unicodedata, re, x5
import xml.etree.ElementTree as ET
from jpkana import jchar
S, OUT = sys.argv[1].rstrip('/') + '/', sys.argv[2]
E = os.environ.get('SF3_EDITOR_SRC', 'H:/遊戲/SF3/SF3_Kronos_Editor/legacy_port') + '/SF3Edit.Resources.xml.'
GM = pickle.load(open(S + 'jp_glyphmap.pkl', 'rb'))
SCN = {'1': 'sc1', '2': 'sc2', '3': 'sc3', '4': 'pd'}

def vals(fn, tag):
    return sorted(set(int(e.get('value'), 16) for e in ET.parse(E + fn).iter(tag)))

def jpstr(d, m, miss):
    out = ''
    for c in m:
        if c < 0x20: continue
        if c < 0x100: out += jchar(c) or ''
        else:
            h = d['main'][c - 0x100][:24].hex()
            if h in GM: out += GM[h]
            else: out += '?'; miss.add(h)
    out = out.replace('゛', '\u3099').replace('゜', '\u309a').replace('゙', '\u3099').replace('゚', '\u309a')
    return unicodedata.normalize('NFC', out).strip()

def tcstr(s):
    return re.sub(r'\{[0-9A-F]+\}', '', s).strip()

res = {}
for n, disc in SCN.items():
    d = x5.parse(open(S + disc + 'jp/X5SHOP_T.BIN', 'rb').read())
    jf = [m for b in d['banks'] for m in b]
    db = json.load(open(f'../data/text_{disc}_zht.json', encoding='utf-8'))
    tf = [m for b in db['X5SHOP_T.BIN'] for m in b]
    base = dict(item=tf.index('青銅小刀') - 1, spell=tf.index('火焰') - 1,
                special=tf.index('會心一擊') - 1, cls=tf.index('劍士'))
    kinds = {'item': vals(f'items{n}.xml', 'item'), 'spell': vals(f'spells{n}.xml', 'spell'),
             'special': vals('specials.xml', 'special'),
             'cls': vals('characters12.xml' if n in '12' else 'characters3.xml', 'class')}
    miss = set(); r = {}
    for k, vs in kinds.items():
        r[k] = {}
        for v in vs:
            i = base[k] + v
            if v == 0 or i >= len(jf): continue
            j, t = jpstr(d, jf[i], miss), tcstr(tf[i])
            if j and t and t not in ('？？？', 'Reserve', '未設定'):
                r[k]['%d' % v] = [j, t]
    res[n] = r
    print(disc, base, {k: len(v) for k, v in r.items()}, 'missing glyphs', len(miss))
# class / special names are shared: take them from the premium disc (most complete); items, spells fall back to SC3
for n in '1234':
    for k in ('cls', 'special'):
        res[n][k] = dict(res['4'][k])
    for k in ('item', 'spell'):
        for v, t in res['3'][k].items():
            res[n][k].setdefault(v, t)

# one-byte name encodings: new TC table, old (有愛漢化) table, default names per scenario for auto detection
import opencc, collections
cc = opencc.OpenCC('s2tw')
newtab = json.load(open('../work/x5/prefix_table.json', encoding='utf-8'))
old = {}
for disc in ('sc1', 'sc2', 'sc3'):
    d = x5.parse(open(S + disc + 'cn/X5SHOP_T.BIN', 'rb').read()); cf = [m for b in d['banks'] for m in b]
    zf = [m for b in json.load(open(f'../data/text_{disc}_zhs.json', encoding='utf-8'))['X5SHOP_T.BIN'] for m in b]
    for c, z in zip(cf, zf):
        t = re.findall(r'\{[0-9A-F]+\}|.', z, re.S)
        if len(t) == len(c):
            for a, b in zip(c, t):
                if 0x20 <= a < 0x100 and len(b) == 1: old.setdefault(a, b)
oldtab = [cc.convert(old.get(a, '\0')) if a in old else '' for a in range(0x20, 0x100)]
FIX = {'台': '台'}
defaults = {}
for n, disc in SCN.items():
    def names(path, base):
        d = x5.parse(open(path, 'rb').read()); f = [m for b in d['banks'] for m in b]
        return [bytes(c for c in f[base + i] if 0x20 <= c < 0x100).hex() if all(c < 0x100 for c in f[base + i]) else '' for i in range(64)]
    tf = [m for b in json.load(open(f'../data/text_{disc}_zht.json', encoding='utf-8'))['X5SHOP_T.BIN'] for m in b]
    cb = tf.index('辛比歐斯')
    dd = {'jp': names(S + disc + 'jp/X5SHOP_T.BIN', cb), 'tc': names(f'../work/x5/{disc}/X5SHOP_T.BIN', cb)}
    if disc != 'pd':
        zf = [m for b in json.load(open(f'../data/text_{disc}_zhs.json', encoding='utf-8'))['X5SHOP_T.BIN'] for m in b]
        dd['old'] = names(S + disc + 'cn/X5SHOP_T.BIN', zf.index('辛比奥斯'))
    defaults[n] = dd
    print(disc, 'defaults', dd['jp'][:3], dd['tc'][:3], dd.get('old', [''])[:3])
res['tables'] = {'tc': newtab, 'old': oldtab}
res['defaults'] = defaults
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
