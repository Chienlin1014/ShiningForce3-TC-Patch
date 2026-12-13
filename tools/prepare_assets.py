"""Extract everything the build needs from your own disc images (nothing from the game ships in this repo).

python prepare_assets.py --jp <sc1.cue> <sc2.cue> <sc3.cue> <pd.cue> --cn <sc1.cue> <sc2.cue> <sc3.cue>
   --jp: Japanese originals (Scenario 1, 2, 3, Premium Disc), --cn: 有愛漢化 simplified-Chinese discs (Scenario 1, 2, 3)

Writes
   work/scratch/<disc>cn/X5*.BIN, X032.BIN   Chinese text files (layout / glyph source for build_x5.py)
   work/scratch/sc3jp/X032.BIN                Japanese name-entry grid
   data/LOGO_jp_<disc>.SPR, data/NOWLOAD_jp.SPR  original title / loading screens (restored on Chinese discs)
   work/STTL1_<disc>.SPR                      chapter title cards redrawn in Traditional Chinese (cards.py)
   work/pdmenu/<NAME>_tc.SPR                  premium disc menus redrawn in Traditional Chinese (pdmenu.py)
"""
import os, sys, json, argparse
from disc import Disc
import cards, pdmenu

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, '..', 'data'); WORK = os.path.join(HERE, '..', 'work'); SCR = os.path.join(WORK, 'scratch')
DISCS = ('sc1', 'sc2', 'sc3')


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'wb').write(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jp', nargs=4, required=True, metavar='CUE')
    ap.add_argument('--cn', nargs=3, required=True, metavar='CUE')
    a = ap.parse_args()
    jp = dict(zip(DISCS + ('pd',), (Disc(c) for c in a.jp)))
    cn = dict(zip(DISCS, (Disc(c) for c in a.cn)))
    titles = json.load(open(os.path.join(DATA, 'chapter_titles.json'), encoding='utf-8'))
    for d in DISCS:
        n = 0
        for p in cn[d].files:
            name = p.lstrip('/')
            if (name.startswith('X5') and name.endswith('.BIN')) or name == 'X032.BIN':
                put(os.path.join(SCR, d + 'cn', name), cn[d].read(p)); n += 1
        put(os.path.join(DATA, f'LOGO_jp_{d}.SPR'), jp[d].read('/LOGO.SPR'))
        put(os.path.join(WORK, f'STTL1_{d}.SPR'),
            cards.build(cn[d].read('/STTL1.SPR'), {int(k): v for k, v in titles[d].items()}, d))
        print(d, n, 'Chinese text files; title screen; chapter cards')
    put(os.path.join(SCR, 'sc3jp', 'X032.BIN'), jp['sc3'].read('/X032.BIN'))
    put(os.path.join(DATA, 'NOWLOAD_jp.SPR'), jp['sc1'].read('/NOWLOAD.SPR'))
    for name, fn in (('MODESEL', pdmenu.modesel), ('MOVIESEL', pdmenu.moviesel), ('MOVSEL2', pdmenu.moviesel)):
        src = os.path.join(SCR, 'pdjp', name + '.SPR')
        put(src, jp['pd'].read(f'/{name}.SPR'))
        os.makedirs(os.path.join(WORK, 'pdmenu'), exist_ok=True)
        pdmenu.save(fn(pdmenu.load(src)), os.path.join(WORK, 'pdmenu', name + '_tc.SPR'))
    print('premium disc menus done')


if __name__ == '__main__':
    main()
