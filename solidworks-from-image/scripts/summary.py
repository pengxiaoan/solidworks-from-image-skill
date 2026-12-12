"""Build a local, portable human-readable review after inspecting actual CAD captures."""
from pathlib import Path
import datetime
from html import escape
import os
from urllib.parse import quote
from plan import read_json,write_json,require,digest

def label(v):
    return escape(str(v),quote=True)

def report(folder,note,trace_dir=None):
    p = folder.resolve()
    ev = read_json(p/"evidence.json")
    require(ev.get("geometry_check") in ("pass","review_required"),"此目录未完成原生验证")
    require(note.strip(),"请记录具体的目检结论和剩余问题")
    require(not (p/"review.html").exists() and not (p/"visual_review.json").exists(),"此版本已记录核对说明")
    raw,job = read_json(p/"plan.json"),read_json(p/"resolved.json")
    require(raw["name"]==job["name"],"计划与成品不对应")
    views = [("isometric","等轴测"),("front","正视"),("top","俯视"),("right","右视")]
    proof = {"observed":note,"timestamp":datetime.datetime.now().astimezone().isoformat(),
             "geometry_check":ev["geometry_check"],"sha256":{}}
    def verify(file):
        require(file.is_file(),f"缺少 {file}")
        proof["sha256"][file.name] = digest(file)
        return proof["sha256"][file.name]
    for file in ["plan.json","resolved.json","evidence.json",*[v+".png" for v,title in views]]:
        verify(p/file)
    links=[]
    for item in ev["files"]:
        file = p/Path(item["path"]).name
        require(verify(file)==item["sha256"],f"CAD 文件已变化，请重新验证 {file.name}")
        links.append(f'<a href="{quote(file.name)}" download>{label(file.name)}</a>')
    links.append('<a href="plan.json">参数文件</a><a href="evidence.json">自动检查记录</a>')
    if trace_dir:
        src = read_json(trace_dir/"plan.json")["source"]
        require(src.get("sha256") and src["sha256"]==raw["source"].get("sha256"),"识图源与建模源不一致")
        overlay = trace_dir.resolve()/"overlay.png"
        verify(overlay)
        # Embed only the overlay, so the review folder can be moved independently.
        import base64
        url = "data:image/png;base64,"+base64.b64encode(overlay.read_bytes()).decode("ascii")
        overlay_html = f'<details><summary>查看初始识图叠图</summary><img src="{url}" alt="图像识别叠图"></details>'
    else:
        overlay_html = ""
    size = " × ".join(f"{n:.5g}" for n in ev["reopened"]["size_mm"])
    source = {"given":"已给定","assumed":"暂定","drawing":"图上标注","derived":"推导","estimated":"估算"}
    rows = "".join(f'<tr><td>{label(k)}</td><td>{v:.6g}</td><td>{source[raw["params"][k]["source"]]}</td>'
                   f'<td>{label(raw["params"][k].get("note",""))}</td></tr>' for k,v in job["params"].items())
    table = ('<h2>可修改参数</h2><table><tr><th>参数</th><th>数值</th><th>来源</th><th>说明</th></tr>'+rows+'</table>') if rows else ""
    images = "".join(f'<figure><a href="{v}.png"><img src="{v}.png" alt="{title}"></a><figcaption>{title}</figcaption></figure>' for v,title in views)
    notes = "".join(f"<li>{label(s)}</li>" for s in raw["assumptions"]+raw.get("unknowns",[]))
    features = "　→　".join(label(f["name"]) for f in job["features"])
    mode = "参考模型" if raw["mode"]=="reference" else "按标注建模"
    status = "几何检查通过" if ev["geometry_check"]=="pass" else "存在待复核项，见自动检查记录"
    trial = ev.get("edit_test",{})
    changed = f'，试改至 {trial["trial_mm"]:.5g} mm 后已还原' if trial.get("status")=="pass" else ""
    css = """
body{margin:0 auto;padding:36px 5% 60px;max-width:1050px;color:#163448;font:16px/1.65 'Segoe UI','Microsoft YaHei',sans-serif}
header{padding-bottom:18px;border-bottom:2px solid #206568;color:#126766;letter-spacing:1px}
h1{font-size:34px;margin:22px 0 0}h2{font-size:20px;margin:26px 0 8px}
nav{display:flex;gap:12px;flex-wrap:wrap}nav a{padding:6px 13px;border:1px solid #a7c3c4;border-radius:5px;color:#175d61;text-decoration:none}
nav a:first-child{color:white;background:#126766}
section{display:grid;grid-template-columns:1fr 1fr;margin:24px 0 10px;gap:12px}
figure{margin:0}img{width:100%;display:block}figcaption{font-size:14px;color:#536875}
summary{color:#126766;cursor:pointer}details img{max-width:760px;margin:12px auto}
table{border-collapse:collapse;width:100%;text-align:left;font-variant-numeric:tabular-nums}
td,th{padding:6px 10px;border-bottom:1px solid #d6dfe4}th{background:#eef5f4}
ul{padding-left:22px}p{margin:6px 0 16px}small{color:#576b78}
@media(max-width:600px){section{grid-template-columns:1fr}td,th{padding:4px}body{font-size:14px}}
"""
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{label(job['name'])} · 模型核对</title><style>{css}</style>
<header>SOLIDWORKS　 /　 单图建模　 /　 {mode}</header>
<h1>{label(job["name"])}</h1>
<p>{size} mm　·　{ev["reopened"]["volume_mm3"]:,.2f} mm³　·　{status}{changed}</p>
<nav>{''.join(links)}</nav>
<section>{images}</section>{overlay_html}
<h2>目视核对</h2><p>{label(note)}</p>
<h2>原生特征</h2><p>{features}</p>{table}
{('<h2>建模假设与待确认项</h2><ul>'+notes+'</ul>') if notes else ''}
<small>几何检查比较计划值与重开模型。实物尺寸、配合和制造条件需另行确认。</small>
</html>"""
    with (p/"review.html").open("x",encoding="utf8") as f:
        f.write(html)
    write_json(p/"visual_review.json",proof)
    print(p/"review.html")
