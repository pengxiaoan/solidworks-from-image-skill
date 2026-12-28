from pathlib import Path
import sys, json, csv
from rig import *
base=Path(sys.argv[1])
factor=float(sys.argv[2]) if len(sys.argv)>2 else 1.0
import numpy as np
from scipy.optimize import least_squares
from scipy.ndimage import gaussian_filter1d
data=json.loads((base/'points.json').read_text('utf-8-sig'))
def mat(roll,pitch,yaw):
    c,s=cos(roll),sin(roll);u,v=cos(pitch),sin(pitch);k,l=cos(yaw),sin(yaw)
    return np.array([[c,-s,0],[s,c,0],[0,0,1]])@np.array([[1,0,0],[0,u,-v],[0,v,u]])@np.array([[k,0,l],[0,1,0],[-l,0,k]])
def project(par):
    x,y,m,r,p,w,a,b=par
    Q=rotate(a,q);C=rotate(a,(L,0));M=(-123.5,23.5)
    mot=angle(M,Q)
    v=np.array([(0,0,31.7),(*C,31.3),(*Q,31.3),(*shift(M,rotate(mot,(48,0))),23),(*M,29.6),(*shift(C,rotate(b,T)),28),(*shift(C,rotate(b,D)),26), (0,0,-35)])
    xy=v@mat(r,p,w)[:2].T*np.array([m,-m])
    xy[:-1]+=[x,y]
    return xy
def get(d):
    obs=np.array([d[k] for k in ('A','C','Q','P','R','T','D','rear_offset')])
    scale=dist_between(d['R'],d['A'])/125.7
    pitch=asin(np.clip(-d['rear_offset_local'][1]/(35*scale),-.4,.83))
    roll=-radians(d['body_deg'])
    a0=-radians(degrees(angle(d['A'],d['C']))-d['body_deg'])
    b0=-radians(d['ct_deg']-d['body_deg'])
    def start(a):return atan2(sin(a),cos(a)*cos(pitch))
    a,b=start(a0),start(b0)
    x,y=np.array(d['A'])-np.array([sin(roll),cos(roll)])*31.7*scale*sin(pitch)
    weights=np.array([1.9,1.7,.77,.67,.76,1,.52,.86])[:,None]
    def loss(v):
        return np.r_[((project(v)-obs)*weights).ravel(),[(v[3]-roll)*36,(v[4]-pitch)*17,v[5]*26,(v[6]-a)*11,(v[7]-b)*6]]
    return least_squares(loss,[x,y,scale,roll,pitch,0,a,b],loss='soft_l1',f_scale=3.5,ftol=1e-6,max_nfev=32).x
def get_all():
    raw=np.array([get(d) for d in data])
    ps=np.stack([gaussian_filter1d(v,w,mode='nearest') for w,v in zip([.63,.63,1.65,1.18,1.4,1.8,.91,.98],raw.T)],axis=1)
    ps[:,6]=ps[:,6].clip(radians(-60),radians(15.8))
    poses=[];err=[]
    for i,(d,par) in enumerate(zip(data,ps)):
        x,y,m,r,p,w,a,b=par
        a,b=degrees(a),degrees(b)
        mx=mat(r,p,w)
        xy=project(par)
        error=np.linalg.norm(xy-np.array([d[k] for k in ('A','C','Q','P','R','T','D','rear_offset')]),axis=1)
        err.append(error)
        center=np.linalg.solve(mx[:2,:2],(np.array(d['O'])-[x,y])/[m,-m])
        pose=dict(frame=i,origin=[x,y],scale=m/factor,roll=degrees(r),pitch=degrees(p),yaw=degrees(w),alpha=a,beta=b,ballXY=d['O'],ballRadius=d['radius'],ballLocal=(center*factor).tolist(),fit=xy[:7].tolist())
        poses.append(pose)
        if i in (0,16,43,60,67,81,109,132,146,158,170,179):print(i,'s',round(m,2),'angles',np.round([pose[k] for k in ('roll','pitch','yaw','alpha','beta')],1),'ball',np.round(center,1),'R',round(d['radius']/m,2),'errors',np.round(error,1))
    print('Mean 2D distance on tracked estimates',np.mean(err,axis=0),'Max',np.max(err,axis=0))
    with (base/'poses.json').open('x',encoding='utf8') as f:
        json.dump(poses,f,indent=1,allow_nan=False)
    with (base/'errors.csv').open('x',encoding='utf-8-sig',newline='')as file:
        writer=csv.writer(file); writer.writerow(['frame','s','roll_deg','pitch_deg','yaw_deg','proximal_deg','terminal_deg']+['fit_px_'+k for k in ('A','C','Q','P','R','T','D','rear_offset')])
        for p,x in zip(poses,err):writer.writerow([p['frame'],p['frame']/30]+[p[k] for k in ('roll','pitch','yaw','alpha','beta')]+x.tolist())
if __name__=='__main__':get_all()
