import numpy as np,matplotlib;matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.patches import FancyArrowPatch
from skfem import MeshTet
import sys
ANG=sys.argv[1];RES=sys.argv[2];a=np.radians(float(ANG));FH=6750/np.tan(a);TS=6750/np.sin(a)
CASES=[(2,'1'),(23.5,'5'),(42,'9')]
d=np.load('mesh.npz');m=MeshTet(d['p'],d['t']);F=m.facets[:,m.boundary_facets()]
VMAX=50.;cmap=plt.get_cmap('turbo').copy();cmap.set_over((.42,0,.12))
MAG=10.;HZ=6.125-2-1.375/2
az,el=np.radians(-28),np.radians(28)
dv=np.array([np.sin(az)*np.cos(el),-np.cos(az)*np.cos(el),np.sin(el)])
rt=np.cross([0,0,1.],dv);rt/=np.linalg.norm(rt);up=np.cross(dv,rt)
lt=np.array([-.35,-.6,.75]);lt/=np.linalg.norm(lt)
bolts=[(x,2.5) for x in (2.5,19,31)]+[(x,-1.75) for x in (2.5,11,27,36)]
pr=lambda X:np.array([X@rt,X@up])
def render(ax,h):
    r=np.load(RES);U=np.vstack([r['ux'],r['uy'],r['uz']])
    P=(m.p+MAG*U).T;tri=P[F.T];vm=r['vm'][F].mean(0)/1e3
    n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);n/=np.linalg.norm(n,axis=1)[:,None]+1e-12
    vis=True
    dep=tri.mean(1)@dv;o=np.argsort(dep)
    sh=.62+.38*np.abs(n@lt);col=cmap(vm/VMAX);col[:,:3]*=sh[:,None]
    xy=np.stack([tri@rt,tri@up],-1)
    pc=PolyCollection(xy[o],facecolors=col[o],edgecolors=col[o],linewidths=.15);pc.set_rasterized(True);ax.add_collection(pc)
    ax.set_aspect('equal');ax.set_axis_off()
    for hh in (2,42):
        s=pr(np.array([hh,-.32,HZ]));e=pr(np.array([hh,-.32+np.cos(a)*4.5,HZ+np.sin(a)*4.5]))
        ax.add_patch(FancyArrowPatch(s,e,arrowstyle='-|>',mutation_scale=16,lw=2.2,color='k',zorder=20))
    for i,(x,y) in enumerate(bolts):
        if y>0:continue
        q=pr(np.array([x,y,.75]));ax.text(q[0],q[1]+(-1.05 if y<0 else .55),f'B{i+1}',fontsize=7,ha='center',va='center',color='k',weight='bold',zorder=21,clip_on=True,
              bbox=dict(boxstyle='round,pad=.15',fc='white',ec='none',alpha=.75))
    return r,xy

fig=plt.figure(figsize=(17,11))
ax=fig.add_axes([.01,.60,.86,.33]);r,xy=render(ax,2);X=xy.reshape(-1,2);ax.set_xlim(X[:,0].min()-.5,X[:,0].max()+.5);ax.set_ylim(X[:,1].min()-.6,X[:,1].max()+.5)
for k,h in enumerate((2,42)):
    az2=fig.add_axes([.01+k*.43,.33,.42,.27]);render(az2,h)
    c=pr(np.array([min(max(h,7.5),37.5),0,2.6]));wx=8.5;az2.set_xlim(c[0]-wx,c[0]+wx);az2.set_ylim(c[1]-wx*.27*11/(.42*17),c[1]+wx*.27*11/(.42*17))
    az2.text(.01,.97,f'Close-up at hole {1 if h<20 else 9}',transform=az2.transAxes,fontsize=10,va='top',weight='bold')
cax=fig.add_axes([.895,.40,.011,.5])
cb=fig.colorbar(plt.cm.ScalarMappable(norm=plt.Normalize(0,VMAX),cmap=cmap),cax=cax,extend='max')
cb.set_label('von Mises stress at service load, ksi',fontsize=10);cb.set_ticks(range(0,51,5))
fig.text(.882,.385,'Maroon = over 50 ksi\n(Gr 50 yield)',fontsize=9,va='top')
fig.text(.012,.972,f'LIFTING TEE - TWO-POINT PICK AT HOLES 1 AND 9, SLING {ANG}° FROM HORIZONTAL',fontsize=15,weight='bold')
fig.text(.012,.947,f'Each hole: 6,750 lb up + {FH:,.0f} lb sideways toward the grating side = {TS:,.0f} lb sling (black arrows); 13,500 lb per tee.  '
         f'Viewed from the side away from the grating. Deflections drawn x{MAG:.0f}.',fontsize=10)
import pickle;pickle.dump(fig,open('fig2pt.pkl','wb'));fig.savefig('heat2pt_draft.png',dpi=100)
