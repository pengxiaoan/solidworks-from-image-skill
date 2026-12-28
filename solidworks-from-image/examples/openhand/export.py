"""Build and round-trip a colored STEP assembly from local part outlines.

Python 3.12, cadquery-ocp-novtk==7.9.3.1.1.  Coordinates in mm. Profile
coordinates live in XY, Z starts at zero. A positive extrude distance adds
depth in +Z. Each instance uses R @ p + t, not the transposed convention.
"""
import argparse, collections, hashlib, json, math, tempfile
from pathlib import Path
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge as Edge, BRepBuilderAPI_MakePolygon as Poly, BRepBuilderAPI_MakeWire as Wire, BRepBuilderAPI_MakeFace as Face
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism as Extrude
from OCP.BRepCheck import BRepCheck_Analyzer as Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepBndLib import BRepBndLib
from OCP.Bnd import Bnd_Box
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_SOLID
from OCP.gp import gp_Ax2,gp_Dir,gp_Pnt,gp_Pln,gp_Circ,gp_Trsf,gp_Vec
from OCP.TopLoc import TopLoc_Location as Loc
from OCP.TDocStd import TDocStd_Document as Doc
from OCP.TDataStd import TDataStd_Name as Name
from OCP.TDF import TDF_Label as Label,TDF_LabelSequence as Labels
from OCP.TCollection import TCollection_ExtendedString as ES
from OCP.XCAFDoc import XCAFDoc_DocumentTool as XDT,XCAFDoc_ShapeTool as XST,XCAFDoc_ColorTool as XCT,XCAFDoc_ColorGen as Gen,XCAFDoc_ColorSurf as Surf
from OCP.Quantity import Quantity_Color as Color, Quantity_TOC_sRGB as SRGB
from OCP.STEPCAFControl import STEPCAFControl_Writer as Writer,STEPCAFControl_Reader as Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static

def check(ok,text):
    if not ok:raise ValueError(text)

def swatch(hexcol):
    values=bytes.fromhex(hexcol.lstrip('#'))
    return Color(*(x/255.0 for x in values),SRGB)

def setname(label,name):
    Name.Set_s(label,ES(name,True))

def getname(label):
    attr=Name()
    if not label.FindAttribute(Name.GetID_s(),attr):return ''
    return attr.Get().ToExtString()

def getcolor(label):
    color=Color()
    for kind in [Surf,Gen]:
        if XCT.GetColor_s(label,kind,color):
            return '#'+''.join(f'{round(x*255):02x}' for x in color.Values(SRGB))

def bounds(shape):
    box=Bnd_Box()
    BRepBndLib.AddOptimal_s(shape,box,False,False)
    return box.Get()

def measure(shape):
    props=GProp_GProps()
    BRepGProp.VolumeProperties_s(shape,props,True)
    return props.Mass()

def ring(x,y,r):
    check(r>0,'Radius must be positive')
    circ=gp_Circ(gp_Ax2(gp_Pnt(x,y,0),gp_Dir(0,0,1)),r)
    return Wire(Edge(circ).Edge()).Wire()

def model(part):
    profile=part['profile'];z=part['depth']
    check(z>0,'Extrusion depth must be positive')
    if isinstance(profile,dict):
        outer=ring(0,0,profile['r'])
        area=math.pi*profile['r']**2
    else:
        area=.5*sum(x*y1-x1*y for (x,y),(x1,y1) in zip(profile,profile[1:]+[profile[0]]))
        poly=Poly()
        for x,y in (profile if area>0 else reversed(profile)):poly.Add(gp_Pnt(x,y,0))
        poly.Close();outer=poly.Wire()
        area=abs(area)
    face=Face(gp_Pln(gp_Pnt(0,0,0),gp_Dir(0,0,1)),outer,True)
    for x,y,r in part.get('holes',[]):
        inner=ring(x,y,r)
        inner.Reverse()
        face.Add(inner)
        area-=math.pi*r*r
    shape=Extrude(face.Face(),gp_Vec(0,0,z),False,True).Shape()
    check(shape.ShapeType()==TopAbs_SOLID,'Solid expected')
    check(Analyzer(shape).IsValid(),'Invalid extrude. Check inner wires for overlap or touching.')
    volume=measure(shape)
    check(volume>0 and math.isclose(volume,area*z,rel_tol=1e-7,abs_tol=1e-7),f'Volume inconsistent: {volume} {area*z}')
    return shape,volume

def placement(instance):
    rows=instance['rot'];pos=instance['pos']
    mat=gp_Trsf()
    mat.SetValues(*(x for row,t in zip(rows,pos) for x in (*row,t)))
    check(not mat.IsNegative() and abs(mat.ScaleFactor()-1)<1e-6,'Transforms must be proper rotations')
    for i in range(3):
        for j in range(3):
            check(abs(mat.Value(i+1,j+1)-rows[i][j])<1e-6,'Rotation matrix failed validation')
    return Loc(mat)

def save(data,path):
    doc=Doc(ES('BinXCAF'))
    st=XDT.ShapeTool_s(doc.Main());ct=XDT.ColorTool_s(doc.Main())
    asm=st.NewShape();setname(asm,'OpenHand_Assembly')
    labels={};stats={}
    used=set(i['part'] for i in data['instances'])
    for part in data['parts']:
        name=part['name']
        if name not in used:continue
        check(name not in labels,'Duplicate part name '+name)
        try:shape,v=model(part)
        except Exception as e:raise ValueError('Part '+name+': '+str(e)) from e
        tag=st.AddShape(shape,False)
        setname(tag,name)
        col=part['color'].lower()
        ct.SetColor(tag,swatch(col),Gen)
        labels[name]=tag
        stats[name]={'name':name,'volume_mm3':v,'color':col,'holes':len(part.get('holes',[]))}
    for instance in data['instances']:
        tag=st.AddComponent(asm,labels[instance['part']],placement(instance))
        setname(tag,instance['name'])
    st.UpdateAssemblies()
    writer=Writer()
    Interface_Static.SetCVal_s('write.step.schema','AP214IS')
    Interface_Static.SetCVal_s('write.step.unit','MM')
    writer.SetColorMode(True);writer.SetNameMode(True)
    check(writer.Transfer(doc),'STEP transfer failed')
    check(writer.Write(str(path))==IFSelect_RetDone,'STEP write failed')
    return stats

def readback(path,stats,instances):
    doc=Doc(ES('BinXCAF'))
    st=XDT.ShapeTool_s(doc.Main());ct=XDT.ColorTool_s(doc.Main())
    reader=Reader();reader.SetColorMode(True);reader.SetNameMode(True)
    check(reader.ReadFile(str(path))==IFSelect_RetDone,'Readback failed')
    check(reader.Transfer(doc),'Readback import failed')
    roots=Labels()
    st.GetFreeShapes(roots)
    check(roots.Length()==1,'One assembly root expected')
    asm=roots.First()
    check(XST.IsAssembly_s(asm),'Assembly not recognized')
    refs=Labels();XST.GetComponents_s(asm,refs,False)
    check(refs.Length()==len(instances),'Component count mismatch')
    matched=set();unique=set();name_hits=0;max_pos_error=0;max_rot_error=0
    for i in range(1,refs.Length()+1):
        ref=refs.Value(i);label=Label()
        check(XST.GetReferredShape_s(ref,label),'Missing source part')
        name=getname(label);iname=getname(ref)
        check(name in stats,'Unrecognized part: '+repr(name))
        target=stats[name]
        if name not in unique:
            shape=XST.GetShape_s(label)
            check(shape.ShapeType()==TopAbs_SOLID and Analyzer(shape).IsValid(),'Invalid solid '+name)
            v=measure(shape)
            check(math.isclose(v,target['volume_mm3'],rel_tol=1e-6,abs_tol=1e-6),'Volume error in '+name)
            color=getcolor(label)
            check(color==target['color'],f'Invalid color {name}: {color} vs {target["color"]}')
            target.update(read_volume_mm3=v,read_color=color)
            unique.add(name)
        tr=XST.GetLocation_s(ref).Transformation()
        def errors(j):
            inst=instances[j]
            dt=max(abs(tr.Value(k+1,4)-inst['pos'][k]) for k in range(3))
            dr=max(abs(tr.Value(k+1,l+1)-inst['rot'][k][l]) for k in range(3) for l in range(3))
            return dt,dr
        pool=[j for j,x in enumerate(instances) if x['part']==name and j not in matched]
        j=min(pool,key=lambda k:sum(errors(k)))
        dt,dr=errors(j)
        check(dt<1e-5 and dr<1e-6,f'Pose error in {name} {dt} {dr}')
        max_pos_error=max(max_pos_error,dt);max_rot_error=max(max_rot_error,dr)
        if iname==instances[j]['name']:name_hits+=1
        matched.add(j)
    check(len(unique)==len(stats),'Not all definitions survived STEP export')
    whole=XST.GetShape_s(asm)
    it=TopExp_Explorer(whole,TopAbs_SOLID);n=0
    while it.More():n+=1;it.Next()
    check(n==len(instances),'Solid count mismatch')
    box=bounds(whole)
    return dict(status='passed',name=getname(asm),unique_parts=len(unique),instances=n,
                valid_solid_occurrences=n,part_name_matches=len(unique),instance_name_matches=name_hits,
                color_matches=len(unique),max_translation_error_mm=max_pos_error,max_rotation_element_error=max_rot_error,
                bounding_box_mm=box,envelope_mm=[round(box[k+3]-box[k],5) for k in range(3)],
                component_volume_sum_mm3=sum(stats[item['part']]['volume_mm3'] for item in instances),
                scope='STEP readback, solid validity, names, appearances, volumes and placements. No claim of collision-free travel or true physical dimensions.',
                definitions=list(stats.values()))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assembly',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--report',type=Path,default=Path('report.json'))
    args=parser.parse_args()
    data=json.loads(args.assembly.read_text('utf-8-sig'))
    check(not args.output.exists() and not args.report.exists() and args.output.resolve()!=args.report.resolve(),
          'Choose separate, new STEP and report file names')
    with tempfile.TemporaryDirectory(prefix='openhand-') as workspace:
        tmp=Path(workspace)/'transfer.step'
        stats=save(data,tmp)
        report=readback(tmp,stats,data['instances'])
        report.update(step_sha256=hashlib.sha256(tmp.read_bytes()).hexdigest(),assembly_json_sha256=hashlib.sha256(args.assembly.read_bytes()).hexdigest())
        with args.output.open('xb') as f:f.write(tmp.read_bytes())
        with args.report.open('x',encoding='utf8') as f:json.dump(report,f,indent=2,ensure_ascii=False)
        print(json.dumps({k:v for k,v in report.items() if k!='definitions'},indent=2,ensure_ascii=False))

if __name__=='__main__':main()
