"""Make the observed hand as editable extrusions in a fixed-pose SOLIDWORKS assembly.

Requires Windows with SOLIDWORKS 2025, pywin32, shapely, Pillow, solidworks-automation,
and solidworks-from-image. Profiles are in mm on local XY with depth along positive Z.
Usage: python -B rebuild_hand.py assembly.json --out new_folder
"""
import argparse, ctypes, csv, hashlib, json, math, os, re, sys, time
from ctypes import wintypes
from pathlib import Path
image=Path(os.environ.get('SW_IMAGE_HOME',Path(__file__).resolve().parents[2]))
backend=Path(os.environ.get('SW_AUTOMATION_HOME',image.parent/'solidworks-automation'))
sys.path[:0]=[str(image/'scripts'),str(backend/'scripts')]
os.environ['SW_AUTO_INSTALL_DEPENDENCIES']='off'
from plan import read_json,require,digest
from native import check_identity,exclusive
from shapely.geometry import Polygon,Point
from PIL import Image
from sw_connect import get_com_member as get

def put(p, data):
    q=p.with_suffix('.json.tmp')
    q.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2),encoding='utf8')
    q.replace(p)

def free():
    class Status(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("load", wintypes.DWORD)] + [
            (item, ctypes.c_ulonglong) for item in
            ("total", "free", "limit", "commit_free", "vm", "vm_free", "extra")]
    v=Status()
    v.size=ctypes.sizeof(v)
    require(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(v)), "Memory status unavailable")
    return min(v.free,v.commit_free)/2**30

def waitmem(start=False):
    limit=4.5 if start else 1.2
    for n in range(240 if start else 5):
        amount=free()
        if amount>limit:return
        if n%8==0:print('Waiting for memory', round(amount,2),flush=True)
        time.sleep(2)
    raise RuntimeError("Insufficient available memory for native build")

def vector(a,b):
    return (a.conjugate()*b).imag

def segments(vertices,fit=True):
    # Consecutive finely sampled points from constant-angle roundovers can
    # be represented by a single native sketch arc. Never round a polygon corner.
    p=[complex(*v) for v in vertices]
    if p[0]==p[-1]:p.pop()
    p.append(p[0])
    k=0
    while k<len(p)-1:
        a=p[k];b=p[k+1];r=b-a
        require(abs(r)>.0001,'Near-duplicate polyline vertex')
        if fit and k+4<len(p):
            t=p[k+2]-b
            step=math.atan2(vector(r,t),(r.conjugate()*t).real)
            if .003<abs(step)<.47 and abs(abs(t)-abs(r))<.0002:
                end=k+2
                while end<len(p)-1 and (end+1-k)*abs(step)<math.pi*1.15:
                    u=p[end+1]-p[end];v=p[end]-p[end-1]
                    s=math.atan2(vector(v,u),(v.conjugate()*u).real)
                    if abs(s-step)>.0006 or abs(abs(u)-abs(r))>.0002:break
                    end+=1
                if end>=k+4:
                    e=p[end];u=p[(k+end)//2]-a;v=e-a
                    center=a+.5j*(abs(v)**2*u-abs(u)**2*v)/vector(u,v)
                    radius=abs(center-a)
                    if max(abs(abs(pt-center)-radius) for pt in p[k:end+1])<.0002:
                        # Direction follows increasing parameter in the original profile.
                        yield a,e,center,1 if step>0 else -1
                        k=end
                        continue
        yield a,b,None,None
        k+=1

def geometry(p,fit=True):
    name=p["name"]; profile=p["profile"]; h=p["depth"]
    require(math.isfinite(h) and h>0, name+' depth')
    if isinstance(profile,dict):
        r=profile['r']
        require(r>0,name+' radius')
        area=math.pi*r*r
        outlines=[]
    else:
        poly=Polygon(profile)
        require(poly.is_valid and poly.area>.001,name+' invalid polygon')
        outlines=list(segments(profile,fit))
        area=0.
        for a,b,c,d in outlines:
            area+=vector(a,b)/2
            if c is not None:
                delta=(b-c)/(a-c)
                step=(d*math.atan2(delta.imag,delta.real))%(2*math.pi)*d
                area+=abs(a-c)**2*(step-math.sin(step))/2
        area=abs(area)
    bores=p.get('holes',[])
    for i,(x,y,r) in enumerate(bores):
        require(r>.0001,name+' hole radius')
        point=Point(x,y)
        if isinstance(profile,dict):
            gap=profile['r']-math.hypot(x,y)-r
        else:
            gap=poly.boundary.distance(point)-r if point.within(poly) else -1.
        require(gap>.0001,f"{name} hole {i} outside profile or touching edge (gap={gap})")
        for u,v,s in bores[:i]:
            require(math.hypot(u-x,v-y)>r+s+.0001,name+' overlapping holes')
        area-=math.pi*r*r
    require(area>.0001,name+' total area')
    return outlines,area*h

def matrix(ins):
    r=ins["rot"];xyz=ins["pos"]
    req=lambda x:require(x,ins['name']+' bad rigid transform')
    req(len(xyz)==3 and len(r)==3 and all(len(row)==3 for row in r))
    x,y,z=r
    cross=[x[(i+1)%3]*y[(i+2)%3]-x[(i+2)%3]*y[(i+1)%3] for i in range(3)]
    req(all(abs(u-v)<1e-5 for u,v in zip(cross,z)))
    req(all(abs(sum(t*t for t in row)-1)<1e-5 for row in r))
    vals=[r[j][i] for i in range(3) for j in range(3)]+[q/1000 for q in xyz]+[1.,0.,0.,0.]
    req(all(math.isfinite(v) for v in vals))
    return vals

def validate(job):
    names=set()
    for p in job['parts']:
        n=p['name'];require(re.fullmatch(r'[a-zA-Z0-9_\-]+',n) and n.casefold() not in names,'Bad part name '+n)
        names.add(n.casefold());require(re.fullmatch(r'#[0-9A-Fa-f]{6}',p['color']),'Bad color')
        seq,vol=geometry(p)
        print('Spec',n,'features',len(seq) or 1,'arcs',sum(v[2] is not None for v in seq),'volume',round(vol,3))
    require({p['name'] for p in job['parts']}=={i['part'] for i in job['instances']},'Design and BOM differ')
    for ins in job['instances']:matrix(ins)
    print('Validated',len(names),'parts and',len(job['instances']),'instances',flush=True)

def verify(model,p):
    from sw_measure import collect_mass_properties
    from sw_appearance import verify_appearance
    n=p['name']
    bodies=get(model,'GetBodies2',0,False)
    require(len(bodies or [])==1,n+' should contain exactly one solid')
    props=collect_mass_properties(model)
    v=props['volume_mm3']
    ctr=props['center_of_mass_mm']
    require(ctr and v and abs(ctr[2]-p['depth']*.5)<.0001,f'{n} extrusion direction/centroid mismatch {ctr}')
    expected=geometry(p)[1]
    require(math.isclose(v,expected,rel_tol=5e-5,abs_tol=.003),f'{n} volume mismatch {v}, expected {expected}')
    palette=verify_appearance(model,p['color'])
    require(palette['ok'],f'{n} color error: {palette}')
    return dict(volume_mm3=v,expected_mm3=expected,center_mm=ctr,rgb=palette['actual_rgb'])

def make(ss,p,path):
    from sw_part import sketch,extrude_boss
    from sw_appearance import set_document_appearance
    from sw_sketch_quality import fully_define_sketch,inspect_model_sketches
    seq,vol=geometry(p)
    n=p['name'];print('Part',n,'RAM',round(free(),1),flush=True)
    require(not path.exists(),'File exists '+str(path))
    m=ss.new_part()
    check_identity(ss.sw,m)
    def draw_circle(x,y,r):
        require(sm.CreateCircleByRadius(x*.001,y*.001,0.,r*.001) is not None,'Circle failed')
    def point(t):return (t.real*.001,t.imag*.001,0.)
    with sketch(m,'Front Plane') as ref:
        sm=m.SketchManager
        old=sm.AddToDB
        try:
            sm.AddToDB=True
            if not seq:draw_circle(0,0,p['profile']['r'])
            for a,b,c,d in seq:
                if c is None:obj=sm.CreateLine(*point(a),*point(b))
                else:obj=sm.CreateArc(*point(c),*point(a),*point(b),d)
                require(obj is not None,n+' segment failed')
            for row in p.get('holes',[]):draw_circle(*row)
        finally:sm.AddToDB=old
        # Fully constrain small, regular sketches. Complex video-derived silhouettes
        # are deliberately left as editable as-traced sketch chains.
        if not seq and len(p.get('holes',[]))<=4:
            try:fully_define_sketch(m)
            except (ValueError,RuntimeError) as ex:print('Dimension review',ex)
    feature=extrude_boss(m,ref,p['depth']*.001,direction=False)
    require(feature is not None,'Extrusion failed '+n)
    feature.Name='Body_'+n
    m.ClearSelection2(True)
    require(set_document_appearance(m,p['color']),'Color failed '+n)
    require(m.ForceRebuild3(False),'Failed part rebuild '+n)
    result=verify(m,p)
    get(m,'ViewZoomtofit2')
    check_identity(ss.sw,m)
    require(ss.save(m,str(path)) and path.stat().st_size>10000,'Part save failed')
    result['sketch_status']=inspect_model_sketches(m)['status']
    result['sha256']=digest(path)
    ss.close(m)
    return result

def insert(m,job,paths):
    from sw_connect import pythoncom,VARIANT
    arr=lambda typ,values:VARIANT(pythoncom.VT_ARRAY|typ,values)
    if hasattr(m,'_FlagAsMethod'):m._FlagAsMethod('AddComponents3')
    files=[str(paths[ins['part']]) for ins in job['instances']]
    transforms=[x for ins in job['instances'] for x in matrix(ins)]
    added=m.AddComponents3(arr(pythoncom.VT_BSTR,files),arr(pythoncom.VT_R8,transforms),arr(pythoncom.VT_BSTR,['']*len(files)))
    require(len(added or [])==len(files),'Component insertion failed')
    require(m.ForceRebuild3(False),'Inserted assembly rebuild failed')

def position(m,job,paths):
    comps=list(get(m,'GetComponents',True) or [])
    require(len(comps)==len(job['instances']),'Missing assembly components')
    by={}
    for c in comps:
        key=Path(get(c,'GetPathName')).resolve()
        mat=list(get(c.Transform2,'ArrayData'))
        by.setdefault(key,[]).append((mat,c))
    out=[]
    for row in job['instances']:
        t=matrix(row); options=by.get(paths[row['part']],[])
        require(options,'Unresolved reference '+row['part'])
        e,j=min((max(abs(q-v) for q,v in zip(t,mat)),i) for i,(mat,c) in enumerate(options))
        mat,c=options.pop(j)
        require(e<1.e-6,f"Wrong pose {row['name']} (max matrix error {e})")
        out.append((row,mat,c))
    return out

def fix(m,links):
    from sw_connect import create_empty_dispatch_variant
    m.ClearSelection2(True)
    cc=[c for _,_,c in links if not get(c,'IsFixed')]
    if cc:
        for i,c in enumerate(cc):require(c.Select4(i>0,create_empty_dispatch_variant(),False),'Select fixed')
        get(m,'FixComponent')
        m.ClearSelection2(True)
        require(m.ForceRebuild3(False),'Fixed assembly rebuild failed')
    require(all(get(c,'IsFixed') for _,_,c in links),'Some parts remain floating')

def orient(sw,m,yaw,pitch,roll=0):
    from sw_assembly import create_math_transform
    a,b,k=map(math.radians,[yaw,pitch,roll])
    ca,sa,cb,sb,ck,sk=math.cos(a),math.sin(a),math.cos(b),math.sin(b),math.cos(k),math.sin(k)
    rows=[[ca,-sa*sb,sa*cb],[0.,cb,sb],[-sa,-ca*sb,ca*cb]]
    v=[n for x,y,z in rows for n in (ck*x-sk*y,sk*x+ck*y,z)]+[0.,0.,0.,1.,0.,0.,0.]
    m.ActiveView.Orientation3=create_math_transform(sw,v)
    get(m,'ViewZoomtofit2')
    m.ActiveView.Scale2 *= 1.19
    get(m,'GraphicsRedraw2')

def screenshot(m,path):
    bmp=path.with_suffix('.bmp')
    require(not bmp.exists() and m.SaveBMP(str(bmp),3200,1800),'Preview failed')
    with Image.open(bmp) as im:
        require(im.size==(3200,1800),'Bad preview size')
        im.save(path)
    bmp.unlink()

def build(ss,job,out,log,rep):
    from sw_assembly import get_component_model
    from sw_review import run_review
    require(ss.connection_info.get('started_by_cad_studio') and not get(ss.sw,'GetDocuments'),'Use a new session')
    by={p['name']:p for p in job['parts']}
    paths={n:out/(n+'.SLDPRT') for n in by}
    for n,p in by.items():
        path=paths[n]
        if path.is_file():
            require(n in rep['parts'] and digest(path)==rep['parts'][n]['sha256'],'Cannot resume '+n)
            continue
        waitmem()
        rep['parts'][n]=make(ss,p,path)
        put(log,rep)
    asm=out/'OpenHand_Reconstruction.SLDASM'
    waitmem()
    if not asm.exists():
        print('Placing',len(job['instances']),'instances',flush=True)
        m=ss.new_assembly()
        check_identity(ss.sw,m)
        insert(m,job,paths)
        fix(m,position(m,job,paths))
        if get(m,'GetLightSourceCount'):
            m.SetAmbientLightProperties(m.GetLightSourceName(0),.99,.86,.45,16777215,True,False)
        orient(ss.sw,m,10,30,25)
        check_identity(ss.sw,m)
        require(ss.save(m,str(asm)) and asm.stat().st_size>10000,'Assembly save failed')
        rep['asm_sha256']=digest(asm)
        put(log,rep)
        ss.close(m)
        del m
    print('Reopening',asm,flush=True)
    require(rep.get('asm_sha256')==digest(asm),'Assembly changed')
    m=ss.open(str(asm),read_only=True,silent=True)
    check_identity(ss.sw,m)
    require(m.ForceRebuild3(False),'Reopen rebuild failed')
    components=position(m,job,paths)
    rep['reopen']={}
    live=[]
    for row,mat,c in components:
        n=row['part']
        require(get(c,'IsFixed'),'Reopened component not fixed')
        if n not in rep['reopen']:
            rep['reopen'][n]=verify(get_component_model(c),by[n])
        live.append(dict(name=row['name'],part=n,native_name=get(c,'Name2'),fixed=True,transform=mat))
    rep['instances']=live
    rep['component_count']=len(live)
    rep['rebuild']='pass'
    put(log,rep)
    print('Assembly verified',len(live),flush=True)
    step=asm.with_suffix('.STEP')
    if not step.exists():
        require(ss.export(m,str(step)) and step.stat().st_size>10000,'STEP export failed')
    with step.open('rb') as f:require(b'ISO-10303-21' in f.read(128),'No STEP header')
    rep['step_sha256']=digest(step)
    views={'oblique':(10,30,25),'front':(0,0,0),'back':(160,20,0),'fingers':(-52,20,8)}
    for name,r in views.items():
        waitmem()
        orient(ss.sw,m,*r)
        screenshot(m,out/(name+'.png'))
    review,rfile=run_review(m,log.parent/'review',basename='OpenHand',expected_outputs=[str(asm),str(step)])
    rep['preview_review']=review['evaluation']
    rep['interference']=review.get('interference')
    print('Preview',rep['preview_review'],flush=True)
    ss.close(m)
    for n,path in paths.items():require(rep['parts'][n]['sha256']==digest(path),'Changed file '+n)
    require(rep['asm_sha256']==digest(asm),'Changed assembly')
    print('Finished',flush=True)
    put(log,rep)
    put(out/'native_check.json',rep)
    with (out/'BOM.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['Part','Count','Thickness_mm','Color','Volume_mm3'])
        for n,p in by.items():
            writer.writerow([n,sum(v['part']==n for v in live),p['depth'],p['color'],rep['reopen'][n]['volume_mm3']])

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source',type=Path)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--check',action='store_true')
    ap.add_argument('--state',type=Path)
    args=ap.parse_args()
    source=args.source.resolve();out=args.out.resolve()
    job=read_json(source)
    validate(job)
    if args.check:return
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    from sw_preflight import run_preflight
    from sw_session import SolidWorksSession
    from sw_process import solidworks_processes
    run_preflight(allow_install=False)
    state=args.state.resolve() if args.state else out.parent/('.'+out.name+'_progress')
    out.mkdir(parents=True,exist_ok=True);state.mkdir(parents=True,exist_ok=True)
    log=state/'checkpoint.json'
    if log.is_file():
        rep=read_json(log)
        require(rep['source_sha256']==digest(source),'Use a fresh folder for a new model')
    else:
        require(not list(out.iterdir()),'Output directory not empty')
        rep=dict(scope='Static rigid assembly. Visible exterior reconstructed at nominal scale. No exact reverse engineering of occluded geometry or moving mates.',source_sha256=digest(source),parts={},rebuild='pending')
        put(log,rep)
    waitmem(True)
    with exclusive():
        require(solidworks_processes()=={},'Use a new SOLIDWORKS session')
        with SolidWorksSession(version=2025,wait_seconds=90,max_documents=len(job['parts'])+12) as ss:
            build(ss,job,out,log,rep)

if __name__=='__main__':main()
