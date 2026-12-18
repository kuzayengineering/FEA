# Elastic-plastic tet10 model of one end of the tee. Usage:
# python3 plastic.py END(1|9) ANG FV_service FY lam1,lam2,...  [elastic]
import numpy as np,sys,time,gmsh,scipy.sparse as sp,pypardiso,json
END=sys.argv[1];ANG=float(sys.argv[2]);FV=float(sys.argv[3]);FY=float(sys.argv[4])*1e3
import os;DBG=os.environ.get("DBG");LAMS=[float(v) for v in sys.argv[5].split(',')];ELASTIC=len(sys.argv)>6
FH=FV/np.tan(np.radians(ANG))
L=45.;BF=7.125;H=6.125;T=.625;TW=.625;RF=.6875;D=1.375;HZ=H-2-D/2;BH=1.0625;WR=1.25
hx=[2,6,10,13,23.5,28,32.5,36.5,42];allb=[(x,2.5) for x in (2.5,19,31)]+[(x,-1.75) for x in (2.5,11,27,36)]
X0,X1,HL=(0.,18.,2.) if END=='1' else (15.,45.,42.)
holes=[x for x in hx if X0+D/2<x<X1-D/2];bolts=[(i,b) for i,b in enumerate(allb) if X0+1<b[0]<X1-1]
E_,nu=29e6,.3;G=E_/2/(1+nu);Kb_=E_/3/(1-2*nu);Hh=E_*1e-3
kb=6.0e6;kc=3e8
# ---------------- mesh
gmsh.initialize();gmsh.option.setNumber('General.Terminal',0);o=gmsh.model.occ
f=o.addBox(X0,-BF/2,0,X1-X0,BF,T);s=o.addBox(X0,-TW/2,T,X1-X0,TW,H-T);v,_=o.fuse([(3,f)],[(3,s)]);o.synchronize()
ed=[c for _,c in gmsh.model.getEntities(1) if (lambda b:abs(b[3]-b[0]-(X1-X0))<1e-6 and abs(b[2]-T)<1e-6 and abs(b[5]-T)<1e-6 and abs(abs(b[1])-TW/2)<1e-6)(gmsh.model.getBoundingBox(1,c))]
v=o.fillet([v[0][1]],ed,[RF]);o.synchronize()
tools=[(3,o.addCylinder(x,-1,HZ,0,2,0,D/2)) for x in holes]+[(3,o.addCylinder(b[0],b[1],-1,0,0,3,BH/2)) for _,b in bolts]
v,_=o.cut(v,tools);o.synchronize()
fl=gmsh.model.mesh.field
b1=fl.add('Box');[fl.setNumber(b1,k,val) for k,val in dict(VIn=.18,VOut=.6,XMin=HL-3,XMax=HL+3,YMin=-1.4,YMax=1.4,ZMin=0,ZMax=H,Thickness=3).items()]
b2=fl.add('Box');[fl.setNumber(b2,k,val) for k,val in dict(VIn=.3,VOut=.6,XMin=X0,XMax=X1,YMin=-2.6,YMax=2.6,ZMin=0,ZMax=1.6,Thickness=1).items()]
mn=fl.add('Min');fl.setNumbers(mn,'FieldsList',[b1,b2]);fl.setAsBackgroundMesh(mn)
for k in ('MeshSizeExtendFromBoundary','MeshSizeFromPoints','MeshSizeFromCurvature'):gmsh.option.setNumber('Mesh.'+k,0)
gmsh.option.setNumber('Mesh.Algorithm3D',10);gmsh.option.setNumber('General.NumThreads',2)
gmsh.model.mesh.generate(3);gmsh.model.mesh.setOrder(2)
nt,xyz,_=gmsh.model.mesh.getNodes();P=np.zeros((int(nt.max())+1,3));P[nt.astype(int)]=xyz.reshape(-1,3)
_,en=gmsh.model.mesh.getElementsByType(11);EL=en.reshape(-1,10).astype(int)
_,fn=gmsh.model.mesh.getElementsByType(9);TR=fn.reshape(-1,6).astype(int)
ref10=np.array(gmsh.model.mesh.getElementProperties(11)[4]).reshape(-1,3);ref6=np.array(gmsh.model.mesh.getElementProperties(9)[4]).reshape(-1,2)
gmsh.finalize()
used=np.unique(EL);mp=-np.ones(len(P),int);mp[used]=np.arange(len(used));P=P[used];EL=mp[EL];TR=mp[TR];nn=len(P);N=3*nn
print(f'end {END}: x {X0}-{X1}, holes {holes}, bolts {[i+1 for i,_ in bolts]}, nodes {nn}, tets {len(EL)}, dof {N}',flush=True)
# ---------------- shape functions
def mono3(x):x,y,z=x.T;return np.stack([np.ones_like(x),x,y,z,x*x,y*y,z*z,x*y,y*z,x*z],1)
def dmono3(x):
    x,y,z=x;return np.array([[0,0,0],[1,0,0],[0,1,0],[0,0,1],[2*x,0,0],[0,2*y,0],[0,0,2*z],[y,x,0],[0,z,y],[z,0,x]])
C3=np.linalg.inv(mono3(ref10))
a_,b_=.5854101966249685,.1381966011250105;QP=np.array([[b_,b_,b_],[a_,b_,b_],[b_,a_,b_],[b_,b_,a_]]);QW=np.ones(4)/24
dN=np.array([(dmono3(q).T@C3).T for q in QP])  # (4,10,3) dN_i/dxi_k
def mono2(x):x,y=x.T;return np.stack([np.ones_like(x),x,y,x*x,y*y,x*y],1)
def dmono2(x):x,y=x;return np.array([[0,0],[1,0],[0,1],[2*x,0],[0,2*y],[y,x]])
C2=np.linalg.inv(mono2(ref6))
q6=np.array([[.445948490915965,.445948490915965],[.108103018168070,.445948490915965],[.445948490915965,.108103018168070],[.091576213509771,.091576213509771],[.816847572980459,.091576213509771],[.091576213509771,.816847572980459]])
w6=np.array([.223381589678011]*3+[.109951743655322]*3)/2
N6=mono2(q6)@C2;dN6=np.array([(dmono2(q).T@C2).T for q in q6])
# ---------------- geometry of elements
Xe=P[EL]                                   # (ne,10,3)
J=np.einsum('eia,qik->eqak',Xe,dN)          # dx_a/dxi_k
dJ=np.linalg.det(J);assert (dJ>0).all(),'neg jac'
Ji=np.linalg.inv(J);G_=np.einsum('qik,eqka->eqia',dN,Ji)   # dN_i/dx_a (ne,4,10,3)
ne=len(EL);B=np.zeros((ne,4,6,30))
for i in range(10):
    gx,gy,gz=G_[:,:,i,0],G_[:,:,i,1],G_[:,:,i,2]
    B[:,:,0,3*i]=gx;B[:,:,1,3*i+1]=gy;B[:,:,2,3*i+2]=gz
    B[:,:,3,3*i]=gy;B[:,:,3,3*i+1]=gx;B[:,:,4,3*i+1]=gz;B[:,:,4,3*i+2]=gy;B[:,:,5,3*i]=gz;B[:,:,5,3*i+2]=gx
WD=dJ*QW
dofs=(3*EL[:,:,None]+np.arange(3)).reshape(ne,30)
iu,ju=np.triu_indices(30)
RI=dofs[:,iu];CI=dofs[:,ju];sw=RI>CI;RI2=np.where(sw,CI,RI);CI2=np.where(sw,RI,CI)
m=np.array([1,1,1,0,0,0.]);Pd=np.diag([1,1,1,.5,.5,.5])-np.outer(m,m)/3;Del=Kb_*np.outer(m,m)+2*G*Pd
# ---------------- surface integrals on tri6
Xt=P[TR];xq=np.einsum('qi,tia->tqa',N6,Xt);t1=np.einsum('qi,tia->tqa',dN6[:,:,0],Xt);t2=np.einsum('qi,tia->tqa',dN6[:,:,1],Xt)
nrm=np.cross(t1,t2);dA=np.linalg.norm(nrm,axis=2)*w6;cen=Xt[:,:3].mean(1)
def surf(mask,trac):  # trac(xq)->(nt,nq,3)
    tq=trac(xq[mask]);fe=np.einsum('qi,tqa,tq->tia',N6,tq,dA[mask]);f=np.zeros(N)
    np.add.at(f,(3*TR[mask][:,:,None]+np.arange(3)).ravel(),fe.ravel());return f
def trib(mask):
    a=np.zeros(nn);np.add.at(a,TR[mask].ravel(),np.repeat(dA[mask].sum(1)/6,6));return a
tol=1e-3
botm=np.abs(cen[:,2])<tol;Abot=trib(botm)
def nb(x,b):return np.hypot(x[...,0]-b[0],x[...,1]-b[1])
kw=kb/(np.pi*(WR**2-(BH/2)**2));Wn=[];kdiag=np.zeros(N)
for i,b in bolts:
    a=trib((np.abs(cen[:,2]-T)<tol)&(nb(cen,b)<WR));Wn.append(a);kdiag[2::3]+=kw*a
bw=np.zeros(nn,bool)
for i,b in bolts:bw|=(np.abs(nb(P,b)-BH/2)<.01)&(P[:,2]<T+tol)
fix=np.r_[3*np.where(bw)[0],3*np.where(bw)[0]+1];free=np.setdiff1d(np.arange(N),fix)
hm=(np.abs(np.hypot(cen[:,0]-HL,cen[:,2]-HZ)-D/2)<.03)&(np.abs(cen[:,1])<TW/2+tol)
def pin(x):
    r=np.stack([x[...,0]-HL,0*x[...,0],x[...,2]-HZ],-1);r/=np.linalg.norm(r,axis=-1,keepdims=True);return np.maximum(r[...,2:3],0)*r
fp=surf(hm,pin);fp*=FV/fp[2::3].sum()
sm=(np.abs(cen[:,1]+TW/2)<tol)&(np.hypot(cen[:,0]-HL,cen[:,2]-HZ)<WR)&(cen[:,2]<H-tol)
fs=surf(sm,lambda x:np.broadcast_to(np.array([0,1.,0]),x.shape));fs*=FH/fs[1::3].sum()
F1=fp+fs;print('ref load',[round(F1[i::3].sum()) for i in range(3)],flush=True)
zb=np.where(Abot>0)[0]
# ---------------- material update
def update(eps,sig0,alp0,epsn):
    de=eps-epsn;st=sig0+de@Del.T
    if ELASTIC:return st,alp0,np.broadcast_to(Del,st.shape[:-1]+(6,6))
    p=st[...,:3].mean(-1,keepdims=True);s=st.copy();s[...,:3]-=p
    ns=np.sqrt((s[...,:3]**2).sum(-1)+2*(s[...,3:]**2).sum(-1))+1e-30
    fy=ns-np.sqrt(2/3)*(FY+Hh*alp0);pl=fy>0
    dg=np.where(pl,fy/(2*G+2*Hh/3),0);n=s/ns[...,None]
    sig=st-2*G*dg[...,None]*n;alp=alp0+np.sqrt(2/3)*dg
    beta=1-2*G*dg/ns;gb=1/(1+Hh/(3*G))-(1-beta)
    Dt=np.broadcast_to(Del,st.shape[:-1]+(6,6)).copy()
    Dt[pl]=Kb_*np.outer(m,m)+2*G*beta[pl][:,None,None]*Pd-2*G*gb[pl][:,None,None]*np.einsum('ni,nj->nij',n[pl],n[pl])
    return sig,alp,Dt
def strain(u):return np.einsum('eqij,ej->eqi',B,u[dofs])
def assemble(Dt,sig):
    fi=np.zeros(N);np.add.at(fi,dofs.ravel(),np.einsum('eqij,eqi,eq->ej',B,sig,WD).ravel())
    Ke=np.einsum('eqai,eqab,eqbj,eq->eij',B,Dt,B,WD,optimize=True)[:,iu,ju]
    K=sp.coo_matrix((Ke.ravel(),(RI2.ravel(),CI2.ravel())),shape=(N,N)).tocsr();return K,fi
sig=np.zeros((ne,4,6));alp=np.zeros((ne,4));epsn=np.zeros((ne,4,6));u=np.zeros(N)
act=np.zeros(N,bool);act[3*zb+2]=True;kca=np.zeros(N);kca[3*zb+2]=kc*Abot[zb]
hist=[];lam_prev=0
ps=pypardiso.PyPardisoSolver(mtype=-2)
for lam in LAMS:
    ok=False;t0=time.time();tot=0
    for co in range(30):
        conv=False
        for it in range(30):
            eps=strain(u);s_,a_,Dt=update(eps,sig,alp,epsn);K,fi=assemble(Dt,s_)
            ks=kdiag+np.where(act,kca,0);r=lam*F1-fi-ks*u;r[fix]=0
            nr=np.linalg.norm(r[free])/(lam*np.linalg.norm(F1))
            if nr<1e-7 and it>0:conv=True;break
            A=(K+sp.diags(ks)).tocsr()[free][:,free];A=sp.triu(A).tocsr();A.sort_indices()
            du=np.zeros(N);du[free]=ps.solve(A,r[free]);ps.free_memory(everything=True);u+=du;tot+=1
            if DBG:print(f"   co{co} it{it} res {nr:.2e} act {act.sum()} |du| {np.abs(du).max():.2e}",flush=True)
        if not conv:break
        newact=np.zeros(N,bool);newact[3*zb+2]=u[3*zb+2]<0
        if (newact==act).all():ok=True;break
        act=newact
    it=tot
    if not ok:print(f' lam {lam}: NOT CONVERGED (res {nr:.1e}) -> collapse below this load',flush=True);break
    sig,alp,epsn=s_,a_,eps
    vm=np.sqrt(.5*((sig[...,0]-sig[...,1])**2+(sig[...,1]-sig[...,2])**2+(sig[...,2]-sig[...,0])**2)+3*(sig[...,3:]**2).sum(-1))
    peeq=alp.max();yfrac=(alp>1e-12).mean()
    bf=[float(kw*(Wn[k]*np.maximum(u[2::3],0)).sum()) for k in range(len(bolts))]
    dh=u[3*np.argmin(np.hypot(P[:,0]-HL,P[:,2]-H)+np.abs(P[:,1]))+1]
    hist.append(dict(lam=lam,V=lam*FV,uy_top=float(dh),peeq=float(peeq),bolts={f'B{i+1}':round(b) for (i,_),b in zip(bolts,bf)},vmmax=float(vm.max())))
    print(f' lam {lam:5.2f}  V/hole {lam*FV:8.0f}  top-of-stem sway {dh:.4f}"  max plastic strain {peeq:.4f}  yielded qp {yfrac:.2%}  bolts {hist[-1]["bolts"]}  its {it}  {time.time()-t0:.0f}s',flush=True)
    np.savez(f'pl_{END}_{int(ANG)}_{int(FY/1e3)}_{lam}.npz',P=P,EL=EL,TR=TR,u=u,vm=vm,alp=alp)
json.dump(hist,open(f'pl_{END}_{int(ANG)}_{int(FY/1e3)}.json','w'),indent=1)
