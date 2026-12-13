"""Premium disc menus (MODESEL.SPR, MOVIESEL.SPR, MOVSEL2.SPR: 320x224 RGB555) redrawn in Traditional Chinese.
usage: python pdmenu.py <dir with the Japanese .SPR files> <outdir>   -> <outdir>/<NAME>_tc.SPR (+ preview PNGs)"""
import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from scipy.ndimage import binary_dilation, gaussian_filter

W, H = 320, 224
FONT = 'C:/Windows/Fonts/msjhbd.ttc'


def load(p):
    d = np.frombuffer(open(p, 'rb').read(), dtype='>u2')[:W * H].reshape(H, W)
    return np.dstack([(d & 31) << 3, ((d >> 5) & 31) << 3, ((d >> 10) & 31) << 3]).astype(np.float64)


def save(rgb, p):
    q = np.clip(np.rint(rgb / 8.0), 0, 31).astype(np.uint16)
    d = 0x8000 | q[..., 0] | (q[..., 1] << 5) | (q[..., 2] << 10)
    open(p, 'wb').write(d.astype('>u2').tobytes())
    return d


def text_mask(rgb, rect, grow=2):
    """Pixels of the old label inside rect (x0, y0, x1, y1): white letters and their dark outline."""
    x0, y0, x1, y1 = rect
    lum = rgb.mean(2); sat = rgb.max(2) - rgb.min(2)
    m = np.zeros((H, W), bool)
    sub = (lum > 150) & (sat < 70) | (lum < 70)
    m[y0:y1, x0:x1] = sub[y0:y1, x0:x1]
    m = binary_dilation(m, iterations=grow)
    keep = np.zeros_like(m); keep[y0:y1, x0:x1] = True
    return m & keep


def fill_rows(rgb, rect, mask):
    """Brushed-metal buttons: per row, interpolate between the nearest clean pixels left and right."""
    x0, y0, x1, y1 = rect
    out = rgb.copy()
    for y in range(y0, y1):
        row = mask[y, x0:x1]
        if not row.any(): continue
        xs = np.arange(x0, x1)
        good = xs[~row]
        if len(good) < 2: continue
        for c in range(3):
            out[y, xs[row], c] = np.interp(xs[row], good, rgb[y, good, c])
    return out


def fill_smooth(rgb, mask, iters=400, tex_from=None):
    """Harmonic fill of the masked pixels, plus fine texture copied from tex_from=(dy) rows away."""
    out = rgb.copy()
    known = ~mask
    out[mask] = gaussian_filter(rgb * known[..., None], (6, 6, 0))[mask] / np.maximum(gaussian_filter(known * 1.0, 6)[mask], 1e-3)[:, None]
    for _ in range(iters):
        avg = (np.roll(out, 1, 0) + np.roll(out, -1, 0) + np.roll(out, 1, 1) + np.roll(out, -1, 1)) / 4
        out[mask] = avg[mask]
    if tex_from:
        hp = rgb - gaussian_filter(rgb, (1.5, 1.5, 0))
        src = np.roll(hp, tex_from, 0)          # rows tex_from above
        out[mask] += src[mask] * 0.9
    return out


def draw(rgb, items, outline=1, shadow=(1, 1), fill=(248, 248, 248), dark=(16, 12, 24)):
    """items: (text, cx, cy, size).  White bold letters, dark outline and drop shadow, like the originals."""
    S = 4
    big = Image.new('L', (W * S, H * S), 0); dr = ImageDraw.Draw(big)
    for text, cx, cy, size in items:
        f = ImageFont.truetype(FONT, size * S)
        bb = dr.textbbox((0, 0), text, font=f)
        dr.text((cx * S - (bb[0] + bb[2]) / 2, cy * S - (bb[1] + bb[3]) / 2), text, font=f, fill=255)
    tm = np.array(big.resize((W, H), Image.LANCZOS), dtype=np.float64) / 255
    tm = np.clip(tm * 1.1, 0, 1)
    ol = tm.copy()
    for _ in range(outline):
        ol = np.array(Image.fromarray((ol * 255).astype('uint8')).filter(ImageFilter.MaxFilter(3)), dtype=np.float64) / 255
    sh = np.roll(np.roll(ol, shadow[1], 0), shadow[0], 1)
    dark = np.array(dark, np.float64)
    out = rgb * (1 - sh[..., None] * 0.75) + dark * sh[..., None] * 0.75
    out = out * (1 - ol[..., None]) + dark * ol[..., None]
    return out * (1 - tm[..., None]) + np.array(fill, np.float64) * tm[..., None]


def modesel(rgb):
    boxes = [(24, 104), (120, 200), (216, 296)]
    rects = [(x0 + 3, 92, x1 - 2, 118) for x0, x1 in boxes] + [(x0 + 3, 176, x1 - 2, 214) for x0, x1 in boxes]
    for r in rects:
        m = text_mask(rgb, r)
        rgb = fill_smooth(rgb, m, tex_from=r[3] - r[1] + 2)
    labels = [('3D角色鑑賞', 106, 13), ('設定插畫集', 106, 14), ('特別戰鬥', 106, 14),
              (None, 0, 0), ('影片選擇', 203, 14), ('音樂鑑賞', 203, 14)]
    items = []
    for i, (t, cy, sz) in enumerate(labels):
        cx = (boxes[i % 3][0] + boxes[i % 3][1]) / 2
        if t:
            items.append((t, cx, cy, sz))
    # シナリオIII / バックアップデータ作成 -> 第三部 / 存檔製作 (two lines, kept above the box edge)
    cx = (boxes[0][0] + boxes[0][1]) / 2
    items += [('第三部', cx, 193, 12), ('存檔製作', cx, 206, 12)]
    return draw(rgb, items)


def moviesel(rgb):
    # buttons 発表会 / 連続再生 (brushed metal) and the prompt 鑑賞したいムービーを / 選んで下さい
    for r in ((159, 23, 226, 44), (240, 23, 306, 44)):
        m = np.zeros((H, W), bool); m[r[1]:r[3], r[0]:r[2]] = True     # whole label area, row by row
        rgb = fill_rows(rgb, (r[0] - 1, r[1], r[2] + 1, r[3]), m)
    r = (10, 54, 136, 90)
    rgb = fill_smooth(rgb, text_mask(rgb, r, grow=3))      # title above, video frame below: no texture source
    return draw(rgb, [('發表會', 192.5, 32.5, 12), ('連續播放', 272.5, 32.5, 12),
                      ('請選擇想欣賞', 72, 64, 12), ('的影片', 72, 79, 12)])


if __name__ == '__main__':
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for name, fn in (('MODESEL', modesel), ('MOVIESEL', moviesel), ('MOVSEL2', moviesel)):
        rgb = fn(load(os.path.join(src, name + '.SPR')))
        d = save(rgb, os.path.join(out, name + '_tc.SPR'))
        prev = np.dstack([(d & 31) << 3, ((d >> 5) & 31) << 3, ((d >> 10) & 31) << 3]).astype(np.uint8)
        Image.fromarray(prev).resize((W * 3, H * 3), Image.NEAREST).save(os.path.join(out, name + '_tc_preview.png'))
        print(name, 'ok')
