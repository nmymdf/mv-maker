import json,subprocess,os,sys
st=json.load(open('/tmp/home/steps.json'))
CARDS=[("photos","用照片做影片","選一個資料夾，配樂、轉場、標題全部自動",["放照片","自動剪","完成"]),
("mv","幫一首歌做 MV","",["放歌","對歌詞","跟著唱"]),("hot","套流行範本","",["挑範本","放照片","完成"]),
("photo3d","照片變立體","",["選照片","看出遠近","會動了"]),("fix","照片一鍵變漂亮","",["修之前","AI 修圖","修好了"]),
("vertical","抖音直式短片","",["橫的照片","對準人臉","卡節拍"]),("greet","節日祝福影片","",["選節日","放照片","傳 LINE"]),
("subs","說話變字幕","",["有人說話","AI 聽打","上字幕"]),("edit","自己剪影片","",["排順序","加轉場","播放"])]
CSS="""*{box-sizing:border-box;margin:0}body{width:1700px;height:930px;overflow:hidden;font-family:'Noto Sans CJK TC';color:#eceef2;background:#121317;position:relative}
.top{height:60px;background:#1a1c22;display:flex;align-items:center;padding:0 14px;gap:22px;font-size:19px;border-bottom:1px solid #2c2f38}.top b{font-size:23px}
.find{flex:1;height:38px;border:1px solid #3a3f4b;border-radius:8px;background:#22252e;color:#8e95a3;display:flex;align-items:center;padding:0 14px;font-size:18px}
.btn{height:40px;padding:0 18px;border-radius:8px;background:#262a33;display:inline-flex;align-items:center}.gold{background:#e8b44a;color:#1b1508;font-weight:700}
.side{position:absolute;left:0;top:60px;width:196px;height:826px;background:#17191e;border-right:1px solid #2c2f38;padding:16px 12px;font-size:19px}
.side div{height:50px;border-radius:9px;display:flex;align-items:center;padding:0 14px;gap:12px;margin-bottom:6px;color:#c3c8d2}.side .on{background:#23303a;color:#2ec4a6;font-weight:700}
.side .new{background:#e8b44a;color:#1b1508;font-weight:700;height:56px;justify-content:center;margin-bottom:16px;font-size:20px}
.side svg{width:23px;height:23px;stroke:currentColor;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.main{position:absolute;left:212px;top:74px;width:1474px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);grid-auto-rows:204px;gap:14px}
.c{position:relative;border-radius:12px;overflow:hidden;background:#000}.c.big{grid-column:span 2;grid-row:span 2;outline:2px solid #e8b44a;outline-offset:-2px}
.c.big:after{content:'';position:absolute;inset:0;border:2px solid #e8b44a;border-radius:12px}
.c img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.sh{position:absolute;left:0;right:0;bottom:0;height:98px;background:linear-gradient(#0000,#000d 70%)}.big .sh{height:210px}
.t{position:absolute;left:16px;bottom:38px;font-size:22px;font-weight:700;text-shadow:0 1px 4px #000}.big .t{font-size:38px;left:26px;bottom:98px}
.d{position:absolute;left:26px;bottom:64px;font-size:19px;color:#dfe3ea}
.s{position:absolute;left:16px;bottom:10px;font-size:17px;color:#a9afbb;display:flex;gap:7px;white-space:nowrap}.big .s{left:26px;bottom:22px;font-size:20px;gap:10px}.s .o{color:#f3c564;font-weight:700}
.go{position:absolute;right:26px;bottom:26px;height:56px;padding:0 28px;border-radius:10px;background:#e8b44a;color:#1b1508;font-weight:700;font-size:22px;display:flex;align-items:center}
.h{font-size:21px;font-weight:700;margin:14px 0 9px;display:flex;justify-content:space-between}.h span{font-size:18px;color:#a9afbb;font-weight:400}
.rec{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}.r{height:92px;background:#1d2027;border-radius:10px;display:flex;overflow:hidden;align-items:center}.r img{width:150px;height:92px;object-fit:cover}
.r div{padding:0 14px;font-size:20px;font-weight:700;line-height:1.35}.r small{font-size:16px;color:#a3a9b6;font-weight:400}
.bar{position:absolute;left:0;bottom:0;width:1700px;height:44px;background:#16171c;border-top:1px solid #2c2f38;display:flex;align-items:center;padding:0 14px;font-size:18px;gap:12px}
.sw{width:50px;height:26px;border-radius:13px;background:#2ec4a6;position:relative}.sw:after{content:'';position:absolute;width:20px;height:20px;border-radius:50%;background:#fff;top:3px;right:3px}"""
ic={'home':'<path d="M3 11 12 4l9 7v9h-6v-6H9v6H3z"/>','film':'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/>','tpl':'<rect x="3" y="4" width="8" height="16" rx="1"/><rect x="14" y="4" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="6" rx="1"/>','bulb':'<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10c1 1 1 2 1 2h6s0-1 1-2a6 6 0 0 0-4-10z"/>','book':'<path d="M4 5h6a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H4zM20 5h-6a2 2 0 0 0-2 2v13a2 2 0 0 1 2-2h6z"/>'}
def page(img,on):
    cs=''
    for k,t,d,s in CARDS:
        steps='<span>›</span>'.join(f'<span class="{"o" if i==on[k] else ""}">{x}</span>' for i,x in enumerate(s))
        cs+=f'<div class="c {"big" if k=="photos" else ""}"><img src="{img(k)}"><div class="sh"></div><div class="t">{t}</div>'+(f'<div class="d">{d}</div><div class="go">開始做</div>' if d else '')+f'<div class="s">{steps}</div></div>'
    side='<div class="new">＋ 新影片</div>'+''.join(f'<div class="{"on" if i==0 else ""}"><svg viewBox="0 0 24 24">{ic[a]}</svg>{b}</div>' for i,(a,b) in enumerate([('home','首頁'),('film','我的影片'),('tpl','全部範本'),('bulb','學技巧'),('book','說明書')]))
    P='/home/claude/mv-maker/data/demo_photos/'
    rec=''.join(f'<div class="r"><img src="{P}{a}.jpg"><div>{b}<br><small>{c}</small></div></div>' for a,b,c in [("l_lake_sunrise","見如來","12/22・6 分 33 秒"),("n_skyline_1","桂林旅行","12/18・3 分 20 秒"),("p_kids_1","家庭聚會","12/10・2 分 5 秒")])+'<div class="r" style="justify-content:center"><div>開啟其他專案…</div></div>'
    return f'''<meta charset=utf-8><style>{CSS}</style><div class=top><b>影音工坊</b><span>檔案</span><span>編輯</span><span>工具</span><span>檢視</span><span>說明</span><div class=find>想做什麼？例如：臉太暗</div><span class=btn>設定</span><i style="color:#e8b44a">作者：ArchieKUO　v6.1</i></div>
<div class=side>{side}</div><div class=main><div class=grid>{cs}</div><div class=h>繼續上次的<span>看全部 ›</span></div><div class=rec>{rec}</div></div>
<div class=bar><b style="color:#e8b44a">提醒</b>滑鼠移到格子上看示範，按一下就開始做<span style="flex:1"></span>使用指引<span class=sw></span>開</div>'''
