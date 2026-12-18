import numpy as np,sys,glob
d=np.load('mesh.npz');p=d['p'];t=d['t']
T=.625;RF=.6875;H=6.125;HZ=H-2-1.375/2
bolts=[(x,2.5) for x in (2.5,19,31)]+[(x,-1.75) for x in (2.5,11,27,36)]
nearbolt=np.min([np.hypot(p[0]-x,p[1]-y) for x,y in bolts],0)<1.05
for fn in sorted(glob.glob('res_*.npz')):
    r=np.load(fn);vm=r['vm']/1e3;s1=r['s1']/1e3;ang,h=fn[4:-4].split('_');h=int(h)/10
    stem=(p[2]>T)&(np.abs(p[1])<=.3125+1e-6)
    root=(p[2]>T-1e-6)&(p[2]<T+RF+.35)&(np.abs(p[1])<.3125+RF+1e-6)
    hole=np.hypot(p[0]-h,p[2]-HZ)<1.0
    fl=(p[2]<=T+1e-6)&~nearbolt
    def mx(mask,a=vm):
        j=np.where(mask)[0][a[mask].argmax()];return f'{a[j]:6.1f} ksi @ x={p[0,j]:.1f} y={p[1,j]:+.2f} z={p[2,j]:.2f}'
    print(f'== {ang} deg, hole x={h}: bolts',np.round(r['bolt']).astype(int),'bearing',round(float(r['cont'])))
    print('  stem root  VM',mx(root),' s1',mx(root,s1))
    print('  around pin VM',mx(hole))
    print('  stem other VM',mx(stem&~hole&~root))
    print('  flange (excl bolt holes) VM',mx(fl),' s1',mx(fl,s1))
    print('  near bolt holes VM',mx(nearbolt),' max uz',round(r['uz'].max(),4),' uy top',round(r['uy'][(p[2]>H-1e-6)].max(),4))
    # stem root bending moment distribution: sigma_z on -y and +y faces at z just above fillet
