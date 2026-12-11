import base64, io, math
from PIL import Image, ImageDraw, ImageFilter
S=256; im=Image.new("RGBA",(S,S),(0,0,0,0)); d=ImageDraw.Draw(im)
d.ellipse([8,8,S-8,S-8],fill=(10,16,32,255))
# 4 swept blades with cyan->violet tint
for k in range(4):
    a0=k*math.pi/2
    pts=[]
    for i in range(30):
        t=i/29; r=20+t*95; a=a0+t*1.3
        pts.append((S/2+math.cos(a)*r, S/2+math.sin(a)*r))
    for i in range(29,-1,-1):
        t=i/29; r=20+t*95; a=a0+t*1.3+0.55*(1-t*0.6)
        pts.append((S/2+math.cos(a)*r, S/2+math.sin(a)*r))
    col=[(34,211,238),(167,139,250),(34,211,238),(255,79,216)][k]
    d.polygon(pts,fill=col+(255,))
d.ellipse([S/2-22,S/2-22,S/2+22,S/2+22],fill=(10,16,32,255),outline=(232,238,252,255),width=6)
d.ellipse([8,8,S-8,S-8],outline=(34,211,238,255),width=8)
b=io.BytesIO(); im.save(b,"PNG")
icon=base64.b64encode(b.getvalue()).decode()
src=open("src/app.py",encoding="utf-8").read()
ui=open("src/ui.html",encoding="utf-8").read()
assert '"""' not in ui
src=src.replace("__UI_HTML__",ui,1).replace("__ICON_PNG_B64__",icon,1)
open("Cyclone.pyw","w",encoding="utf-8",newline="\r\n").write(src)
print("built", len(src))
