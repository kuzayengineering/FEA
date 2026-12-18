import numpy as np,time,sys
from skfem import *
from skfem.models.elasticity import linear_elasticity,lame_parameters
import pypardiso,scipy.sparse as sp
from skfem import condense
d=np.load('mesh.npz');m=MeshTet(d['p'],d['t'])
L=45.;BF=7.125;H=6.125;T=.625;TW=.625;D=1.375;HZ=H-2-D/2;BH=1.0625;WR=1.25
bolts=[(x,2.5) for x in (2.5,19,31)]+[(x,-1.75) for x in (2.5,11,27,36)]
FV=float(sys.argv[2]) if len(sys.argv)>3 else 13500.;ANG=0;FH=FV/np.tan(np.radians(ANG))
E_,nu=29e6,.3;kb=6.0e6;kc=3e8
e=ElementVector(ElementTetP2());ib=Basis(m,e,intorder=3)
t0=time.time();form=linear_elasticity(*lame_parameters(E_,nu));K=None
for ch in np.array_split(np.arange(m.t.shape[1]),12):
    k=asm(form,Basis(m,e,elements=ch,intorder=2)).tocsr();K=k if K is None else K+k
import gc;gc.collect();print('K',K.shape,round(time.time()-t0,1),flush=True)
tol=1e-4
bf=m.boundary_facets();mid=m.p[:,m.facets[:,bf]].mean(1)
def sel(fn):return bf[fn(mid)]
bot=sel(lambda x:x[2]<tol)
def nb(x,b):return np.hypot(x[0]-b[0],x[1]-b[1])
wash=[sel(lambda x,b=b:(abs(x[2]-T)<tol)&(nb(x,b)<WR)) for b in bolts]
bwall=sel(lambda x:np.any([(abs(nb(x,b)-BH/2)<.02)&(x[2]<T+tol) for b in bolts],0))
def fa(f):
    P=m.p[:,m.facets[:,f]];return np.linalg.norm(np.cross((P[:,1]-P[:,0]).T,(P[:,2]-P[:,0]).T),axis=1)/2
print('areas bot',round(fa(bot).sum(),1),'washers',[round(fa(w).sum(),2) for w in wash],'bwall',len(bwall),flush=True)
@BilinearForm
def spz(u,v,w):return w.k*u[2]*v[2]
def springK(facets,kk):return asm(spz,FacetBasis(m,e,facets=facets,intorder=4),k=kk)
kw=kb/(np.pi*(WR**2-(BH/2)**2))
Kbi=[springK(w,kw).tocsr() for w in wash];Kb=sum(Kbi)
zb=ib.get_dofs(bot).all(['u^3']);trib=np.zeros(ib.N)
for k in range(3):np.add.at(trib,ib.nodal_dofs[2][m.facets[k,bot]],fa(bot)/6)
for k,ed in enumerate(m.f2e[:,bot]):np.add.at(trib,ib.edge_dofs[2][ed],fa(bot)/6)
print('trib area',round(trib.sum(),1),flush=True)
D0=ib.get_dofs(bwall).all(['u^1','u^2'])
def load(h,sc=1.):
    hole=sel(lambda x:(abs(np.hypot(x[0]-h,x[2]-HZ)-D/2)<.03)&(np.abs(x[1])<TW/2+tol))
    face=sel(lambda x:(abs(x[1]+TW/2)<tol)&(np.hypot(x[0]-h,x[2]-HZ)<WR)&(x[2]<H-tol))
    p0=2*FV/(np.pi*D/2*TW)*sc
    @LinearForm
    def pin(v,w):
        rx=(w.x[0]-h);rz=(w.x[2]-HZ);r=np.hypot(rx,rz);rx=rx/r;rz=rz/r;p=p0*np.maximum(rz,0)
        return p*(rx*v[0]+rz*v[2])
    Af=fa(face).sum()
    @LinearForm
    def side(v,w):return FH/Af*v[1]
    f=asm(pin,FacetBasis(m,e,facets=hole,intorder=4))+asm(side,FacetBasis(m,e,facets=face,intorder=4))
    return f
for hs in sys.argv[3:]:
  hl=[float(v) for v in hs.split('+')];h=hl[0]
  for ANG in map(float,sys.argv[1].split(',')):
      FH=FV/np.tan(np.radians(ANG))
      f=0
      for h in hl:
        g=load(h);g0=load(h,0.);gp=g-g0;f=f+g0+gp*FV/gp[2::3].sum()
      print(f'hole x={h} angle {ANG}: load resultant x,y,z',[round(f[i::3].sum()) for i in range(3)],flush=True)
      act=np.ones(ib.N,bool);act[:]=False;act[zb]=True;u_prev=None
      for it in range(25):
          Kc=sp.diags(np.where(act,kc*trib,0.))
          A,b,x,I=condense(K+Kb+Kc,f,D=D0)
          t0=time.time();u=np.zeros(K.shape[0])
          ps=pypardiso.PyPardisoSolver(mtype=2);Au=sp.triu(A).tocsr();Au.sort_indices();u[I]=ps.solve(Au,b);ps.free_memory(everything=True)
          new=np.zeros(ib.N,bool);new[zb]=u[zb]<0
          print(f' it{it} contact dofs {act.sum()}/{len(zb)} -> {new.sum()}  {time.time()-t0:.1f}s',flush=True)
          if (new==act).all():break
          act=new
      Kc=sp.diags(np.where(act,kc*trib,0.))
      U={k:u[ib.nodal_dofs[i]] for i,k in enumerate('xyz')}
      bolt=[float((Ki@u).sum()) for Ki in Kbi];cont=-float((Kc@u).sum());cb=ib.doflocs[:,act]
      print(' bolt tensions B1..B7',np.round(bolt).astype(int),' sum',round(sum(bolt)),' bearing',round(cont),' net up',round(sum(bolt)-cont),
            ' contact x-range',cb[0].min().round(1),cb[0].max().round(1),flush=True)
      qp=np.array([[0,1,0,0],[0,0,1,0],[0,0,0,1.]]);vb=Basis(m,e,quadrature=(qp,np.ones(4)/24))
      G=vb.interpolate(u).grad
      eps=.5*(G+G.transpose(1,0,2,3));lam,mu=lame_parameters(E_,nu);tr=eps[0,0]+eps[1,1]+eps[2,2]
      S=2*mu*eps+lam*tr*np.eye(3)[:,:,None,None]
      vm=np.sqrt(.5*((S[0,0]-S[1,1])**2+(S[1,1]-S[2,2])**2+(S[2,2]-S[0,0])**2)+3*(S[0,1]**2+S[1,2]**2+S[0,2]**2))
      n=m.p.shape[1];vmn=np.zeros(n);cnt=np.zeros(n);np.add.at(vmn,m.t.T,vm);np.add.at(cnt,m.t.T,1);vmn/=cnt
      s1=np.linalg.eigvalsh(S.transpose(2,3,0,1))[...,2];s1n=np.zeros(n);np.add.at(s1n,m.t.T,s1);s1n/=cnt
      np.savez(f'res_{int(ANG)}_'+hs+f'_{int(FV)}.npz',ux=U['x'],uy=U['y'],uz=U['z'],vm=vmn,s1=s1n,bolt=bolt,act=act,cont=cont)
      j=vmn.argmax();print(' max VM',round(vmn[j]),'at',m.p[:,j].round(2),' max |u|',round(np.sqrt(U['x']**2+U['y']**2+U['z']**2).max(),4),flush=True)
