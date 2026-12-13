"""Re-draw the chapter title cards (STTL1.SPR, 8 frames of 288x96 RGB555) in Traditional Chinese.
Frame 0 is not a card; frames 1-7 are chapters (SC1/SC2 frame 7 is the original Japanese advert, kept)."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FR = 288, 96, 27648

# per disc: title band rows, glyph height, pitch, font, fill grey, halo strength/radius
STYLE = {
    'sc1': dict(top=55, bot=72, size=19, pitch=21, font='msjhbd.ttc', fill=244, halo=1.0, rad=2.6, frames=range(1, 7)),
    'sc2': dict(top=51, bot=67, size=18, pitch=23, font='msjh.ttc', fill=236, halo=0.9, rad=2.2, frames=range(1, 7)),
    'sc3': dict(top=56, bot=72, size=18, pitch=23, font='msjhbd.ttc', fill=232, halo=0.95, rad=2.4, frames=range(1, 8)),
}


def to_rgb(a):
    return np.dstack([(a & 31) << 3, ((a >> 5) & 31) << 3, ((a >> 10) & 31) << 3]).astype(np.float64)


def to_555(rgb):
    q = np.clip(np.rint(rgb / 8.0), 0, 31).astype(np.uint16)
    return 0x8000 | q[..., 0] | (q[..., 1] << 5) | (q[..., 2] << 10)


def frames(data):
    d = np.frombuffer(data, dtype='>u2')
    return [d[f * FR:(f + 1) * FR].reshape(H, W).copy() for f in range(len(d) // FR)]


def clean_band(rgb, y0, y1):
    """Replace rows y0..y1 with a plausible parchment: vertical interpolation of the rows just
    outside the band plus fine texture borrowed from the rows below."""
    out = rgb.copy()
    a = rgb[y0 - 1]; b = rgb[y1 + 1]
    hgt = y1 - y0 + 1
    src_rows = list(range(y1 + 2, min(H - 4, y1 + 2 + hgt)))
    tex = np.stack([rgb[r] for r in src_rows]) if src_rows else np.zeros((1, W, 3))
    tex_lp = np.array(Image.fromarray(np.clip(tex, 0, 255).astype('uint8')).filter(ImageFilter.GaussianBlur(3)), dtype=np.float64)
    hp = tex - tex_lp
    for i, y in enumerate(range(y0, y1 + 1)):
        t = (i + 1) / (hgt + 1)
        base = a * (1 - t) + b * t
        out[y] = base + np.roll(hp[i % len(hp)], 41 * (i // len(hp)) + 13 * (i % 3), axis=0)
    # soften the interpolated base horizontally a little
    blk = Image.fromarray(np.clip(out[y0:y1 + 1], 0, 255).astype('uint8')).filter(ImageFilter.GaussianBlur(0.6))
    out[y0:y1 + 1] = np.array(blk, dtype=np.float64)
    return out


def draw_title(rgb, text, st):
    S = 4
    f = ImageFont.truetype('C:/Windows/Fonts/' + st['font'], st['size'] * S)
    n = len(text); pitch = st['pitch']
    if n * pitch > W - 24:                      # long titles: tighten the pitch
        pitch = (W - 24) // n
    width = (n - 1) * pitch + st['size']
    x0 = (W - width) / 2.0
    big = Image.new('L', (W * S, H * S), 0); dr = ImageDraw.Draw(big)
    cy = (st['top'] + st['bot']) / 2.0
    for i, ch in enumerate(text):
        bb = dr.textbbox((0, 0), ch, font=f)
        cx = x0 + i * pitch + st['size'] / 2.0
        dr.text((cx * S - (bb[0] + bb[2]) / 2, cy * S - (bb[1] + bb[3]) / 2), ch, font=f, fill=255)
    mask = np.array(big.resize((W, H), Image.LANCZOS), dtype=np.float64) / 255.0
    mask = np.clip(mask * 1.15, 0, 1)
    # dark halo: dilated + blurred mask
    hal = Image.fromarray((mask * 255).astype('uint8')).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(st['rad']))
    hal = np.clip(np.array(hal, dtype=np.float64) / 255.0 * 2.2, 0, 1) * st['halo']
    dark = np.array([16, 10, 6], np.float64)
    out = rgb * (1 - hal[..., None]) + dark * hal[..., None]
    fill = np.array([st['fill']] * 3, np.float64)
    out = out * (1 - mask[..., None]) + fill * mask[..., None]
    return out


def build(cn_data, titles, disc):
    """cn_data: CN STTL1.SPR bytes; titles: {frame: TC title}.  Returns new STTL1.SPR bytes."""
    st = STYLE[disc]
    fr = frames(cn_data)
    y0, y1 = st['top'] - 7, st['bot'] + 7
    for f, text in titles.items():
        rgb = to_rgb(fr[f])
        rgb = clean_band(rgb, y0, y1)
        rgb = draw_title(rgb, text, st)
        new = to_555(rgb)
        keep = (fr[f] & 0x8000) == 0              # never touch transparent pixels
        new[keep] = fr[f][keep]
        fr[f] = new
    return b''.join(x.astype('>u2').tobytes() for x in fr)
