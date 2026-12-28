"""Create and verify a second fixed pose from existing OpenHand native parts."""
from rebuild_hand import *
from sw_preflight import run_preflight
from sw_session import SolidWorksSession
from sw_process import solidworks_processes
from sw_assembly import get_component_model
from sw_review import run_review
import shutil
def make_open(ss, out, stage, job, report, paths, asm):
    require(ss.connection_info.get('started_by_cad_studio') and not get(ss.sw,'GetDocuments'),'Require an empty new SOLIDWORKS session')
    by={p['name']:p for p in job['parts']}
    waitmem()
    m=ss.new_assembly()
    check_identity(ss.sw,m)
    insert(m,job,paths)
    fix(m,position(m,job,paths))
    if get(m,'GetLightSourceCount'):
        m.SetAmbientLightProperties(m.GetLightSourceName(0),.99,.86,.45,16777215,True,False)
    orient(ss.sw,m,10,30,25)
    check_identity(ss.sw,m)
    require(not asm.exists(),'Output name in use')
    require(ss.save(m,str(asm)) and asm.stat().st_size>10000,'Assembly save failed')
    report['asm_sha256']=digest(asm)
    put(stage/'pending.json',report)
    ss.close(m)
    del m
    m=ss.open(str(asm),read_only=True,silent=True)
    check_identity(ss.sw,m)
    require(m.ForceRebuild3(False),'Reopen rebuild failed')
    components=position(m,job,paths)
    result={}
    live=[]
    for row,mat,c in components:
        n=row['part']
        require(get(c,'IsFixed'),'Reopened component not fixed')
        if n not in result:
            result[n]=verify(get_component_model(c),by[n])
        live.append(dict(name=row['name'],part=n,native_name=get(c,'Name2'),fixed=True,transform=mat))
    require(len(live)==139 and len(result)==35,'Unexpected assembly size')
    report.update(reopen=result,instances=live,component_count=len(live),rebuild='pass')
    put(stage/'pending.json',report)
    for name,r in [('open',(10,30,25)),('open_front',(0,0,0))]:
        waitmem()
        orient(ss.sw,m,*r)
        screenshot(m,stage/(name+'.png'))
    review,rfile=run_review(m,stage/'review',basename='OpenHand_Open',expected_outputs=[str(asm)])
    report['preview_review']=review['evaluation']
    report['interference']=review['interference']
    print('Checks',report['preview_review'],report['interference'],flush=True)
    ss.close(m)
    require(report['asm_sha256']==digest(asm),'Changed assembly')
    put(stage/'pending.json',report)

def run():
    cli=argparse.ArgumentParser()
    cli.add_argument('source',type=Path)
    cli.add_argument('out',type=Path)
    cli.add_argument('--state',type=Path,default=Path('open_validate'))
    args=cli.parse_args()
    src=args.source.resolve()
    out=args.out.resolve()
    stage=args.state.resolve()
    stage.mkdir(exist_ok=False)
    job=read_json(src)
    validate(job)
    existing={p:digest(p) for p in out.iterdir() if p.is_file()}
    first=read_json(out/'native_check.json')
    require(digest(out/'OpenHand_Reconstruction.SLDASM')==first['asm_sha256'],'Original assembly modified')
    paths={n:out/(n+'.SLDPRT') for n in first['parts']}
    require(all(digest(path)==first['parts'][n]['sha256'] for n,path in paths.items()),'Original part changed')
    require(set(paths)=={p['name'] for p in job['parts']},'Parts not matched')
    asm=out/'OpenHand_Open.SLDASM'
    require(not any((out/n).exists() for n in (asm.name,'open.png','open_check.json')),'Output name in use')
    report=dict(scope='Static open pose with 139 fixed instances, reusing the same 35 original solid parts. No moving mates.',source_sha256=digest(src))
    run_preflight(allow_install=False)
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    waitmem(True)
    with exclusive():
        require(solidworks_processes()=={},'Use a fresh SOLIDWORKS session')
        with SolidWorksSession(version=2025,wait_seconds=90,max_documents=50) as ss:
            make_open(ss,out,stage,job,report,paths,asm)
    require(all(digest(p)==x for p,x in existing.items()),'Original files changed')
    report['preserved_original_files']=True
    put(stage/'open_check.json',report)
    for n in ('open.png','open_check.json'):
        with (stage/n).open('rb') as s,(out/n).open('xb') as t:shutil.copyfileobj(s,t)
    print('Complete')
if __name__=='__main__':run()
