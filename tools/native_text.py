"""The wording of SF3-PC-Origin (the native PC version, https://github.com/Chienlin1014/SF3-PC-Origin) is the one this patch follows.

python native_text.py <SF3-PC-Origin folder>
    compares its lang/*.zh-TW.txt with data/text_*_zht.json and writes the differences to
    data/native_wording.json   {disc: {the patch's own text: the text to use}}
    data/native_fill.json      {disc: {"bank.message": {text: [files]}}}  messages the Chinese release left empty
    data/native_places.json    {disc: {"bank.message": {the text there: the text to use}}}  the Chinese release said several
                               Japanese sentences in the same words: where they are not all to be changed alike
then brings data/text_*_zht.json up to date.
Run again it changes nothing until the PC version's text does; which empty messages are filled is chosen once a file
(delete native_fill.json, and take text_*_zht.json back to before, to choose anew).
convert.py calls apply() at its end, once, on text without it: one text's new wording can be another's old one.  text_pd_zht.json has no such step of its own, so it is only changed here."""
import json, os, re, sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, '..', 'data')
DISCS = {'sc1': 'sc1jp', 'sc2': 'sc2jp', 'sc3': 'sc3jp', 'pd': 'scpjp'}
TESTS = {'Reserve', '未設定', '（測試順序）', '（商店測試）', '片頭動畫', 'LOGO畫面', '開始的老爺爺'}     # never shown: not worth the room
ROOM = 64760                            # the longest X5 file of the Japanese discs
KANA_PAGES = re.compile('漢字[一二]')         # the naming screen: the patch's pages hold hanzi, the PC version's are the disc's kana


def _path(n): return os.path.join(DATA, n)
def _load(p): return json.load(open(p, encoding='utf-8'))
def _dump(x, p): json.dump(x, open(p, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=0)


def apply(disc, db):
    """Puts the PC version's wording into {file: banks}; returns (changed, filled)."""
    words, fill = _load(_path('native_wording.json'))[disc], _load(_path('native_fill.json'))[disc]
    changed = filled = 0
    for banks in db.values():
        for b in banks:
            for i, t in enumerate(b):
                if t in words: b[i] = words[t]; changed += 1
    for k, texts in fill.items():
        bank, i = map(int, k.split('.'))
        for text, files in texts.items():
            for f in files:
                if not db[f][bank][i].strip(): db[f][bank][i] = text; filled += 1
    return changed + _placed(_load(_path('native_places.json')).get(disc, {}), db), filled


def _placed(places, db):
    """After the two others: one place of a text that stays, or becomes something else, elsewhere."""
    n = 0
    for k, w in places.items():
        b, i = map(int, k.split('.'))
        for banks in db.values():
            if b < len(banks) and i < len(banks[b]) and banks[b][i] in w: banks[b][i] = w[banks[b][i]]; n += 1
    return n


def fitting(job):
    """Of a file's empty messages the ones there is room for: first those that need the fewest new characters."""
    disc, f, banks, empty = job
    import build_x5
    B = build_x5.Builder(disc, os.path.join(HERE, '..', 'work', 'scratch')); build_x5.MAXSIZE = 1 << 30
    have = {c for b in banks for t in b for c in t}
    order = sorted(empty, key=lambda x: (len(set(re.sub(r'\{.*?\}', '', x[2])) - have), x[0], x[1]))

    def size(n):
        t = [list(b) for b in banks]
        for b, i, text in order[:n]: t[b][i] = text
        return len(B.build_file(f, t, []))
    lo, hi = 0, len(order)
    if size(hi) <= ROOM: lo = hi
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if size(mid) <= ROOM: lo = mid
        else: hi = mid
    return disc, f, order[:lo], len(order)


def read_native(path):
    out = {}; cur = None
    for l in open(path, encoding='utf-8').read().split('\n'):
        if l.startswith('['):
            cur = out.setdefault(l[1:-1].split(' ')[0], {})
        elif l and l[0] != ';':
            k, _, v = l.partition('=')
            cur[k] = v
    return out


def main(native):
    sys.path.insert(0, os.path.join(native, 'converter'))
    import build_x5, lang
    letter = {0x20 + i: c for i, c in enumerate(build_x5.prefix_table()[0]) if c}; code = {}
    for k, c in letter.items(): code.setdefault(c, k)
    there = lambda t: lang.show(lang.codes_of(t, code))             # a message as the PC version writes it

    def here(line):                                                # and back: a code's value is a code or a letter of its own
        def one(m):
            v = [int(x, 16) for x in m[1].split(':')]
            if v[0] == 0x11 and len(v) == 2: return '{11:%X}' % v[1]
            return '{%X}' % v[0] + ''.join('{%X}' % x if x < 0x20 else letter[x] for x in v[1:])
        t = re.sub(r'\{([0-9A-F:]+)\}', one, line)
        assert there(t) == line, line
        return t
    words = _load(_path('native_wording.json')) if os.path.exists(_path('native_wording.json')) else {}
    fill = _load(_path('native_fill.json')) if os.path.exists(_path('native_fill.json')) else {}
    places = _load(_path('native_places.json')) if os.path.exists(_path('native_places.json')) else {}
    for d in DISCS: fill.setdefault(d, {}); places.setdefault(d, {})
    done = {(d, f) for d in DISCS for v in fill[d].values() for files in v.values() for f in files}
    empty, texts = {}, {}
    for disc, name in DISCS.items():
        db = _load(_path('text_%s_zht.json' % disc)); L = read_native(os.path.join(native, 'lang', name + '.zh-TW.txt'))
        new = {}; w = words.setdefault(disc, {}); said = {}
        for f, banks in db.items():
            for b, bank in enumerate(banks):
                for i, t in enumerate(bank):
                    k = '%X' % (b << 8 | i); line = L[f].get(k, L['*'].get(k))
                    if KANA_PAGES.search(t): continue
                    if t.strip(): said.setdefault(t, {}).setdefault(t if there(t) == line else here(line), set()).add('%d.%d' % (b, i))
                    elif there(t) == line: continue
                    elif line not in TESTS and (disc, f) not in done:
                        empty.setdefault((disc, f), []).append((b, i, here(line)))
        for old, to in said.items():
            if len(to) == 1: new[old] = next(iter(to)); continue
            for t, at in to.items():
                for k in at:
                    assert sum(k in x for x in to.values()) == 1, ('one place, two texts', k, old)
                    if t != old: places[disc].setdefault(k, {})[old] = t
        new = {old: t for old, t in new.items() if old != t}
        for k, v in places[disc].items(): places[disc][k] = {new.get(o, o): new.get(t, t) for o, t in v.items()}
        for old, t in w.items(): w[old] = new.get(t, t)            # changed once before: still from the patch's own text
        for old, t in new.items(): w.setdefault(old, t)
        for v in fill[disc].values():
            for t in [t for t in v if t in new]: v.setdefault(new[t], []).extend(v.pop(t))
        for old in [o for o, t in w.items() if o == t]: del w[old]
        texts[disc] = {f: [[new.get(t, t) for t in b] for b in banks] for f, banks in db.items()}
        print(disc, len(new), 'texts changed,', sum(map(len, places[disc].values())), 'places of their own')
    with ProcessPoolExecutor(8) as p:
        for disc, f, some, of in p.map(fitting, [(d, f, texts[d][f], e) for (d, f), e in empty.items()]):
            for b, i, t in some: fill[disc].setdefault('%d.%d' % (b, i), {}).setdefault(t, []).append(f)
            if len(some) < of: print('%s %s: room for %d of %d empty messages' % (disc, f, len(some), of))
    _dump(words, _path('native_wording.json')); _dump(fill, _path('native_fill.json')); _dump(places, _path('native_places.json'))
    for disc, db in texts.items():
        for k, v in fill[disc].items():
            b, i = map(int, k.split('.'))
            for t, files in v.items():
                for f in files: db[f][b][i] = t
        _placed(places[disc], db)
        json.dump(db, open(_path('text_%s_zht.json' % disc), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)


if __name__ == '__main__':
    main(sys.argv[1])
