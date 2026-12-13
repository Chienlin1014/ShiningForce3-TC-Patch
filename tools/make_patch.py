"""Assemble the release: patchdata.zip (manifest + replacement files) next to the patcher.

python make_patch.py <scratch_root_with_extracted_discs> <x5_root> <release_dir>
"""
import os, sys, json, zipfile, shutil, hashlib

HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, '..', 'data'); WORK = os.path.join(HERE, '..', 'work')

DISCS = {
    'sc1': dict(title='第一部 王都的巨神', detect='/X5ASPI_1.BIN'),
    'sc2': dict(title='第二部 被狙擊的神子', detect='/X52BAL2.BIN'),
    'sc3': dict(title='第三部 冰壁的邪神宮', detect='/X5ASPI_H.BIN'),
    'pd':  dict(title='特典光碟 (Premium Disc)', detect='/X5PREM.BIN'),
}
JP_QUAD = '1822ffe00048009f0048009f0069ffe00069'
CN_QUAD = '28e0ff60ff90009fff90009f006fff60006f'
PAGES = (0x7df4, 0x7e78, 0x7efc)


def grid_pages(scratch, table):
    jp = open(os.path.join(scratch, 'sc3jp', 'X032.BIN'), 'rb').read()
    cn = open(os.path.join(scratch, 'sc3cn', 'X032.BIN'), 'rb').read()
    jpp = [jp[o:o + 104] for o in PAGES]; cnp = [cn[o:o + 104] for o in PAGES]
    code = {}
    for i, c in enumerate(table):
        if c and c not in code:
            code[c] = 0x20 + i
    names = [table[c - 0x20] for c in list(range(0x9A, 0x100)) + [0x7A] if table[c - 0x20]]
    names = sorted(set(names), key=lambda c: c.encode('cp950', 'replace'))
    extra = []
    for x in cnp[0] + cnp[1]:
        if 0x20 < x < 0x9A and x != 0x7A and x not in extra:
            extra.append(x)
    seq = [code[c] for c in names] + [x for x in extra]
    newp = []
    k = 0
    for p in cnp[:2]:
        b = bytearray(p)
        for i, x in enumerate(b):
            if x != 0x20:
                b[i] = seq[k] if k < len(seq) else 0x20; k += 1
        newp.append(bytes(b))
    if k < len(names):
        raise ValueError('name grid too small')
    p3 = bytes(0x20 if x == 0x7A else x for x in cnp[2])
    newp.append(p3)
    return [dict(op='port', file='/X032.BIN', olds=[jpp[i].hex(), cnp[i].hex()], new=newp[i].hex(),
                 what='取名畫面字表 %d' % (i + 1)) for i in range(3)]


def main(scratch, x5root, rel):
    os.makedirs(rel, exist_ok=True)
    table = json.load(open(os.path.join(x5root, 'prefix_table.json'), encoding='utf-8'))
    # JP_QUAD/CN_QUAD in 1ST.BIN is the NOWLOAD.SPR sprite command: 192x34 "Now Loading" in the corner (JP)
    # vs the 320x224 full-screen 有愛漢化 splash (CN).  The patch keeps / restores the JP one.
    man = dict(name='光明與黑暗III 繁體中文化補丁', version='1.0.2', discs={})
    zf = zipfile.ZipFile(os.path.join(rel, 'patchdata.zip'), 'w', zipfile.ZIP_DEFLATED, compresslevel=9)

    def add(member, data):
        zf.writestr(member, data)
        return member
    # Chinese (有愛漢化) discs: undo their boot splash so every disc ends up the same (no-op on JP discs)
    jp_nowload = open(os.path.join(HERE, '..', 'data', 'NOWLOAD_jp.SPR'), 'rb').read()
    common = grid_pages(scratch, table) + [
        dict(op='port', file='/1ST.BIN', olds=[CN_QUAD], new=JP_QUAD, what='讀取畫面顯示（還原原版）'),
        dict(op='replace', file='/NOWLOAD.SPR', data=add('common/NOWLOAD.SPR', jp_nowload), skip_if_same=True,
             what='讀取畫面（還原原版 Now Loading）')]
    for disc, info in DISCS.items():
        ops = list(common)
        xdir = os.path.join(x5root, disc)
        if not os.path.isdir(xdir):
            print('skip', disc, '(no text built)'); continue
        for fn in sorted(os.listdir(xdir)):
            if not fn.startswith('X5') or not fn.endswith('.BIN'):
                continue
            data = open(os.path.join(xdir, fn), 'rb').read()
            op = dict(op='replace', file='/' + fn, data=add(f'{disc}/{fn}', data), sha1=hashlib.sha1(data).hexdigest())
            if disc == 'sc2' and fn == 'X5BTL218.BIN':
                v2 = open(os.path.join(xdir, 'X5BTL218.V2000'), 'rb').read()
                op = dict(op='x5variant', file='/X5BTL218.BIN', by_last_bank={'73': op['data'], '83': add('sc2/X5BTL218.V2000', v2)})
            ops.append(op)
        # graphics
        # title screen (PRESS START BUTTON): keep / restore the original Japanese logo (no-op on JP discs)
        if disc in ('sc1', 'sc2', 'sc3'):
            ops.append(dict(op='replace', file='/LOGO.SPR', data=add(f'{disc}/LOGO.SPR', open(os.path.join(DATA, f'LOGO_jp_{disc}.SPR'), 'rb').read()),
                            skip_if_same=True, what='標題畫面（還原原版）'))
        if disc in ('sc1', 'sc2', 'sc3'):
            ops.append(dict(op='replace', file='/STTL1.SPR', data=add(f'{disc}/STTL1.SPR', open(os.path.join(WORK, f'STTL1_{disc}.SPR'), 'rb').read()), what='章節標題卡'))
        if disc == 'pd':
            ops.append(dict(op='replace', file='/STTL1.SPR', data='sc3/STTL1.SPR', what='章節標題卡'))
            # premium disc menus redrawn in Traditional Chinese (tools/pdmenu.py)
            for n, what in (('MODESEL', '特典選單'), ('MOVIESEL', '影片選擇畫面'), ('MOVSEL2', '影片選擇畫面 2')):
                ops.append(dict(op='replace', file=f'/{n}.SPR', data=add(f'pd/{n}.SPR', open(os.path.join(WORK, 'pdmenu', f'{n}_tc.SPR'), 'rb').read()), what=what))
        # the 有愛漢化 boot splash (NOWLOAD.SPR) is no longer added: the original NOW LOADING screen stays
        man['discs'][disc] = dict(title=info['title'], detect=info['detect'], ops=ops)
    man['prefix_table'] = table
    zf.writestr('manifest.json', json.dumps(man, ensure_ascii=False, indent=1))
    zf.close()
    for f in ('patcher.py', 'disc.py', 'x5.py'):
        shutil.copy(os.path.join(HERE, f), os.path.join(rel, f))
    print('release written to', rel, os.path.getsize(os.path.join(rel, 'patchdata.zip')), 'bytes')


if __name__ == '__main__':
    main(*sys.argv[1:4])
