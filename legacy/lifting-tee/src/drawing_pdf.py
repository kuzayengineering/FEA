from reportlab.pdfgen import canvas
from reportlab.lib.colors import Color,black,white
from fractions import Fraction
import math
I=72;W,Hh=17*I,11*I
OUT='Lifting Tee - Dimensioned Drawing Rev A.pdf'
c=canvas.Canvas(OUT,pagesize=(W,Hh));c.setTitle('Existing Lifting Tee - Dimensioned Drawing')
BL=Color(0,.25,.7);GR=Color(.45,.45,.45);FILL=Color(.93,.94,.95)
def fr(v):
    n=int(v);f=Fraction(v-n).limit_denominator(16)
    return (f'{n}' if f==0 else (f'{n}-{f}' if n else f'{f}'))+'"'
def st(w=.5,col=black,dash=None):
    c.setLineWidth(w);c.setStrokeColor(col);c.setDash(*(dash or ([],0)))
CL=([9,2.5,2.5,2.5],0);HID=([4,2.5],0)
def ln(x1,y1,x2,y2,w=.5,col=black,dash=None):st(w,col,dash);c.line(x1,y1,x2,y2)
def tx(x,y,s,sz=8,col=black,al='c',b=False,bg=False):
    f='Helvetica-Bold' if b else 'Helvetica';tw=c.stringWidth(s,f,sz);x0={'c':x-tw/2,'l':x,'r':x-tw}[al]
    if bg:c.setFillColor(white);c.rect(x0-1.5,y-1.5,tw+3,sz+.5,stroke=0,fill=1)
    c.setFillColor(col);c.setFont(f,sz);c.drawString(x0,y,s)
def arr(x,y,a,col,s=6):
    c.setFillColor(col);p=c.beginPath();p.moveTo(x,y)
    for d in(.16,-.16):p.lineTo(x-s*math.cos(a+d),y-s*math.sin(a+d))
    p.close();c.drawPath(p,stroke=0,fill=1)
def hdim(x1,x2,y,s,col=black,e1=None,e2=None,sz=8):
    for x,e in((x1,e1),(x2,e2)):
        if e is not None:
            d=1 if y>e else -1;ln(x,e+3*d,x,y+4*d,.35,col)
    w=c.stringWidth(s,'Helvetica',sz)
    if x2-x1>w+16 or x2-x1>w+4:
        ln(x1,y,x2,y,.35,col);arr(x1,y,math.pi,col,min(6,(x2-x1)/4));arr(x2,y,0,col,min(6,(x2-x1)/4));tx((x1+x2)/2,y+3,s,sz,col)
    else:
        ln(x1-14,y,x1,y,.35,col);ln(x2,y,x2+14,y,.35,col);arr(x1,y,0,col);arr(x2,y,math.pi,col);tx(x2+17,y-3,s,sz,col,'l')
def vdim(y1,y2,x,s,col=black,e1=None,e2=None,sz=8,out='r'):
    for y,e in((y1,e1),(y2,e2)):
        if e is not None:
            d=1 if x>e else -1;ln(e+3*d,y,x+4*d,y,.35,col)
    w=c.stringWidth(s,'Helvetica',sz)
    if y2-y1>w+8:
        ln(x,y1,x,y2,.35,col);arr(x,y1,-math.pi/2,col);arr(x,y2,math.pi/2,col)
        c.saveState();c.translate(x-3,(y1+y2)/2);c.rotate(90);tx(0,0,s,sz,col);c.restoreState()
    else:
        ln(x,y1-13,x,y1,.35,col);ln(x,y2,x,y2+13,.35,col);ln(x,y1,x,y2,.35,col);arr(x,y1,math.pi/2,col);arr(x,y2,-math.pi/2,col)
        tx(x+(5 if out=='r' else -5),(y1+y2)/2-3,s,sz,col,'l' if out=='r' else 'r')
def lead(x,y,xe,ye,lines,col=black,al='l',sz=8):
    k=10 if al=='l' else -10
    ln(x,y,xe,ye,.4,col);ln(xe,ye,xe+k,ye,.4,col);arr(x,y,math.atan2(y-ye,x-xe),col)
    for i,s in enumerate(lines):tx(xe+k*1.3,ye-3-i*(sz+2),s,sz,col,al)
def bub(x,y,s,r=6.5):
    st(.6);c.setFillColor(white);c.circle(x,y,r,stroke=1,fill=1);tx(x,y-2.5,s,7,b=True)
def title(x,y,s,sc):
    tx(x,y,s,11,b=True);w=c.stringWidth(s,'Helvetica-Bold',11);ln(x-w/2-6,y-4,x+w/2+6,y-4,1);tx(x,y-14,sc,7.5)
def hexpl(x,y,af,w=.9):
    r=af/math.sqrt(3);p=c.beginPath()
    for i in range(6):
        a=math.radians(60*i);q=(x+r*math.cos(a),y+r*math.sin(a));p.moveTo(*q) if i==0 else p.lineTo(*q)
    p.close();st(w);c.setFillColor(white);c.drawPath(p,stroke=1,fill=1)
# ---- geometry (inches)
L=45.;BF=7.125;H=6.125;TW=TF=.625;D=1.375;CLR=2.;HZ=H-CLR-D/2;RF=.6875
hx=[2,6,10,13,23.5,28,32.5,36.5,42];near=[2.5,19,31];far=[2.5,11,27,36];gn,gf=2.5,1.75
WO,WT,AF,HH=2.5,.156,1.5,.61
# ---- frame
st(1.6);c.rect(.4*I,.4*I,W-.8*I,Hh-.8*I)
s=I/4;X0=2.35*I
# ===== PLAN (top)
yc=9.15*I;X=lambda v:X0+v*s;Y=lambda v:yc-v*s      # + = grating side, drawn down
st(1.3);c.setFillColor(FILL);c.rect(X(0),Y(BF/2),L*s,BF*s,stroke=1,fill=1)
for e in(TW/2+RF,-TW/2-RF):ln(X(0),Y(e),X(L),Y(e),.3,GR)
st(1.1);c.setFillColor(white);c.rect(X(0),Y(TW/2),L*s,TW*s,stroke=1,fill=1)
for h in hx:
    for q in(-D/2,D/2):ln(X(h+q),Y(TW/2),X(h+q),Y(-TW/2),.4,GR,HID)
def bolt(x,g,n):
    st(.7);c.setFillColor(white);c.circle(X(x),Y(g),WO/2*s,stroke=1,fill=1);hexpl(X(x),Y(g),AF*s)
    tx(X(x),Y(g)-2.5,n,7,b=True)
for i,x in enumerate(near):bolt(x,gn,f'B{i+1}')
for i,x in enumerate(far):bolt(x,-gf,f'B{i+4}')
ln(X(-1),Y(0),X(L+1),Y(0),.35,GR,CL)
yt=Y(-BF/2);yb=Y(BF/2)
def chain(pts,y,e):
    P=[0]+pts+[L]
    for a,b in zip(P,P[1:]):hdim(X(a),X(b),y,fr(b-a)+'±',BL,e,e)
chain(far,yt+20,yt);chain(near,yb-24,yb)
# gauges
xg=X(L)+30
vdim(Y(0),Y(-gf),xg,fr(gf)+'±',BL);vdim(Y(gn),Y(0),xg,fr(gn)+'±',BL)
ln(X(36)+WO/2*s+4,Y(-gf),xg+4,Y(-gf),.35,BL);ln(X(31)+WO/2*s+4,Y(gn),xg+4,Y(gn),.35,BL);ln(X(L)+20,Y(0),xg+4,Y(0),.35,BL)
vdim(Y(BF/2),Y(-BF/2),X(0)-22,fr(BF),black,X(0),X(0))
tx(X(21.2),yt-11,'SIDE AWAY FROM GRATING (4 BOLTS)',6.5,GR);tx(X(11),yb+6,'GRATING SIDE (3 BOLTS)',6.5,GR)
tx(X(0)-44,Y(0)+3,'END A',8,b=True,al='r');tx(X(0)-44,Y(0)-7,'(free end)',6.5,al='r')
tx(xg+48,Y(0)+3,'END B',8,b=True,al='l');tx(xg+48,Y(0)-7,'(at toe plate)',6.5,al='l')
title(X(L/2),yb-42,'PLAN','SCALE: 3" = 1\'-0"')
# ===== ELEVATION
y0=5.12*I;Z=lambda v:y0+v*s
st(1.3);c.setFillColor(FILL);c.rect(X(0),Z(0),L*s,H*s,stroke=1,fill=1);ln(X(0),Z(TF),X(L),Z(TF),1)
ln(X(0),Z(TF+RF),X(L),Z(TF+RF),.3,GR)
for i,h in enumerate(hx):
    st(1.1);c.setFillColor(white);c.circle(X(h),Z(HZ),D/2*s,stroke=1,fill=1)
    ln(X(h),Z(HZ-1.15),X(h),Z(H)+3,.35,GR);bub(X(h),Z(HZ+1.6),str(i+1),6)
ln(X(-.8),Z(HZ),X(L+.8),Z(HZ),.35,GR,CL)
for x in near:
    st(.7);c.setFillColor(white);c.rect(X(x-WO/2),Z(TF),WO*s,WT*s,stroke=1,fill=1)
    r=AF/math.sqrt(3);c.rect(X(x-r),Z(TF+WT),2*r*s,HH*s,stroke=1,fill=1)
    for q in(-r/2,r/2):ln(X(x+q),Z(TF+WT),X(x+q),Z(TF+WT+HH),.5)
chain(hx,Z(H)+20,Z(H));hdim(X(0),X(L),Z(H)+41,fr(L)+'± OVERALL',BL,Z(H)+22,Z(H)+22,9)
vdim(Z(0),Z(H),X(0)-22,fr(H),black,X(0),X(0))
xr=X(L)+22;hb=HZ+D/2
vdim(Z(hb),Z(H),xr,'2" CLR (TYP)',black,X(42)+4,X(L))
lead(X(23.5)+D/2*s*.72,Z(HZ)-D/2*s*.72,X(24.9),Z(1.95),['(9) 1-3/8" DIA HOLES'],black,sz=7.5)
lead(X(19)+AF/2*s*.9,Z(TF+WT+.3),X(20.9),Z(0)-13,['(7) 1" DIA SAE GRADE 5 BOLTS W/ FLAT WASHERS: 3 THIS SIDE, 4 FAR SIDE (NOT SHOWN)'],black,sz=7.5)
tx(X(0)-44,Z(3)+3,'END A',8,b=True,al='r');tx(xg+48,Z(3)+3,'END B',8,b=True,al='l')
for x,d in((X(10),1),):
    for a,b in((Z(H)+3,Z(H)-9),(Z(0)-4,Z(0)+6)):ln(x,a,x,b,1.6)
    ln(x,Z(0)-4,x+13,Z(0)-4,1.2);arr(x+18,Z(0)-4,0,black,8);tx(x-8,Z(0)-11,'A',10,b=True)
    ln(x,Z(H)+3,x+13,Z(H)+3,1.2);arr(x+18,Z(H)+3,0,black,8);tx(x-8,Z(H)+3,'A',10,b=True)
title(X(L/2),Z(0)-40,'ELEVATION - VIEWED FROM GRATING SIDE','SCALE: 3" = 1\'-0"')
# ===== SECTION A-A half size
S=I/2;xc=3.95*I;yb0=1.5*I;U=lambda v:xc+v*S;V=lambda v:yb0+v*S
p=c.beginPath();p.moveTo(U(-BF/2),V(0));p.lineTo(U(BF/2),V(0));p.lineTo(U(BF/2),V(TF));p.lineTo(U(TW/2+RF),V(TF))
k=.5523*RF
p.curveTo(U(TW/2+RF-k),V(TF),U(TW/2),V(TF+RF-k),U(TW/2),V(TF+RF));p.lineTo(U(TW/2),V(H));p.lineTo(U(-TW/2),V(H));p.lineTo(U(-TW/2),V(TF+RF))
p.curveTo(U(-TW/2),V(TF+RF-k),U(-TW/2-RF+k),V(TF),U(-TW/2-RF),V(TF));p.lineTo(U(-BF/2),V(TF));p.close()
for g in(gn,-gf):
    st(.7);c.setFillColor(white);c.rect(U(g-WO/2),V(TF),WO*S,WT*S,stroke=1,fill=1);c.rect(U(g-AF/2),V(TF+WT),AF*S,HH*S,stroke=1,fill=1);ln(U(g),V(TF+WT),U(g),V(TF+WT+HH),.5)
c.saveState();c.clipPath(p,stroke=0,fill=0);c.setFillColor(FILL);c.rect(U(-4),V(-1),8*S,8*S,stroke=0,fill=1)
for i in range(-80,120):ln(U(-4)+i*6,V(0),U(-4)+i*6+V(H)-V(0),V(H),.25,GR)
c.setFillColor(white);c.rect(U(-TW/2),V(HZ-D/2),TW*S,D*S,stroke=0,fill=1);c.restoreState()
st(1.4);c.drawPath(p,stroke=1,fill=0)
for z in(HZ-D/2,HZ+D/2):ln(U(-TW/2),V(z),U(TW/2),V(z),1)
for g in(gn,-gf):
    for q in(-.5,.5):ln(U(g+q),V(0),U(g+q),V(TF),.6,black,HID)
    ln(U(g),V(0)-18,U(g),V(1.75),.35,GR,CL)
xd_=U(TW/2)+44
ln(U(0),V(0)-18,U(0),V(H+.2),.35,GR,CL);ln(U(-.9),V(HZ),xd_-14,V(HZ),.35,GR,CL)
hdim(U(-BF/2),U(BF/2),V(0)-38,fr(BF),black,V(0),V(0))
hdim(U(-gf),U(0),V(0)-18,fr(gf)+'±',BL);hdim(U(0),U(gn),V(0)-18,fr(gn)+'±',BL)
hdim(U(-TW/2),U(TW/2),V(H)+14,'5/8"',black,V(H),V(H))
vdim(V(0),V(H),U(-BF/2)-46,fr(H),black,U(-BF/2),U(-TW/2))
vdim(V(0),V(TF),U(-BF/2)-18,'5/8"',black,U(-BF/2),U(-BF/2),out='l')
xd=U(TW/2)+44
vdim(V(hb),V(H),xd,'2" CLR',black,U(TW/2),U(TW/2));vdim(V(hb-D),V(hb),xd,'1-3/8"',black,U(TW/2),U(TW/2),out='r')
xd2=xd+46;vdim(V(HZ),V(H),xd2,'2-11/16" TO C.L.',black,xd+3,xd+3,sz=7)
lead(U(-TW/2-RF*.29),V(TF+RF*.29),U(-1.3),V(2.55),['ROLLED FILLET','R 11/16"±'],BL,'r',7.5)
tx(U(BF/2)+12,V(TF)+14,'GRATING',6.5,GR,'l');tx(U(BF/2)+12,V(TF)+6,'SIDE',6.5,GR,'l')
title(U(0),V(0)-57,'SECTION A-A','SCALE: 6" = 1\'-0"  (AT HOLE 3, LOOKING TOWARD END B; BOLTS BEYOND)')
# ===== NOTES
nx=7.0*I;ny=3.98*I
tx(nx,ny,'NOTES',10,b=True,al='l');y=ny-15
N=[('1.',['All dimensions are in inches.'],black),
('2.',['BLUE DIMENSIONS MARKED ± were scaled from photographs, rounded to the nearest 1/2"','(1/4" for bolt offsets). Field verify before fabrication, analysis or load rating.'],BL),
('3.',['Black dimensions are as measured in the field. 2-11/16" to hole centerline is calculated','from the 2" clear and the 1-3/8" hole diameter.'],black),
('4.',['Holes are drawn at a uniform 2" clear below top of stem. Verify clear distance and','diameter at each hole.'],black),
('5.',['Bolts: (7) 1" diameter SAE Grade 5 hex head with flat washers. Bolt length, thread','engagement and flange hole diameter are not known.'],black),
('6.',['Steel grade is not known. Support below the tee is not shown.'],black),
('7.',['This drawing records dimensions only. It does not establish a lifting capacity.'],black)]
for n,ls,col in N:
    tx(nx,y,n,8,col,'l')
    for l in ls:tx(nx+14,y,l,8,col,'l');y-=10.5
    y-=3
# ===== TITLE BLOCK
tx0,ty0,tw,th=12.35*I,.4*I,4.25*I,2.75*I
st(1.4);c.setFillColor(white);c.rect(tx0,ty0,tw,th,stroke=1,fill=1)
rows=[.45,.45,.45,.45];yy=ty0
def cell(x,y,w,h,lab,val,sz=9,b=False):
    st(.6);c.rect(x,y,w,h,stroke=1,fill=0);tx(x+4,y+h-8,lab,5.5,GR,'l');tx(x+6,y+7,val,sz,al='l',b=b)
h=.45*I
cell(tx0,ty0,tw*.5,h,'SHEET','1 OF 1');cell(tx0+tw*.5,ty0,tw*.5,h,'REVISION','A - FOR REVIEW',b=True)
cell(tx0,ty0+h,tw*.5,h,'DATE','12/17/2026');cell(tx0+tw*.5,ty0+h,tw*.5,h,'SCALE (11x17)','AS NOTED')
cell(tx0,ty0+2*h,tw*.5,h,'DRAWN BY','');cell(tx0+tw*.5,ty0+2*h,tw*.5,h,'CHECKED BY','')
cell(tx0,ty0+3*h,tw,h,'PROJECT / LOCATION','')
tx(tx0+tw/2,ty0+4*h+36,'EXISTING LIFTING TEE',15,b=True);tx(tx0+tw/2,ty0+4*h+19,'DIMENSIONED PLAN, ELEVATION AND SECTION',8.5)
c.save()
