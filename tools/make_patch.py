"""Assemble the release: patchdata.zip (manifest + replacement files) next to the patcher.

python make_patch.py <scratch_root_with_extracted_discs> <x5_root> <release_dir> <version, e.g. 1.5.3>
The version is what the patcher shows in its window title.
"""
import os, re, sys, json, zipfile, shutil, hashlib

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

# ---- gameplay changes (X031.BIN = level-up in battle, X033.BIN = level-up outside battle) ----
# Each stat gain on level-up is  (per-level slope x 256 + rand(128) + rand(128)) >> 8 , where rand(128)
# is 0..127.  The optional "max growth" makes both rolls return their highest value 127, i.e. every
# level-up gives the best result the original game can roll -- what players get by reloading.
# Pattern: jsr @r9 (rand) / mov r8,r4 / mov r0,r11 / jsr @r9 / mov r8,r4 / mov r10,r1 / add r11,r1 /
#          mov r1,r4 / add r0,r4   -> each jsr becomes  mov #127,r0 .
# The routine is there twice per file (unpromoted / promoted); found by pattern so every disc version works.
_GROWTH_TAIL = '6483' '6b03' '{0}' '6483' '61a3' '31bc' '6413' '340c'
GROWTH_RAND = '490b' + _GROWTH_TAIL.format('490b')
GROWTH_FIXED_121 = 'e079' + _GROWTH_TAIL.format('e079')     # left by another mod (rolls fixed at 121)
GROWTH_MAX = 'e07f' + _GROWTH_TAIL.format('e07f')

# Garosh, 3rd promotion: HP curve 61 71 81 91 101 [12] 161 (start, Lv 4, 9, 14, 19, 29, 99).
# The Lv 29 point is a data error (12 < 101), so every level from 20 to 29 subtracts about 8 HP.
# The other two archers of the same final class (0x4C), Hayward and Kate, both have
# 63 73 83 93 103 123 163: +20 from Lv 19 to Lv 29, then +40 to Lv 99.  Garosh's curve is theirs minus 2
# everywhere else, so the missing point is 101 + 20 = 121 (also the median 1/3 step of all curves).
GAROSH_BAD = '0a' '3d47515b65' '0c' 'a1'
GAROSH_FIX = '0a' '3d47515b65' '79' 'a1'
GAROSH_FILES = {'sc3': ('/X031.BIN', '/X033.BIN', '/X046.BIN'), 'pd': ('/X031.BIN', '/X033.BIN', '/X044.BIN', '/X046.BIN')}

# Hagane (char 17, class 0x2C, joins promoted), Scenario 1 only: MP curve 19 22 26 28 30 [26] 55.
# The Lv 29 point is below the Lv 19 one, so from Lv 20 to 29 he gains almost no MP.
# Sega's own tables on Scenario 2, 3 and the Premium Disc carry the same curve with 36 there,
# so Scenario 1 gets that value.  The table is in X031 / X033 (level up) and X046.
HAGANE_BAD = '00' '13161a1c1e' '1a' '37'
HAGANE_FIX = '00' '13161a1c1e' '24' '37'
HAGANE_FILES = {'sc1': ('/X031.BIN', '/X033.BIN', '/X046.BIN')}

# Bernard (char 0x1A, class 0x05 -> 0x25): promoted AGI curve 15 19 23 26 28 32 37.  Promotion adds +3 AGI to
# the Lv 10 value, and his unpromoted curve has 11 at Lv 10, so the start must be 14 -- the other 0x05 -> 0x25
# character (char 4: 10 at Lv 10, start 13) follows that rule.  With 15 he actually starts 1 below the table and
# gains exactly +1 per level up to the next point; with 14 he reaches the table's 19 as designed (reported in
# issue #3).  Later points and his 3rd class (start = promoted Lv 20 point + 3, like everyone in class 0x4C)
# already agree, so only this byte changes.  The record is preceded by his DEF curve, which makes it unique.
BERNARD_BAD = '030f1721292f333c' '03' '0f' '13171a1c2025'
BERNARD_FIX = '030f1721292f333c' '03' '0e' '13171a1c2025'
BERNARD_FILES = {'sc2': ('/X031.BIN', '/X033.BIN', '/X046.BIN'), 'sc3': ('/X031.BIN', '/X033.BIN', '/X046.BIN'),
                 'pd': ('/X031.BIN', '/X033.BIN', '/X044.BIN', '/X046.BIN')}

# ---- experimental options in X013.BIN (battle action results); every pattern is unique on all seven discs ----
# EXP and coins of an action are scaled by the friendship bonus:  value * (100 + bonus) / 100 , bonus 0..15.
# The /100 is  dmuls.l by 0x51EB851F, then shar r1 five times.  Dropping one shar (-> nop) divides by 50,
# so the result is doubled.  EXP per action is clamped to 1..49 before the bonus, so at most 49*1.15*2 = 112:
# 99 + 112 = 211 still fits the byte EXP counter and gives one level-up (x3 or more could overflow it).
_SHAR5 = '4121' * 5
_SHAR4 = '4121' * 4 + '0009'
EXP_X2 = ('321d010a' + _SHAR5 + '4200322a31282911', '321d010a' + _SHAR4 + '4200322a31282911')
GOLD_X2 = ('321d63b1010a' + _SHAR5 + '4200322a31282b11', '321d63b1010a' + _SHAR4 + '4200322a31282b11')
# Friendship points (-100..100 per pair, levels at 10/20/30/45):  +1 when healing / supporting an ally
# (mov #1,r6 before the add call; Scenario 1 calls it through r13, the others through r12) and +1, or +2
# when the enemy falls, to the ally who attacked the same enemy before (mov #1,r8 / mov #2,r8).  x2 here.
FRIEND_SUPPORT = {'sc1': ('e60164824d0b', 'e60264824d0b')}
FRIEND_SUPPORT_OTHER = ('e60164824c0b', 'e60264824c0b')
FRIEND_ATTACK = ('8f01e801e802', '8f01e802e804')
# At 45 points a pair rolls its compatibility (mostly 10 %); a failed roll takes 10 points off
# (mov #-10,r6 / mov r9,r5 / jsr @r0 / mov r10,r4).  Adding 0 instead keeps them at the top level.
FRIEND_NODROP = ('e6f66593400b64a3', 'e6006593400b64a3')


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


def main(scratch, x5root, rel, version):
    assert re.fullmatch(r'\d+\.\d+\.\d+', version), 'version must look like 1.5.3'
    os.makedirs(rel, exist_ok=True)
    table = json.load(open(os.path.join(x5root, 'prefix_table.json'), encoding='utf-8'))
    # JP_QUAD/CN_QUAD in 1ST.BIN is the NOWLOAD.SPR sprite command: 192x34 "Now Loading" in the corner (JP)
    # vs the 320x224 full-screen 有愛漢化 splash (CN).  The patch keeps / restores the JP one.
    man = dict(name='光明與黑暗III 繁體中文化補丁', version=version, discs={})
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
        # gameplay: Garosh HP bug fix (always), max growth (only when the player ticks the option)
        for f in GAROSH_FILES.get(disc, ()):
            ops.append(dict(op='subst', file=f, olds=[GAROSH_BAD], new=GAROSH_FIX, soft=True, what='修正加洛修轉職後升級扣 HP'))
        for f in HAGANE_FILES.get(disc, ()):
            ops.append(dict(op='subst', file=f, olds=[HAGANE_BAD], new=HAGANE_FIX, soft=True, what='修正鋼升級時 MP 不成長'))
        for f in BERNARD_FILES.get(disc, ()):
            ops.append(dict(op='subst', file=f, olds=[BERNARD_BAD], new=BERNARD_FIX, soft=True, what='修正巴納德轉職後速度起始值'))
        for f in ('/X031.BIN', '/X033.BIN'):
            ops.append(dict(op='subst', file=f, olds=[GROWTH_RAND, GROWTH_FIXED_121], new=GROWTH_MAX, soft=True,
                            option='max_growth', what='角色成長最大化'))
        for (old, new), opt, what in ((EXP_X2, 'exp_x2', '經驗值 2 倍'), (GOLD_X2, 'gold_x2', '金錢 2 倍'),
                                      (FRIEND_SUPPORT.get(disc, FRIEND_SUPPORT_OTHER), 'friend_x2', '好感度加點 2 倍（輔助）'),
                                      (FRIEND_ATTACK, 'friend_x2', '好感度加點 2 倍（接力攻擊）'),
                                      (FRIEND_NODROP, 'friend_nodrop', '取消摯友判定失敗扣 10 點')):
            ops.append(dict(op='subst', file='/X013.BIN', olds=[old], new=new, soft=True, option=opt, what=what))
        # the 有愛漢化 boot splash (NOWLOAD.SPR) is no longer added: the original NOW LOADING screen stays
        if disc == 'sc3':
            # opt-in: the redrawn third-class portraits, read from the player's own Premium Disc at patch time;
            # data/pd_portraits.json holds only which pieces to take and SHA-1 sums, none of the art
            spec = json.load(open(os.path.join(HERE, '..', 'data', 'pd_portraits.json'), encoding='utf-8'))
            ops.append(dict(op='pd_portraits', file='/FACE64D.DAT', option='pd_portraits',
                            what='改用特典光碟的光轉頭像', **spec))
        man['discs'][disc] = dict(title=info['title'], detect=info['detect'], ops=ops)
    man['prefix_table'] = table
    zf.writestr('manifest.json', json.dumps(man, ensure_ascii=False, indent=1))
    zf.close()
    for f in ('patcher.py', 'disc.py', 'x5.py', 'portraits.py'):
        shutil.copy(os.path.join(HERE, f), os.path.join(rel, f))
    # the text font's license (SIL OFL 1.1) travels with the glyphs built from it
    lic = os.path.join(rel, '授權')
    shutil.rmtree(lic, ignore_errors=True)
    fp = os.path.join(HERE, '..', 'fonts', 'fusion-pixel')
    dst = os.path.join(lic, 'Fusion-Pixel-Font')
    shutil.copytree(os.path.join(fp, 'LICENSES'), os.path.join(dst, 'LICENSES'))
    shutil.copy(os.path.join(fp, 'OFL.txt'), os.path.join(dst, 'OFL.txt'))
    print('release written to', rel, os.path.getsize(os.path.join(rel, 'patchdata.zip')), 'bytes')


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
