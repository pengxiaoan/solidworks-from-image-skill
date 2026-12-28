"""Exact pairwise volumetric interference screening for the supplied single pose."""
import argparse, json, math, time
from pathlib import Path
from export import model, placement, bounds, measure,check
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common as Common

def test(inp,minimum=5):
    shapes={}
    for p in inp['parts']:
        try:shapes[p['name']]=model(p)[0]
        except Exception as e:raise ValueError(f"Invalid solid {p['name']} ({e})") from e
    current=[];hits=[];tests=0
    for j,item in enumerate(inp['instances']):
        s=shapes[item['part']].Moved(placement(item))
        bb=bounds(s)
        for i,(other,box) in enumerate(current):
            span=[min(bb[k+3],box[k+3])-max(bb[k],box[k]) for k in range(3)]
            if min(span)<1e-7 or span[0]*span[1]*span[2]<=minimum:continue
            tests+=1
            cut=Common(s,other)
            check(cut.IsDone(),f'Common failed for pair {i}, {j}')
            volume=measure(cut.Shape())
            if volume>minimum:
                hits.append(dict(a=inp['instances'][i]['name'],b=item['name'],mm3=round(volume,6),i=i,j=j))
        current.append((s,bb))
    hits.sort(key=lambda x:x['mm3'],reverse=True)
    return dict(scope='Static rigid components only. Broad-phase AABBs then BRep Common volumes above threshold.',min_mm3=minimum,instances=len(current),pairs_tested=tests,count=len(hits),hits=hits)

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('assembly',type=Path)
    cli.add_argument('--min',type=float,default=5)
    cli.add_argument('--out',type=Path)
    args=cli.parse_args()
    check(math.isfinite(args.min) and args.min>=0, 'Expected a finite, nonnegative threshold')
    start=time.monotonic()
    result=test(json.loads(args.assembly.read_text('utf-8-sig')),args.min)
    if args.out:
        with args.out.open('x',encoding='utf8') as f:json.dump(result,f,indent=2,ensure_ascii=False)
    for hit in result['hits']:
        print(f"{hit['mm3']:10.4f} mm3    {hit['i']:3d}:{hit['a']}    {hit['j']:3d}:{hit['b']}")
    print(f"{result['instances']} instances, {result['pairs_tested']} full boolean tests, {result['count']} overlaps > {args.min:g} mm3, {time.monotonic()-start:.2f} s")
