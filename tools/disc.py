"""Saturn BIN/CUE (single BIN, MODE1/2352 data track + audio tracks): read ISO9660 files and
write a new image with some files replaced.  Files are laid out again in their original order;
directories / path tables (which sit before the first file) stay where they are, audio tracks
move as one block, zero-length CDDA pointer files follow the audio track."""
import os, re, struct
import numpy as np

SEC = 2352


# ------------------------------------------------------------------ CUE
def parse_cue(path):
    txt = open(path, 'rb').read()
    for enc in ('utf-8-sig', 'cp950', 'cp932', 'latin1'):
        try:
            txt = txt.decode(enc); break
        except UnicodeDecodeError:
            continue
    binname = None; tracks = []
    for line in txt.splitlines():
        t = line.strip()
        m = re.match(r'FILE\s+"(.*)"\s+(\S+)', t)
        if m:
            if binname is not None:
                raise ValueError('multi-BIN CUE is not supported')
            binname = m.group(1); continue
        m = re.match(r'TRACK\s+(\d+)\s+(\S+)', t)
        if m:
            tracks.append(dict(no=int(m.group(1)), mode=m.group(2), idx={})); continue
        m = re.match(r'INDEX\s+(\d+)\s+(\d+):(\d+):(\d+)', t)
        if m:
            tracks[-1]['idx'][int(m.group(1))] = (int(m.group(2)) * 60 + int(m.group(3))) * 75 + int(m.group(4))
            continue
        m = re.match(r'PREGAP\s+(\d+):(\d+):(\d+)', t)
        if m and tracks:      # gap not stored in the BIN: keep it as is in the new CUE
            tracks[-1]['pregap'] = (int(m.group(1)) * 60 + int(m.group(2))) * 75 + int(m.group(3))
            continue
        if t.startswith('POSTGAP'):
            raise ValueError('POSTGAP lines are not supported')
    binpath = os.path.join(os.path.dirname(path), binname)
    if not os.path.exists(binpath):
        # some tools write the CUE with a different encoding: fall back to same-stem BIN
        stem = os.path.splitext(path)[0]
        for ext in ('.bin', '.BIN', '.Bin'):
            if os.path.exists(stem + ext):
                binpath = stem + ext; break
    if tracks[0]['mode'] != 'MODE1/2352' or tracks[0]['idx'].get(1) != 0:
        raise ValueError('track 1 must be MODE1/2352 at 00:00:00')
    return binpath, tracks


def msf(f):
    return '%02d:%02d:%02d' % (f // 4500, (f // 75) % 60, f % 75)


# ------------------------------------------------------------------ EDC / ECC (vectorised)
_EDC = np.zeros(256, np.uint32)
for i in range(256):
    e = i
    for _ in range(8):
        e = (e >> 1) ^ (0xD8018001 if e & 1 else 0)
    _EDC[i] = e
_FF = np.zeros(256, np.uint8); _FB = np.zeros(256, np.uint8)
for i in range(256):
    j = ((i << 1) ^ (0x11D if i & 0x80 else 0)) & 0xFF
    _FF[i] = j; _FB[i ^ j] = i
_Q_IDX = np.array([[((ma >> 1) * 86 + (ma & 1) + mi * 88) % 2236 for mi in range(43)] for ma in range(52)])


def encode_mode1(first_lba, user):
    """user: (N,2048) uint8 -> (N,2352) uint8 raw sectors."""
    n = user.shape[0]
    s = np.zeros((n, SEC), np.uint8)
    s[:, 1:11] = 0xFF
    a = np.arange(first_lba, first_lba + n) + 150
    bcd = lambda x: ((x // 10) << 4) | (x % 10)
    s[:, 12] = bcd(a // 4500); s[:, 13] = bcd((a // 75) % 60); s[:, 14] = bcd(a % 75); s[:, 15] = 1
    s[:, 16:2064] = user
    e = np.zeros(n, np.uint32)
    for i in range(2064):
        e = (e >> 8) ^ _EDC[(e ^ s[:, i]) & 0xFF]
    s[:, 2064:2068] = e.astype('<u4').view(np.uint8).reshape(n, 4)
    # P parity
    m = s[:, 12:2076].reshape(n, 24, 86)
    pa = np.zeros((n, 86), np.uint8); pb = np.zeros((n, 86), np.uint8)
    for mi in range(24):
        t = m[:, mi]; pa ^= t; pb ^= t; pa = _FF[pa]
    pa = _FB[_FF[pa] ^ pb]
    s[:, 2076:2162] = pa; s[:, 2162:2248] = pa ^ pb
    # Q parity
    m = s[:, 12:2248][:, _Q_IDX]           # (n,52,43)
    qa = np.zeros((n, 52), np.uint8); qb = np.zeros((n, 52), np.uint8)
    for mi in range(43):
        t = m[:, :, mi]; qa ^= t; qb ^= t; qa = _FF[qa]
    qa = _FB[_FF[qa] ^ qb]
    s[:, 2248:2300] = qa; s[:, 2300:2352] = qa ^ qb
    return s


# ------------------------------------------------------------------ image
class Disc:
    def __init__(self, cue):
        self.cue = cue
        self.bin, self.tracks = parse_cue(cue)
        self.f = open(self.bin, 'rb')
        self.nsec = os.path.getsize(self.bin) // SEC
        t2 = self.tracks[1] if len(self.tracks) > 1 else None
        self.data_end = (t2['idx'].get(0, t2['idx'][1]) if t2 else self.nsec)
        self._scan()

    def sec(self, lba, n=1):
        self.f.seek(lba * SEC); raw = self.f.read(SEC * n)
        return b''.join(raw[i * SEC + 16: i * SEC + 2064] for i in range(n))

    def _scan(self):
        pvd = self.sec(16)
        if pvd[1:6] != b'CD001':
            raise ValueError('no ISO9660 volume')
        self.pvd = pvd
        self.files = {}      # path -> [lba, size, (dir_lba, offset_in_dir)]
        self.dirs = []       # (lba, nsectors)
        root = pvd[156:190]

        def walk(lba, size, path):
            ns = (size + 2047) // 2048
            self.dirs.append((lba, ns))
            data = self.sec(lba, ns); i = 0
            while i < len(data):
                L = data[i]
                if L == 0:
                    i = (i // 2048 + 1) * 2048; continue
                r = data[i:i + L]
                el = struct.unpack('<I', r[2:6])[0]; sz = struct.unpack('<I', r[10:14])[0]
                fl = r[25]; nm = r[33:33 + r[32]]
                if nm not in (b'\x00', b'\x01'):
                    n = path + nm.decode('ascii', 'replace').split(';')[0]
                    if fl & 2:
                        walk(el, sz, n + '/')
                    else:
                        self.files[n] = [el, sz, (lba, i)]
                i += L
        walk(struct.unpack('<I', root[2:6])[0], struct.unpack('<I', root[10:14])[0], '/')

    def read(self, path):
        el, sz, _ = self.files[path]
        return self.sec(el, (sz + 2047) // 2048)[:sz]

    def ip(self):
        return self.sec(0)[:256]

    # -------------------------------------------------------------- write
    def write(self, out_bin, out_cue, repl, progress=None):
        """repl: {path: bytes}.  Writes a new BIN + CUE."""
        F = self.files
        body = sorted((p for p in F if F[p][0] < self.data_end and F[p][1] > 0), key=lambda p: F[p][0])
        first = F[body[0]][0]
        if any(lba + ns > first for lba, ns in self.dirs):
            # rebuilt image (e.g. the Chinese releases): directories sit among the files
            return self.write_append(out_bin, out_cue, repl, progress)
        # new placement, preserving original gaps
        newpos = {}; cur = first; prev_end = first
        for p in body:
            el, sz, _ = F[p]
            cur += max(0, el - prev_end)
            newpos[p] = cur
            nsz = len(repl[p]) if p in repl else sz
            prev_end = el + (sz + 2047) // 2048
            cur += (nsz + 2047) // 2048
        new_data_end = cur + max(0, self.data_end - prev_end)
        shift = new_data_end - self.data_end
        # zero-length / out-of-data files
        for p in F:
            if p in newpos:
                continue
            el = F[p][0]
            if el >= self.data_end:
                newpos[p] = el + shift
            else:
                before = [q for q in body if F[q][0] <= el]
                newpos[p] = newpos[before[-1]] + (el - F[before[-1]][0]) if before else el
        # system area + directories with patched records
        sysarea = bytearray(self.sec(0, first))
        for p, (el, sz, (dl, off)) in F.items():
            nsz = len(repl[p]) if p in repl else sz
            o = dl * 2048 + off
            struct.pack_into('<I', sysarea, o + 2, newpos[p]); struct.pack_into('>I', sysarea, o + 6, newpos[p])
            struct.pack_into('<I', sysarea, o + 10, nsz); struct.pack_into('>I', sysarea, o + 14, nsz)
        vs = struct.unpack('<I', self.pvd[80:84])[0] + shift
        struct.pack_into('<I', sysarea, 16 * 2048 + 80, vs); struct.pack_into('>I', sysarea, 16 * 2048 + 84, vs)

        out = open(out_bin, 'wb')
        CH = 4096
        buf = []; buf_lba = [0]

        def flush():
            if not buf:
                return
            u = np.frombuffer(b''.join(buf), np.uint8).reshape(-1, 2048)
            out.write(encode_mode1(buf_lba[0], u).tobytes())
            buf_lba[0] += len(buf); buf.clear()
            if progress:
                progress(buf_lba[0], new_data_end)

        def put(data):
            for i in range(0, len(data), 2048):
                buf.append(data[i:i + 2048].ljust(2048, b'\0'))
                if len(buf) >= CH:
                    flush()
        put(bytes(sysarea))
        pos = first; prev_end = first
        for p in body:
            el, sz, _ = F[p]
            gap = newpos[p] - pos
            if gap:
                put(self.sec(prev_end, gap))      # original gap content
            data = repl[p] if p in repl else self.sec(el, (sz + 2047) // 2048)[:sz]
            put(data)
            n = (len(data) + 2047) // 2048
            if n == 0:
                pass
            pos = newpos[p] + n; prev_end = el + (sz + 2047) // 2048
        tail = new_data_end - pos
        if tail:
            put(self.sec(prev_end, tail))
        flush()
        assert buf_lba[0] == new_data_end, (buf_lba[0], new_data_end)
        # audio: copy raw
        self.f.seek(self.data_end * SEC)
        while True:
            blk = self.f.read(SEC * 4096)
            if not blk:
                break
            out.write(blk)
        out.close()
        self._write_cue(out_bin, out_cue, shift)
        return dict(shift=shift, data_end=new_data_end)

    def _write_cue(self, out_bin, out_cue, shift):
        lines = ['FILE "%s" BINARY' % os.path.basename(out_bin)]
        for t in self.tracks:
            lines.append('  TRACK %02d %s' % (t['no'], t['mode']))
            if t.get('pregap'):
                lines.append('    PREGAP %s' % msf(t['pregap']))
            for k in sorted(t['idx']):
                f = t['idx'][k] + (shift if t['no'] > 1 else 0)
                lines.append('    INDEX %02d %s' % (k, msf(f)))
        txt = '\r\n'.join(lines) + '\r\n'
        try:                                   # old emulators (SSF) read CUE files in the ANSI code page
            data = txt.encode('mbcs', 'strict') if os.name == 'nt' else txt.encode('ascii')
        except (UnicodeEncodeError, LookupError):
            data = txt.encode('utf-8')
        open(out_cue, 'wb').write(data)

    def write_append(self, out_bin, out_cue, repl, progress=None):
        """Layout-agnostic write: a replacement that fits its old extent is written in place, a larger one
        is appended after the last used sector of the data track (the way the Chinese releases were built).
        Everything after that point (data-track tail, audio) moves back by the appended size."""
        import struct as st
        F = self.files
        ext = lambda n: (n + 2047) // 2048
        data = sorted((p for p in F if F[p][0] < self.data_end and F[p][1] > 0), key=lambda p: F[p][0])
        pvd = self.pvd
        used = [F[p][0] + ext(F[p][1]) for p in data] + [lba + ns for lba, ns in self.dirs] + [18]
        ptsz = ext(st.unpack('<I', pvd[132:136])[0])
        for o, fmt in ((140, '<I'), (144, '<I'), (148, '>I'), (152, '>I')):
            v = st.unpack(fmt, pvd[o:o + 4])[0]
            if v:
                used.append(v + ptsz)
        app = max(used)
        if app > self.data_end:
            raise ValueError('data track layout not understood')
        newpos = {p: F[p][0] for p in F}; nsize = {p: (len(repl[p]) if p in repl else F[p][1]) for p in F}
        cur = app; moved = []
        for p in data:
            if p in repl and ext(len(repl[p])) > ext(F[p][1]):
                newpos[p] = cur; cur += ext(len(repl[p])); moved.append(p)
        added = cur - app
        for p in F:
            if F[p][0] >= self.data_end:
                newpos[p] = F[p][0] + added
        new_data_end = self.data_end + added
        # sector overrides inside [0, app): in-place files, patched directory records, volume size
        over = {}
        for p in data:
            if p in repl and p not in moved:
                b = repl[p] + b'\0' * (ext(F[p][1]) * 2048 - len(repl[p]))
                for i in range(ext(F[p][1])):
                    over[F[p][0] + i] = b[i * 2048:(i + 1) * 2048]
        dsec = {}
        for p, (el, sz, (dl, off)) in F.items():
            if newpos[p] == el and nsize[p] == sz:
                continue
            ls = dl + off // 2048; o = off % 2048
            if ls not in dsec:
                dsec[ls] = bytearray(over.get(ls) or self.sec(ls))
            b = dsec[ls]
            st.pack_into('<I', b, o + 2, newpos[p]); st.pack_into('>I', b, o + 6, newpos[p])
            st.pack_into('<I', b, o + 10, nsize[p]); st.pack_into('>I', b, o + 14, nsize[p])
        for ls, b in dsec.items():
            over[ls] = bytes(b)
        v = bytearray(over.get(16) or self.sec(16))
        vs = st.unpack('<I', pvd[80:84])[0] + added
        st.pack_into('<I', v, 80, vs); st.pack_into('>I', v, 84, vs)
        over[16] = bytes(v)

        out = open(out_bin, 'wb')
        CH = 4096
        state = dict(lba=0)

        def emit(block):          # block: n*2048 user bytes
            u = np.frombuffer(block, np.uint8).reshape(-1, 2048)
            out.write(encode_mode1(state['lba'], u).tobytes())
            state['lba'] += u.shape[0]
            if progress:
                progress(state['lba'], new_data_end)

        for s0 in range(0, app, CH):           # original area, in-place patches applied
            n = min(CH, app - s0)
            blk = bytearray(self.sec(s0, n))
            for i in range(n):
                if s0 + i in over:
                    blk[i * 2048:(i + 1) * 2048] = over[s0 + i]
            emit(bytes(blk))
        for p in moved:                        # appended files
            d = repl[p]
            emit(d + b'\0' * (ext(len(d)) * 2048 - len(d)))
        for s0 in range(app, self.data_end, CH):   # data-track tail
            emit(self.sec(s0, min(CH, self.data_end - s0)))
        assert state['lba'] == new_data_end
        self.f.seek(self.data_end * SEC)
        while True:
            blk = self.f.read(SEC * 4096)
            if not blk:
                break
            out.write(blk)
        out.close()
        self._write_cue(out_bin, out_cue, added)
        return dict(shift=added, data_end=new_data_end, moved=len(moved))
