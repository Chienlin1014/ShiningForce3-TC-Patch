"""Simplified -> Taiwan Traditional, then apply the CSV names.  Writes text_<disc>_zht.json."""
import os, re, json, csv, collections, opencc
import native_text
HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, '..', 'data')
CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'names', '人名地名對照_全三部.csv')
s2tw = opencc.OpenCC('s2tw'); t2s = opencc.OpenCC('t2s')
TOK = re.compile(r'(\{[^}]*\})')

# Taiwan wording / OpenCC corrections applied after s2tw (plain substring replace, in order)
FIXES = [
    ('臺', '台'), ('鍾', '鐘'),
    ('信息', '訊息'), ('窗口', '視窗'), ('設置', '設定'), ('激光', '雷射'), ('數據', '資料'),
    ('搜索', '搜尋'), ('回覆', '回復'), ('艾恩裡齊', '艾恩里齊'), ('古裡福', '古里福'),
]


def conv_text(s):
    parts = TOK.split(s); out = []
    for p in parts:
        if p.startswith('{'):
            out.append(p); continue
        t = s2tw.convert(p)
        for a, b in FIXES:
            t = t.replace(a, b)
        out.append(t)
    return ''.join(out)


# context rules applied before the generic name table (place name オブサーブ -> 觀察之村)
CTX_RULES = [
    (re.compile(r'奧布薩布(?:之|的)?(\{3\})?塔'), lambda m: '觀察之' + (m.group(1) or '') + '塔'),
    (re.compile(r'奧布薩布展望塔'), lambda m: '觀察展望塔'),
    (re.compile(r'奧布薩布遺蹟'), lambda m: '觀察遺蹟'),
    (re.compile(r'奧布薩布村'), lambda m: '觀察之村'),
]


def load_names():
    rows = list(csv.reader(open(CSV, encoding='utf-8-sig')))[1:]
    pairs = []
    for r in rows:
        cur, new = r[2].strip(), r[3].strip()
        if not cur or not new or cur == new:
            continue
        canon = conv_text(t2s.convert(cur))
        pairs.append((canon, new, r[0]))
    # variant / mistyped spellings found in the Chinese script
    pairs += [('阿帕斯', '亞斯比亞', '異寫'), ('馬羅里', '馬洛里', '異寫'), ('布爾扎神殿', '普魯桑神殿', '異寫')]
    return pairs


# single-character names that are also ordinary characters: replace by context
SINGLE_RULES = [
    # ジェーン 簡 -> 珍, except the words 簡單 簡直 簡樸 ...
    ('簡', re.compile(r'(?<![精書竹])簡(?![單直樸陋易短潔略稱化要介便明訊報體])'), '珍'),
    # ペン 盼 -> 翩, except 期盼 盼望 苦盼已久 盼來 ...
    ('盼', re.compile(r'(?<![期企苦顧])盼(?![望已來著那你])'), '翩'),
]
_split_rx = {}


def join_split_names(s, pairs, mode='auto'):
    """Move control codes that split a multi-character name out of the name.
    A break in the second half goes after the name, otherwise before it."""
    orig = s
    for cur, new, cat in pairs:
        if len(cur) < 2: continue
        rx = _split_rx.get(cur)
        if rx is None:
            rx = _split_rx[cur] = re.compile(re.escape(cur[0]) + ''.join(r'((?:\{[^}]*\})+)?' + re.escape(c) for c in cur[1:]))
        def rep(m, cur=cur):
            gs = m.groups()
            if not any(gs): return m.group(0)
            toks = ''.join(g for g in gs if g)
            k = next(i for i, g in enumerate(gs) if g) + 1
            after = k * 2 >= len(cur) if mode == 'auto' else mode == 'after'
            return cur + toks if after else toks + cur
        s = rx.sub(rep, s)
    if s != orig:   # do not start a line with punctuation
        s = re.sub(r'((?:\{[35]\})+)([，。、！？；：])', r'\2\1', s)
    return s


def line_width(s):
    return max(sum(1 if ord(c) < 0x80 else 2 for c in TOK.sub('', l)) / 2
               for l in re.split(r'\{(?:3|1|2|1E)\}', s))


def join_fit(s, pairs):
    """join_split_names, choosing the placement that keeps lines inside the window."""
    t = join_split_names(s, pairs)
    limit = max(line_width(s), 18)
    if t == s or line_width(t) <= limit:
        return t
    return min((join_split_names(s, pairs, m) for m in ('before', 'after')), key=line_width)


def apply_names(s, pairs, stats):
    parts = TOK.split(s); out = []
    whole = TOK.sub('', s)
    for p in parts:
        if p.startswith('{'):
            out.append(p); continue
        for cur, new, cat in pairs:
            if len(cur) == 1:
                rule = next((r for r in SINGLE_RULES if r[0] == cur), None)
                if rule:
                    n = len(rule[1].findall(p))
                    if n: stats[cur] += n; p = rule[1].sub(rule[2], p)
                elif whole == cur:        # other single-char names only as a whole entry
                    if p == cur:
                        p = new; stats[cur] += 1
                continue
            if cur in p:
                stats[cur] += p.count(cur); p = p.replace(cur, new)
        out.append(p)
    return ''.join(out)


# hand re-wrapped lines (a longer new name pushed a line past the window), exact match on the result
MANUAL = {
    # errors in the original Chinese script, checked against the Japanese
    '他是我已經亡故的戀人{11:25}的弟弟，{3}由衷地希望打敗在碼頭戰中殺死哥哥們{3}的{11:1}軍……{1}海多蘭德和帝國的友好條約的決裂，{3}{11:26}失去了和共和國軍戰鬥的機會，{11:3EA}以，他把希望寄託於{11:15}軍。{2}':
    '他是我已經亡故的戀人{11:25}的弟弟，{3}由衷地希望打敗在碼頭戰中殺死哥哥們{3}的{11:1}軍……{1}海多蘭德和帝國的友好條約決裂，{3}{11:26}失去了和共和國軍戰鬥的機會，{3}所以，他希望到{11:15}軍任職。{2}',
    '{9}{4}{8}{6}{11:2}：{7}{3}{C}{B}啊，你是帝國的坎貝爾將軍，{3}還有……3王子……。{2}':
    '{9}{4}{8}{6}{11:2}：{7}{3}{C}{B}啊，你是帝國的坎貝爾將軍，{3}還有……您是……。{2}',
    '那麼，還有{11:2D}……。{2}': '那麼，剩下的就是{11:2C}的事了……。{2}',
    '這裡的人對你還不熟悉，所以你去{3}薩拉班德的各個地方逛逛，和居民們多交流{3}交流，收集一些我們得不到的情報吧。{2}':
    '這裡的人對你還不熟悉，所以你去{3}薩拉班德各地逛逛，和居民們多交流{3}交流，收集一些我們得不到的情報吧。{2}',
    '因厭惡多米奈特皇帝對帝國的完全支配{3}而成為斯瓦普蘭德領主的原帝國皇族，{3}和海多蘭德的領主達卡一起發動對{3}多米奈特皇帝的決戰而敗北，其妻叫伊利亞{3}還有一雙兒女伊阿宋和洛瑪特拉。{3}':
    '因厭惡多米奈特皇帝對帝國的完全支配{3}而成為斯瓦普蘭德領主的原帝國皇族，{3}和海多蘭德的領主達卡一起發動對{3}多米奈特皇帝決戰而敗北，其妻叫伊利亞{3}還有一雙兒女伊阿宋和洛瑪特拉。{3}',
    '{8}{4}{9}{2}怦怦怦怦{5}{7}，從現在起，這裡……將上演{3}薩拉班德有史以來最大規模逮捕罪犯行動。{2}':
    '{8}{4}{9}{2}怦怦怦怦{5}{7}，從現在起，這裡……將上演{3}薩拉班德有史以來最大規模的逮捕行動。{2}',
    '呵呵，因國內的政情不安所累才被{3}亞羅杭特軍佔領了亞斯比亞，我一直覺得那僅{3}僅是一時而已，可不是嘛。{2}':
    '呵呵，因國內政情不安所累，才被{3}亞羅杭特軍佔領了亞斯比亞，我一直{3}覺得那僅僅是一時而已，可不是嘛。{2}',
    '{9}{4}{8}{6}血雨暗殺團 王：{7}{3}哼哼，那個人，我記得好像是在{3}艾爾貝賽姆神殿被我們打敗中的一個……。{2}':
    '{9}{4}{8}{6}血雨暗殺團 王：{7}{3}哼哼，那個人，我記得好像是在{3}艾爾貝賽姆神殿被我們打敗的一個……。{2}',
    '失望於現狀與共和理念相差太遠，為了構築{3}新秩序掀起叛亂卻遭失敗，失意中，被{3}布萊巴布爾利用為破壞共和國的體制而戰鬥，{3}被{11:8}軍擊敗武藝高超的厄運將軍。{3}':
    '失望於現狀與共和理念相差太遠，為了構築{3}新秩序掀起叛亂卻遭失敗，失意中，{3}被布萊巴布爾利用來破壞共和國體制，{3}最終被{11:8}軍擊敗，武藝高超的厄運將軍。{3}',
    '曾是海門號先遣隊的調查員，由於{3}普魯桑的侵略迪斯特尼亞陷入危機，發揮其飛{3}行系的機動力，接受了把皇帝的信送給{3}馬傑斯提王子的任務而出發的飛馬騎士。{3}':
    '曾是海門號先遣隊的調查員，由於普魯桑{3}的侵略使迪斯特尼亞陷入危機，發揮其{3}飛行系的機動力，接受了把皇帝的信送給{3}馬傑斯提王子的任務而出發的飛馬騎士。{3}',
}


# translation fixes found by checking against the Japanese script (exact match on the result)
MANUAL.update(json.load(open(os.path.join(DATA, 'tc_fixes.json'), encoding='utf-8')))


# plain typos in the original script, replaced everywhere
TYPOS = [(re.compile('撮施'), '措施'), (re.compile('漸愧'), '慚愧'), (re.compile('(?<!尼)內特雷姆'), '貝尼特雷姆'),
         (re.compile('怎么'), '怎麼'), (re.compile('瞭如此'), '了如此'), (re.compile('采購'), '採購'),
         (re.compile('准許'), '準許'), (re.compile(r'拉\{3\}面'), '拉{3}麵'),
         # rare variant forms the Fusion Pixel font does not have: use the standard Taiwan forms
         (re.compile('懮'), '憂'), (re.compile('衚衕'), '胡同'),
         # OpenCC reads 布雷 (mine-laying) / 布教 (preaching) as words and writes 佈: wrong inside names
         (re.compile(r'佈((?:\{[0-9A-F:]+\})*雷)'), r'布\1'), (re.compile(r'(薩(?:\{[0-9A-F:]+\})*)佈'), r'\1布')]


def fix_typos(t):
    for rx, r in TYPOS:
        t = rx.sub(r, t)
    return t


# ---- item / spell / class names (建議譯名_道具魔法職業.csv) ----
ITEM_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'names', '建議譯名_道具魔法職業.csv')
SERIES = [('標槍', '騎槍'), ('戟', '斧槍'), ('護手', '指虎'), ('飛彈', '炮彈'), ('飛鏢', '手裡劍')]
SERIES_KEEP = {'標槍魔杖', '迴旋飛鏢'}
NAMELIKE = re.compile(r'^[^，。！？…、\s]{1,8}$')


# one current name shared by two items: decided by item id (item n = entry n after the one before 青銅小刀)
BY_ID = {'天使法杖': {182: '熾天使法杖', 291: '拉菲爾法杖'}}
# enemy names that are proper names (safe in dialogue too); the rest only inside the enemy list
ENEMY_EVERYWHERE = [('合金戰車', '合金炮手'), ('僱傭兵', '傭兵'), ('艾爾林克', '艾立克'), ('高利亞多', '歌利亞'), ('泥偶', '土偶'),
                    ('鳥身女怪', '哈比'), ('夢魔女妖', '魅魔'), ('石像怪', '石像鬼'), ('入侵隊長', '進攻隊長'),
                    ('剪刀鉗蟹', '剪刀蟹'), ('巨型盔甲士兵', '巨人鎧甲'), ('白武士', '白騎士'), ('黑武士', '黑騎士'),
                    ('地獄雙頭犬', '地獄三頭犬'), ('多頭蛇怪', '九頭蛇'), ('暗黑之杖', '負力之杖')]
# enemy list (from 薩拉班德士兵) and special list (from 會心一擊) entries, by position; see gen_name_positions.py
POSITIONS = json.load(open(os.path.join(DATA, 'name_positions.json'), encoding='utf-8'))
POS_STATS = collections.Counter()
CLASS_SPAN = 110        # class names: the entries from 劍士 on (same names elsewhere are enemies / titles)


def load_item_names():
    whole, sub, spell, everywhere = {}, [], [], [('等離子', '電漿'), ('奧格騎手', '食人魔騎手')] + ENEMY_EVERYWHERE
    global CLASSES
    CLASSES = {}
    for r in list(csv.reader(open(ITEM_CSV, encoding='utf-8-sig')))[1:]:
        if not r[5]:
            continue
        for cur in r[3].split(' / '):
            cur = re.sub(r'\[\d+\]$', '', cur)
            if cur == r[4]:
                continue
            if r[0] == '職業':
                CLASSES[cur] = r[4]; continue
            if cur in BY_ID:
                continue
            whole[cur] = r[4]
            if r[0] == '道具武器' and cur != '戟':
                sub.append((cur, r[4]))
            elif r[0] == '魔法':
                (everywhere if len(cur) >= 4 else spell).append((cur, r[4]))
    sub.sort(key=lambda x: -len(x[0]))
    # spells that are ordinary words (援助, 沉默 ...): only in skill / effect lists
    spell = [(re.compile(r'(?:(?<=學會)|(?<=L\d)|(?<=必殺技 )|(?<= ))' + re.escape(c) + r'|(?<=、)' + re.escape(c) +
                         r'(?=、| |$)|' + re.escape(c) + r'(?=L\d|魔法|效果)'), n) for c, n in spell]
    return whole, sub, spell, everywhere


ITEMS = load_item_names()


def apply_items(t):
    whole, sub, spell, everywhere = ITEMS
    bare = TOK.sub('', t).strip()
    parts = TOK.split(t); out = []
    for p in parts:
        if p.startswith('{'):
            out.append(p); continue
        if bare in whole and bare in p:
            p = p.replace(bare, whole[bare])
        else:
            for c, n in sub + everywhere:
                p = p.replace(c, n)
            for rx, n in spell:
                p = rx.sub(n, p)
        if NAMELIKE.match(bare) and bare not in SERIES_KEEP or re.search('技$|系列武器', bare):
            for c, n in SERIES:
                p = re.sub(re.escape(c) + r'(?=$|技|系列武器)', n, p)
        out.append(p)
    return ''.join(out)


def fix_positional(nb, disc, only=None):
    """Class names (only inside the class list), BY_ID item names, enemy and special names by position.
    only: set of (bank, msg) the class / item part may touch (enemy / special entries are checked by old name)."""
    flat = [(bi, mi) for bi, b in enumerate(nb) for mi in range(len(b))]
    bare = [TOK.sub('', nb[bi][mi]).strip() for bi, mi in flat]
    starts = [(k, 'enemy') for k in range(len(bare) - 1) if bare[k] == '薩拉班德士兵' and bare[k + 1] in ('僱傭兵', '傭兵')]
    starts += [(k, 'special') for k in range(len(bare) - 1) if bare[k] == '會心一擊' and bare[k + 1] == '反擊']
    if '劍士' in bare:     # sparse lists (battle files list only their own enemies): count from the class list
        c0 = bare.index('劍士')
        starts += [(c0 + POSITIONS[disc]['enemy_from_class'], 'enemy'), (c0 + POSITIONS[disc]['special_from_class'], 'special')]
    for k0, kind in sorted(set(starts)):
        for off, olds, new in POSITIONS[disc][kind]:
            k = k0 + off
            if k >= len(flat) or not bare[k] or bare[k] == new:
                continue
            if bare[k] in olds:
                bi, mi = flat[k]; nb[bi][mi] = nb[bi][mi].replace(bare[k], new); POS_STATS[kind, 'ok'] += 1
            else:
                POS_STATS[kind, 'skip'] += 1

    def put(k, new):
        bi, mi = flat[k]
        if only is None or (bi, mi) in only:
            nb[bi][mi] = nb[bi][mi].replace(bare[k], new)
    if '劍士' in bare:
        k0 = bare.index('劍士')
        for k in range(k0, min(k0 + CLASS_SPAN, len(flat))):
            if bare[k] in CLASSES:
                put(k, CLASSES[bare[k]])
    if '青銅小刀' in bare:
        base = bare.index('青銅小刀') - 1
        for cur, ids in BY_ID.items():
            for i, new in ids.items():
                if base + i < len(flat) and bare[base + i] == cur:
                    put(base + i, new)


# wording / consistency fixes on the finished text (checked 2026-12-13)
POST_FIXES = {
    'all': [(re.compile('好象'), '好像'), (re.compile('能象翼龍'), '能像翼龍'), (re.compile('(?<=[帝川])后(?=，)'), '後'),
            (re.compile('干脆'), '乾脆'), (re.compile('每天干勁'), '每天幹勁'), (re.compile('制造'), '製造'),
            (re.compile('(?<=是)隻(?=[要有能是對知])'), '只'), (re.compile('份子'), '分子'), (re.compile('螺旋漿'), '螺旋槳'),
            # simplified -> traditional slips (OpenCC picked the wrong form) and look-alike typos (checked 2026-12-13)
            (re.compile('來之(?=共和國|亞斯比|迪斯特尼亞|艾爾貝賽姆|福特赫爾|船上|帝都)'), '來自'),
            (re.compile('被髮(?=[掘明現])'), '被發'), (re.compile('碼頭髮生'), '碼頭發生'),
            (re.compile('城鎮里'), '城鎮裡'), (re.compile('海里'), '海裡'), (re.compile('嘴巴里'), '嘴巴裡'),
            (re.compile('几乎'), '幾乎'), (re.compile('譁(?![然眾變])'), '嘩'), (re.compile('覆命'), '復命'),
            (re.compile('多加註意'), '多加注意'), (re.compile('迴歸'), '回歸'), (re.compile('不準砍'), '不准砍'),
            (re.compile('準許'), '准許'), (re.compile('國傢俬有'), '國家私有'), (re.compile('一齣門'), '一出門'),
            (re.compile('被衝(?=[下到走])'), '被沖'), (re.compile('氣衝衝'), '氣沖沖'), (re.compile('鍛煉'), '鍛鍊'),
            (re.compile('徵服'), '征服'), (re.compile('出徵'), '出征'), (re.compile('徵軍'), '征軍'),
            (re.compile('事發于'), '事發於'), (re.compile('幹淨'), '乾淨'), (re.compile('面包'), '麵包'),
            (re.compile('水麵'), '水面'), (re.compile('以毒製毒'), '以毒制毒'), (re.compile('製定'), '制定'),
            (re.compile('孃'), '娘'), (re.compile('併(?=兼備|非)'), '並'), (re.compile('迷上游戲'), '迷上遊戲'),
            (re.compile('彆著急'), '別著急'), (re.compile('步步高昇'), '步步高升'), (re.compile('銷聲匪跡'), '銷聲匿跡'),
            (re.compile('獨佔欲'), '獨佔慾'), (re.compile('征服欲'), '征服慾'), (re.compile('漬敗'), '潰敗'),
            (re.compile('濯輸'), '灌輸'),
            # レインブラッド = 血雨部隊 (user's choice); control codes inside the old name move before 部隊
            (re.compile(r'血雨((?:\{[^}]*\})*)暗((?:\{[^}]*\})*)殺((?:\{[^}]*\})*)[團者]'), lambda m: '血雨' + ''.join(m.groups()) + '部隊')],
    # one Japanese name, two renderings between the discs
    'sc1': [(re.compile('鼻沸蟲'), '鼻涕蟲'), (re.compile('冰凍吐息'), '冰雪吐息'), (re.compile('精力的麵包'), '元氣麵包'), (re.compile('醒悟的蜂蜜'), '開悟蜂蜜'),
            (re.compile('0P片頭影像'), 'OP片頭影像')],
    'sc2': [(re.compile('^結尾$'), '尾聲')],
    'sc3': [(re.compile('卡迪亞拉'), '卡迪亞納'), (re.compile('^破法$'), '海嘯')],
}
# single messages: (file, bank, msg): (old, new)   アスピア = 亞斯比亞, アスピニア = 亞斯比尼亞
LOCATED = {
    'sc2': {('X5ENDING.BIN', 9, 43): ('侵略亞斯比尼亞', '侵略亞斯比亞'), ('X5BTL65.BIN', 8, 216): ('吞併亞斯比亞', '吞併亞斯比尼亞'),
            # 死刑執行部隊レインブラッド / 皇帝直属の部隊: avoid 「部隊血雨部隊」
            ('X5ELBTL.BIN', 9, 3): ('甚至連死刑執行部隊血雨{3}部隊也出動來這裡了嗎', '甚至連執行死刑的血雨部隊{3}也出動來這裡了嗎'),
            ('X5STOJI.BIN', 8, 216): ('那就是皇帝的直屬部隊血雨部隊，', '那就是血雨部隊直屬於皇帝，')},
    'sc3': {('X5Z_AS.BIN', 9, 110): ('侵略亞斯比尼亞', '侵略亞斯比亞'), ('X5JINMEI.BIN', 5, 241): ('亞羅杭特', '亞羅杭特軍'),
            ('X5DLMA_J.BIN', 9, 157): ('如果皇帝直屬的殺人部隊血雨{3}部隊對', '如果皇帝直屬的殺手血雨部隊{3}對')},
}


def post_fix(t, disc):
    for rx, r in POST_FIXES['all'] + POST_FIXES.get(disc, []):
        t = rx.sub(r, t)
    return t


def run(disc, pairs):
    db = json.load(open(os.path.join(DATA, f'text_{disc}_zhs.json'), encoding='utf-8'))
    stats = collections.Counter(); out = {}
    cache = {}
    for f, banks in db.items():
        nb = []
        for b in banks:
            nm = []
            for m in b:
                if m not in cache:
                    t = join_fit(conv_text(m), pairs)
                    for rx, fn in CTX_RULES:
                        t = rx.sub(fn, t)
                    t = apply_names(t, pairs, stats)
                    cache[m] = apply_items(fix_typos(MANUAL.get(t, t)))
                nm.append(cache[m])
            nb.append(nm)
        fix_positional(nb, disc)
        for bi, b in enumerate(nb):
            for mi, m in enumerate(b):
                if m:
                    b[mi] = post_fix(m, disc)
                loc = LOCATED.get(disc, {}).get((f, bi, mi))
                if loc and loc[0] in b[mi] and loc[1] not in b[mi]:
                    b[mi] = b[mi].replace(loc[0], loc[1]); POS_STATS['located'] += 1
        out[f] = nb
    native_text.apply(disc, out)      # the wording of the native PC version
    json.dump(out, open(os.path.join(DATA, f'text_{disc}_zht.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    return stats


if __name__ == '__main__':
    pairs = sorted(load_names(), key=lambda x: -len(x[0]))
    allst = {}
    for d in ('sc1', 'sc2', 'sc3'):
        allst[d] = run(d, pairs)
    for cur, new, cat in pairs:
        print(f'{cat}\t{cur}->{new}\t' + '\t'.join(str(allst[d][cur]) for d in ('sc1', 'sc2', 'sc3')))
    print('positional', dict(POS_STATS))
