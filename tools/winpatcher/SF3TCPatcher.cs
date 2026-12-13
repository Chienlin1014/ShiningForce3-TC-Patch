// 光明與黑暗III 繁體中文化補丁 套用程式 (Windows native port of tools/patcher.py + disc.py)
// Build with the C# compiler that ships with .NET Framework 4 (no install needed):
//   csc /target:winexe /codepage:65001 /optimize /r:System.IO.Compression.dll /r:System.Web.Extensions.dll
//       /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:SF3_TC_Patcher.exe SF3TCPatcher.cs
// Usage: double-click (window), drop CUE files on the exe (window, pre-filled), or
//   SF3_TC_Patcher.exe --cli [--out folder] [--max-growth] [--pd-portraits [--pd-source pd.cue]] [--exp-x2] [--gold-x2] [--friend-x2] [--friend-nodrop] a.cue b.cue ...
using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace SF3TC
{
    class PatchError : Exception { public PatchError(string m) : base(m) { } }

    class Track
    {
        public int No; public string Mode; public int Pregap; public SortedDictionary<int, int> Idx = new SortedDictionary<int, int>();
        public string FileName, FileType, Path; public int SecSize; public long ByteStart, ByteEnd; public int Start, AudioRel;
    }

    class FileRec { public int Lba; public int Size; public int DirLba; public int DirOff; }

    // ------------------------------------------------------------------ CD sector encoding
    static class Ecc
    {
        static readonly uint[] EDC = new uint[256];
        static readonly byte[] FF = new byte[256], FB = new byte[256];
        static readonly int[] QIDX = new int[52 * 43];
        static Ecc()
        {
            for (uint i = 0; i < 256; i++)
            {
                uint e = i;
                for (int k = 0; k < 8; k++) e = (e >> 1) ^ ((e & 1) != 0 ? 0xD8018001u : 0u);
                EDC[i] = e;
            }
            for (int i = 0; i < 256; i++)
            {
                int j = ((i << 1) ^ ((i & 0x80) != 0 ? 0x11D : 0)) & 0xFF;
                FF[i] = (byte)j; FB[i ^ j] = (byte)i;
            }
            for (int ma = 0; ma < 52; ma++)
                for (int mi = 0; mi < 43; mi++)
                    QIDX[ma * 43 + mi] = ((ma >> 1) * 86 + (ma & 1) + mi * 88) % 2236;
        }
        static byte Bcd(int x) { return (byte)(((x / 10) << 4) | (x % 10)); }

        // user: 2048 bytes at uoff -> 2352-byte MODE1 sector into s
        public static void Encode(int lba, byte[] user, int uoff, byte[] s)
        {
            Array.Clear(s, 0, 2352);
            for (int i = 1; i <= 10; i++) s[i] = 0xFF;
            int a = lba + 150;
            s[12] = Bcd(a / 4500); s[13] = Bcd((a / 75) % 60); s[14] = Bcd(a % 75); s[15] = 1;
            Buffer.BlockCopy(user, uoff, s, 16, 2048);
            uint e = 0;
            for (int i = 0; i < 2064; i++) e = (e >> 8) ^ EDC[(e ^ s[i]) & 0xFF];
            s[2064] = (byte)e; s[2065] = (byte)(e >> 8); s[2066] = (byte)(e >> 16); s[2067] = (byte)(e >> 24);
            // P parity: 86 columns of 24 rows over bytes 12..2075
            for (int col = 0; col < 86; col++)
            {
                byte pa = 0, pb = 0;
                for (int mi = 0; mi < 24; mi++)
                {
                    byte t = s[12 + mi * 86 + col]; pa ^= t; pb ^= t; pa = FF[pa];
                }
                pa = FB[FF[pa] ^ pb];
                s[2076 + col] = pa; s[2162 + col] = (byte)(pa ^ pb);
            }
            // Q parity: 52 diagonals of 43 over bytes 12..2247
            for (int ma = 0; ma < 52; ma++)
            {
                byte qa = 0, qb = 0;
                for (int mi = 0; mi < 43; mi++)
                {
                    byte t = s[12 + QIDX[ma * 43 + mi]]; qa ^= t; qb ^= t; qa = FF[qa];
                }
                qa = FB[FF[qa] ^ qb];
                s[2248 + ma] = qa; s[2300 + ma] = (byte)(qa ^ qb);
            }
        }
    }

    // ------------------------------------------------------------------ BIN/CUE image
    class Disc : IDisposable
    {
        public const int SEC = 2352;
        public string Cue, Bin;
        public List<string> Sources = new List<string>();   // every image file the CUE uses
        int dataSec; long dataStart;
        public List<Track> Tracks = new List<Track>();
        public Dictionary<string, FileRec> Files = new Dictionary<string, FileRec>();
        public List<int[]> Dirs = new List<int[]>();
        public int DataEnd;
        byte[] pvd;
        FileStream f;

        public Disc(string cue)
        {
            Cue = cue;
            ParseCue();
            Layout();
            f = new FileStream(Bin, FileMode.Open, FileAccess.Read, FileShare.Read, 1 << 20);
            Scan();
        }

        public void Dispose() { if (f != null) { f.Dispose(); f = null; } }

        static string DecodeCue(byte[] raw)
        {
            int start = (raw.Length >= 3 && raw[0] == 0xEF && raw[1] == 0xBB && raw[2] == 0xBF) ? 3 : 0;
            try { return new UTF8Encoding(false, true).GetString(raw, start, raw.Length - start); }
            catch (DecoderFallbackException) { }
            foreach (int cp in new[] { 950, 932 })
            {
                try { return Encoding.GetEncoding(cp, EncoderFallback.ExceptionFallback, DecoderFallback.ExceptionFallback).GetString(raw); }
                catch (Exception) { }
            }
            return Encoding.GetEncoding(28591).GetString(raw);
        }

        void ParseCue()
        {
            string ext = System.IO.Path.GetExtension(Cue).ToLowerInvariant();
            if (ext == ".iso")
            {   // plain ISO image: a single 2048-byte data track
                var t = new Track { No = 1, Mode = "MODE1/2048", FileName = System.IO.Path.GetFileName(Cue), FileType = "BINARY", Path = System.IO.Path.GetFullPath(Cue) };
                t.Idx[1] = 0; Tracks.Add(t); return;
            }
            string txt = DecodeCue(File.ReadAllBytes(Cue));
            string curName = null, curType = null;
            var names = new List<string>();
            foreach (string line in txt.Split(new[] { "\r\n", "\n", "\r" }, StringSplitOptions.None))
            {
                string t = line.Trim();
                Match m = Regex.Match(t, "^FILE\\s+(?:\"(.*)\"|(\\S+))\\s+(\\S+)\\s*$", RegexOptions.IgnoreCase);
                if (m.Success)
                {
                    curName = m.Groups[1].Success ? m.Groups[1].Value : m.Groups[2].Value;
                    curType = m.Groups[3].Value.ToUpperInvariant();
                    names.Add(curName); continue;
                }
                m = Regex.Match(t, "^TRACK\\s+(\\d+)\\s+(\\S+)", RegexOptions.IgnoreCase);
                if (m.Success)
                {
                    if (curName == null) throw new PatchError("CUE 檔內容無法辨識（TRACK 前沒有 FILE）");
                    Tracks.Add(new Track { No = int.Parse(m.Groups[1].Value), Mode = m.Groups[2].Value.ToUpperInvariant(), FileName = curName, FileType = curType });
                    continue;
                }
                m = Regex.Match(t, "^INDEX\\s+(\\d+)\\s+(\\d+):(\\d+):(\\d+)", RegexOptions.IgnoreCase);
                if (m.Success && Tracks.Count > 0)
                {
                    Tracks[Tracks.Count - 1].Idx[int.Parse(m.Groups[1].Value)] =
                        (int.Parse(m.Groups[2].Value) * 60 + int.Parse(m.Groups[3].Value)) * 75 + int.Parse(m.Groups[4].Value);
                    continue;
                }
                m = Regex.Match(t, "^PREGAP\\s+(\\d+):(\\d+):(\\d+)", RegexOptions.IgnoreCase);
                if (m.Success && Tracks.Count > 0)
                {   // gap not stored in the image: keep it as is in the new CUE
                    Tracks[Tracks.Count - 1].Pregap = (int.Parse(m.Groups[1].Value) * 60 + int.Parse(m.Groups[2].Value)) * 75 + int.Parse(m.Groups[3].Value);
                    continue;
                }
                if (t.StartsWith("POSTGAP", StringComparison.OrdinalIgnoreCase)) throw new PatchError("不支援 POSTGAP 的 CUE");
            }
            if (Tracks.Count == 0) throw new PatchError("CUE 檔內容無法辨識");
            string dir = System.IO.Path.GetDirectoryName(System.IO.Path.GetFullPath(Cue));
            var resolved = new Dictionary<string, string>();
            foreach (string n in names.Distinct())
            {
                string bp = null;
                try { bp = System.IO.Path.Combine(dir, n); } catch (ArgumentException) { }
                if ((bp == null || !File.Exists(bp)) && names.Distinct().Count() == 1)
                {   // CUE written in another encoding: fall back to an image with the same name as the CUE
                    string stem = System.IO.Path.Combine(dir, System.IO.Path.GetFileNameWithoutExtension(Cue));
                    bp = null;
                    foreach (string e in new[] { ".bin", ".BIN", ".Bin", ".img", ".IMG", ".iso", ".ISO" })
                        if (File.Exists(stem + e)) { bp = stem + e; break; }
                }
                if (bp == null || !File.Exists(bp)) throw new PatchError("找不到 CUE 指向的映像檔：" + n);
                resolved[n] = bp;
            }
            foreach (Track t in Tracks) t.Path = resolved[t.FileName];
        }

        // Sector size and byte range of every track; the data track (track 1) and the audio blocks after it.
        void Layout()
        {
            foreach (Track t in Tracks)
            {
                if (t.FileType != "BINARY")
                    throw new PatchError(string.Format("第 {0} 軌的檔案是 {1} 格式（{2}），只支援 BIN / ISO 格式的映像", t.No, t.FileType, t.FileName));
                if (t.Mode == "MODE1/2048") t.SecSize = 2048;
                else if (t.Mode == "MODE1/2352" || t.Mode == "AUDIO") t.SecSize = 2352;
                else throw new PatchError(string.Format("第 {0} 軌是 {1} 格式，不是 Saturn 光碟的軌道格式", t.No, t.Mode));
                if (!t.Idx.ContainsKey(1)) throw new PatchError(string.Format("第 {0} 軌缺少 INDEX 01", t.No));
                t.Start = t.Idx.ContainsKey(0) ? Math.Min(t.Idx[0], t.Idx[1]) : t.Idx[1];
            }
            Track d = Tracks[0];
            if (!d.Mode.StartsWith("MODE1"))
                throw new PatchError("第 1 軌是 " + d.Mode + "，不是資料軌（應為 MODE1/2352 或 MODE1/2048）");
            for (int i = 1; i < Tracks.Count; i++)
                if (Tracks[i].Mode != "AUDIO") throw new PatchError(string.Format("第 {0} 軌是 {1}，Saturn 光碟只有第 1 軌是資料軌", Tracks[i].No, Tracks[i].Mode));
            foreach (var g in Tracks.GroupBy(t => t.Path))
            {
                List<Track> ts = g.ToList();
                long len = new FileInfo(g.Key).Length;
                ts[0].ByteStart = (long)ts[0].Start * ts[0].SecSize;
                for (int i = 1; i < ts.Count; i++)
                    ts[i].ByteStart = ts[i - 1].ByteStart + (long)(ts[i].Start - ts[i - 1].Start) * ts[i - 1].SecSize;
                for (int i = 0; i < ts.Count; i++) ts[i].ByteEnd = i + 1 < ts.Count ? ts[i + 1].ByteStart : len;
                Sources.Add(g.Key);
            }
            Bin = d.Path; dataSec = d.SecSize;
            dataStart = d.ByteStart + (long)(d.Idx[1] - d.Start) * d.SecSize;
            DataEnd = (int)((d.ByteEnd - dataStart) / dataSec);
            if (DataEnd < 32) throw new PatchError("第 1 軌資料太短，映像檔可能不完整");
            int rel = 0;
            for (int i = 1; i < Tracks.Count; i++) { Tracks[i].AudioRel = rel; rel += (int)((Tracks[i].ByteEnd - Tracks[i].ByteStart) / SEC); }
        }

        // audio tracks: raw copy, in track order
        void CopyAudio(Stream outs)
        {
            byte[] buf = new byte[SEC * 1024];
            for (int i = 1; i < Tracks.Count; i++)
            {
                Track t = Tracks[i];
                Stream src = t.Path == Bin ? (Stream)f : new FileStream(t.Path, FileMode.Open, FileAccess.Read, FileShare.Read, 1 << 20);
                try
                {
                    src.Seek(t.ByteStart, SeekOrigin.Begin);
                    long left = t.ByteEnd - t.ByteStart;
                    while (left > 0)
                    {
                        int rn = src.Read(buf, 0, (int)Math.Min(buf.Length, left));
                        if (rn <= 0) break;
                        outs.Write(buf, 0, rn); left -= rn;
                    }
                }
                finally { if (src != f) src.Dispose(); }
            }
        }

        public byte[] Sec(int lba, int n)
        {
            byte[] raw = new byte[(long)dataSec * n];
            f.Seek(dataStart + (long)lba * dataSec, SeekOrigin.Begin);
            int got = 0;
            while (got < raw.Length) { int r = f.Read(raw, got, raw.Length - got); if (r <= 0) break; got += r; }
            if (dataSec == 2048) return raw;
            byte[] o = new byte[2048 * n];
            for (int i = 0; i < n; i++) Buffer.BlockCopy(raw, i * SEC + 16, o, i * 2048, 2048);
            return o;
        }

        static int U32LE(byte[] b, int o) { return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24); }

        void Scan()
        {
            pvd = Sec(16, 1);
            if (Encoding.ASCII.GetString(pvd, 1, 5) != "CD001") throw new PatchError("不是 ISO9660 光碟映像");
            Walk(U32LE(pvd, 156 + 2), U32LE(pvd, 156 + 10), "/");
        }

        void Walk(int lba, int size, string path)
        {
            int ns = (size + 2047) / 2048;
            Dirs.Add(new[] { lba, ns });
            byte[] data = Sec(lba, ns);
            int i = 0;
            while (i < data.Length)
            {
                int L = data[i];
                if (L == 0) { i = (i / 2048 + 1) * 2048; continue; }
                int el = U32LE(data, i + 2), sz = U32LE(data, i + 10);
                int fl = data[i + 25], nl = data[i + 32];
                bool special = nl == 1 && (data[i + 33] == 0 || data[i + 33] == 1);
                if (!special)
                {
                    StringBuilder sb = new StringBuilder();
                    for (int k = 0; k < nl; k++) { byte c = data[i + 33 + k]; sb.Append(c < 128 ? (char)c : '�'); }
                    string n = path + sb.ToString().Split(';')[0];
                    if ((fl & 2) != 0) Walk(el, sz, n + "/");
                    else Files[n] = new FileRec { Lba = el, Size = sz, DirLba = lba, DirOff = i };
                }
                i += L;
            }
        }

        public byte[] Read(string path)
        {
            FileRec r = Files[path];
            byte[] d = Sec(r.Lba, (r.Size + 2047) / 2048);
            if (d.Length == r.Size) return d;
            byte[] o = new byte[r.Size]; Buffer.BlockCopy(d, 0, o, 0, r.Size); return o;
        }

        static void PutLE(byte[] b, int o, int v) { b[o] = (byte)v; b[o + 1] = (byte)(v >> 8); b[o + 2] = (byte)(v >> 16); b[o + 3] = (byte)(v >> 24); }
        static void PutBE(byte[] b, int o, int v) { b[o] = (byte)(v >> 24); b[o + 1] = (byte)(v >> 16); b[o + 2] = (byte)(v >> 8); b[o + 3] = (byte)v; }

        static string Msf(int fr) { return string.Format("{0:00}:{1:00}:{2:00}", fr / 4500, (fr / 75) % 60, fr % 75); }

        class Writer
        {
            public Stream Out; public int Lba; public byte[] Pend = new byte[2048]; public int PendLen; public byte[] S = new byte[SEC];
            public Action<int> Progress;
            public void Put(byte[] data)
            {
                int off = 0;
                while (off < data.Length)
                {
                    int n = Math.Min(2048 - PendLen, data.Length - off);
                    Buffer.BlockCopy(data, off, Pend, PendLen, n); PendLen += n; off += n;
                    if (PendLen == 2048) Emit();
                }
                if (PendLen > 0) { Array.Clear(Pend, PendLen, 2048 - PendLen); PendLen = 2048; Emit(); }   // pad each item to a sector
            }
            void Emit()
            {
                Ecc.Encode(Lba, Pend, 0, S); Out.Write(S, 0, SEC); Lba++; PendLen = 0;
                if (Progress != null && (Lba & 1023) == 0) Progress(Lba);
            }
        }

        // repl: path -> new content.  Writes a new BIN + CUE, files laid out again in original order.
        public void Write(string outBin, string outCue, Dictionary<string, byte[]> repl, Action<int, int> progress)
        {
            var F = Files;
            List<string> body = F.Keys.Where(p => F[p].Lba < DataEnd && F[p].Size > 0).OrderBy(p => F[p].Lba).ToList();
            int first = F[body[0]].Lba;
            if (Dirs.Any(d => d[0] + d[1] > first))
            {   // rebuilt image (e.g. the Chinese releases): directories sit among the files
                WriteAppend(outBin, outCue, repl, progress); return;
            }
            var newpos = new Dictionary<string, int>();
            int cur = first, prevEnd = first;
            foreach (string p in body)
            {
                FileRec r = F[p];
                cur += Math.Max(0, r.Lba - prevEnd);
                newpos[p] = cur;
                int nsz = repl.ContainsKey(p) ? repl[p].Length : r.Size;
                prevEnd = r.Lba + (r.Size + 2047) / 2048;
                cur += (nsz + 2047) / 2048;
            }
            int newDataEnd = cur + Math.Max(0, DataEnd - prevEnd);
            int shift = newDataEnd - DataEnd;
            foreach (string p in F.Keys)
            {
                if (newpos.ContainsKey(p)) continue;
                int el = F[p].Lba;
                if (el >= DataEnd) newpos[p] = el + shift;
                else
                {
                    string before = null;
                    foreach (string q in body) if (F[q].Lba <= el) before = q;
                    newpos[p] = before != null ? newpos[before] + (el - F[before].Lba) : el;
                }
            }
            byte[] sys = Sec(0, first);
            foreach (var kv in F)
            {
                FileRec r = kv.Value;
                int nsz = repl.ContainsKey(kv.Key) ? repl[kv.Key].Length : r.Size;
                int o = r.DirLba * 2048 + r.DirOff;
                PutLE(sys, o + 2, newpos[kv.Key]); PutBE(sys, o + 6, newpos[kv.Key]);
                PutLE(sys, o + 10, nsz); PutBE(sys, o + 14, nsz);
            }
            int vs = U32LE(pvd, 80) + shift;
            PutLE(sys, 16 * 2048 + 80, vs); PutBE(sys, 16 * 2048 + 84, vs);

            using (var outs = new FileStream(outBin, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 20))
            {
                var w = new Writer { Out = outs };
                w.Progress = l => { if (progress != null) progress(l, newDataEnd); };
                w.Put(sys);
                int pos = first; prevEnd = first;
                foreach (string p in body)
                {
                    FileRec r = F[p];
                    int gap = newpos[p] - pos;
                    if (gap > 0) w.Put(Sec(prevEnd, gap));     // original gap content
                    byte[] data = repl.ContainsKey(p) ? repl[p] : Read(p);
                    w.Put(data);
                    pos = newpos[p] + (data.Length + 2047) / 2048; prevEnd = r.Lba + (r.Size + 2047) / 2048;
                }
                int tail = newDataEnd - pos;
                if (tail > 0) w.Put(Sec(prevEnd, tail));
                if (w.Lba != newDataEnd) throw new PatchError("內部錯誤：資料軌長度不符");
                CopyAudio(outs);
            }
            if (progress != null) progress(newDataEnd, newDataEnd);
            WriteCue(outBin, outCue, shift);
        }

        static int Ext(int n) { return (n + 2047) / 2048; }
        static int U32BE(byte[] b, int o) { return (b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]; }

        // Layout-agnostic write: a replacement that fits its old extent is written in place, a larger one is
        // appended after the last used sector of the data track; the data-track tail and audio move back.
        void WriteAppend(string outBin, string outCue, Dictionary<string, byte[]> repl, Action<int, int> progress)
        {
            var F = Files;
            List<string> data = F.Keys.Where(p => F[p].Lba < DataEnd && F[p].Size > 0).OrderBy(p => F[p].Lba).ToList();
            var used = new List<int> { 18 };
            foreach (string p in data) used.Add(F[p].Lba + Ext(F[p].Size));
            foreach (int[] d in Dirs) used.Add(d[0] + d[1]);
            int ptsz = Ext(U32LE(pvd, 132));
            foreach (int v in new[] { U32LE(pvd, 140), U32LE(pvd, 144), U32BE(pvd, 148), U32BE(pvd, 152) })
                if (v != 0) used.Add(v + ptsz);
            int app = used.Max();
            if (app > DataEnd) throw new PatchError("光碟資料軌配置無法辨識");
            var newpos = new Dictionary<string, int>(); var nsize = new Dictionary<string, int>();
            foreach (var kv in F) { newpos[kv.Key] = kv.Value.Lba; nsize[kv.Key] = repl.ContainsKey(kv.Key) ? repl[kv.Key].Length : kv.Value.Size; }
            int cur = app; var moved = new List<string>();
            foreach (string p in data)
                if (repl.ContainsKey(p) && Ext(repl[p].Length) > Ext(F[p].Size)) { newpos[p] = cur; cur += Ext(repl[p].Length); moved.Add(p); }
            int added = cur - app;
            foreach (var kv in F) if (kv.Value.Lba >= DataEnd) newpos[kv.Key] = kv.Value.Lba + added;
            int newDataEnd = DataEnd + added;
            // sector overrides inside [0, app): in-place files, patched directory records, volume size
            var over = new Dictionary<int, byte[]>();
            foreach (string p in data)
            {
                if (!repl.ContainsKey(p) || moved.Contains(p)) continue;
                int ns = Ext(F[p].Size);
                byte[] b = new byte[ns * 2048]; Buffer.BlockCopy(repl[p], 0, b, 0, repl[p].Length);
                for (int i = 0; i < ns; i++) { byte[] sct = new byte[2048]; Buffer.BlockCopy(b, i * 2048, sct, 0, 2048); over[F[p].Lba + i] = sct; }
            }
            foreach (var kv in F)
            {
                FileRec r = kv.Value;
                if (newpos[kv.Key] == r.Lba && nsize[kv.Key] == r.Size) continue;
                int ls = r.DirLba + r.DirOff / 2048, o = r.DirOff % 2048;
                if (!over.ContainsKey(ls)) over[ls] = Sec(ls, 1);
                byte[] b = over[ls];
                PutLE(b, o + 2, newpos[kv.Key]); PutBE(b, o + 6, newpos[kv.Key]);
                PutLE(b, o + 10, nsize[kv.Key]); PutBE(b, o + 14, nsize[kv.Key]);
            }
            if (!over.ContainsKey(16)) over[16] = Sec(16, 1);
            int vs = U32LE(pvd, 80) + added;
            PutLE(over[16], 80, vs); PutBE(over[16], 84, vs);

            using (var outs = new FileStream(outBin, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 20))
            {
                var w = new Writer { Out = outs };
                w.Progress = l => { if (progress != null) progress(l, newDataEnd); };
                const int CH = 4096;
                for (int s0 = 0; s0 < app; s0 += CH)
                {
                    int n = Math.Min(CH, app - s0);
                    byte[] blk = Sec(s0, n);
                    for (int i = 0; i < n; i++) { byte[] ov; if (over.TryGetValue(s0 + i, out ov)) Buffer.BlockCopy(ov, 0, blk, i * 2048, 2048); }
                    w.Put(blk);
                }
                foreach (string p in moved) w.Put(repl[p]);
                for (int s0 = app; s0 < DataEnd; s0 += CH) w.Put(Sec(s0, Math.Min(CH, DataEnd - s0)));
                if (w.Lba != newDataEnd) throw new PatchError("內部錯誤：資料軌長度不符");
                CopyAudio(outs);
            }
            if (progress != null) progress(newDataEnd, newDataEnd);
            WriteCue(outBin, outCue, added);
        }

        void WriteCue(string outBin, string outCue, int shift)
        {
            var lines = new List<string> { "FILE \"" + Path.GetFileName(outBin) + "\" BINARY" };
            lines.Add(string.Format("  TRACK {0:00} MODE1/2352", Tracks[0].No));
            if (Tracks[0].Pregap > 0) lines.Add("    PREGAP " + Msf(Tracks[0].Pregap));
            lines.Add("    INDEX 01 00:00:00");
            int audio0 = DataEnd + shift;          // the audio tracks follow the new data track, one after another
            for (int i = 1; i < Tracks.Count; i++)
            {
                Track t = Tracks[i];
                lines.Add(string.Format("  TRACK {0:00} AUDIO", t.No));
                if (t.Pregap > 0) lines.Add("    PREGAP " + Msf(t.Pregap));
                foreach (var kv in t.Idx) lines.Add(string.Format("    INDEX {0:00} {1}", kv.Key, Msf(audio0 + t.AudioRel + kv.Value - t.Start)));
            }
            // old emulators (SSF) read CUE files in the ANSI code page; the names written here are ASCII
            File.WriteAllText(outCue, string.Join("\r\n", lines) + "\r\n", Encoding.Default);
        }
    }

    // ------------------------------------------------------------------ Premium Disc portraits (tools/portraits.py)
    // Scenario 3 option: the redrawn third-class portraits are read from the player's own Premium Disc; the
    // manifest names the pieces and carries SHA-1 sums, none of the art.  Same algorithm as the Python version,
    // so the results match the sums byte for byte.
    static class Portraits
    {
        public static string Sha1(byte[] b)
        {
            using (var h = System.Security.Cryptography.SHA1.Create())
                return string.Concat(h.ComputeHash(b).Select(x => x.ToString("x2")));
        }
        static int U16(byte[] b, int o) { return (b[o] << 8) | b[o + 1]; }
        static uint U32(byte[] b, int o) { return (uint)((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]); }

        // one compressed 32x32 picture at pos -> 1024 pixels, or null when it does not decode
        static byte[] Unpack32(byte[] src, int pos, int limit)
        {
            var o = new List<int>();
            while (true)
            {
                if (pos + 2 > src.Length) return null;
                int ctrl = U16(src, pos); pos += 2;
                for (int bit = 15; bit >= 0; bit--)
                {
                    if (pos + 2 > src.Length) return null;
                    int w = U16(src, pos); pos += 2;
                    if (((ctrl >> bit) & 1) != 0)
                    {
                        int dist = w >> 5;
                        if (dist == 0)
                        {
                            if (o.Count != 512 || pos > limit) return null;
                            byte[] r = new byte[1024];
                            for (int i = 0; i < 512; i++) { r[i * 2] = (byte)(o[i] >> 8); r[i * 2 + 1] = (byte)o[i]; }
                            return r;
                        }
                        if (dist > o.Count) return null;
                        for (int k = 0; k < (w & 31) + 2; k++) o.Add(o[o.Count - dist]);
                    }
                    else o.Add(w);
                    if (o.Count > 512) return null;
                }
            }
        }

        static byte[] Pack32(byte[] px)
        {
            int[] w = new int[512];
            for (int i = 0; i < 512; i++) w[i] = U16(px, i * 2);
            var items = new List<int[]>();
            int at = 0;
            while (at < 512)
            {
                int bd = 0, bn = 0;
                for (int dist = 1; dist <= Math.Min(at, 2047); dist++)
                {
                    int n = 0;
                    while (n < 33 && at + n < 512 && w[at + n] == w[at + n - dist]) n++;
                    if (n > bn) { bd = dist; bn = n; }
                }
                if (bn >= 2) { items.Add(new[] { 1, (bd << 5) | (bn - 2) }); at += bn; }
                else { items.Add(new[] { 0, w[at] }); at++; }
            }
            items.Add(new[] { 1, 0 });
            var o = new List<byte>();
            for (int k = 0; k < items.Count; k += 16)
            {
                int ctrl = 0, cnt = Math.Min(16, items.Count - k);
                for (int j = 0; j < cnt; j++) ctrl |= items[k + j][0] << (15 - j);
                o.Add((byte)(ctrl >> 8)); o.Add((byte)ctrl);
                for (int j = 0; j < cnt; j++) { o.Add((byte)(items[k + j][1] >> 8)); o.Add((byte)items[k + j][1]); }
            }
            return o.ToArray();
        }

        class Small { public uint[] Table = new uint[256]; public int[] Pal = new int[256]; public Dictionary<int, int[]> Span = new Dictionary<int, int[]>(); public Dictionary<int, byte[]> Px = new Dictionary<int, byte[]>(); }

        static Small Read32(byte[] d)
        {
            var s = new Small();
            for (int i = 0; i < 256; i++) { s.Table[i] = U32(d, i * 4); s.Pal[i] = U16(d, 0x400 + i * 2); }
            var starts = s.Table.Where(x => x != 0xFFFFFFFF).Select(x => (int)x).Distinct().OrderBy(x => x).ToList();
            for (int slot = 0; slot < 256; slot++)
            {
                if (s.Table[slot] == 0xFFFFFFFF) continue;
                int o = (int)s.Table[slot], k = starts.IndexOf(o);
                int end = k + 1 < starts.Count ? starts[k + 1] : d.Length;
                byte[] px = Unpack32(d, o, end);
                if (px == null)
                {
                    if (end - o < 0x400) throw new PatchError("小頭像資料無法解讀");
                    px = new byte[0x400]; Buffer.BlockCopy(d, o, px, 0, 0x400);     // stored uncompressed
                }
                s.Span[slot] = new[] { o, end }; s.Px[slot] = px;
            }
            return s;
        }

        static byte[] Remap(byte[] px, int[] sp, int[] dp)
        {
            var cache = new Dictionary<int, int>();
            byte[] o = new byte[px.Length];
            for (int i = 0; i < px.Length; i++)
            {
                int b = px[i];
                if (b == 0) continue;
                int best;
                if (!cache.TryGetValue(b, out best))
                {
                    int r = sp[b] & 31, g = (sp[b] >> 5) & 31, bl = (sp[b] >> 10) & 31;
                    best = 1; int be = -1;
                    for (int k = 1; k < 256; k++)
                    {
                        int dr = (dp[k] & 31) - r, dg = ((dp[k] >> 5) & 31) - g, db = ((dp[k] >> 10) & 31) - bl;
                        int e = dr * dr + dg * dg + db * db;
                        if (be < 0 || e < be) { best = k; be = e; }
                    }
                    cache[b] = best;
                }
                o[i] = (byte)best;
            }
            return o;
        }

        static byte[] Replace32(byte[] dst, byte[] src, IEnumerable<int> slots)
        {
            Small a = Read32(dst), b = Read32(src);
            var nw = new Dictionary<int, byte[]>();
            foreach (int s in slots) nw[s] = Pack32(Remap(b.Px[s], b.Pal, a.Pal));
            var o = new List<byte>(dst.Take(0x600));
            var pos = new Dictionary<uint, int>();
            foreach (uint off in a.Table.Where(x => x != 0xFFFFFFFF).Distinct().OrderBy(x => x))
            {
                int slot = Array.IndexOf(a.Table, off);
                pos[off] = o.Count;
                if (nw.ContainsKey(slot)) o.AddRange(nw[slot]);
                else o.AddRange(dst.Skip((int)off).Take(a.Span[slot][1] - (int)off));
            }
            byte[] r = o.ToArray();
            for (int slot = 0; slot < 256; slot++)
            {
                if (a.Table[slot] == 0xFFFFFFFF) continue;
                int p = pos[a.Table[slot]];
                r[slot * 4] = (byte)(p >> 24); r[slot * 4 + 1] = (byte)(p >> 16); r[slot * 4 + 2] = (byte)(p >> 8); r[slot * 4 + 3] = (byte)p;
            }
            return r;
        }

        static IEnumerable<int> Ints(object o) { return ((IEnumerable)o).Cast<object>().Select(x => Convert.ToInt32(x)); }

        public static Dictionary<string, byte[]> Build(Dictionary<string, object> op, Func<string, byte[]> readSc3, Func<string, byte[]> readPd)
        {
            var srcSum = (Dictionary<string, object>)op["src_sha1"];
            var dstSum = (Dictionary<string, object>)op["dst_sha1"];
            var outSum = (Dictionary<string, object>)op["out_sha1"];
            var f64 = (Dictionary<string, object>)op["face64"];
            var f32 = (Dictionary<string, object>)op["face32"];
            var src = new Dictionary<string, byte[]>();
            var bad = new List<string>();
            foreach (var kv in srcSum) { src[kv.Key] = readPd(kv.Key); if (Sha1(src[kv.Key]) != (string)kv.Value) bad.Add(kv.Key); }
            if (bad.Count > 0) throw new PatchError("特典光碟的頭像檔和預期不同（" + string.Join(", ", bad) + "），請使用未經修改的特典光碟映像");
            var res = new Dictionary<string, byte[]>();
            byte[] s32 = src[(string)op["face32_src"]];
            foreach (var kv in dstSum)
            {
                string f = kv.Key;
                byte[] cur = readSc3(f);
                string h = Sha1(cur);
                if (h == (string)outSum[f]) continue;                 // already done
                if (h != (string)kv.Value) throw new PatchError("第三部的 " + f + " 不是可辨識的版本");
                byte[] nw;
                if (f64.ContainsKey(f))
                {
                    nw = (byte[])cur.Clone();
                    foreach (int k in Ints(f64[f])) Buffer.BlockCopy(src[f], k * 8192, nw, k * 8192, 8192);
                }
                else if (f32.ContainsKey(f)) nw = Replace32(cur, s32, Ints(f32[f]));
                else nw = src[f];                                     // KAO: whole file
                if (Sha1(nw) != (string)outSum[f]) throw new PatchError(f + " 換頭像後的結果和預期不同");
                res[f] = nw;
            }
            return res;
        }
    }

    // ------------------------------------------------------------------ patch logic
    class Patcher
    {
        public Dictionary<string, object> Man;
        public List<string> DiscKeys = new List<string>();
        ZipArchive zip;
        static readonly Dictionary<string, string> OutNames = new Dictionary<string, string> {
            { "sc1", "SF3_Scenario1_TC" }, { "sc2", "SF3_Scenario2_TC" }, { "sc3", "SF3_Scenario3_TC" }, { "pd", "SF3_PremiumDisc_TC" } };

        public Patcher(string zipPath)
        {
            if (!File.Exists(zipPath)) throw new PatchError("找不到補丁資料檔 patchdata.zip（請和本程式放在同一個資料夾）");
            zip = new ZipArchive(File.OpenRead(zipPath), ZipArchiveMode.Read);
            string json;
            using (var r = new StreamReader(zip.GetEntry("manifest.json").Open(), new UTF8Encoding(false))) json = r.ReadToEnd();
            var js = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            Man = (Dictionary<string, object>)js.DeserializeObject(json);
            foreach (string k in Disc_(Man).Keys) DiscKeys.Add(k);
        }

        static Dictionary<string, object> Disc_(Dictionary<string, object> man) { return (Dictionary<string, object>)man["discs"]; }
        public Dictionary<string, object> Info(string key) { return (Dictionary<string, object>)Disc_(Man)[key]; }
        public string Title(string key) { return (string)Info(key)["title"]; }
        public string Name { get { return (string)Man["name"] + " " + (string)Man["version"]; } }

        byte[] Member(string name)
        {
            var e = zip.GetEntry(name);
            if (e == null) throw new PatchError("補丁資料缺少 " + name);
            using (var s = e.Open()) using (var ms = new MemoryStream()) { s.CopyTo(ms); return ms.ToArray(); }
        }

        public string Identify(Disc d)
        {
            var hits = DiscKeys.Where(k => d.Files.ContainsKey((string)Info(k)["detect"])).ToList();
            if (hits.Count != 1) throw new PatchError("無法辨識這片光碟（不是光明與黑暗III 第一～三部或特典）");
            return hits[0];
        }

        public string IdentifyCue(string cue)
        {
            using (var d = new Disc(cue)) return Identify(d);
        }

        public string FindPd(IEnumerable<string> cues)
        {
            foreach (string c in cues)
            {
                try { if (IdentifyCue(c) == "pd") return c; } catch (Exception) { }
            }
            return null;
        }

        static byte[] Hex(string s)
        {
            byte[] b = new byte[s.Length / 2];
            for (int i = 0; i < b.Length; i++) b[i] = Convert.ToByte(s.Substring(i * 2, 2), 16);
            return b;
        }

        static List<int> FindAll(byte[] d, byte[] pat)
        {
            var r = new List<int>();
            for (int i = 0; i + pat.Length <= d.Length; i++)
            {
                if (d[i] != pat[0]) continue;
                int k = 1;
                while (k < pat.Length && d[i + k] == pat[k]) k++;
                if (k == pat.Length) { r.Add(i); i += pat.Length - 1; }
            }
            return r;
        }

        static byte[] ApplyPort(byte[] data, Dictionary<string, object> op, out bool already)
        {
            already = false;
            byte[] nw = Hex((string)op["new"]);
            string what = op.ContainsKey("what") ? (string)op["what"] : "";
            foreach (object oo in (IEnumerable)op["olds"])
            {
                byte[] o = Hex((string)oo);
                var hits = FindAll(data, o);
                if (hits.Count == 1)
                {
                    byte[] r = new byte[data.Length - o.Length + nw.Length];
                    Buffer.BlockCopy(data, 0, r, 0, hits[0]);
                    Buffer.BlockCopy(nw, 0, r, hits[0], nw.Length);
                    Buffer.BlockCopy(data, hits[0] + o.Length, r, hits[0] + nw.Length, data.Length - hits[0] - o.Length);
                    return r;
                }
                if (hits.Count > 1) throw new PatchError(string.Format("{0}：找到多個符合位置，無法安全修改（{1}）", op["file"], what));
            }
            if (FindAll(data, nw).Count == 1) { already = true; return data; }
            throw new PatchError(string.Format("{0} 不是可辨識的版本，無法套用「{1}」。可能已被其他補丁修改。", op["file"], what));
        }

        // replace every occurrence of any of op["olds"] with op["new"] (same length);
        // returns the count, 0 = already as wanted, -1 = none of the patterns is there
        static int ApplySubst(ref byte[] data, Dictionary<string, object> op)
        {
            byte[] nw = Hex((string)op["new"]);
            int n = 0;
            foreach (object oo in (IEnumerable)op["olds"])
            {
                byte[] o = Hex((string)oo);
                if (o.Length != nw.Length) throw new PatchError("補丁資料錯誤（長度不符）");
                foreach (int at in FindAll(data, o))
                {
                    if (n == 0) data = (byte[])data.Clone();
                    Buffer.BlockCopy(nw, 0, data, at, nw.Length);
                    n++;
                }
            }
            if (n == 0 && FindAll(data, nw).Count == 0) return -1;
            return n;
        }

        // number of messages in the last text bank of an X5 file (tells SC2 V1.003 / V2.000 apart)
        static int X5LastBankCount(byte[] d)
        {
            Func<int, long> P = o => (((long)d[o] << 24) | ((long)d[o + 1] << 16) | ((long)d[o + 2] << 8) | d[o + 3]) - 0x200000;
            long[] w = new long[10];
            for (int i = 0; i < 10; i++) w[i] = P(i * 4);
            bool sc2 = w[1] == -0x200000 && w[9] >= 0 && w[9] < d.Length;
            long pre = w[0], tt = sc2 ? w[6] : w[3], bt = sc2 ? w[9] : w[6];
            long len = d.Length;
            long[] cand = { tt, bt, pre, len };
            long minAfter = cand.Where(x => x > bt).Min();
            int nb = (int)Math.Min(16, (minAfter - bt) / 4);
            var valid = new List<long>();
            for (int i = 0; i < nb; i++)
            {
                long s = P((int)(bt + i * 4));
                if (s >= 0 && s < len && s != tt && s != bt && s != pre) valid.Add(s); else break;
            }
            if (valid.Count == 0) return -1;
            long last = valid[valid.Count - 1];
            long lim = cand.Where(x => x > last).Min();
            int count = 0; long pos = last;
            while (pos < lim)
            {
                int L = d[pos];
                if (L == 0) break;
                count++; pos += 1 + L;
            }
            return count;
        }

        public string PatchDisc(string cue, string outDir, Action<string> log, Action<int, int> progress, ICollection<string> options = null, string pdSource = null)
        {
            string key, outBin, outCue;
            var repl = new Dictionary<string, byte[]>();
            using (var d = new Disc(cue))
            {
                key = Identify(d);
                var info = Info(key);
                log("辨識結果：" + Title(key));
                foreach (object o in (IEnumerable)info["ops"])
                {
                    var op = (Dictionary<string, object>)o;
                    if (op.ContainsKey("option") && (options == null || !options.Contains((string)op["option"]))) continue;
                    string file = (string)op["file"], kind = (string)op["op"];
                    if (!d.Files.ContainsKey(file)) throw new PatchError("光碟中找不到 " + file);
                    if (kind == "replace")
                    {
                        byte[] data = Member((string)op["data"]);
                        if (op.ContainsKey("skip_if_same") && (bool)op["skip_if_same"] && d.Read(file).SequenceEqual(data)) continue;
                        repl[file] = data;
                    }
                    else if (kind == "x5variant")
                    {
                        string n = X5LastBankCount(d.Read(file)).ToString();
                        var by = (Dictionary<string, object>)op["by_last_bank"];
                        if (!by.ContainsKey(n)) throw new PatchError(string.Format("{0} 的版本無法辨識（最後段落 {1} 則）", file, n));
                        repl[file] = Member((string)by[n]);
                        log("  第二部版本：" + (n == "83" ? "V2.000" : "V1.003"));
                    }
                    else if (kind == "port")
                    {
                        byte[] src = repl.ContainsKey(file) ? repl[file] : d.Read(file);
                        bool already;
                        byte[] r = ApplyPort(src, op, out already);
                        if (!already) repl[file] = r;          // already as wanted: leave the file alone
                    }
                    else if (kind == "subst")
                    {
                        byte[] src = repl.ContainsKey(file) ? repl[file] : d.Read(file);
                        string what = op.ContainsKey("what") ? (string)op["what"] : "";
                        int n = ApplySubst(ref src, op);
                        if (n < 0)
                        {
                            if (op.ContainsKey("soft") && (bool)op["soft"]) { log(string.Format("  略過「{0}」（{1} 已被其他補丁改動）", what, file)); continue; }
                            throw new PatchError(string.Format("{0} 不是可辨識的版本，無法套用「{1}」", file, what));
                        }
                        if (n > 0) { repl[file] = src; log(string.Format("  {0}（{1}，{2} 處）", what, file, n)); }
                    }
                    else if (kind == "pd_portraits")
                    {
                        if (string.IsNullOrEmpty(pdSource)) throw new PatchError("要換特典光轉頭像，必須提供你自己擁有的特典光碟映像（CUE）");
                        Dictionary<string, byte[]> nw;
                        using (var pd = new Disc(pdSource))
                        {
                            if (Identify(pd) != "pd") throw new PatchError("指定的特典光碟不是光明與黑暗III 特典光碟：" + pdSource);
                            nw = Portraits.Build(op, f => repl.ContainsKey(f) ? repl[f] : d.Read(f), f => pd.Read(f));
                        }
                        foreach (var kv in nw) repl[kv.Key] = kv.Value;
                        log(nw.Count > 0 ? string.Format("  {0}（{1} 個檔案）", op.ContainsKey("what") ? (string)op["what"] : "", nw.Count) : "  特典光轉頭像已經換過");
                    }
                    else throw new PatchError("未知的補丁項目 " + kind);
                }
                string stem = OutNames.ContainsKey(key) ? OutNames[key] : "SF3_" + key + "_TC";
                if (string.IsNullOrEmpty(outDir)) outDir = Path.GetDirectoryName(Path.GetFullPath(cue));
                Directory.CreateDirectory(outDir);
                outBin = Path.Combine(outDir, stem + ".bin"); outCue = Path.Combine(outDir, stem + ".cue");
                if (d.Sources.Any(src => string.Equals(Path.GetFullPath(outBin), Path.GetFullPath(src), StringComparison.OrdinalIgnoreCase)))
                    throw new PatchError("輸出檔名和原始檔相同，請換一個輸出資料夾");
                log(string.Format("  替換 {0} 個檔案，寫出新映像…", repl.Count));
                try { d.Write(outBin, outCue, repl, progress); }
                catch (IOException ex)
                {
                    if (ex is FileNotFoundException || ex is DirectoryNotFoundException) throw;
                    throw new PatchError("無法寫入輸出檔（" + Path.GetFileName(outBin) + "）：檔案可能正被模擬器或其他程式開啟，"
                                         + "請先關閉後再試，或換一個輸出資料夾。\r\n  " + ex.Message);
                }
            }
            using (var chk = new Disc(outCue))   // verify by reading back
            {
                var bad = repl.Where(kv => !chk.Read(kv.Key).SequenceEqual(kv.Value)).Select(kv => kv.Key).Take(3).ToList();
                if (bad.Count > 0) throw new PatchError("寫出後驗證失敗：" + string.Join(", ", bad));
            }
            log("  完成：" + outCue);
            return outCue;
        }
    }

    // ------------------------------------------------------------------ GUI
    class MainForm : Form
    {
        Patcher pt;
        List<TextBox> rows = new List<TextBox>();
        List<string> keys = new List<string>();
        TextBox outBox, logBox;
        ProgressBar bar;
        Button go;
        // optional changes: option name in the manifest, check box text; the experimental ones after the first
        static readonly string[,] Options = {
            { "max_growth", "是否要讓角色成長最大化（不用凹點）？　每次升級都取遊戲可能的最佳結果" },
            { "pd_portraits", "第三部改用特典光碟重畫的光轉頭像（丹達烈、愛鈴、坎貝爾、艾科爾等 7 人）" },
            { "exp_x2", "打怪經驗值 2 倍" },
            { "gold_x2", "打怪金錢 2 倍" },
            { "friend_x2", "同伴好感度加點 2 倍" },
            { "friend_nodrop", "摯友判定失敗時不扣好感度（原版失敗會扣 10 點）" },
        };
        public static readonly Dictionary<string, string> Flags = new Dictionary<string, string> {
            { "--max-growth", "max_growth" }, { "--pd-portraits", "pd_portraits" }, { "--exp-x2", "exp_x2" }, { "--gold-x2", "gold_x2" },
            { "--friend-x2", "friend_x2" }, { "--friend-nodrop", "friend_nodrop" },
        };
        const int FirstExperimental = 2;
        public const string PdNote = "※ 頭像取自特典光碟，補丁本身不附帶：必須自己擁有特典光碟映像，並在上方「特典光碟」欄選擇";
        List<CheckBox> optBoxes = new List<CheckBox>();

        public MainForm(Patcher p, string[] pre)
        {
            pt = p;
            Text = p.Name;
            Font = new Font("Microsoft JhengHei UI", 9f);
            AutoScaleMode = AutoScaleMode.Font;
            AutoSize = true; AutoSizeMode = AutoSizeMode.GrowAndShrink;
            StartPosition = FormStartPosition.CenterScreen;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
            var tl = new TableLayoutPanel { ColumnCount = 3, AutoSize = true, Padding = new Padding(10), Dock = DockStyle.Fill };
            tl.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            tl.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            tl.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            Controls.Add(tl);
            AddSpan(tl, new Label { Text = "選擇日文原版或有愛漢化簡中版光碟的 CUE 檔（可只選其中幾片，也可以把 CUE 檔拖到視窗上）：", AutoSize = true, Margin = new Padding(3, 3, 3, 8) });
            foreach (string k in p.DiscKeys)
            {
                keys.Add(k);
                var tb = new TextBox { Width = 460, Anchor = AnchorStyles.Left | AnchorStyles.Right };
                rows.Add(tb);
                AddRow(tl, p.Title(k), tb, () => Browse(tb));
            }
            outBox = new TextBox { Width = 460 };
            AddRow(tl, "輸出資料夾", outBox, () =>
            {
                using (var fb = new FolderBrowserDialog()) if (fb.ShowDialog(this) == DialogResult.OK) outBox.Text = fb.SelectedPath;
            });
            tl.Controls.Add(new Label { AutoSize = true }, 0, tl.RowCount);
            tl.Controls.Add(new Label { Text = "（留空＝輸出到原始檔所在資料夾；原始檔不會被修改）", AutoSize = true, ForeColor = SystemColors.GrayText }, 1, tl.RowCount);
            tl.RowCount++;
            for (int i = 0; i < Options.GetLength(0); i++)
            {
                if (i == FirstExperimental)
                    AddSpan(tl, new Label { Text = "實驗性功能（未經完整實機測試，使用前請先備份存檔）：", AutoSize = true, ForeColor = Color.DarkRed, Margin = new Padding(3, 8, 3, 0) });
                bool exp = i >= FirstExperimental;
                var cb = new CheckBox { Text = Options[i, 1], Tag = Options[i, 0], AutoSize = true, Margin = new Padding(exp ? 15 : 3, i == 0 ? 8 : 2, 3, 0) };
                optBoxes.Add(cb);
                AddSpan(tl, cb);
                if (Options[i, 0] == "pd_portraits")
                    AddSpan(tl, new Label { Text = PdNote, AutoSize = true, ForeColor = Color.DarkRed, Margin = new Padding(21, 0, 3, 0) });
            }
            bar = new ProgressBar { Dock = DockStyle.Fill, Height = 18, Margin = new Padding(3, 8, 3, 4) };
            AddSpan(tl, bar);
            logBox = new TextBox { Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, Height = 200, Dock = DockStyle.Fill, BackColor = SystemColors.Window };
            AddSpan(tl, logBox);
            go = new Button { Text = "開始套用", AutoSize = true, Anchor = AnchorStyles.None, Padding = new Padding(16, 2, 16, 2), Margin = new Padding(3, 8, 3, 3) };
            go.Click += (s, e) => Start();
            AddSpan(tl, go);
            AllowDrop = true;
            DragEnter += (s, e) => { if (e.Data.GetDataPresent(DataFormats.FileDrop)) e.Effect = DragDropEffects.Copy; };
            DragDrop += (s, e) => Prefill((string[])e.Data.GetData(DataFormats.FileDrop));
            if (pre != null && pre.Length > 0) Shown += (s, e) => Prefill(pre);
        }

        void AddSpan(TableLayoutPanel tl, Control c)
        {
            tl.Controls.Add(c, 0, tl.RowCount); tl.SetColumnSpan(c, 3); tl.RowCount++;
        }

        void AddRow(TableLayoutPanel tl, string label, TextBox tb, Action browse)
        {
            tl.Controls.Add(new Label { Text = label, AutoSize = true, Anchor = AnchorStyles.Left, Margin = new Padding(3, 6, 8, 3) }, 0, tl.RowCount);
            tl.Controls.Add(tb, 1, tl.RowCount);
            var b = new Button { Text = "瀏覽…", AutoSize = true };
            b.Click += (s, e) => browse();
            tl.Controls.Add(b, 2, tl.RowCount);
            tl.RowCount++;
        }

        void Browse(TextBox tb)
        {
            using (var od = new OpenFileDialog { Filter = "光碟映像 (*.cue;*.iso)|*.cue;*.iso|所有檔案 (*.*)|*.*" })
                if (od.ShowDialog(this) == DialogResult.OK) { tb.Text = od.FileName; Prefill(new[] { od.FileName }, tb); }
        }

        // put each CUE into the row of the disc it is
        void Prefill(string[] files, TextBox fallback = null)
        {
            foreach (string f in files)
            {
                if (!f.EndsWith(".cue", StringComparison.OrdinalIgnoreCase) && !f.EndsWith(".iso", StringComparison.OrdinalIgnoreCase)) continue;
                try
                {
                    string k = pt.IdentifyCue(f);
                    int i = keys.IndexOf(k);
                    if (fallback != null && fallback != rows[i]) fallback.Text = "";
                    rows[i].Text = f;
                }
                catch (Exception ex)
                {
                    Log(Path.GetFileName(f) + "：" + ex.Message);
                }
            }
        }

        void Log(string s)
        {
            if (InvokeRequired) { BeginInvoke(new Action<string>(Log), s); return; }
            logBox.AppendText(s + "\r\n");
        }

        void Start()
        {
            var cues = rows.Select(r => r.Text.Trim().Trim('"')).Where(t => t.Length > 0).ToList();
            if (cues.Count == 0) { MessageBox.Show(this, "請至少選擇一片光碟的 CUE 檔", "提示", MessageBoxButtons.OK, MessageBoxIcon.Warning); return; }
            go.Enabled = false; logBox.Clear();
            string outDir = outBox.Text.Trim().Trim('"');
            var opts = new List<string>();
            foreach (var cb in optBoxes) if (cb.Checked) opts.Add((string)cb.Tag);
            string pdCue = rows[keys.IndexOf("pd")].Text.Trim().Trim('"');
            if (pdCue.Length == 0) pdCue = null;
            if (opts.Contains("pd_portraits") && rows[keys.IndexOf("sc3")].Text.Trim().Length > 0 && pdCue == null)
            {
                go.Enabled = true;
                MessageBox.Show(this, "要換特典光轉頭像，必須在「特典光碟」欄選擇你自己擁有的特典光碟映像。", "提示", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            var th = new Thread(() =>
            {
                int errs = 0;
                foreach (string c in cues)
                {
                    Log("== " + c);
                    try
                    {
                        pt.PatchDisc(c, outDir, Log, (i, n) => BeginInvoke(new Action(() => bar.Value = (int)Math.Min(100L, i * 100L / Math.Max(n, 1)))), opts, pdCue);
                    }
                    catch (PatchError ex) { errs++; Log("  失敗：" + ex.Message); }
                    catch (Exception ex) { errs++; Log("  錯誤：" + ex.ToString()); }
                }
                BeginInvoke(new Action(() =>
                {
                    go.Enabled = true;
                    MessageBox.Show(this, errs == 0 ? "全部完成" : string.Format("有 {0} 片失敗，請看訊息", errs), "完成",
                        MessageBoxButtons.OK, errs == 0 ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
                }));
            });
            th.IsBackground = true;
            th.Start();
        }
    }

    static class Program
    {
        [DllImport("kernel32.dll")] static extern bool AttachConsole(int pid);
        [DllImport("user32.dll")] static extern bool SetProcessDPIAware();

        static int Cli(Patcher pt, string[] args)
        {
            AttachConsole(-1);
            var stdout = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
            string outDir = null, pdSource = null; var cues = new List<string>(); var opts = new List<string>();
            for (int i = 0; i < args.Length; i++)
            {
                if (args[i] == "--cli") continue;
                if (args[i] == "--out" && i + 1 < args.Length) { outDir = args[++i]; continue; }
                if (args[i] == "--pd-source" && i + 1 < args.Length) { pdSource = args[++i]; continue; }
                if (MainForm.Flags.ContainsKey(args[i])) { opts.Add(MainForm.Flags[args[i]]); continue; }
                cues.Add(args[i]);
            }
            if (opts.Contains("pd_portraits") && pdSource == null) pdSource = pt.FindPd(cues);
            bool ok = true;
            foreach (string c in cues)
            {
                stdout.WriteLine("== " + c);
                try
                {
                    int last = 0;
                    pt.PatchDisc(c, outDir, s => stdout.WriteLine(s), (i, n) =>
                    {
                        int p = (int)(i * 100L / Math.Max(n, 1));
                        if (p >= last + 10) { last = p; stdout.WriteLine("  " + p + "%"); }
                    }, opts, pdSource);
                }
                catch (PatchError e) { ok = false; stdout.WriteLine("  失敗：" + e.Message); }
                catch (Exception e) { ok = false; stdout.WriteLine(e.ToString()); }
            }
            return ok ? 0 : 1;
        }

        [STAThread]
        static int Main(string[] args)
        {
            string here = Path.GetDirectoryName(Application.ExecutablePath);
            bool cli = args.Contains("--cli");
            Patcher pt;
            try { pt = new Patcher(Path.Combine(here, "patchdata.zip")); }
            catch (Exception e)
            {
                if (cli) { AttachConsole(-1); Console.Error.WriteLine(e.Message); }
                else MessageBox.Show(e.Message, "錯誤", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 2;
            }
            if (cli) return Cli(pt, args);
            try { SetProcessDPIAware(); } catch (Exception) { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm(pt, args));
            return 0;
        }
    }
}
