"""OpenHand appearance reconstruction from the 6-second clip. Right-handed, millimetres, XY is the finger plane."""
from math import *
L=70.0
# Neutral wrist -X, fingers towards +X. Two lanes, thickness along Z.
DARK='#212229';SOFT='#303137'; EDGE='#3c3f44'; BODY='#1e1f24'; OX='#414550'
WHITE='#e3ebef';WARM='#d3dadd';EDGEW='#c7d0d8'; CHROME='#a5acb2'; ALU='#c2c9ce'; PISTON='#dde1e5'; GUN='#646d78';BLACK='#13161a'
parts={}
def part(key,c,w,profile,holes=(),bev=.38,metal=.12,rough=.44):
    if type(profile) in (float,int):profile={'r':profile}
    assert key not in parts
    parts[key]=dict(name=key,color=c,depth=w,profile=profile,holes=list(holes),bevel=bev,metal=metal,rough=rough)
def arc(x,y,r,a,b,n=7):
    return [(x+r*cos(radians(a+(b-a)*i/n)),y+r*sin(radians(a+(b-a)*i/n))) for i in range(n+1)]
def rect(a,b,c,d,r):
    return arc(a+r,b+r,r,180,270,5)+arc(c-r,b+r,r,270,360,5)+arc(c-r,d-r,r,0,90,5)+arc(a+r,d-r,r,90,180,5)
def ring(key,c,r,w,inner=None,bev=.15,metal=.8,rough=.3):
    part(key,c,w,r,[] if inner is None else [[0,0,inner]],bev,metal,rough)
# Curved black palm, square lower pad, two support clevises
part('P01_Palm',DARK,51,[(-192,-23),(-191,-17),(-181,-6),(-161,1),(-143,4),(-135,7),(-108,7),(-98,5),(-34,3),(-27,3),(-26,2),(-27,1),(-32,-3),(-43,-7),(-51,-11),(-58,-18),(-62,-27),(-65,-34),(-69,-36),(-143,-36),(-168,-33),(-185,-29),(-190,-26)],bev=1.65,rough=.66)
part('P02_PalmBand',EDGE,55,rect(-93,-42,-64,-36,1.8),bev=.8,rough=.77)
part('P03_BandFlank',SOFT,2,rect(-93,-36,-64,-5,2),bev=.60,rough=.72)
part('P04_Rail',BODY,67,rect(-135,7,-108,10,.7),bev=.35)
part('P05_Knuckle',WARM,13,[(-34,3),(-33,5),(-21,5),(-9,8)]+arc(0,0,8,90,-104,13)+[(-14,-5),(-23,.3),(-26,2),(-27,3)],[(0,0,3.5)],bev=.68)
part('P06_Motor',BODY,23,rect(-5,-11.25,48,11.25,3.2),[(0,0,2.15)],bev=.88,rough=.53)
part('P07_Cover',SOFT,1.0,rect(-4,-10.9,47,10.9,3),[(0,0,2.15),(35,8.5,1.2),(35,-8.5,1.2),(5,8.5,1.2),(5,-8.5,1.2)],bev=.28)
part('P08_MotorBack',WARM,17,rect(-13,-7.5,-5,7.5,2.5),bev=.72)
ring('P09_Barrel',ALU,10.5,46,6.8,.48,.61,.32)
ring('P10_Scraper',BLACK,10.7,1.5,6.1,.2,.24)
ring('P11_Ram',PISTON,5.86,45,None,.38,.86,.205)
ring('P12_Eye',CHROME,5.65,11.8,2.45,.36,.65)
ring('P13_Sleeve',GUN,6.64,3.1,5.9,.2)
ring('P14_StrapPin',GUN,2.06,30.4,None,.12)
ring('P15_MotorScrew',CHROME,1.1,1.45,None,.17)
ring('P16_Seal',BLACK,1.35,.40,None,.065)
# AC plate with integral rear actuator horn. Q is 23.5 mm from A.
q=(-12.6,19.5)
prox=arc(0,0,10.25,203,275,8)+[(32,-9.4),(35,-8.9),(40.5,-5),(42,-4.7),(62,-4.7),(66,-6.2)]+arc(L,0,7,240,444,12)+[(55,7.95),(34,8.9),(12,9.5),(8.5,11),(1,17),(-8.2,23.9)]+arc(*q,6.6,49,210,10)+[(-11,-2)]
part('P17_Proximal',WHITE,4.1,prox,[(0,0,3.5),(L,0,2.45),(*q,2.45)],.67,.05,.41)
part('P18_Web',WHITE,14.4,[(11,-7.4),(32,-7.4),(37,-4),(51,-3),(51,5.8),(11,8.35)],bev=.5)
part('P19_HornCore',EDGEW,14.4,[(1.2,8.25),(8.7,9.45),(6.25,12.1),(.5,16.6),(-5.5,18),(-3.3,12.0)],bev=.39)
T=(50,0);D=(42,10)
distal=arc(0,0,6,100,267,11)+[(19,-7.7),(27,-7.9),(43,-6.7)]+arc(*T,5.75,-92,38,9)+[(47.3,12.4)]+arc(*D,6.1,25,113,6)+[(27,10),(24,8.3),(8,6.7)]
part('P20_Terminal',WHITE,13.8,distal,[(0,0,2.45),(*D,2.15),(*T,2.15),(32.5,2.6,2.15)],.71,.05,.43)
part('P21_TipPad',WARM,12,[(29,-7.75),(43,-6.7),(50,-5.9),(55,-6.3),(59,-12),(58,-15),(53,-16),(49,-13),(37,-11),(31,-11)],bev=.59)
part('P22_EndLink',EDGEW,2.1,arc(32.5,2.6,4.2,80,260,9)+arc(50,0,4.2,260,440,9),[(32.5,2.6,2.15),(*T,2.15)],.28)
ring('P23_Axle',GUN,3.38,22.6,None)
ring('P24_Bezel',CHROME,9.2,1.15,4.4,.23)
ring('P25_Hub',GUN,7.8,1.1,4.4,.21,.72)
ring('P26_Button',CHROME,4.27,2.9,None,.4,.88)
part('P27_Socket',BLACK,.24,[(2*cos(i*pi/3),2*sin(i*pi/3)) for i in range(6)],bev=.047)
ring('P28_CrossPin',CHROME,2.32,22.6,None)
ring('P29_Washer',GUN,4.6,.74,2.45,.17)
ring('P30_Cap',PISTON,3.49,1.6,None,.35,.8,.23)
ring('P31_Torx',OX,1.57,.27,None,.06,.65)
ring('P32_TipPin',CHROME,2.05,18,None)
ring('P33_EndButton',ALU,3.07,1.4,None,.31)
ring('P34_Rivet',CHROME,2.05,13.8,None)
# Dark actuator base tabs and pivot straps
part('P35_Saddle',EDGE,2.1,[(-132,10),(-115,10),(-115,23.5)]+arc(-123.5,23.5,8.5,0,180,8)[1:], [(-123.5,23.5,2.15)],.41)
def rotate(a,p):
    x,y=p
    return cos(a)*x-sin(a)*y,sin(a)*x+cos(a)*y
def shift(a,b):return a[0]+b[0],a[1]+b[1]
def angle(a,b):return atan2(b[1]-a[1],b[0]-a[0])
def make(alpha=-56,beta=-171,spread=0):
    inst=[]
    I=[[1,0,0],[0,1,0],[0,0,1]]
    def place(k,p,z,a=0,axis='Z',group='base'):
        name=list(parts)[k-1];o=parts[name];h=o['depth']/2
        C,S=cos(a),sin(a)
        rot=[[C,-S,0],[S,C,0],[0,0,1]] if axis=='Z' else [[-S,0,C],[C,0,S],[0,1,0]]
        pos=[x-h*rot[j][2] for j,x in enumerate([*p,z])]
        inst.append(dict(name=name+'_'+str(len(inst)+1).zfill(3),part=name,pos=pos,rot=rot,group=group))
    place(1,(0,0),0);place(2,(0,0),0);place(4,(0,0),0)
    for side in [1,-1]:
        z=side*17.5
        place(3,(0,0),side*26.5)
        place(5,(0,0),z)
        place(35,(0,0),side*31.64)
        a,b=radians(alpha+(spread if side<0 else 0)),radians(beta+(spread if side<0 else 0))
        A=(0,0);Q=rotate(a,q);C=rotate(a,(L,0));M=(-123.5,23.5)
        m=angle(M,Q)
        def along(dist):return shift(M,rotate(m,(dist,0)))
        def motor(k,p,z,axis='Z'):place(k,p,z,m,axis,'drive')
        for k in (6,8,14):motor(k,M,z)
        for face in (1,-1):
            motor(7,M,z+face*12)
            for x,y in [(35,8.5),(35,-8.5),(5,8.5),(5,-8.5)]:motor(15,shift(M,rotate(m,(x,y))),z+face*12.225)
        for k,dist in [(9,71),(10,94.75),(13,97.05),(11,dist_between(M,Q)-28.15)]:motor(k,along(dist),z,'X')
        motor(12,Q,z)
        motor(16,along(88.7),z+side*10.7)
        for face in [1,-1]:place(17,A,z+face*9.25,a,group='arm')
        for k in [18,19]:place(k,A,z,a,group='arm')
        for k in [20,21]:place(k,C,z,b,group='tip')
        for face in [1,-1]:place(22,C,z+face*7.95,b,group='tip')
        for anchor in [A,C,Q]:
            group='base' if anchor==A else 'arm'
            place(23 if anchor==A else 28,anchor,z,group=group)
            for face in [1,-1]:
                for k,depth in ([(24,11.875),(25,13.0),(26,12.75),(27,14.32)] if anchor==A else [(29,11.67),(30,12.84),(31,13.775)]):
                    place(k,anchor,z+face*depth,group=group)
        for anchor in (T,D,(32.5,2.6)):
            p=shift(C,rotate(b,anchor));l=6.9 if anchor==D else 9
            place(34 if anchor==D else 32,p,z,group='tip')
            for face in [1,-1]:
                place(33,p,z+face*(l+.7),group='tip')
                place(31,p,z+face*(l+1.535),group='tip')
    return inst
def dist_between(a,b):return hypot(a[0]-b[0],a[1]-b[1])
if __name__=='__main__':
    from shapely.geometry import Polygon,Point
    for key,p in parts.items():
        path=p['profile']
        poly=Polygon(path) if type(path)==list else Point(0,0).buffer(path['r'])
        if not poly.is_valid:print('invalid',key)
        for x,y,r in p['holes']:
            if not poly.contains(Point(x,y).buffer(r)):print('hole',key,x,y,r)
    obj=dict(parts=list(parts.values()),instances=make())
    print(len(parts),len(obj['instances']))
