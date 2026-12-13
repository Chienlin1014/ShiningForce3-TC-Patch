"""Shining Force III X5*.BIN text container: parse and rebuild.

Two layouts:
  sc1 : header 9 words  (w0 font[prefix+main, 28B entries], w3 tree table, w6 bank table)
  sc2 : header 10 words (w0 prefix font 26B entries, w3 main font 24B entries, w6 tree table, w9 bank table)
Text: per message a length byte L, then L bytes of bitstream.  Bitstream = context Huffman
(context = previous output byte, reset to 0 per message), output = big-endian 16-bit codes
terminated by 0x0000.  Trees are pre-order, bit 1 = leaf, 0 = internal; leaves in a separate list.
"""
import struct, heapq, itertools

BASE = 0x200000


def _p(d, o):
    return struct.unpack_from('>I', d, o)[0] - BASE


class _Bits:
    __slots__ = ('d', 'p')

    def __init__(s, d, pos):
        s.d = d; s.p = pos * 8

    def bit(s):
        b = (s.d[s.p >> 3] >> (7 - (s.p & 7))) & 1; s.p += 1; return b


def _tree(d, leaf_off, tree_off):
    br = _Bits(d, tree_off); it = iter(d[leaf_off:])

    def node():
        if br.bit():
            return next(it)
        l = node(); r = node(); return (l, r)
    return node()


def layout_of(d):
    w = [_p(d, i * 4) for i in range(10)]
    if w[1] == -BASE and 0 <= w[9] < len(d):
        return 'sc2'
    return 'sc1'


def parse(d):
    """Return dict(layout, banks=[[codes,...],...], prefix=[bytes]*224, main=[bytes], hdr=...)."""
    lay = layout_of(d)
    w = [_p(d, i * 4) for i in range(10)]
    if lay == 'sc2':
        pre, mn, tt, bt = w[0], w[3], w[6], w[9]
    else:
        pre, mn, tt, bt = w[0], w[0] + 224 * 28, w[3], w[6]
    trees = []
    for c in range(256):
        try:
            trees.append(_tree(d, _p(d, tt + c * 8), _p(d, tt + c * 8 + 4)))
        except Exception:
            trees.append(None)
    struct_offs = [x for x in (tt, bt, pre, len(d)) if x > bt]
    nb = min(16, (min(struct_offs) - bt) // 4)
    starts = [_p(d, bt + i * 4) for i in range(nb)]
    # bank table may run into following data: keep only entries that look like bank starts
    valid = []
    for s in starts:
        if 0 <= s < len(d) and s not in (tt, bt, pre):
            valid.append(s)
        else:
            break
    lim = min(x for x in (tt, bt, pre, len(d)) if x > max(valid))
    banks = []
    for i, s in enumerate(valid):
        e = valid[i + 1] if i + 1 < len(valid) else lim
        pos = s; msgs = []
        while pos < e:
            L = d[pos]
            if L == 0:
                break
            msgs.append(_decode(d, trees, pos + 1))
            pos += 1 + L
        banks.append(msgs)
    if lay == 'sc2':
        prefix = [d[pre + i * 26: pre + i * 26 + 26] for i in range(224)]
        ends = sorted(x for x in (tt, bt, len(d)) if x > mn)
        main = [d[k:k + 24] for k in range(mn, ends[0] - 23, 24)]
    else:
        ends = sorted(x for x in (tt, bt, len(d)) if x > pre)
        ents = [d[k:k + 28] for k in range(pre, ends[0] - 27, 28)]
        prefix, main = ents[:224], ents[224:]
    return dict(layout=lay, banks=banks, prefix=prefix, main=main)


def _decode(d, trees, pos):
    br = _Bits(d, pos); out = []; ctx = 0
    while True:
        t = trees[ctx]
        while isinstance(t, tuple):
            t = t[br.bit()]
        out.append(t); ctx = t
        if len(out) % 2 == 0 and out[-2] == 0 and out[-1] == 0:
            break
        if len(out) > 4000:
            raise ValueError('runaway message')
    codes = [out[i] << 8 | out[i + 1] for i in range(0, len(out) - 2, 2)]
    return codes


# ---------------------------------------------------------------- building

def _huffman(freq):
    """freq: {byte: count} (>=2 symbols) -> tree tuple (deterministic)."""
    cnt = itertools.count()
    h = [(f, next(cnt), s) for s, f in sorted(freq.items())]
    heapq.heapify(h)
    while len(h) > 1:
        f1, _, a = heapq.heappop(h); f2, _, b = heapq.heappop(h)
        heapq.heappush(h, (f1 + f2, next(cnt), (a, b)))
    return h[0][2]


def _limit_depth(freq, maxd=24):
    # flatten very skewed distributions so no code exceeds maxd bits
    t = _huffman(freq)
    while _depth(t) > maxd:
        freq = {k: (v + 1) // 2 + 1 for k, v in freq.items()}
        t = _huffman(freq)
    return t


def _depth(t):
    return 0 if not isinstance(t, tuple) else 1 + max(_depth(t[0]), _depth(t[1]))


def _serial(t):
    bits = []; leaves = []

    def walk(n):
        if isinstance(n, tuple):
            bits.append(0); walk(n[0]); walk(n[1])
        else:
            bits.append(1); leaves.append(n)
    walk(t)
    by = bytearray((len(bits) + 7) // 8)
    for i, b in enumerate(bits):
        if b:
            by[i >> 3] |= 0x80 >> (i & 7)
    return bytes(leaves), bytes(by)


def _codes(t):
    cb = {}

    def walk(n, path):
        if isinstance(n, tuple):
            walk(n[0], path + '0'); walk(n[1], path + '1')
        else:
            cb[n] = path
    walk(t, '')
    return cb


def _align(b, a=4):
    while len(b) % a:
        b.append(0)


def _tree_cost_bytes(t):
    lv, bits = _serial(t)
    return len(lv) + len(bits)


def _choose_trees(freq):
    """Per context: own Huffman tree, or reuse an already chosen tree covering its symbols
    when that costs fewer bits overall (trees are shared through the pointer table)."""
    trees = [None] * 256; pool = []   # pool: (tree, codebook)
    order = sorted(range(256), key=lambda c: -sum(freq[c].values()))
    for c in order:
        f = freq[c]
        if len(f) == 0:
            continue
        g = f if len(f) > 1 else {next(iter(f)): 2, (0 if next(iter(f)) else 1): 1}
        own = _limit_depth(g); ocb = _codes(own)
        best = sum(n * len(ocb[k]) for k, n in f.items()) + 8 * _tree_cost_bytes(own); pick = None
        for i, (t, cb) in enumerate(pool):
            if all(k in cb for k in f):
                cost = sum(n * len(cb[k]) for k, n in f.items())
                if cost < best:
                    best = cost; pick = i
        if pick is None:
            pool.append((own, ocb)); trees[c] = own
        else:
            trees[c] = pool[pick][0]
    filler = pool[0][0] if pool else _huffman({0: 1, 1: 1})
    return [t if t is not None else filler for t in trees]


def build(layout, banks, prefix, main, max_msg=255):
    """banks: list of list of code lists (without terminator). Returns bytes."""
    msgs_b = []
    freq = [dict() for _ in range(256)]
    for bank in banks:
        for codes in bank:
            seq = []
            for c in list(codes) + [0]:
                seq += [c >> 8, c & 255]
            ctx = 0
            for b in seq:
                freq[ctx][b] = freq[ctx].get(b, 0) + 1; ctx = b
            msgs_b.append(seq)
    trees = _choose_trees(freq)
    cbs = [_codes(t) for t in trees]
    hdr_words = 10 if layout == 'sc2' else 9
    out = bytearray(hdr_words * 4)
    tree_ptr = []; seen = {}
    for t in trees:
        lv, bits = _serial(t)
        if (lv, bits) in seen:
            tree_ptr.append(seen[(lv, bits)]); continue
        lo = len(out); out += lv
        to = len(out); out += bits
        seen[(lv, bits)] = (lo, to); tree_ptr.append((lo, to))
    bank_ptr = []
    for bank in banks:
        _align(out)
        bank_ptr.append(len(out))
        for codes in bank:
            seq = []
            for c in list(codes) + [0]:
                seq += [c >> 8, c & 255]
            ctx = 0; s = []
            for b in seq:
                s.append(cbs[ctx][b]); ctx = b
            s = ''.join(s)
            n = (len(s) + 7) // 8
            if n > max_msg:
                raise ValueError('message too long (%d bytes)' % n)
            v = int(s, 2) << (n * 8 - len(s)) if s else 0
            out.append(n); out += v.to_bytes(n, 'big')
    _align(out)
    tt = len(out)
    for lo, to in tree_ptr:
        out += struct.pack('>II', lo + BASE, to + BASE)
    bt = len(out)
    for p in bank_ptr:
        out += struct.pack('>I', p + BASE)
    pre = len(out)
    if layout == 'sc2':
        for e in prefix:
            assert len(e) == 26; out += e
        mn = len(out)
        for e in main:
            assert len(e) == 24; out += e
        struct.pack_into('>I', out, 0x00, pre + BASE)
        struct.pack_into('>I', out, 0x0C, mn + BASE)
        struct.pack_into('>I', out, 0x18, tt + BASE)
        struct.pack_into('>I', out, 0x24, bt + BASE)
    else:
        for e in list(prefix) + list(main):
            assert len(e) == 28; out += e
        struct.pack_into('>I', out, 0x00, pre + BASE)
        struct.pack_into('>I', out, 0x0C, tt + BASE)
        struct.pack_into('>I', out, 0x18, bt + BASE)
    return bytes(out)
