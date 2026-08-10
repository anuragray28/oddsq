from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
root=Path('C:/Users/anura/OneDrive/Documents/codex/pmn')
out=root/'out'/'pmn_escalation_x_card.png'
W,H=1600,900
img=Image.new('RGB',(W,H),(9,11,17))
d=ImageDraw.Draw(img)

def font(size,bold=False,serif=False,mono=False):
    candidates=[]
    if mono:
        candidates=['C:/Windows/Fonts/consolab.ttf','C:/Windows/Fonts/consola.ttf']
    elif serif:
        candidates=['C:/Windows/Fonts/georgiab.ttf' if bold else 'C:/Windows/Fonts/georgia.ttf']
    else:
        candidates=['C:/Windows/Fonts/arialbd.ttf' if bold else 'C:/Windows/Fonts/arial.ttf','C:/Windows/Fonts/segoeuib.ttf' if bold else 'C:/Windows/Fonts/segoeui.ttf']
    for p in candidates:
        try:
            return ImageFont.truetype(p,size)
        except Exception:
            pass
    return ImageFont.load_default()

F_mono=font(28,mono=True)
F_mono_b=font(32,bold=True,mono=True)
F_title=font(78,bold=True,serif=True)
F_big=font(190,bold=True)
F_label=font(26,mono=True)
F_small=font(23)

for y in range(H):
    r=9+int(y/H*8); g=11+int(y/H*10); b=17+int(y/H*22)
    d.line([(0,y),(W,y)], fill=(r,g,b))
for x in range(80,W,80):
    d.line([(x,110),(x,H-90)], fill=(30,36,52), width=1)
for y in range(160,H-90,80):
    d.line([(80,y),(W-80,y)], fill=(30,36,52), width=1)

d.rounded_rectangle([72,54,380,112], radius=29, fill=(246,241,232), outline=(255,255,255))
d.text((96,72),'PMN',font=F_mono_b,fill=(12,15,22))
d.text((176,72),'LIVE SIGNAL',font=F_mono,fill=(23,105,255))
d.text((1190,72),'POLYMARKET · MAY 20',font=F_mono,fill=(156,168,190))
d.text((82,160),'GEOPOLITICS',font=F_mono_b,fill=(85,214,255))

title='Markets price a 25% chance of escalation before month-end'
words=title.split(); lines=[]; cur=''
for w in words:
    test=(cur+' '+w).strip()
    if d.textbbox((0,0),test,font=F_title)[2] > 880:
        lines.append(cur); cur=w
    else:
        cur=test
lines.append(cur)
y=205
for line in lines:
    d.text((78,y),line,font=F_title,fill=(246,248,255)); y+=84

d.rounded_rectangle([1060,166,1518,518], radius=42, fill=(246,241,232))
d.text((1110,206),'CURRENT ODDS',font=F_label,fill=(92,94,102))
d.text((1102,250),'25%',font=F_big,fill=(10,13,20))
d.rounded_rectangle([1110,444,1464,492], radius=24, fill=(220,255,239))
d.text((1142,455),'+8 PTS / 24H',font=F_mono_b,fill=(7,130,84))

d.rounded_rectangle([78,548,1518,792], radius=38, fill=(15,19,30), outline=(48,57,78), width=2)
chart=[11,12,12,13,15,17,16,18,20,19,21,22,25]
x0,y0,x1,y1=130,590,1468,748
for i in range(4):
    yy=y0+i*(y1-y0)/3
    d.line([(x0,yy),(x1,yy)],fill=(42,50,70),width=1)
pts=[]; mn=min(chart); mx=max(chart)
for i,v in enumerate(chart):
    x=x0+i*(x1-x0)/(len(chart)-1); y=y1-(v-mn)/(mx-mn)*(y1-y0); pts.append((x,y))
d.polygon([(pts[0][0],y1)]+pts+[(pts[-1][0],y1)], fill=(18,56,82))
for i in range(len(pts)-1):
    d.line([pts[i],pts[i+1]], fill=(85,214,255), width=7)
d.ellipse([pts[-1][0]-9,pts[-1][1]-9,pts[-1][0]+9,pts[-1][1]+9], fill=(85,214,255))
d.text((130,808),'Market-implied probability, not certainty. Source: Polymarket · Volume USD 2.4M · Liquidity USD 410K',font=F_small,fill=(164,174,194))
img.save(out, quality=95)
print(out)
