import gmsh,numpy as np
L=45.;BF=7.125;H=6.125;T=.625;TW=.625;RF=.6875;D=1.375;HZ=H-2-D/2
hx=[2,6,10,13,23.5,28,32.5,36.5,42];near=[2.5,19,31];far=[2.5,11,27,36];gn,gf=2.5,-1.75;BH=1.0625
gmsh.initialize();gmsh.option.setNumber('General.Terminal',0);o=gmsh.model.occ
f=o.addBox(0,-BF/2,0,L,BF,T);s=o.addBox(0,-TW/2,T,L,TW,H-T)
v,_=o.fuse([(3,f)],[(3,s)]);o.synchronize()
ed=[c for _,c in gmsh.model.getEntities(1) if (lambda b:abs(b[3]-b[0]-L)<1e-6 and abs(b[2]-T)<1e-6 and abs(b[5]-T)<1e-6 and abs(abs(b[1])-TW/2)<1e-6)(gmsh.model.getBoundingBox(1,c))]
print('fillet edges',len(ed))
v=o.fillet([v[0][1]],ed,[RF]);o.synchronize()
tools=[(3,o.addCylinder(x,-1,HZ,0,2,0,D/2)) for x in hx]+[(3,o.addCylinder(x,g,-1,0,0,3,BH/2)) for xs,g in((near,gn),(far,gf)) for x in xs]
v,_=o.cut(v,tools);o.synchronize()
# refinement
fl=gmsh.model.mesh.field
bs=[]
for x in (2,23.5,42):
    b=fl.add('Box');fl.setNumber(b,'VIn',.19);fl.setNumber(b,'VOut',.8);fl.setNumber(b,'XMin',x-2.2);fl.setNumber(b,'XMax',x+2.2)
    fl.setNumber(b,'YMin',-1.6);fl.setNumber(b,'YMax',1.6);fl.setNumber(b,'ZMin',0);fl.setNumber(b,'ZMax',H);fl.setNumber(b,'Thickness',2.5);bs.append(b)
b=fl.add('Box');fl.setNumber(b,'VIn',.32);fl.setNumber(b,'VOut',.8);fl.setNumber(b,'XMin',0);fl.setNumber(b,'XMax',L);fl.setNumber(b,'YMin',-1.2);fl.setNumber(b,'YMax',1.2);fl.setNumber(b,'ZMin',0);fl.setNumber(b,'ZMax',2.2);fl.setNumber(b,'Thickness',.5);bs.append(b)
for xs,g in((near,gn),(far,gf)):
    for x in xs:
        b=fl.add('Ball');fl.setNumber(b,'VIn',.25);fl.setNumber(b,'VOut',.8);fl.setNumber(b,'XCenter',x);fl.setNumber(b,'YCenter',g);fl.setNumber(b,'ZCenter',.3);fl.setNumber(b,'Radius',1.4);fl.setNumber(b,'Thickness',.6);bs.append(b)
mn=fl.add('Min');fl.setNumbers(mn,'FieldsList',bs);fl.setAsBackgroundMesh(mn)
for k in ('MeshSizeExtendFromBoundary','MeshSizeFromPoints','MeshSizeFromCurvature'):gmsh.option.setNumber('Mesh.'+k,0)
gmsh.option.setNumber('Mesh.Algorithm3D',10);gmsh.option.setNumber('General.NumThreads',2)
gmsh.model.mesh.generate(3)
nt,xyz,_=gmsh.model.mesh.getNodes();X=np.zeros((int(nt.max())+1,3));X[nt.astype(int)]=xyz.reshape(-1,3)
et,en=gmsh.model.mesh.getElementsByType(4);t=en.reshape(-1,4).astype(int)
used=np.unique(t);mp=-np.ones(len(X),int);mp[used]=np.arange(len(used))
np.savez('mesh.npz',p=X[used].T,t=mp[t].T);print('nodes',len(used),'tets',len(t))
