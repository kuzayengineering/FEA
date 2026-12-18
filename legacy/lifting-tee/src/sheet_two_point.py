import pickle,json,numpy as np,matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
fig=pickle.load(open('fig2pt.pkl','rb'))
SC=50/36  # elastic-perfectly-plastic problem is homogeneous: loads and sway scale exactly with yield stress
H={e:[dict(x,V=x['V']*SC,uy_top=x['uy_top']*SC,bolts={k:v*SC for k,v in x['bolts'].items()}) for x in json.load(open(f'pl_{e}_60_36.json'))] for e in ('1','9')}
def tes(h):
    V=np.array([0]+[x['V'] for x in h]);d=np.array([0]+[x['uy_top'] for x in h]);k=V[1]/d[1];g=V-(k/2)*d
    i=np.where(g<0)[0][0];t=g[i-1]/(g[i-1]-g[i]);return V[i-1]+t*(V[i]-V[i-1]),k
C={e:tes(H[e]) for e in H};REQ=33750
ax=fig.add_axes([.045,.085,.28,.205])
for e,c in (('1','#c0392b'),('9','#1f5fa8')):
    d=[0]+[x['uy_top'] for x in H[e]];V=[0]+[x['V']/1e3 for x in H[e]];ax.plot(d,V,'o-',color=c,ms=3.5,lw=1.8,label=f'Hole {e}')
    k=C[e][1]/1e3;dd=np.array([0,.55]);ax.plot(dd,k/2*dd,':',color=c,lw=1)
    ax.plot([C[e][0]/1e3/(k/2)],[C[e][0]/1e3],'s',color=c,mfc='white',ms=7,mew=1.6)
ax.axhline(REQ/1e3,color='k',lw=1.2,ls='--');ax.text(.54,REQ/1e3+.7,'5:1 required, 33.75 kips',ha='right',fontsize=8.5)
ax.axhline(6.75,color='gray',lw=.8);ax.text(.54,7.4,'service, 6.75 kips',ha='right',fontsize=8,color='gray')
ax.set_xlim(0,.55);ax.set_ylim(0,50);ax.set_xlabel('Sideways sway at top of stem over the hole, in.',fontsize=9);ax.set_ylabel('Vertical load per hole, kips',fontsize=9)
ax.tick_params(labelsize=8);ax.grid(alpha=.3);ax.legend(fontsize=8.5,loc='center right')
ax.set_title('ELASTIC-PLASTIC LOAD-UP, GRADE 50 (Fy = 50 ksi, no strain hardening)',fontsize=9.5,weight='bold',loc='left')
fig.text(.045,.008,'Dotted line = twice-elastic-slope; open square = collapse load where the curve crosses it.',fontsize=7.8,color='#333')
x0=.37;y=.30
fig.text(x0,y,'5:1 CHECK, 33,750 lb VERTICAL PER HOLE (5 x 6,750 lb)',fontsize=12,weight='bold')
def bolt_at(h,V):
    Vs=np.array([0]+[x['V'] for x in h]);ks=h[0]['bolts'].keys()
    return max(((k,float(np.interp(V,Vs,[0]+[x['bolts'][k] for x in h]))) for k in ks),key=lambda kv:kv[1])
b5={e:bolt_at(H[e],REQ) for e in H}
bS={'1':('B4',5674),'9':('B7',7903)};sig={'1':25.9,'9':20.3}
rows=[('',['Hole 1','Hole 9']),
 ('Stem base stress at service',[f"{sig[e]:.0f} ksi" for e in '19']),
 ('Peak bolt at service',[f"{bS[e][0]}: {bS[e][1]:,} lb" for e in '19']),
 ('Collapse load per hole (from curve)',[f"{C[e][0]:,.0f} lb  ({C[e][0]/6750:.1f}:1)" for e in '19']),
 ('Peak bolt at 33,750 lb  (1" Gr 5 ~72,700)',[f"{b5[e][0]}: {b5[e][1]:,.0f} lb ({b5[e][1]/72720:.0%})" for e in '19']),
 ('Pin hole tear-out (Fu = 65 ksi)',['131,000 lb (pass)']*2),
 ('Result at 5:1',[('PASS' if C[e][0]>=REQ else 'SHORT') for e in '19'])]
for i,(lab,v) in enumerate(rows):
    yy=y-.03-i*.0215;bold=i in(0,len(rows)-1)
    fig.text(x0,yy,lab,fontsize=9.5,weight='bold' if bold else 'normal')
    for k,t in enumerate(v):fig.text(x0+.22+k*.135,yy,t,fontsize=9.5,weight='bold' if bold else 'normal',color=(('#1e7d32' if 'PASS' in t else '#b00000') if (i==len(rows)-1) else 'k'))
notes=['Elastic model: 80,000 ten-node elements, whole tee, both holes loaded together. Plastic load-up: same element type on each end of the tee (x = 0-18" and 15-45"),',
 'loaded proportionally until the stem folds over. ASTM A572 Gr 50 (Fy 50, Fu 65 ksi), elastic-perfectly plastic: no credit for strain hardening, so real steel has more reserve.',
 'Flange sits on a rigid flat plate and can lift off. Bolts snug (no pretension), 6,000 kip/in springs under 2-1/2" washers; bolt holes take the sideways load in bearing.',
 'Peaks at the bolt holes come from those idealized supports and are not used. Dimensions from Rev A drawing (blue ± values unverified).',
 'Shackles are side-loaded 30° because the hole axis runs across the tee; check the shackle rating for that.']
for i,t in enumerate(notes):fig.text(x0,y-.215-i*.0175,t,fontsize=7.9,color='#333')
fig.text(.988,.006,'Preliminary analysis for discussion, not a sealed design. Field-verify dimensions.',fontsize=7.5,ha='right',style='italic')
fig.savefig('Lifting Tee FEA - Two-Point Pick 60 deg - Gr 50.pdf',dpi=220);fig.savefig('sheet2.png',dpi=110)
print({e:round(C[e][0]) for e in C})
