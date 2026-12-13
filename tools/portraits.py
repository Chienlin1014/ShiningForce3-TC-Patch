"""Scenario 3: take the redrawn third-class portraits from the player's own Premium Disc.

Nothing of the art is shipped with the patch: the manifest only says which pieces to take and carries SHA-1
sums of the files involved, so a wrong or modified disc is refused instead of producing a broken image.

  FACE64?.DAT   status-screen portraits, 64x64 RGB555, 8192 bytes each; the listed blocks are copied.
  KAO###.DAT    talk portraits, three sub-images; the first two are the same on both discs, so the whole
                Premium Disc file is taken.
  FACE32?.DAT   small portraits: 256 big-endian offsets (0xFFFFFFFF = none), a 256-colour RGB555 palette at
                0x400, then 32x32 8-bit images.  A/B/C hold characters 0-19 / 20-39 / 40-59 (the save screen
                uses them), D all of them.  The Premium Disc redrew most of these only in D, so every target
                takes its picture from the Premium Disc's FACE32D ('face32_src').  Every file has its own
                palette: the picture is mapped to the nearest colour of the Scenario 3 palette and compressed
                again.

Image compression (FACE32): a 16-bit control word, read from the top bit down, then 16 items of one 16-bit
word each.  Bit 0: the word is two pixels.  Bit 1: the word is a back reference, distance = word >> 5 words,
length = (word & 31) + 2 words; distance 0 ends the image.  The Premium Disc keeps some files uncompressed
(the offsets are then 0x400 apart and the data does not decode to 512 words), which is read as is.
"""
import hashlib
import struct

FACE32_WORDS = 512                              # 32 x 32 pixels, two per word


class PortraitError(Exception):
    pass


def sha1(b):
    return hashlib.sha1(b).hexdigest()


def unpack32(src, pos, limit):
    """Decode one compressed small portrait at pos; returns the 1024 pixels, or None if it does not decode."""
    out = []
    try:
        while True:
            ctrl = struct.unpack_from('>H', src, pos)[0]; pos += 2
            for bit in range(15, -1, -1):
                w = struct.unpack_from('>H', src, pos)[0]; pos += 2
                if ctrl >> bit & 1:
                    dist = w >> 5
                    if dist == 0:
                        if len(out) != FACE32_WORDS or pos > limit:
                            return None
                        return struct.pack('>512H', *out)
                    if dist > len(out):
                        return None
                    for _ in range((w & 31) + 2):
                        out.append(out[-dist])
                else:
                    out.append(w)
                if len(out) > FACE32_WORDS:
                    return None
    except struct.error:
        return None


def pack32(pixels):
    """Compress 1024 pixels: at every word the longest earlier match (nearest distance on ties), else a literal."""
    w = struct.unpack('>512H', pixels)
    items = []
    i = 0
    while i < len(w):
        best_d, best_n = 0, 0
        for dist in range(1, min(i, 2047) + 1):
            n = 0
            while n < 33 and i + n < len(w) and w[i + n] == w[i + n - dist]:
                n += 1
            if n > best_n:
                best_d, best_n = dist, n
        if best_n >= 2:
            items.append((1, best_d << 5 | (best_n - 2))); i += best_n
        else:
            items.append((0, w[i])); i += 1
    items.append((1, 0))
    out = bytearray()
    for k in range(0, len(items), 16):
        grp = items[k:k + 16]
        ctrl = 0
        for j, (flag, _) in enumerate(grp):
            ctrl |= flag << (15 - j)
        out += struct.pack('>H', ctrl)
        for _, v in grp:
            out += struct.pack('>H', v)
    return bytes(out)


def read32(data):
    """-> (offset table, palette, {slot: (start, end, pixels)})"""
    table = list(struct.unpack_from('>256I', data, 0))
    pal = struct.unpack_from('>256H', data, 0x400)
    starts = sorted(set(o for o in table if o != 0xFFFFFFFF))
    ends = {o: (starts[k + 1] if k + 1 < len(starts) else len(data)) for k, o in enumerate(starts)}
    imgs = {}
    for slot, o in enumerate(table):
        if o == 0xFFFFFFFF:
            continue
        px = unpack32(data, o, ends[o])
        if px is None:
            if ends[o] - o < 0x400:
                raise PortraitError('小頭像資料無法解讀')
            px = data[o:o + 0x400]                     # stored uncompressed
        imgs[slot] = (o, ends[o], px)
    return table, pal, imgs


def remap(px, src_pal, dst_pal):
    """Pixels in src_pal -> nearest colour of dst_pal (index 0 is the transparent colour and stays 0)."""
    def rgb(v):
        return v & 31, (v >> 5) & 31, (v >> 10) & 31
    dst = [rgb(v) for v in dst_pal]
    cache = {}
    out = bytearray(len(px))
    for i, b in enumerate(px):
        if b == 0:
            continue
        if b not in cache:
            r, g, bl = rgb(src_pal[b])
            best, best_e = 1, None
            for k in range(1, 256):
                e = (dst[k][0] - r) ** 2 + (dst[k][1] - g) ** 2 + (dst[k][2] - bl) ** 2
                if best_e is None or e < best_e:
                    best, best_e = k, e
            cache[b] = best
        out[i] = cache[b]
    return bytes(out)


def replace32(dst, src, slots):
    """Scenario 3 small-portrait file dst with the given slots taken from the Premium Disc file src."""
    table, pal, imgs = read32(dst)
    _, spal, simgs = read32(src)
    new = {s: pack32(remap(simgs[s][2], spal, pal)) for s in slots}
    out = bytearray(dst[:0x600])
    pos = {}
    for o in sorted(set(o for o in table if o != 0xFFFFFFFF)):
        slot = table.index(o)
        pos[o] = len(out)
        if slot in new:
            out += new[slot]
        else:
            out += dst[o:imgs[slot][1]]
    for slot, o in enumerate(table):
        if o != 0xFFFFFFFF:
            struct.pack_into('>I', out, slot * 4, pos[o])
    return bytes(out)


def build(op, read_sc3, read_pd):
    """Return {path: new content} for Scenario 3.  read_* take an ISO path and return the bytes."""
    src = {f: read_pd(f) for f in op['src_sha1']}
    bad = [f for f, h in op['src_sha1'].items() if sha1(src[f]) != h]
    if bad:
        raise PortraitError('特典光碟的頭像檔和預期不同（%s），請使用未經修改的特典光碟映像' % ', '.join(bad))
    out = {}
    s32 = src[op['face32_src']]
    for f in op['dst_sha1']:
        cur = read_sc3(f)
        if sha1(cur) == op['out_sha1'][f]:
            continue                                   # already done
        if sha1(cur) != op['dst_sha1'][f]:
            raise PortraitError('第三部的 %s 不是可辨識的版本' % f)
        if f in op['face64']:
            b = bytearray(cur)
            for k in op['face64'][f]:
                b[k * 8192:(k + 1) * 8192] = src[f][k * 8192:(k + 1) * 8192]
            new = bytes(b)
        elif f in op['face32']:
            new = replace32(cur, s32, op['face32'][f])
        else:
            new = src[f]                               # KAO: whole file
        if sha1(new) != op['out_sha1'][f]:
            raise PortraitError('%s 換頭像後的結果和預期不同' % f)
        out[f] = new
    return out
