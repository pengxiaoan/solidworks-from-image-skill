"""Generate an offline six-bar video and kinematic review in one HTML file."""
import argparse
import base64
import hashlib
import html
import json
import math
from pathlib import Path

POINTS = "ABCDEFGT"
MIME = {".mp4": "video/mp4", ".webm": "video/webm"}
MAX_VIDEO_BYTES = 96 * 1024 * 1024


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("坐标和帧率必须是有限数字")
    return value


def _load(path, video):
    source = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(source, dict):
        raise ValueError("输入应为 linkage.json 对象")
    if "video_sha256" in source:
        with video.open("rb") as stream:
            if source["video_sha256"] != hashlib.file_digest(stream, "sha256").hexdigest():
                raise ValueError("输入视频与生成轨迹时使用的视频不同，请使用原文件")
    if "tracks" in source:
        source.update(measured=source["tracks"], predicted=source["reconstruction"],
                      train_count=source["train_frames"])
    fps = _number(source["fps"])
    w, h = source["width"], source["height"]
    n = len(source["measured"])
    train = source["train_count"]
    if not 0 < fps <= 1000 or not all(type(v) is int and v > 0 for v in (w, h)):
        raise ValueError("请提供原视频宽度、高度和有效帧率")
    if type(train) is not int or not 0 < train < n or len(source["predicted"]) != n:
        raise ValueError("实测和反推的总帧数应相等，拟合和留出段应分别至少有一帧")

    def series(key):
        result = []
        for frame in source[key]:
            points = {}
            for label in POINTS:
                x, y = frame[label]
                points[label] = [_number(x), _number(y)]
            result.append(points)
        return result

    return dict(width=w, height=h, fps=fps, train_count=train,
                measured=series("measured"), predicted=series("predicted"),
                simulated=source.get("source") == "simulation")


def generate(input_path, video, out):
    """Read pixel tracks, never embedded executable content, and create a fresh HTML."""
    video, out = Path(video), Path(out)
    mime = MIME.get(video.suffix.lower())
    if not mime or not 0 < video.stat().st_size <= MAX_VIDEO_BYTES:
        raise ValueError("请使用非空且不超过 96 MiB 的 MP4 或 WebM 文件")
    data = _load(Path(input_path), video)
    if out.suffix.lower() != ".html":
        raise ValueError("输出路径应以 .html 结尾")
    media_slot = "@@MEDIA@@"
    before, after = PAGE.split(media_slot)
    before = before.replace("@@MIME@@", mime).replace("@@VIDEO@@", html.escape(video.name))
    after = after.replace("@@DATA@@", json.dumps(data, separators=(",", ":"), allow_nan=False))
    out.parent.mkdir(parents=True, exist_ok=True)
    with video.open("rb") as src, out.open("x", encoding="utf-8", newline="\n") as dest:
        dest.write(before)
        while chunk := src.read(3 * 1024 * 1024):
            dest.write(base64.b64encode(chunk).decode("ascii"))
        dest.write(after)
    return out


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; media-src data:; object-src 'none'">
<title>六连杆运动复核</title>
<style>
:root{--ink:#102a40;--muted:#536b7d;--line:#dce4ea;--teal:#007c8c;--sun:#bd5109;--num:'Bahnschrift','Segoe UI',Arial,sans-serif;font-size:clamp(13px,min(1.1111vw,1.9753vh),24px)}
*{box-sizing:border-box}
body,h1,h2,p{margin:0}
body{font-family:'Microsoft YaHei','PingFang SC',system-ui,sans-serif;color:var(--ink);background:#edf2f5;font-variant-numeric:tabular-nums}
button,select,input{color:inherit;font:inherit;cursor:pointer;accent-color:var(--teal);-webkit-tap-highlight-color:transparent}
button,select{background:none;border:0;border-radius:.45rem;display:inline-flex;align-items:center;justify-content:center;gap:.46rem;padding:.5rem .68rem;white-space:nowrap;font-weight:600;line-height:1.36}
button:hover,select:hover{background:#edf4f7}
button:focus-visible,input:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:3px solid #189fca;outline-offset:2px}
button:disabled{opacity:.45;cursor:default}
.ico{display:inline-block;width:1.25rem;height:1.25rem;flex:none;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
.wrap{width:min(86.7rem,96.6vw);margin:auto}
.row{display:flex;align-items:center}
.space{justify-content:space-between}
header{background:#10283c;color:white}
header .wrap{height:3.95rem;gap:1.1rem}
h1{font-size:1.48rem;letter-spacing:.04em;white-space:nowrap;font-weight:720}
.logo{width:2.45rem;height:2.45rem}
.source{border-left:1px solid #426075;padding-left:1rem;color:#d3e3ec;font-size:.92rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#meta{margin-left:auto;white-space:nowrap;font:1rem var(--num);color:#c5d6de}
#save{color:#f2fbff;border:1px solid #567084;font-size:.92rem;padding:.48rem .76rem}
#save:hover{background:#25475e}
main{display:grid;grid-template-columns:minmax(0,2.30fr) minmax(0,1fr);gap:1.1rem;padding-top:1.1rem}
.box{min-width:0;background:#fff;border-radius:.82rem;box-shadow:0 2px 4px #10364a07,0 0 0 1px #122e4210;overflow:hidden}
.toolbar{padding:0 .95rem;height:3.45rem;gap:.9rem;flex-wrap:wrap}
.segment{background:#eaf0f4;display:inline-flex;padding:.18rem;border-radius:.5rem;gap:.12rem}
.segment button{font-size:.95rem;min-width:5rem;padding:.34rem .86rem;color:#52677a}
.segment [aria-pressed=true]{background:#123247;color:white;box-shadow:0 1px 3px #07182720}
.opts{gap:.75rem;white-space:nowrap}
.opts label{cursor:pointer;display:inline-flex;align-items:center;gap:.4rem;font-size:.94rem;font-weight:550}
.opts input{margin:0;width:1.04rem;height:1.04rem}
#expand{padding:.3rem .16rem .3rem .5rem}
.stage{position:relative;background:#122939;overflow:hidden;isolation:isolate}
.stage video,.stage svg{position:absolute;inset:0;width:100%;height:100%;display:block}
.stage video{object-fit:fill}
.stage[data-mode=links] video,.stage[data-mode=video] svg{visibility:hidden}
.stage[data-mode=links]{background-color:#0d2537;background-image:linear-gradient(#41718c30 1px,transparent 1px),linear-gradient(90deg,#41718c30 1px,transparent 1px);background-size:3.5% 6.22%}
.stage svg{text-rendering:geometricPrecision;pointer-events:none}
#key{display:flex;position:absolute;bottom:1rem;left:1.1rem;padding:.42rem .66rem;gap:.93rem;
     font-size:.88rem;color:#f4f8fc;background:#102b3de0;border-radius:.42rem;pointer-events:none}
#key span{display:flex;align-items:center;gap:.42rem}
#key span:before{content:'';width:1.45rem;border-bottom:.22rem solid #ffac3d}
#key span:last-child:before{border-bottom:.22rem dashed #53e3e8}
.stage[data-mode=video] #key,#key[hidden]{display:none}
#warning{position:absolute;top:.45rem;left:.45rem;right:.45rem;color:#7e3208;background:#fff2d9eb;font-size:.9rem;border-radius:.34rem;text-align:center;padding:.45rem .6rem}
#footage:fullscreen{border-radius:0;display:flex;flex-direction:column;align-items:center;justify-content:center;background:#0d2434}
#footage:fullscreen>*{width:min(100%,calc((100vh - 10rem)*var(--ratio)))}
#footage:fullscreen .toolbar,#footage:fullscreen .transport{background:white}
.transport{padding:.66rem 1.25rem .76rem}
.axis{height:1.08rem;position:relative;display:flex;align-items:center}
.track{width:100%;height:.42rem;border-radius:1rem;background:linear-gradient(to right,#28a6b0 0 var(--split),white var(--split) calc(var(--split) + 3px),#ef9140 calc(var(--split) + 3px) 100%)}
#time{position:absolute;width:calc(100% + 1rem);left:-.5rem;margin:0;height:1.9rem;appearance:none;background:none;touch-action:pan-y}
#time::-webkit-slider-thumb{appearance:none;background:#143448;width:1.03rem;height:1.03rem;border:2px solid white;border-radius:50%;box-shadow:0 0 0 1px #21435970}
#time::-moz-range-thumb{background:#143448;width:.8rem;height:.8rem;border:2px solid white;border-radius:50%}
.controls{padding-top:.55rem;gap:.48rem;font-size:.92rem}
#play{border-radius:100%;background:#0f2b40;color:white;width:2.5rem;height:2.5rem}
#play:hover{background:var(--teal)}
.step{padding:.4rem}
#readout{font:1.06rem var(--num);white-space:nowrap}
#rate{font:1rem var(--num);padding:.34rem .1rem .34rem .4rem}
#frame{margin-left:auto;gap:.42rem;display:flex;align-items:center}
#frame button{font-size:.9rem;color:var(--teal);padding:.36rem .47rem}
#frame button:last-child{color:var(--sun)}
#frame button::before{display:block;content:'';width:.6rem;height:.6rem;border-radius:50%;background:#20a7b4}
#frame button:last-child::before{background:#ee8d36}
#frame [aria-current=true]:first-child{background:#e2f5f5}
#frame [aria-current=true]:last-child{background:#fff0df}
aside{display:flex;flex-direction:column}
.summary,.detail{padding:1.14rem 1.26rem}
h2{font-size:1.15rem;line-height:1.5;letter-spacing:.01em}
.subtitle{color:var(--muted);font-size:.84rem;font-weight:500}
#peak{cursor:pointer}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:.4rem;margin:1.13rem 0 .4rem}
.stat{text-align:left;padding:0;display:block}
.stat span{font-size:.89rem;color:var(--muted);display:flex;align-items:center;gap:.33rem;line-height:1.4}
.stat .ico{width:1rem;height:1rem;stroke:var(--teal)}
.stat strong{display:inline-block;font-family:var(--num);font-size:2.15rem;line-height:1.25;margin-top:.18rem;font-weight:600;letter-spacing:-.025em}
.stat:first-child strong{color:var(--teal)}
.stat small{font:1rem var(--num);color:var(--muted);margin-left:.35rem}
#graph{width:100%;height:auto;display:block;overflow:visible;cursor:crosshair;touch-action:pan-y;user-select:none}
#graph text{font:13px var(--num);fill:#547084}
#legend{padding:.3rem 0 0;font-size:.87rem}
#legend span{display:flex;align-items:center;gap:.42rem}
#legend span:before{content:'';width:1.1rem;height:.22rem;border-radius:.1rem;background:#15a1af}
#legend span:last-child:before{background:#ef862b}
.detail{border-top:1px solid var(--line);display:flex;flex-direction:column;flex:1;gap:.69rem;padding-bottom:.84rem}
#marker{font-family:var(--num);color:var(--teal);font-size:1rem}
table{border-collapse:collapse;width:100%;text-align:right;flex:1}
th{font-size:.825rem;color:var(--muted);font-weight:500;white-space:nowrap}
th,td{padding:.31rem .14rem}
td{border-top:1px solid #e7edf1;font: .92rem var(--num);white-space:nowrap}
th:first-child,td:first-child{text-align:left;padding-left:.38rem}
th:last-child,td:last-child{padding-right:.38rem}
td:first-child{font-weight:bold}
tr.tip{color:#006b76;background:#e6f6f6}
tr.tip td{font-weight:600}
tbody tr:hover{background:#fff0df}
footer{min-height:2.34rem;color:#506779;gap:.48rem;font-size:.89rem;padding:.48rem 0}
footer .ico{width:1.1rem;height:1.1rem}
#shortcuts{margin-left:auto}
@media(max-width:1149px){
:root{font-size:clamp(14px,1.75vw,17px)}
.wrap{width:min(60rem,96%)}
main{grid-template-columns:1fr}
aside{display:grid;grid-template-columns:1fr 1fr}
.detail{border-top:0;border-left:1px solid var(--line)}
.source,#shortcuts{display:none}
#graph{max-height:8rem}
}
@media(max-width:750px){
header .wrap{gap:.5rem;height:3.65rem}
h1{font-size:1.29rem}
#meta{display:none}
#save{margin-left:auto;padding:.36rem .55rem}
.logo{width:2rem;height:2rem}
.wrap{width:95%}
main{gap:.75rem;padding-top:.75rem}
aside{display:flex}
.detail{border-left:0;border-top:1px solid var(--line)}
.toolbar{padding:.5rem .58rem;gap:.38rem;height:auto}
.segment button{min-width:0;padding:.32rem .45rem}
.opts{gap:.5rem}
.opts label{font-size:.86rem;gap:.22rem}
.opts input{width:.94rem;height:.94rem}
#expand{display:none}
.transport{padding:.54rem 1rem .36rem}
.controls{flex-wrap:wrap;gap:.42rem}
#frame{width:100%;justify-content:space-between}
#rate{margin-left:auto}
#readout{font-size:1rem}
.summary,.detail{padding:.95rem 1rem}
#graph{max-height:none}
#key{font-size:.72rem;bottom:.53rem;left:.55rem;padding:.28rem .42rem;gap:.52rem}
#warning{font-size:.76rem}
footer{align-items:flex-start!important;font-size:.87rem}
footer .ico{margin-top:.1rem}
td{padding-block:.56rem}
}
</style>
</head>
<body>
<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true">
<defs>
<symbol id="download" viewBox="0 0 24 24"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></symbol>
<symbol id="prev" viewBox="0 0 24 24"><path d="M5 5v14m14-14L9 12l10 7Z"/></symbol>
<symbol id="next" viewBox="0 0 24 24"><path d="M19 5v14M5 5l10 7-10 7Z"/></symbol>
<symbol id="go" viewBox="0 0 24 24"><path fill="currentColor" d="M7 4l12 8-12 8Z"/></symbol>
<symbol id="pause" viewBox="0 0 24 24"><path stroke-width="4" d="M8 5v14m8-14v14"/></symbol>
<symbol id="open" viewBox="0 0 24 24"><path d="M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5"/></symbol>
<symbol id="peakicon" viewBox="0 0 24 24"><path d="M5 19 18 6M8 6h10v10"/></symbol>
<symbol id="info" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.2"/></symbol>
</defs></svg>
<header><div class="wrap row">
<svg viewBox="0 0 40 40" class="logo" aria-hidden="true">
<path d="M7 31 15 9 32 15 24 31Z" stroke="#55dce0" stroke-width="4" stroke-linejoin="round" fill="none"/>
<path d="m15 9 9 22" stroke="#fdac4b" stroke-width="3"/>
<g fill="#0f2b40" stroke="#eefcff" stroke-width="3">
<circle cx="7" cy="31" r="4"/><circle cx="15" cy="9" r="4"/><circle cx="32" cy="15" r="4"/><circle cx="24" cy="31" r="4"/></g>
</svg>
<h1>六连杆运动复核</h1>
<span class="source" id="src">@@VIDEO@@</span>
<span id="meta"></span>
<button id="save" title="导出逐帧观测坐标、反推坐标和偏差"><svg class="ico"><use href="#download"/></svg>导出 CSV</button>
</div></header>
<main class="wrap">
<section class="box" id="footage">
<div class="toolbar row space">
<div class="segment" aria-label="画面模式">
<button data-view="video" aria-pressed="false">原视频</button>
<button data-view="overlay" aria-pressed="true">叠加</button>
<button data-view="links" aria-pressed="false">杆系</button>
</div>
<div class="row opts">
<label><input type="checkbox" id="trail" checked>指尖轨迹</label>
<label><input type="checkbox" id="tags" checked>点号</label>
<button id="expand" title="全屏查看" aria-label="全屏查看"><svg class="ico"><use href="#open"/></svg></button>
</div>
</div>
<div class="stage" id="stage" data-mode="overlay">
<video id="movie" playsinline muted preload="auto" disablepictureinpicture src="data:@@MIME@@;base64,@@MEDIA@@"></video>
<svg id="layer" xmlns="http://www.w3.org/2000/svg" aria-label="反推六杆机构与指尖轨迹">
<g id="paths" stroke-linecap="round" fill="none"></g><g id="bars"></g>
</svg>
<div id="key"><span>观测轨迹</span><span>反推轨迹</span></div>
<div hidden id="warning" role="alert"></div>
</div>
<div class="transport">
<div class="axis"><div class="track"></div><input id="time" aria-label="逐帧定位" type="range" min="0" step="1" value="0"></div>
<div class="row controls">
<button id="play" title="播放" aria-label="播放"><svg class="ico"><use href="#go"/></svg></button>
<button id="back" class="step" aria-label="上一帧" title="上一帧"><svg class="ico"><use href="#prev"/></svg></button>
<button id="forward" class="step" aria-label="下一帧" title="下一帧"><svg class="ico"><use href="#next"/></svg></button>
<span id="readout"></span>
<select id="rate" aria-label="回放速度">
<option value="0.25">0.25×</option><option value="0.5">0.5×</option><option selected value="1">1×</option><option value="1.5">1.5×</option>
</select>
<div id="frame"><button id="train" title="跳至拟合段起点"></button><button id="test" title="跳至留出段起点"></button></div>
</div>
</div>
</section>
<aside class="box">
<section class="summary">
<div class="row space"><h2>指尖误差</h2><span class="subtitle" id="hold"></span></div>
<div class="stats">
<div class="stat"><span>留出段均方根</span><strong id="rms"></strong><small>px</small></div>
<button id="peak" class="stat" title="跳至留出段指尖误差最大的帧"><span>留出段最大值 <svg class="ico"><use href="#peakicon"/></svg></span><strong id="max"></strong><small>px</small></button>
</div>
<svg id="graph" viewBox="0 0 380 110" aria-label="指尖误差逐帧曲线，点击定位"></svg>
<div class="row space" id="legend"><span id="fitLabel"></span><span id="testLabel"></span></div>
</section>
<section class="detail">
<div class="row space"><h2>逐点对照 <span class="subtitle">/ px</span></h2><span id="marker"></span></div>
<table><thead><tr><th>点号</th><th>观测 (x, y)</th><th>反推 (x, y)</th><th>偏差</th></tr></thead><tbody id="points"></tbody></table>
</section>
</aside>
</main>
<footer class="wrap row">
<svg class="ico"><use href="#info"/></svg><span id="note"></span>
<span id="shortcuts">空格 播放 / 暂停　　← → 逐帧</span>
</footer>
<script>
(()=>{
'use strict';
const {width:W,height:H,fps,measured:M,predicted:P,train_count:K,simulated} = @@DATA@@;
const $ = id=>document.getElementById(id), txt=(id,s)=>$(id).textContent=s;
const N=M.length, keys=Array.from("ABCDEFGT"), V=$("movie"), G=$("graph"), S=$("stage");
const err=(i,k)=> Math.hypot(M[i][k][0]-P[i][k][0], M[i][k][1]-P[i][k][1]);
const E=M.map((_,i)=>err(i,"T")), hold=E.slice(K);
const max=arr=>arr.reduce((a,b)=>Math.max(a,b),0);
const peak=max(hold), peakIndex=E.indexOf(peak,K);
let index=0, playing=false, timer, fallback=false, activePoint="";
const cap=i=>Math.min(N-1,Math.max(0,Math.round(i)||0));
const digits=x=>x.toFixed(3);
const width=W/1920, height=H/1080, scale=Math.min(width,height);
const t=i=>(i/fps).toFixed(2)+" s";
const doc=document.documentElement;
doc.style.setProperty("--split", (100*K/N)+"%");
doc.style.setProperty("--ratio",W/H);
S.style.aspectRatio=W+"/"+H;
$("layer").setAttribute("viewBox","0 0 "+W+" "+H);
$("time").max=N-1;
txt("rms",digits(Math.sqrt(hold.reduce((s,v)=>s+v*v,0)/hold.length)));
txt("max",digits(peak));
txt("hold","留出 "+hold.length+" 帧");
txt("train","拟合段  1–"+K);
txt("test","留出段  "+(K+1)+"–"+N);
txt("fitLabel","拟合段 · "+K+" 帧");
txt("testLabel","留出段 · "+hold.length+" 帧");
txt("meta",(simulated?"仿真视频":"输入视频")+"　"+W+" × "+H+"　"+Number(fps.toFixed(3))+" fps");
txt("note",(simulated?"仿真测试。":"")+"前 "+K+" 帧拟合杆长，后 "+(N-K)+" 帧只读取 AC 主动角，复核指尖 T 的位置。");
const rows={};
for (const k of keys) {
  const row=$("points").insertRow();
  if(k==="T") row.className="tip";
  row.insertCell().textContent=k;
  rows[k]=[row.insertCell(),row.insertCell(),row.insertCell()];
  row.onmouseenter=()=>{activePoint=k;bars(index)};
  row.onmouseleave=()=>{activePoint="";bars(index)};
}
function tipPath(data,color,w,dash=""){
  return '<polyline stroke="'+color+'" stroke-width="'+(scale*w)+'" stroke-dasharray="'+dash+'" points="'+
         data.map(f=>f.T.join(",")).join(" ")+'"/>';
}
$("paths").innerHTML=tipPath(M,"#092d3bbb",14)+tipPath(M,"#ffac3d",10)+
                    tipPath(P,"#0b6074",8,(scale*11)+" "+(scale*21))+
                    tipPath(P,"#53e3e8",5,(scale*11)+" "+(scale*21));
$("paths").setAttribute("aria-label","橙色为观测轨迹，青色虚线为反推轨迹");
$("trail").parentNode.title="橙色为观测轨迹，青色虚线为反推轨迹";
// Pick a consistent label offset across the clip. Minimize collisions with pins,
// previous labels and rods, with a penalty for large jumps from one frame to the next.
function layoutTags(){
  const offsets=Array.from({length:24},(_,i)=>[Math.cos(i*Math.PI/12)*58*scale,Math.sin(i*Math.PI/12)*58*scale]);
  const placed=P.map(()=>({})), samples=offsets.length;
  const rods=["AB","BD","FG","AC","AF","CF","CD","DE","CE","EG","GT","ET"];
  for(const k of keys){
    let scores=new Float64Array(samples);
    const history=new Uint8Array(N*samples);
    for(let i=0;i<N;i++){
      const points=P[i], next=new Float64Array(samples);
      const obstacles=[...Object.values(points),...Object.values(placed[i])];
      for(let j=0;j<samples;j++){
        const x=points[k][0]+offsets[j][0], y=points[k][1]+offsets[j][1];
        let cost=Math.min(x,y,W-x,H-y)<24*scale?2000:0;
        for(const p of obstacles){
          const gap=Math.sqrt((p[0]-x)**2+(p[1]-y)**2)/scale;
          cost+=Math.max(0,49-gap)**2;
        }
        for(const r of rods){
          const a=points[r[0]],b=points[r[1]], dx=b[0]-a[0],dy=b[1]-a[1];
          const u=Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy||1)));
          const gap=Math.sqrt((x-a[0]-u*dx)**2+(y-a[1]-u*dy)**2)/scale;
          cost+=Math.max(0,39-gap)**2*.1;
        }
        let best=Infinity;
        for(let m=0;m<samples;m++){
          const d=Math.abs(j-m), value=scores[m]+Math.min(d,samples-d)**2*6;
          if(value<best){best=value;history[i*samples+j]=m}
        }
        next[j]=best+cost;
      }
      scores=next;
    }
    let j=scores.indexOf(Math.min(...scores));
    for(let i=N-1;i>=0;i--){
      placed[i][k]=[P[i][k][0]+offsets[j][0],P[i][k][1]+offsets[j][1]];
      j=history[i*samples+j];
    }
  }
  return placed;
}
const labels=layoutTags();
function bars(i){
  const pts=P[i], simple=S.dataset.mode==="links";
  let html="";
  const circle=(p,r,f,s,w)=>'<circle cx="'+p[0]+'" cy="'+p[1]+'" r="'+r*scale+'" fill="'+f+
                  '" stroke="'+s+'" stroke-width="'+w*scale+'"/>';
  for (const [ids,tone] of [["AB","#9aabb9"],["BD","#ffa02d"],["FG","#ffa02d"],
                              ["ACF","#18c2ce"],["CDE","#3ce0d6"],["EGT","#27c6f8"]]){
    const poly=ids.length>2, d="M"+Array.from(ids,k=>pts[k].join(",")).join("L")+(poly?"Z":"");
    const stroke=simple?17:8;
    html+='<path d="'+d+'" fill="'+(poly?tone:"none")+'" fill-opacity="'+(simple?.41:.17)+
          '" stroke="#09394cdc" stroke-width="'+scale*(stroke+5)+'" stroke-linejoin="round"/>';
    html+='<path d="'+d+'" fill="none" stroke="'+tone+'" stroke-width="'+scale*stroke+'" stroke-linejoin="round"/>';
  }
  for(const k of keys){
    if(activePoint===k)html+=circle(pts[k],37,"#ffa02d80","#fff",3);
    html+=circle(pts[k],simple?20:16,"#103145",k==="T"?"#ffae3c":"#eafcff",5)+
          circle(pts[k],7,k==="T"?"#ffae3c":"#52dbdc","none",0);
    if(!simple)html+=circle(M[i][k],3,"#ff62a4","#130c24",1);
  }
  if($("tags").checked){
    for(const k of keys){
      const pt=pts[k], picked=labels[i][k];
      const [x,y]=picked;
      html+='<line x1="'+pt[0]+'" y1="'+pt[1]+'" x2="'+x+'" y2="'+y+'" stroke="#113751" stroke-width="'+2*scale+'"/>';
      html+=circle(picked,21,k==="T"?"#9b4207":"#0d3148","#f3feff",2)+
        '<text x="'+x+'" y="'+(y+.34*scale*28)+'" text-anchor="middle" fill="white" font-family="Arial" font-size="'+(28*scale)+'" font-weight="bold">'+k+'</text>';
    }
  }
  $("bars").innerHTML=html;
}
function mode(key){
  if(!["video","links","overlay"].includes(key))throw new Error("未知复核模式");
  const value=fallback?"links":key;
  S.dataset.mode=value;
  for(const b of document.querySelectorAll("[data-view]")){
    b.disabled=fallback&&b.dataset.view!=="links";
    b.setAttribute("aria-pressed",b.dataset.view===value);
  }
  $("trail").disabled=$("tags").disabled=value==="video";
  bars(index);
}
for(const b of document.querySelectorAll("[data-view]"))b.onclick=()=>mode(b.dataset.view);
$("tags").onchange=()=>bars(index);
function path(on){$("trail").checked=on;$("paths").style.display=on?"":"none";$("key").hidden=!on}
$("trail").onchange=()=>path($("trail").checked);
const top=Math.max(.001,max(E)*1.12), gx=i=>49+i*325/(N-1), gy=e=>99-86*e/top;
function graph(){
  let html="";
  for (const y of [0,.5,1]) {
    const yy=gy(top*y);
    html+='<path d="M49 '+yy+'h325" stroke="#d9e3e8"/><text x="43" y="'+(yy+4)+'" text-anchor="end">'+
          (y===0?"0":(top*y).toFixed(top<.1?3:top<1?2:1))+'</text>';
  }
  for(const [a,b,col] of [[0,K-1,"#068f9d"],[K-1,N-1,"#e47925"]]){
    const d="M"+E.slice(a,b+1).map((e,j)=>gx(a+j)+","+gy(e)).join("L");
    html+='<path d="'+d+"V99H"+gx(a)+'Z" fill="'+col+'" opacity=".12"/>'+
          '<path d="'+d+'" stroke="'+col+'" fill="none" stroke-width="1.8" stroke-linejoin="round"/>';
  }
  html+='<path d="M'+gx(K-.5)+' 7V99" stroke="#7f9aaa" stroke-dasharray="4 3"/>'+
        '<path d="M0 4V102" id="cursor" stroke="#153342" stroke-width="1.5"/>'+
        '<circle id="dot" r="4.4" fill="#123449" stroke="white" stroke-width="2"/>';
  G.innerHTML=html;
}
graph();
function render(i){
  index=cap(i);i=index;
  $("time").value=i;
  $("back").disabled=i===0;
  $("forward").disabled=i===N-1;
  txt("readout",t(i)+"  /  "+t(N));
  txt("marker","第 "+(i+1)+" / "+N+" 帧");
  $("train").setAttribute("aria-current",i<K);
  $("test").setAttribute("aria-current",i>=K);
  $("cursor").setAttribute("transform","translate("+gx(i)+" 0)");
  $("dot").setAttribute("cx",gx(i));$("dot").setAttribute("cy",gy(E[i]));
  for(const k of keys){
    const fmt=p=>p[0].toFixed(1)+", "+p[1].toFixed(1);
    rows[k][0].textContent=fmt(M[i][k]);
    rows[k][1].textContent=fmt(P[i][k]);
    rows[k][2].textContent=digits(err(i,k));
  }
  bars(i);
}
function warn(message){txt("warning",message);$("warning").hidden=false}
function unsupported(){
  fallback=true;
  mode("links");
  warn("视频未能解码，已切换至杆系回放。请在支持该视频格式的浏览器中打开。");
}
function validate(){
  if(V.videoWidth!==W||V.videoHeight!==H||Math.abs(V.duration*fps-N)>1.01)
    warn("视频与轨迹的尺寸或时长不一致，请核对输入文件。");
}
const ready=new Promise(resolve=>{
  if(V.error){unsupported();resolve()}
  else if(V.readyState>=2){validate();resolve()}
  else{
    V.addEventListener("loadeddata",()=>{validate();resolve()},{once:true});
    V.addEventListener("error",()=>{unsupported();resolve()},{once:true});
  }
});
function state(on){
  playing=on;
  $("play").querySelector("use").setAttribute("href",on?"#pause":"#go");
  $("play").title=on?"暂停":"播放";
  $("play").setAttribute("aria-label",$("play").title);
}
function pause(){
  state(false);
  V.pause();
  cancelAnimationFrame(timer);
}
let token=0;
async function seek(i){
  pause();
  const id=++token;
  await ready;
  if(id!==token)return;
  i=cap(i);render(i);
  if(fallback)return;
  const at=(i+.45)/fps;
  if(Math.abs(V.currentTime-at)>1e-5||V.seeking){
    await new Promise(resolve=>{
      V.addEventListener("seeked",resolve,{once:true});
      V.currentTime=at;
    });
  }
  await new Promise(resolve=>requestAnimationFrame(resolve));
}
async function play(){
  if(playing)return;
  await ready;
  if(index===N-1)await seek(0);
  const id=++token, first=index, start=performance.now();
  state(true);
  if(!fallback){
    try{await V.play()}
    catch(e){if(id===token){pause();warn("播放被浏览器阻止，可使用左右方向键逐帧查看。")}return}
  }
  function update(timestamp,frame){
    if(!playing||id!==token)return;
    const sec=fallback?first/fps+(timestamp-start)*V.playbackRate/1000:frame?frame.mediaTime:V.currentTime;
    const i=cap(Math.floor(sec*fps+.001));
    if(i!==index)render(i);
    if(sec>=N/fps){pause();return}
    if(!fallback&&V.requestVideoFrameCallback)V.requestVideoFrameCallback(update);
    else timer=requestAnimationFrame(update);
  }
  update(start);
}
V.onended=()=>{if(playing){pause();render(N-1)}};
function toggle(){if(playing)pause();else play()}
$("play").onclick=toggle;
$("time").oninput=e=>seek(+e.target.value);
$("rate").onchange=e=>V.playbackRate=+e.target.value;
$("back").onclick=()=>seek(index-1);
$("forward").onclick=()=>seek(index+1);
$("train").onclick=()=>seek(0);
$("test").onclick=()=>seek(K);
$("peak").onclick=()=>seek(peakIndex);
$("expand").hidden=!document.fullscreenEnabled;
$("expand").onclick=()=>document.fullscreenElement?document.exitFullscreen():$("footage").requestFullscreen();
if(!document.fullscreenEnabled)$("expand").style.display="none";
function scrubGraph(e){
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(G.getScreenCTM().inverse());
  seek((p.x-49)/325*(N-1));
}
G.onpointerdown=e=>{G.setPointerCapture(e.pointerId);scrubGraph(e)};
G.onpointermove=e=>{if(G.hasPointerCapture(e.pointerId))scrubGraph(e)};
document.onkeydown=e=>{
  if(e.ctrlKey||e.altKey||e.metaKey||e.target.tagName==="SELECT")return;
  if(e.key===" "&&e.target.tagName!=="BUTTON") toggle();
  else if(e.key==="ArrowLeft")seek(index-(e.shiftKey?10:1));
  else if(e.key==="ArrowRight")seek(index+(e.shiftKey?10:1));
  else if(e.key==="Home")seek(0);
  else if(e.key==="End")seek(N-1);
  else return;
  e.preventDefault();
};
$("save").onclick=()=>{
  const csv=["frame,display_frame,time_s,segment,point,measured_x_px,measured_y_px,model_x_px,model_y_px,error_px"];
  for(let i=0;i<N;i++)for(const k of keys)
    csv.push([i,i+1,i/fps,i<K?"fit":"holdout",k,...M[i][k],...P[i][k],err(i,k)].join(","));
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob([csv.join("\r\n")],{type:"text/csv;charset=utf-8"}));
  link.download="linkage_review.csv";link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),5000);
};
render(0);
window.review={ready,seek,play,pause,path,mode,get index(){return index},get hasVideo(){return !fallback}};
})();
</script>
</body>
</html>
"""


def main():
    cli = argparse.ArgumentParser(description="导出离线六连杆逐帧复核页")
    cli.add_argument("--input", required=True, type=Path, help="linkage.json")
    cli.add_argument("--video", required=True, type=Path, help="同源恒定帧率 MP4 或 WebM")
    cli.add_argument("--out", required=True, type=Path, help="新建的 .html 文件")
    args = cli.parse_args()
    try:
        print(generate(args.input, args.video, args.out))
    except (KeyError, ValueError, OSError, TypeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
