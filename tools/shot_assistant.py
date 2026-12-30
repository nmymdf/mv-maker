"""剪片助手的實際畫面截圖：python tools/shot_assistant.py（深色大畫面）或加任何參數（淺色 1366×768）。存到 AV_SHOTS，預設 shots/。"""
import os,sys,time
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); OUT=os.environ.get("AV_SHOTS","shots"); os.makedirs(OUT,exist_ok=True)
sys.path.insert(0,ROOT); os.environ["QT_QPA_PLATFORM"]="offscreen"; os.environ["AV_SMOKE"]="1"
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont
app=QApplication([]); f=QFont("Noto Sans CJK TC"); f.setPointSize(13); app.setFont(f); app.setStyle("Fusion")
from studio.app import MainWindow, apply_theme
from studio.model import Project
from studio import assistant as S
dark=len(sys.argv)<2; apply_theme(app,dark,1.0)
w=MainWindow(); W,H=(1700,956) if dark else (1366,768); w.resize(W,H); w.show(); w.close_start_page()
P=lambda n:os.path.join(ROOT,'data','demo_photos',n+'.jpg')
def spin(s):
    t=time.time()
    while time.time()-t<s: app.processEvents(); time.sleep(.01)
def idle(m=60):
    t=time.time()
    while time.time()-t<m and (w.jobs.busy() or w.ai_panel.run.running or w.ai_panel.job): app.processEvents(); time.sleep(.01)
w.p=Project.new("16:9"); w.add_to_library([P(n) for n in ("w_beach_3","f_dish","p_family_1","l_alpine","w_dog_2","n_lanterns_4")]); w.append_media(list(w.p.media)); w.refresh_all(); w.sel=[]
spin(1); w.open_assistant(); p=w.ai_panel; spin(.5)
p.ask("照片都死死的不會動"); spin(.3); w.grab().save(OUT+"/a1.png")
c,b=p.pending; p.go([x for x,_ in b],c); idle(); spin(.5)
p.ask("第二張放到最前面"); c,b=p.pending; p.go([x for x,_ in b],c); idle(); spin(.3)
p.ask("歌跟照片沒有對拍"); spin(.4); w.grab().save(OUT+"/a2.png")
p.ask("把第三張拿掉"); spin(.3); w.grab().save(OUT+"/a3.png")
w.helper.show("place","6 個素材還在左邊，還沒放進影片。要我依拍攝時間幫你排好嗎？","好，幫我排",lambda:0); spin(.3); w.grab().save(OUT+"/a4.png")
w.helper.close(); w.finder.setFocus(); w.finder.setText("音樂太大聲"); spin(.3); w.grab().save(OUT+"/a5.png")
print(w.status.text(), [c.path[-12:] for c in S.Facts(w).main]); os._exit(0)
