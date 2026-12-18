import numpy as np,matplotlib;matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.patches import FancyArrowPatch
from skfem import MeshTet
import sys
ANG=sys.argv[1];a=np.radians(float(ANG));FH=13500/np.tan(a);TS=13500/np.sin(a)
CASES=[(2,'1'),(23.5,'5'),(42,'9')]
d=np.load('mesh.npz');m=MeshTet(d['p'],d['t']);F=m.facets[:,m.boundary_facets()]
VMAX=36.;cmap=plt.get_cmap('turbo').copy();cmap.set_over((.42,0,.12))
MAG=10.;HZ=6.125-2-1.375/2
az,el=np.radians(-28),np.radians(28)
dv=np.array([np.sin(az)*np.cos(el),-np.cos(az)*np.cos(el),np.sin(el)])
rt=np.cross([0,0,1.],dv);rt/=np.linalg.norm(rt);up=np.cross(dv,rt)
lt=np.array([-.35,-.6,.75]);lt/=np.linalg.norm(lt)
bolts=[(x,2.5) for x in (2.5,19,31)]+[(x,-1.75) for x in (2.5,11,27,36)]
pr=lambda X:np.array([X@rt,X@up])
def render(ax,h):
    r=np.load(f'res_{ANG}_{int(h*10)}.npz');U=np.vstack([r['ux'],r['uy'],r['uz']])
    P=(m.p+MAG*U).T;tri=P[F.T];vm=r['vm'][F].mean(0)/1e3
    n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);n/=np.linalg.norm(n,axis=1)[:,None]+1e-12
    vis=True
    dep=tri.mean(1)@dv;o=np.argsort(dep)
    sh=.62+.38*np.abs(n@lt);col=cmap(vm/VMAX);col[:,:3]*=sh[:,None]
    xy=np.stack([tri@rt,tri@up],-1)
    pc=PolyCollection(xy[o],facecolors=col[o],edgecolors=col[o],linewidths=.15);pc.set_rasterized(True);ax.add_collection(pc)
    ax.set_aspect('equal');ax.set_axis_off()
    s=pr(np.array([h,-.32,HZ]));e=pr(np.array([h,-.32+np.cos(a)*4.5,HZ+np.sin(a)*4.5]))
    ax.add_patch(FancyArrowPatch(s,e,arrowstyle='-|>',mutation_scale=16,lw=2.2,color='k',zorder=20))
    for i,(x,y) in enumerate(bolts):
        if y>0:continue
        q=pr(np.array([x,y,.75]));ax.text(q[0],q[1]+(-1.05 if y<0 else .55),f'B{i+1}',fontsize=7,ha='center',va='center',color='k',weight='bold',zorder=21,clip_on=True,
              bbox=dict(boxstyle='round,pad=.15',fc='white',ec='none',alpha=.75))
    return r,xy
fig=plt.figure(figsize=(17,11))
rows=[]
for k,(h,lab) in enumerate(CASES):
    y0=.735-k*.198
    ax=fig.add_axes([.01,y0,.62,.19]);r,xy=render(ax,h)
    X=xy.reshape(-1,2);ax.set_xlim(X[:,0].min()-.5,X[:,0].max()+.5);ax.set_ylim(X[:,1].min()-.6,X[:,1].max()+.5)
    ax.text(.0,.97,f'LIFT AT HOLE {lab}',transform=ax.transAxes,fontsize=12,weight='bold',va='top')
    az2=fig.add_axes([.635,y0+.005,.235,.18]);render(az2,h)
    c=pr(np.array([min(max(h,6.5),38.5),0,2.6]));az2.set_xlim(c[0]-7,c[0]+7);az2.set_ylim(c[1]-3.6,c[1]+3.6)
    az2.text(.02,.97,f'Close-up at hole {lab}',transform=az2.transAxes,fontsize=9,va='top',style='italic')
    for s in ('left','right','top','bottom'):pass
    rows.append((lab,r))
cax=fig.add_axes([.895,.39,.011,.51])
cb=fig.colorbar(plt.cm.ScalarMappable(norm=plt.Normalize(0,VMAX),cmap=cmap),cax=cax,extend='max')
cb.set_label('von Mises stress at working load, ksi',fontsize=10);cb.set_ticks(range(0,37,4))
fig.text(.882,.375,'Maroon = over 36 ksi\n(A36 yield)',fontsize=9,va='top')
fig.text(.012,.972,f'LIFTING TEE - LINEAR FEA, VON MISES STRESS AT WORKING LOAD,  SLING {ANG}° FROM HORIZONTAL',fontsize=15,weight='bold')
fig.text(.012,.947,f'Each tee: 13,500 lb up + {FH:,.0f} lb sideways toward the grating side = {TS:,.0f} lb sling (black arrow). One hole loaded per case.  '
         f'Viewed from the side away from the grating. Deflections drawn ×{MAG:.0f}.',fontsize=10)
#np.save('rows.npy',np.array([[float(x) for x in r['bolt']] for _,r in rows]))

import json
R=json.load(open('summary.json'))[ANG]
y=.315;fig.add_artist(plt.Line2D([.012,.988],[y+.012,y+.012],color='k',lw=1.2))
fig.text(.012,y-.008,'5:1 CHECK - REQUIRED ULTIMATE CAPACITY 67,500 lb VERTICAL PER TEE (5 x 13,500 lb)',fontsize=12,weight='bold')
cols=[.012,.075,.205,.345,.505,.625,.775,.875];hd=['Lift at','Stem base stress\nat 13,500 lb','Vertical load at first\nyield (A36 / Gr 50)','Est. collapse in side\nbending (A36 / Gr 50)*',
 'Peak bolt\nat 13,500 lb','Same bolt at 67,500 lb\n(1" Gr 5 breaks ~72,700)','Pin hole tear-out\ncapacity (A36)','Result at 5:1']
for x,t in zip(cols,hd):fig.text(x,y-.05,t,fontsize=9,weight='bold',va='bottom')
for i,r in enumerate(R):
    yy=y-.078-i*.03
    vals=[f"Hole {r['hole']}",f"{r['sig']:.0f} ksi",f"{r['vy36']/1e3:.1f} / {r['vy50']/1e3:.1f} kips",f"{r['vu36']/1e3:.0f} / {r['vu50']/1e3:.0f} kips",
          f"B{r['bn']}: {r['b']:,.0f} lb",f"{5*r['b']:,.0f} lb ({5*r['b']/72720:.0%})",f"{r['tear']/1e3:.0f} kips (pass)",r['verdict']]
    for k,(x,t) in enumerate(zip(cols,vals)):fig.text(x,yy,t,fontsize=9.5,color=('#b00000' if k==7 or (k==5 and 5*r['b']>72720) else 'k'),weight=('bold' if k in(0,7) else 'normal'))
fig.add_artist(plt.Line2D([.012,.988],[y-.164,y-.164],color='k',lw=.6))
notes=['* Generous estimate: assumes the stem carries 2.5 times its first-yield load before it folds over. Even so, no case reaches 67,500 lb.',
 'Model: linear elastic, 80,000 ten-node elements, E = 29,000 ksi. The flange sits on a rigid flat plate and is free to lift off. Bolts are snug (no pretension), modeled as 6,000 kip/in springs under',
 '2-1/2" washers; the bolt holes take the sideways load in bearing. The shackle pin bears on the top half of the hole; the sideways pull is applied by the shackle ear pressing on the face around the hole.',
 'Peaks right at the bolt holes come from those idealized supports and are not used. Dimensions from Rev A drawing (blue ± values unverified). Steel grade unknown, so A36 and Gr 50 are both shown.',
 f'45° not run: 60° already fails, and at 45° the sideways force rises to 13,500 lb (73% more). Shackles are side-loaded {90-int(float(ANG))}° because the hole axis runs across the tee; check the shackle rating for that.']
for i,t in enumerate(notes):fig.text(.012,y-.185-i*.0195,t,fontsize=8.3,color=('#333' if i else 'k'))
fig.text(.988,.012,'Preliminary analysis for discussion, not a sealed design. Field-verify dimensions and steel grade.',fontsize=8,ha='right',style='italic')
fig.savefig(f'Lifting Tee FEA - {ANG} deg sling.pdf',dpi=220);fig.savefig(f'heat_{ANG}.png',dpi=110)

