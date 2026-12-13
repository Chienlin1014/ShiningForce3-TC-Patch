"""Recognise the kanji glyphs of the Japanese discs: bitmap similarity to MS Gothic plus
co-occurrence with the aligned Chinese translation. usage: jpocr.py <scratch>"""
import sys, os, re, json, pickle, collections, numpy as np, x5, opencc
from PIL import Image, ImageDraw, ImageFont
S = sys.argv[1].rstrip('/') + '/'
t2jp = opencc.OpenCC('t2jp')
DB = {d: json.load(open(f'../data/text_{d}_zht.json', encoding='utf-8')) for d in ('sc1', 'sc2', 'sc3', 'pd')}
# --- pair JP glyph sets with TC character sets (unique messages only)
pairs = {}
for disc in ('sc1', 'sc2', 'sc3', 'pd'):
    for fn in sorted(os.listdir(S + disc + 'jp')):
        if not fn.startswith('X5') or fn not in DB[disc]: continue
        d = x5.parse(open(S + disc + 'jp/' + fn, 'rb').read()); tb = DB[disc][fn]
        for bi, b in enumerate(d['banks']):
            if bi >= len(tb) or len(tb[bi]) != len(b): continue
            for mi, m in enumerate(b):
                key = tuple(c if c < 0x100 else d['main'][c - 0x100][:24].hex() for c in m)
                if key in pairs: continue
                tc = re.sub(r'\{[0-9A-F]+\}', '', tb[bi][mi])
                pairs[key] = tc
print('unique paired messages', len(pairs))
gl_msgs = collections.defaultdict(list); charfreq = collections.Counter()
for key, tc in pairs.items():
    jtc = set(t2jp.convert(tc)) | set(tc)
    for ch in jtc: charfreq[ch] += 1
    for h in set(c for c in key if isinstance(c, str)): gl_msgs[h].append(jtc)
N = len(pairs)
# --- candidate set: JIS kanji
cands = []
for hi in list(range(0x88, 0xA0)) + list(range(0xE0, 0xEB)):
    for lo in list(range(0x40, 0x7F)) + list(range(0x80, 0xFD)):
        try: c = bytes([hi, lo]).decode('cp932')
        except Exception: continue
        if '\u4e00' <= c <= '\u9fff': cands.append(c)
cands += list('々〆ヶ')
CI = {c: i for i, c in enumerate(cands)}
def render_all(size):
    f = ImageFont.truetype('C:/Windows/Fonts/msgothic.ttc', size)
    arr = np.zeros((len(cands), 18, 18), bool)
    for i, c in enumerate(cands):
        im = Image.new('1', (18, 18), 0); ImageDraw.Draw(im).text((1, 1), c, font=f, fill=1)
        arr[i] = np.array(im)
    return arr
R = {12: render_all(12), 13: render_all(13)}
def garr(h): return np.array([[int(h[y*4:y*4+4], 16) >> (15 - x) & 1 for x in range(16)] for y in range(12)], bool)
def dil(a):
    b = a.copy()
    b[..., 1:, :] |= a[..., :-1, :]; b[..., :-1, :] |= a[..., 1:, :]
    b[..., :, 1:] |= a[..., :, :-1]; b[..., :, :-1] |= a[..., :, 1:]
    return b
W_NEAR = float(os.environ.get('W_NEAR', '0.4'))
PW = float(os.environ.get('PW', '0.35'))
RD = {k: dil(v) for k, v in R.items()}
RS = {k: v.sum((1, 2)) for k, v in R.items()}
def iou_all(g, size, idx):
    arr, arrd, asum = R[size][idx], RD[size][idx], RS[size][idx]
    best = np.zeros(len(idx))
    ys, xs = np.nonzero(g)
    if len(ys) == 0: return best
    gb = g[ys.min():ys.max()+1, xs.min():xs.max()+1]; H, W = gb.shape
    pad = np.zeros((H + 2, W + 2), bool); pad[1:-1, 1:-1] = gb; gd = dil(pad)
    gs = gb.sum()
    for dy in range(0, 19 - H):
        for dx in range(0, 19 - W):
            win = arr[:, dy:dy+H, dx:dx+W]
            ex = (win & gb).sum((1, 2))
            a = (arrd[:, dy:dy+H, dx:dx+W] & gb).sum((1, 2))          # glyph pixels near a font pixel
            y0, x0 = max(dy - 1, 0), max(dx - 1, 0)
            sub = arr[:, y0:dy+H+1, x0:dx+W+1]
            gdw = gd[y0 - (dy - 1):, x0 - (dx - 1):][:sub.shape[1], :sub.shape[2]]
            b = (sub & gdw).sum((1, 2))                                  # font pixels near a glyph pixel
            sc = (2 * ex + W_NEAR * (a + b - 2 * ex)) / (gs + asum)
            best = np.maximum(best, sc)
    return best
out = {}
items = list(gl_msgs.items())
if len(sys.argv) > 2 and sys.argv[2] == 'bench':
    gm = pickle.load(open(S + 'jp_glyphmap.pkl', 'rb')); items = [(h, m) for h, m in items if h in gm][:120]
import time; t0 = time.time()
for k, (h, ml) in enumerate(items):
    n = len(ml); co = collections.Counter()
    for s in ml: co.update(c for c in s if c in CI)
    prior = {c: (v / n) * min(1.0, 3 * v / max(charfreq[c], 1)) for c, v in co.items()}
    top = [c for c, _ in sorted(prior.items(), key=lambda t: -t[1])[:40]]
    g = garr(h)
    # 13px font glyphs are wider: decide by ink extent
    size = 13 if g[:, 13:].any() or g[11].any() else 12
    idx = np.arange(len(cands))
    sc = iou_all(g, size, idx)
    res = sorted(((float(s) + PW * prior.get(cands[i], 0), cands[i], float(s), prior.get(cands[i], 0)) for s, i in zip(sc, idx)), reverse=True)[:5]
    out[h] = (n, res)
    if k % 300 == 0: print(k, len(gl_msgs), flush=True)
print('time', time.time() - t0)
if len(sys.argv) > 2 and sys.argv[2] == 'bench':
    ok = sum(1 for h in out if out[h][1][0][1] == gm[h]); print('bench ok', ok, len(out))
    print([(gm[h], [(r[1], round(r[2], 2), round(r[3], 2)) for r in out[h][1][:3]]) for h in out if out[h][1][0][1] != gm[h]][:25])
else:
    pickle.dump(out, open(S + 'jpocr.pkl', 'wb'))
