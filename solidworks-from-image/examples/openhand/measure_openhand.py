"""Measure the 180-frame OpenHand clip using the reviewed landmarks stored below.
Input is the 464 x 848 raw excerpt and the A/C/P/Q tracking.json for this clip.
The keyframe priors are clip-specific. Coordinates are not lengths.
"""
from pathlib import Path
import argparse,hashlib,json,cv2 as cv,numpy as np,math

# Estimated offsets in pixels from the C pivot measured in the original frame
# frame : [Tx, Ty, Dx, Dy] T=outer terminal screw, D=other screw on white plate
TM={
0:[-8,45,3,35],2:[-2,45,6,34],4:[4,44,10,32],6:[8,42,14,28],8:[13,36,15,23],10:[17,33,18,19],12:[23,27,21,14],14:[29,19,25,7],16:[36,10,27,1],18:[35,13,26,4],20:[31,18,24,8],22:[28,22,21,12],
24:[22,27,18,15],26:[11,34,13,21],28:[8,35,12,21],30:[8,35,12,21],32:[9,35,12,22],34:[7,36,12,22],36:[3,38,8,25],38:[-5,40,3,28],40:[-11,40,-1,30],42:[-15,40,-4,31],44:[-18,40,-8,31],46:[-22,38,-11,32],
48:[-25,38,-13,32],50:[-26,37,-14,32],52:[-27,36,-15,31],54:[-28,35,-16,30],56:[-29,35,-17,30],60:[-30,35,-17,31],64:[-31,34,-18,31],67:[-31,34,-18,31],71:[-31,34,-18,31],76:[-30,35,-17,31],80:[-28,36,-16,32],84:[-27,39,-15,34],
87:[-25,42,-13,37],90:[-23,45,-10,40],93:[-20,47,-7,42],96:[-18,48,-6,44],99:[-16,49,-4,45],103:[-16,49,-4,45],107:[-16,50,-3,45],109:[-15,50,-3,45],114:[-14,50,-2,45],120:[-14,51,-2,45],126:[-14,51,-2,45],132:[-14,51,-2,45],
134:[-14,52,-2,46],136:[-13,52,-1,46],138:[-10,53,2,46],140:[-7,54,5,45],142:[-3,54,9,45],144:[-1,54,11,44],146:[1,54,12,43],148:[5,54,15,43],150:[10,53,19,39],152:[14,51,22,37],154:[20,49,26,33],156:[26,44,28,27],158:[32,38,31,23],160:[37,32,34,16],162:[42,25,36,11],164:[46,16,37,3],166:[48,7,36,-3],168:[46,-5,32,-10],170:[44,-17,29,-16],172:[40,-29,23,-24],174:[38,-29,23,-23],176:[41,-25,26,-21],178:[43,-22,27,-17],179:[43,-22,27,-17],
}

BM={
0:[310,404,36],9:[316,406,36],15:[317,407,36],21:[316,409,36],26:[318,410,36],30:[322,414,36],37:[319,415,36],45:[303,416,36],53:[289,411,36],61:[283,404,36],67:[281,402,36],77:[275,392,36],
82:[273,376,36],85:[266,362,36],88:[263,340,37],91:[261,317,38],95:[254,301,39],100:[244,296,40],105:[238,289,40],109:[236,282,41],122:[228,272,41],132:[232,270,41],137:[236,270,41],140:[242,270,41],
141:[248,271,41],142:[251,272,41],143:[254,273,41],144:[256,276,40],145:[259,278,40],146:[262,281,40],147:[267,292,39],148:[277,312,38],149:[287,340,36],150:[298,380,35],151:[303,372,36],152:[306,350,37],153:[310,342,38],154:[317,342,38],155:[323,356,38],156:[331,379,38],157:[338,401,38],158:[343,383,38],159:[349,378,38],160:[356,382,39],161:[363,397,39],162:[370,411,39],163:[376,402,39],164:[381,403,39],165:[388,413,40],167:[399,419,40],169:[411,431,41],171:[422,437,41],173:[432,447,42],175:[443,455,42],177:[454,462,43],179:[463,469,44]
}

def proj(n,p):
    a,b=[np.array(tracks[n][k]) for k in 'PQ']
    u=(b-a)/np.linalg.norm(b-a);v=np.array([-u[1],u[0]])
    return a+u*p[0]+v*p[1]

def interp(keys,t):
    times=list(keys)
    values=np.asarray(list(keys.values()))
    return np.array([np.interp(t,times,col) for col in values.T])
def O_fit(im,seeds):
    """Find the local contour where the dark ball gives way to a brighter background."""
    x,y,r=seeds
    gray=cv.GaussianBlur(cv.cvtColor(im,cv.COLOR_BGR2GRAY),(5,5),.98)
    theta=np.deg2rad(np.arange(0,360,2))
    u=np.c_[np.cos(theta),np.sin(theta)]
    radii=r+np.arange(-13,13.1,.5)
    xy=np.array([x,y])[None,None,:]+u[:,None,:]*radii[None,:,None]
    sample=cv.remap(gray.astype('f'),xy.astype('f'),None,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
    # Find an outward transition using a 4 px sample gap and subpixel radial grid.
    grad=sample[:,8:]-sample[:,:-8]
    score=grad*np.exp(-.5*((radii[4:-4]-r)/7)**2)
    best=score.argmax(axis=1)
    ids=np.arange(len(best))
    m=(grad[ids,best]>32)&(sample[ids,best]<82)&(sample[ids,best+8]>65)
    positions=xy[ids,best+4,:][m,:];p=seeds
    for _ in range(6):
        q=positions-p[:2];d=np.linalg.norm(q,axis=1);e=d-p[2]
        A=np.c_[q/(d[:,None]+1e-9),np.ones(len(q))];w=1/(1+(e/2.6)**2)
        L=np.diag([6.,6.,15.])
        delta=np.linalg.solve(A.T@(A*w[:,None])+L, A.T@(w*e)+L@(seeds-p))
        p=p+delta
    return p,int((abs(e)<3).sum())

# x,y are in local image coordinates after in-plane rotation about P so PQ runs right.
# First pair: rear motor-end pivot centre. Second pair: projection offset to parallel far actuator.
# Last value: small corrections of the rigid chassis relative to the PQ ray in degrees.
# The distant actuator is occluded over the central portion of the clip. Its framewise offset
# is an extrapolation through the period of overlap, not a separate tracked joint.
M={
0:[-53,5,2,-19,-0.7],6:[-53,5,1,-20,-1.2],10:[-53,5,1,-22,-1.2],
16:[-52,5,1,-25,-1.2],22:[-53,5,1,-24,-1],26:[-53,5,1,-24,-.7],
31:[-53,5,1,-24,-.9],38:[-53,5,1,-24,-1.5],42:[-53,5,1,-23,-1.4],
50:[-53,5,1,-22,-1.3],56:[-53,5,1,-22,-1],67:[-52,5,2,-21,-1.4],75:[-52,5,2,-18,-1.3],
80:[-52,5,2,-16,-1],84:[-52,4,2,-11,-.6],87:[-53,2,2,-7,-.4],89:[-53,1,1,-4,.3],
92:[-54,-1,1,0,.5],96:[-54,-1,1,3,.5],109:[-54,-1,1,4,.4],120:[-54,-1,1,4,.4],
136:[-54,-1,1,4,.4],146:[-54,-1,1,4,0],152:[-54,-1,1,4,.1],156:[-54,-1,1,4,-.1],
160:[-54,-1,1,4,-.1],162:[-54,-1,1,3,0],166:[-54,-1,1,0,0],169:[-53,3,1,-9,-.2],
173:[-53,4,1,-12,-.5],179:[-53,4,1,-13,-.8]}
def xy(x):return [float(round(v,3)) for v in x]
def arg(p):return math.degrees(math.atan2(p[1],p[0]))
def tip(n):return np.array(tracks[n]['C'])+np.array(TM[n]).reshape(2,2)
def flow(images,pts):
    keys=[pts]
    for a,b in zip(images,images[1:-1]):
        pp,valid,_=cv.calcOpticalFlowPyrLK(a,b,np.float32(keys[-1]),None,winSize=(11,11),maxLevel=2,criteria=(3,30,.01))
        if not valid.all() or not np.isfinite(pp).all():return None
        keys.append(pp.astype(float))
    return np.asarray(keys[1:],float)
def digitize():
    n=180
    values={i:tip(i) for i in TM};methods={i:'manual' for i in TM}
    for a,b in zip(TM,list(TM)[1:]):
        if b==a+1:continue
        frames=[cv.cvtColor(images[i],cv.COLOR_BGR2GRAY) for i in range(a,b+1)]
        fwd=flow(frames,tip(a));bwd=flow(frames[::-1],tip(b))
        for i in range(a+1,b):
            w=(i-a)/(b-a)
            local=np.array(tracks[i]['C'])+interp(TM,i).reshape(2,2)
            pts=local;method='interpolated_from_C'
            if fwd is not None and bwd is not None:
                left,right=fwd[i-a-1],bwd[b-i-1]
                p=(1-w)*left+w*right
                if np.linalg.norm(left-right,axis=1).max()<4 and np.linalg.norm(local-p,axis=1).max()<4:
                    pts=p;method='bidirectional_flow'
            values[i]=pts;methods[i]=method
    out=[]
    for i in range(n):
        A,C,P,Q=[np.array(tracks[i][k]) for k in 'ACPQ']
        T,D=values[i]
        im=images[i]
        O,arc=O_fit(im,interp(BM,i));x,y,r=O
        rx,ry,dx,dy,delta=interp(M,i)
        R=proj(i,[rx,ry])
        fp=proj(i,[dx,dy]);off=fp-P
        rod=arg(Q-P);angle=rod+delta
        partial=bool(x+r>464)
        out.append(dict(frame=i,**tracks[i],T=xy(T),D=xy(D),O=xy(O[:2]),radius=round(float(r),3),
            sphere_visible=True,center_in_frame=bool(0<=x<464 and 0<=y<848),sphere_cropped=partial,
            sphere_occluded=bool((9<=i<148)),sphere_arc_samples=arc,
            sphere_source='visible_arc_fit_with_keyframe_prior',tip_source=methods[i],
            rod_deg=round(rod,3),body_deg=round(angle,3),ct_deg=round(arg(T-C),3),cd_deg=round(arg(D-C),3),dt_deg=round(arg(T-D),3),
            R=xy(R),rear_offset=xy(off),rear_offset_local=xy([dx,dy]),rear_visible=bool(i<=89 or i>=169)))
    return out

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('video',type=Path)
    parser.add_argument('tracking',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    tracking=json.loads(args.tracking.read_text('utf-8-sig'))
    tracks=tracking['tracks']
    expected='09959eab47e8d8ae2eb81b7afcb7a5882d559165871c352fc823c5bf8fcb5e00'
    if tracking.get('video_sha256')!=expected or hashlib.sha256(args.video.read_bytes()).hexdigest()!=expected:
        raise ValueError('Clip and annotations must match the reviewed excerpt')
    if len(tracks)!=180 or args.out.exists():
        raise ValueError('Check input length and choose a new output file')
    cap=cv.VideoCapture(str(args.video))
    images=[]
    try:
        while True:
            ok,im=cap.read()
            if not ok:break
            images.append(im)
    finally:cap.release()
    if len(images)!=180 or any(img.shape!=(848,464,3) for img in images):
        raise ValueError('Check decoded video')
    data=digitize()
    with args.out.open('x',encoding='utf8') as f:json.dump(data,f,indent=2,ensure_ascii=False,allow_nan=False)
    print('Wrote',len(data),'frames to',args.out)
