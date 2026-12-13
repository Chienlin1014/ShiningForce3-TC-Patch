"""Full story script (TC) for SC1-3 with speakers recovered from the X1 event code.

usage: python make_script.py <scratch with sc1jp/sc2jp/sc3jp> <out dir>

How speakers are found: event code (SH-2) stores a message number into a work-RAM slot, then calls the
talk routine 0x060700E4 with r4 = actor; each further talk call shows the next message.  Actor 0-59 is a
character ({11:actor+1}); higher actors are scene NPC slots, named from the "{9}{4}{8}{x}NAME：{7}" label
the game puts on a character's first line in a scene.
"""
import os, sys, re, json, struct, collections

TALK = 0x060700E4
SLOT = {'sc1': 0x06021EF4, 'sc2': 0x06023984, 'sc3': 0x06023B04}
LO = {'sc1': 0x700, 'sc2': 0x800, 'sc3': 0x900}          # map dialogue starts here
NAME0 = {'sc1': 310, 'sc2': 313, 'sc3': 313}             # {11:n} = flat[NAME0 + n]
HERO = {'sc1': '辛比歐斯', 'sc2': '梅迪恩', 'sc3': '朱里安'}
HERO_ACTOR = {'sc1': 0, 'sc2': 20, 'sc3': 7}                    # the silent hero only ever says "……"   # {10}: the player-named hero
TITLE = {'sc1': '第一部 王都的巨神', 'sc2': '第二部 被狙擊的神子', 'sc3': '第三部 冰壁的邪神宮'}
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '..', 'data')
LABEL = re.compile(r'\{9\}\{4\}\{8\}\{[0-9A-F]+\}(.*?)：\{7\}')


def u16(d, a): return struct.unpack('>H', d[a:a + 2])[0]
def u32(d, a): return struct.unpack('>I', d[a:a + 4])[0]


def scan(d, slot):
    """Linear walk over SH-2 code with constant tracking; literal pools are skipped."""
    regs = {}; cur = None; out = []; pend = []; data = set()
    a = 0; n = len(d) - 1

    def mark(op, a):
        hi = op >> 12; i8 = op & 0xff
        if hi == 0xD:
            la = ((a + 4) & ~3) + i8 * 4; data.update(range(la, la + 4))
        elif hi == 9:
            la = a + 4 + i8 * 2; data.update(range(la, la + 2))

    def ex(op, a):
        nonlocal cur
        hi = op >> 12; rn = (op >> 8) & 15; rm = (op >> 4) & 15; i8 = op & 0xff; s8 = i8 - 256 if i8 > 127 else i8
        if hi == 0xE: regs[rn] = s8
        elif hi == 0xD:
            la = ((a + 4) & ~3) + i8 * 4
            regs[rn] = u32(d, la) if la + 4 <= len(d) else None
        elif hi == 9:
            la = a + 4 + i8 * 2; v = u16(d, la) if la + 2 <= len(d) else None
            regs[rn] = (v - 65536 if v is not None and v > 32767 else v)
        elif hi == 6 and op & 15 == 3: regs[rn] = regs.get(rm)
        elif hi == 7 and regs.get(rn) is not None: regs[rn] += s8
        elif hi == 1:
            disp = (op & 15) * 4
            if regs.get(rn) is not None and regs[rn] + disp == slot and regs.get(rm) is not None and 0x100 <= regs[rm] < 0x1000:
                cur = regs[rm]; pend.append(cur)

    while a < n:
        if a in data:
            a += 2; continue
        op = u16(d, a); mark(op, a)
        if a + 2 < n and a + 2 not in data: mark(u16(d, a + 2), a + 2)
        if op & 0xf0ff == 0x400b:                      # jsr @rn; the delay slot runs first
            tgt = regs.get((op >> 8) & 15)
            ex(u16(d, a + 2), a + 2)
            if tgt == TALK and cur is not None:
                for v in dict.fromkeys(pend):
                    if v != cur: out.append((a, v, regs.get(4)))
                out.append((a, cur, regs.get(4))); cur += 1
                pend.clear()
            for r in range(8): regs.pop(r, None)
            a += 4; continue
        if op == 0x000b or op & 0xf000 == 0xa000:     # rts / bra
            ex(u16(d, a + 2), a + 2)
            if op == 0x000b: regs = {k: v for k, v in regs.items() if k >= 8}
            a += 4; continue
        ex(op, a); a += 2
    return out


def clean(t, names, hero):
    t = re.sub(r'\{[89BC]\}\{[0-9A-F]+(?::[0-9A-F]+)?\}', '', t)    # codes that take one argument
    t = re.sub(r'\{11:([0-9A-F]+)\}', lambda m: names(int(m.group(1), 16)), t)
    t = t.replace('{10}', hero)
    for k, v in (('{12}', '〈角色〉'), ('{13}', '〈職業〉'), ('{14}', '〈道具〉'), ('{15}', '〈物品〉'), ('{16}', '〈數量〉'),
                 ('{1A}', '〈名字〉')):
        t = t.replace(k, v)
    t = re.sub(r'\{1\}', '　', t)
    t = re.sub(r'\{[0-9A-F]+(?::[0-9A-F]+)?\}', '', t)
    return t.strip()


def main():
    S, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    for disc in ('sc1', 'sc2', 'sc3'):
        B = json.load(open(os.path.join(DATA, f'text_{disc}_zht.json'), encoding='utf-8'))
        flats = {f: [m for bk in b for m in bk] for f, b in B.items()}
        # text shared by many files at the same index (examine messages and the like) is not story text
        common = collections.Counter((i, m) for f, fl in flats.items() for i, m in enumerate(fl) if i >= LO[disc] and m)
        shared = {k for k, v in common.items() if v >= 6}

        def namefn(fl):
            return lambda n: TAG(fl[NAME0[disc] + n]) if NAME0[disc] + n < len(fl) else '？'
        TAG = lambda s: re.sub(r'\{[^}]*\}', '', s)
        any_fl = next(iter(flats.values()))
        party = lambda a: TAG(any_fl[NAME0[disc] + a + 1])
        root = os.path.join(S, disc + 'jp')
        x1s = sorted(f for f in os.listdir(root) if f.startswith('X1') and f.endswith('.BIN'))
        events = {f: scan(open(os.path.join(root, f), 'rb').read(), SLOT[disc]) for f in x1s}
        hero = HERO[disc]
        stat = collections.Counter()

        def label_of(t, fl):
            m = LABEL.search(t)
            return clean(m.group(1), namefn(fl), hero) if m else None

        # pair every X1 with the X5 that holds its text
        pairs = {}
        for f, ev in events.items():
            if not ev: continue
            best = None
            for c, fl in flats.items():
                sc = good = bad = 0
                for _, m, a in ev:
                    if m >= len(fl) or not fl[m]: sc -= 2; bad += 1; continue
                    if (m, fl[m]) in shared: continue
                    sc += 1
                    lab = label_of(fl[m], fl)
                    if lab and a is not None and 0 <= a < 60:
                        if lab == party(a & 0xff): good += 1
                        else: bad += 1
                    if a == HERO_ACTOR[disc] and not lab:
                        if re.fullmatch(r'[…。．.！？]*', clean(fl[m], namefn(fl), hero)): good += 1
                        else: bad += 1
                same = f[2:-4] == c[2:-4]
                if not same and good - bad < 2: continue
                sc += 4 * (good - bad) + (20 if same else 0)
                if best is None or sc > best[0]: best = (sc, c)
            if best is None: continue
            pairs[f] = best[1]

        # speakers per X5 message
        spk = collections.defaultdict(collections.Counter)
        for f, ev in events.items():
            if f not in pairs: continue
            fl = flats[pairs[f]]; npc = {}
            ordered = sorted(ev)
            for _, m, a in ordered:                 # learn NPC slot names from labels
                if m < len(fl) and a is not None:
                    lab = label_of(fl[m], fl)
                    if lab and not (0 <= (a & 0xff) < 60 and a >= 0): npc.setdefault(a, lab)
            for _, m, a in ordered:
                if m >= len(fl): continue
                lab = label_of(fl[m], fl)
                if a is not None and a < 0: who = lab or '（旁白）'
                elif a is not None and 0 <= (a & 0xff) < 60: who = lab or party(a & 0xff)
                elif a is not None: who = lab or npc.get(a)
                else: who = lab
                if who: spk[(pairs[f], m)][who] += 1
                if lab and a is not None and 0 <= a < 60:
                    stat['label ok' if lab == party(a & 0xff) else 'label mismatch'] += 1

        lines = [f'光明與黑暗III {TITLE[disc]}　劇情文本（繁體中文版補丁的譯文）', '',
                 '說明：',
                 '・依遊戲的場景文字檔分段（■ 後面是檔名代號），段落依檔名排列，段內大致是劇情順序。',
                 '・說話者是從遊戲的事件程式推算出來的，主要劇情對話大多有標，可能有少數判斷錯誤。',
                 '・「（旁白）」是畫面上的說明文字；行首空白、沒有名字的句子，是路人、隊友閒聊',
                 '　或無法判定說話者的句子。',
                 f'・主角名字一律以預設名「{hero}」顯示。', '']
        nmsg = nspk = 0
        for c in sorted(flats):
            fl = flats[c]; body = []
            for i in range(LO[disc], len(fl)):
                t = fl[i]
                if not t or (i, t) in shared: continue
                txt = clean(LABEL.sub('', t), namefn(fl), hero)
                if not txt or not re.search(r'[一-鿿…！？]', txt): continue
                who = spk[(c, i)].most_common(1)[0][0] if spk[(c, i)] else label_of(t, fl)
                nmsg += 1; nspk += bool(who)
                body.append(f'{who}：{txt}' if who else f'　{txt}')
            if body:
                lines += [f'■ {c[:-4]}', ''] + body + ['']
        path = os.path.join(outdir, f'{TITLE[disc].split()[0]}_劇情文本.txt')
        open(path, 'w', encoding='utf-8-sig', newline='\r\n').write('\n'.join(lines) + '\n')
        print(disc, 'messages', nmsg, 'with speaker', nspk, dict(stat), '->', path)
        print('  pairs:', {k[2:-4]: v[2:-4] for k, v in pairs.items() if k[2:] != v[2:]})


if __name__ == '__main__':
    main()
