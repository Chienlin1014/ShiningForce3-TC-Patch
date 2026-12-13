"""光明與黑暗III（Shining Force III）繁體中文化補丁 套用程式

用法：
  python patcher.py                 開啟視窗介面
  python patcher.py [選項] A.cue B.cue ...
      --out 資料夾      輸出位置（預設：與原始 CUE 相同資料夾）
      --max-growth      角色成長最大化（每次升級都取最佳結果，不用凹點）
      --pd-portraits    第三部改用特典光碟重畫的光轉頭像（7 人）。需要你自己擁有的
                        特典光碟映像：一起列出特典的 CUE，或用 --pd-source 指定
      --pd-source 檔案  只讀取頭像用的特典光碟 CUE（不會套用特典光碟）
    實驗性功能（未經完整實機測試，使用前請先備份存檔）：
      --exp-x2          打怪經驗值 2 倍
      --gold-x2         打怪金錢 2 倍
      --friend-x2       同伴好感度加點 2 倍
      --friend-nodrop   摯友判定失敗時不扣好感度

會自動辨識第一部／第二部／第三部／特典；原始檔案不會被修改，另外輸出
純英數檔名的映像（SSF 等舊模擬器讀不了含日文或中文的檔名）：
  SF3_Scenario1_TC / SF3_Scenario2_TC / SF3_Scenario3_TC / SF3_PremiumDisc_TC (.bin / .cue)
"""
import os, sys, json, zipfile, hashlib, traceback

# optional changes: (command-line flag, option name in the manifest, check box text)
OPTIONS = [('--max-growth', 'max_growth', '是否要讓角色成長最大化（不用凹點）？　每次升級都取遊戲可能的最佳結果'),
           ('--pd-portraits', 'pd_portraits', '第三部改用特典光碟重畫的光轉頭像（丹達烈、愛鈴、坎貝爾、艾科爾等 7 人）')]
PD_NOTE = '※ 頭像取自特典光碟，補丁本身不附帶：必須自己擁有特典光碟映像，並在上方「特典光碟」欄選擇'
EXPERIMENTAL = [('--exp-x2', 'exp_x2', '打怪經驗值 2 倍'),
                ('--gold-x2', 'gold_x2', '打怪金錢 2 倍'),
                ('--friend-x2', 'friend_x2', '同伴好感度加點 2 倍'),
                ('--friend-nodrop', 'friend_nodrop', '摯友判定失敗時不扣好感度（原版失敗會扣 10 點）')]
FLAGS = {f: o for f, o, _ in OPTIONS + EXPERIMENTAL}

HERE = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, 'frozen', False) else __file__))
sys.path.insert(0, HERE)
import disc as discmod  # noqa: E402
import x5  # noqa: E402
import portraits  # noqa: E402

PATCHDATA = os.path.join(HERE, 'patchdata.zip')


class PatchError(Exception):
    pass


OUT_NAMES = {'sc1': 'SF3_Scenario1_TC', 'sc2': 'SF3_Scenario2_TC', 'sc3': 'SF3_Scenario3_TC', 'pd': 'SF3_PremiumDisc_TC'}


def load_patch():
    z = zipfile.ZipFile(PATCHDATA)
    man = json.loads(z.read('manifest.json').decode('utf-8'))
    return z, man


def identify(d, man):
    hits = [k for k, v in man['discs'].items() if v['detect'] in d.files]
    if len(hits) != 1:
        raise PatchError('無法辨識這片光碟（不是光明與黑暗III 第一～三部或特典）')
    return hits[0]


def apply_port(data, op):
    new = bytes.fromhex(op['new'])
    for old in op['olds']:
        o = bytes.fromhex(old)
        n = data.count(o)
        if n == 1:
            i = data.find(o)
            return data[:i] + new + data[i + len(o):], 'ok'
        if n > 1:
            raise PatchError('%s：找到多個符合位置，無法安全修改（%s）' % (op['file'], op.get('what', '')))
    if data.count(new) == 1:
        return data, 'already'
    raise PatchError('%s 不是可辨識的版本，無法套用「%s」。可能已被其他補丁修改。' % (op['file'], op.get('what', '')))


def apply_subst(data, op):
    """Replace every occurrence of any of op['olds'] with op['new'] (same length).
    Returns (data, count); count 0 with op['new'] present means already as wanted, None means not found."""
    new = bytes.fromhex(op['new'])
    n = 0
    for old in op['olds']:
        o = bytes.fromhex(old)
        n += data.count(o)
        data = data.replace(o, new)
    if n == 0 and new not in data:
        return data, None
    return data, n


def patch_disc(cue, z, man, out_dir=None, log=print, progress=None, options=(), pd_source=None):
    d = discmod.Disc(cue)
    key = identify(d, man)
    info = man['discs'][key]
    log('辨識結果：%s' % info['title'])
    repl = {}
    for op in info['ops']:
        if op.get('option') and op['option'] not in options:
            continue
        f = op['file']
        if f not in d.files:
            raise PatchError('光碟中找不到 %s' % f)
        kind = op['op']
        if kind == 'replace':
            data = z.read(op['data'])
            if op.get('skip_if_same') and d.read(f) == data:
                continue
            repl[f] = data
        elif kind == 'x5variant':
            cur = x5.parse(d.read(f))
            n = str(len(cur['banks'][-1]))
            if n not in op['by_last_bank']:
                raise PatchError('%s 的版本無法辨識（最後段落 %s 則）' % (f, n))
            repl[f] = z.read(op['by_last_bank'][n])
            log('  第二部版本：%s' % ('V2.000' if n == '83' else 'V1.003'))
        elif kind == 'port':
            src = repl.get(f, d.read(f))
            new, st = apply_port(src, op)
            if st == 'already':
                continue                      # already as wanted: leave the file alone
            repl[f] = new
        elif kind == 'subst':
            src = repl.get(f, d.read(f))
            new, n = apply_subst(src, op)
            if n is None:
                if op.get('soft'):
                    log('  略過「%s」（%s 已被其他補丁改動）' % (op.get('what', ''), f)); continue
                raise PatchError('%s 不是可辨識的版本，無法套用「%s」' % (f, op.get('what', '')))
            if n:
                repl[f] = new; log('  %s（%s，%d 處）' % (op.get('what', ''), f, n))
        elif kind == 'pd_portraits':
            if not pd_source:
                raise PatchError('要換特典光轉頭像，必須提供你自己擁有的特典光碟映像（CUE）')
            pd = discmod.Disc(pd_source)
            try:
                if identify(pd, man) != 'pd':
                    raise PatchError('指定的特典光碟不是光明與黑暗III 特典光碟：%s' % pd_source)
                new = portraits.build(op, lambda f: repl.get(f, d.read(f)), pd.read)
            except portraits.PortraitError as e:
                raise PatchError(str(e))
            finally:
                pd.f.close()
            repl.update(new)
            log('  %s（%d 個檔案）' % (op.get('what', ''), len(new)) if new else '  特典光轉頭像已經換過')
        else:
            raise PatchError('未知的補丁項目 %s' % kind)
    stem = OUT_NAMES.get(key, 'SF3_%s_TC' % key)       # ASCII only: SSF reads CUE/BIN names in the ANSI code page
    out_dir = out_dir or os.path.dirname(os.path.abspath(cue))
    os.makedirs(out_dir, exist_ok=True)
    ob = os.path.join(out_dir, stem + '.bin'); oc = os.path.join(out_dir, stem + '.cue')
    if os.path.abspath(ob) == os.path.abspath(d.bin):
        raise PatchError('輸出檔名和原始檔相同，請換一個輸出資料夾')
    log('  替換 %d 個檔案，寫出新映像…' % len(repl))
    r = d.write(ob, oc, repl, progress=progress)
    d.f.close()
    # verify by reading back
    chk = discmod.Disc(oc)
    bad = [f for f, v in repl.items() if chk.read(f) != v]
    chk.f.close()
    if bad:
        raise PatchError('寫出後驗證失敗：%s' % bad[:3])
    log('  完成：%s' % oc)
    return oc


def find_pd(cues, man):
    for c in cues:
        try:
            d = discmod.Disc(c)
            try:
                if identify(d, man) == 'pd':
                    return c
            finally:
                d.f.close()
        except Exception:
            pass
    return None


# ---------------------------------------------------------------- CLI
def cli(args):
    out = None; cues = []; opts = set(); pd_source = None
    it = iter(args)
    for a in it:
        if a == '--out':
            out = next(it)
        elif a == '--pd-source':
            pd_source = next(it)
        elif a in FLAGS:
            opts.add(FLAGS[a])
        else:
            cues.append(a)
    z, man = load_patch()
    if 'pd_portraits' in opts and not pd_source:
        pd_source = find_pd(cues, man)
    ok = True
    for c in cues:
        print('==', c)
        try:
            last = [0]

            def prog(i, n):
                p = i * 100 // max(n, 1)
                if p >= last[0] + 10:
                    last[0] = p; print('  %d%%' % p)
            patch_disc(c, z, man, out, progress=prog, options=opts, pd_source=pd_source)
        except PatchError as e:
            ok = False; print('  失敗：', e)
        except Exception:
            ok = False; traceback.print_exc()
    return 0 if ok else 1


# ---------------------------------------------------------------- GUI
def gui():
    import threading
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    z, man = load_patch()
    root = tk.Tk(); root.title(man['name'] + ' ' + man['version'])
    rows = []
    frm = ttk.Frame(root, padding=10); frm.grid(sticky='nsew')
    ttk.Label(frm, text='選擇日文原版或有愛漢化簡中版光碟的 CUE 檔（可只選其中幾片）：').grid(row=0, column=0, columnspan=3, sticky='w')
    for i, (k, v) in enumerate(man['discs'].items()):
        var = tk.StringVar()
        ttk.Label(frm, text=v['title']).grid(row=i + 1, column=0, sticky='w', padx=(0, 8))
        ttk.Entry(frm, textvariable=var, width=60).grid(row=i + 1, column=1, sticky='we')
        ttk.Button(frm, text='瀏覽…', command=lambda var=var: var.set(filedialog.askopenfilename(filetypes=[('CUE', '*.cue'), ('全部', '*.*')]) or var.get())).grid(row=i + 1, column=2, padx=4)
        rows.append(var)
    n = len(rows) + 1
    outv = tk.StringVar()
    ttk.Label(frm, text='輸出資料夾').grid(row=n, column=0, sticky='w')
    ttk.Entry(frm, textvariable=outv, width=60).grid(row=n, column=1, sticky='we')
    ttk.Button(frm, text='瀏覽…', command=lambda: outv.set(filedialog.askdirectory() or outv.get())).grid(row=n, column=2, padx=4)
    ttk.Label(frm, text='（留空＝與原始檔同資料夾；原始檔不會被修改）').grid(row=n + 1, column=1, sticky='w')
    optv = []
    r = n + 2
    for i, (_, o, label) in enumerate(OPTIONS + EXPERIMENTAL):
        if i == len(OPTIONS):
            ttk.Label(frm, text='實驗性功能（未經完整實機測試，使用前請先備份存檔）：').grid(row=r, column=0, columnspan=3, sticky='w', pady=(6, 0)); r += 1
        v = tk.BooleanVar(value=False); optv.append((o, v))
        ttk.Checkbutton(frm, text=label, variable=v).grid(row=r, column=0, columnspan=3, sticky='w', pady=(6 if i == 0 else 0, 0)); r += 1
        if o == 'pd_portraits':
            ttk.Label(frm, text=PD_NOTE, foreground='#a00000').grid(row=r, column=0, columnspan=3, sticky='w', padx=(20, 0)); r += 1
    n = r - 3
    pb = ttk.Progressbar(frm, length=400, maximum=100); pb.grid(row=n + 3, column=0, columnspan=3, sticky='we', pady=4)
    txt = tk.Text(frm, height=12, width=80); txt.grid(row=n + 4, column=0, columnspan=3, sticky='nsew')
    btn = ttk.Button(frm, text='開始套用'); btn.grid(row=n + 5, column=0, columnspan=3, pady=6)

    pd_cue = None

    def log(s):
        root.after(0, lambda: (txt.insert('end', s + '\n'), txt.see('end')))

    def prog(i, nn):
        root.after(0, lambda: pb.configure(value=i * 100 / max(nn, 1)))

    def work(cues):
        errs = 0
        for c in cues:
            log('== ' + c)
            try:
                patch_disc(c, z, man, outv.get() or None, log=log, progress=prog, options={o for o, v in optv if v.get()},
                           pd_source=pd_cue)
            except PatchError as e:
                errs += 1; log('  失敗：%s' % e)
            except Exception as e:
                errs += 1; log('  錯誤：%r' % e); log(traceback.format_exc())
        root.after(0, lambda: (btn.configure(state='normal'),
                               messagebox.showinfo('完成', '全部完成' if not errs else '有 %d 片失敗，請看訊息' % errs)))

    def start():
        nonlocal pd_cue
        cues = [v.get() for v in rows if v.get().strip()]
        if not cues:
            messagebox.showwarning('提示', '請至少選擇一片光碟的 CUE 檔'); return
        keys = list(man['discs'])
        pd_cue = rows[keys.index('pd')].get().strip() or None
        if dict(optv)['pd_portraits'].get() and rows[keys.index('sc3')].get().strip() and not pd_cue:
            messagebox.showwarning('提示', '要換特典光轉頭像，必須在「特典光碟」欄選擇你自己擁有的特典光碟映像。'); return
        btn.configure(state='disabled'); txt.delete('1.0', 'end')
        threading.Thread(target=work, args=(cues,), daemon=True).start()
    btn.configure(command=start)
    root.mainloop()


if __name__ == '__main__':
    if len(sys.argv) > 1:
        sys.exit(cli(sys.argv[1:]))
    gui()
