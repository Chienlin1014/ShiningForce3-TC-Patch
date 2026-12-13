"""SC2 title logo (LOGO.SPR, 320x224 RGB555): replace the simplified 击 of 被狙击的神子 with 擊."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 320, 224


def _rgb(d):
    return np.dstack([(d & 31) << 3, ((d >> 5) & 31) << 3, ((d >> 10) & 31) << 3]).astype(np.float64)


def _555(rgb):
    q = np.clip(np.rint(rgb / 8.0), 0, 31).astype(np.uint16)
    return 0x8000 | q[..., 0] | (q[..., 1] << 5) | (q[..., 2] << 10)


def _stoneish(rgb):
    mx = rgb.max(2); mn = rgb.min(2)
    return ((mx - mn) < 40) & (mx > 70)


def _dark(rgb):
    return rgb.max(2) < 60


def fix_sc2(data, cell=(134, 109, 164, 137), src_dx=-29, ch='擊'):
    d = np.frombuffer(data, dtype='>u2').copy()
    img = d[:W * H].reshape(H, W)
    rgb = _rgb(img)
    x0, y0, x1, y1 = cell
    sub = rgb[y0:y1, x0:x1]
    old = _stoneish(sub) | _dark(sub)
    # new glyph mask (bold font, drawn at 4x then reduced)
    S = 4; cw, chh = x1 - x0, y1 - y0
    f = ImageFont.truetype('C:/Windows/Fonts/msjhbd.ttc', int(chh * 1.0) * S)
    big = Image.new('L', (cw * S, chh * S), 0); dr = ImageDraw.Draw(big)
    bb = dr.textbbox((0, 0), ch, font=f)
    dr.text(((cw * S - (bb[0] + bb[2])) / 2, (chh * S - (bb[1] + bb[3])) / 2), ch, font=f, fill=255,
            stroke_width=int(0.25 * S), stroke_fill=255)
    m = np.array(big.resize((cw, chh), Image.LANCZOS), dtype=np.float64) / 255.0
    glyph = m > 0.5
    outline = np.array(Image.fromarray((glyph * 255).astype('uint8')).filter(ImageFilter.MaxFilter(3))) > 0
    # stone texture taken from the neighbouring character
    src = rgb[y0:y1, x0 + src_dx:x1 + src_dx]
    sm = _stoneish(src)
    mean = src[sm].mean(0) if sm.any() else np.array([150, 150, 150.])
    tex = np.where(sm[..., None], src, mean)
    # bevel: light from top-left
    g = glyph.astype(np.float64)
    up = np.roll(g, 1, 0); lf = np.roll(g, 1, 1); dn = np.roll(g, -1, 0); rt = np.roll(g, -1, 1)
    light = ((up == 0) | (lf == 0)) & glyph
    shade = ((dn == 0) | (rt == 0)) & glyph & ~light
    out = sub.copy()
    # pixels of the old glyph not covered by the new outline: fill from surroundings
    hole = old & ~outline
    known = ~(old | outline)
    fill = out.copy()
    for _ in range(40):
        acc = np.zeros_like(fill); cnt = np.zeros(fill.shape[:2])
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            k = np.roll(known, (dy, dx), (0, 1)); v = np.roll(fill, (dy, dx), (0, 1))
            acc += v * k[..., None]; cnt += k
        upd = hole & (cnt > 0) & ~known
        fill[upd] = acc[upd] / cnt[upd][:, None]
        known = known | upd
    out[hole] = fill[hole]
    out[outline] = np.array([8, 8, 10.])
    stone = tex.copy()
    stone[light] = np.clip(stone[light] * 1.25 + 20, 0, 248)
    stone[shade] = stone[shade] * 0.6
    out[glyph] = stone[glyph]
    rgb[y0:y1, x0:x1] = out
    new = _555(rgb)
    d[:W * H] = new.reshape(-1)
    return d.astype('>u2').tobytes()
