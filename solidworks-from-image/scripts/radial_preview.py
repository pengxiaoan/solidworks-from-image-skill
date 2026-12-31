"""1:1 DXF layout and self-contained radial motion inspector.

All lengths of the kinematic skeleton come from the fitted model. The
profile widths, pin diameters, lightening windows and piston envelopes
are illustrative. They must not be used to infer manufacturing tolerances.
"""
import json
import math
from pathlib import Path


def _layout(path, model, first):
    import ezdxf

    doc = ezdxf.new("R2000")
    doc.units = 4  # $INSUNITS: millimetres
    doc.header["$MEASUREMENT"] = 1
    doc.header["$LUNITS"] = 2
    doc.header["$LUPREC"] = 4
    space = doc.modelspace()
    for name, color in (("AXES", 8), ("DRIVE", 1), ("MASTER", 30), ("LINKS", 5),
                        ("PISTONS", 4), ("PIN_CENTRES", 2), ("MASTER_BLANK", 30),
                        ("LINK_BLANK", 5), ("NOTES", 7)):
        doc.layers.add(name, color=color)

    r, master, slave, satellite = [model[key] for key in (
        "R_mm", "master_mm", "slave_mm", "satellite_mm")]
    # Keep illustrative eye profiles inside the available link length.
    k = min(r / 40, master / 100, slave / 84, satellite / 16)
    size = max(master, slave) + satellite + r + 34 * k
    origin = model["O_px"]
    scale = r / model["R_px"]
    pins = [((x - origin[0]) * scale, (origin[1] - y) * scale)
            for x, y in first["film"]]
    attrs = lambda layer: {"layer": layer}

    def note(x, y, text, height=1):
        space.add_text(text, dxfattribs={"height": 0.022 * size * height,
                                       "layer": "NOTES"}).set_placement((x, y))

    def rotate(x, y, a, anchor=(0, 0)):
        co, si = math.cos(a), math.sin(a)
        return (anchor[0] + x * co - y * si, anchor[1] + x * si + y * co)

    def segment(a, b, layer):
        space.add_line(a, b, dxfattribs=attrs(layer))

    def hole(center, radius, layer):
        space.add_circle(center, radius, dxfattribs=attrs(layer))

    # Orthographic first pose. Separate centre lines & pin circles from
    # profile layers so users can import only what their sketch needs.
    hole((0, 0), r, "AXES")
    hole((0, 0), 3 * k, "AXES")
    hole(pins[0], satellite, "AXES")
    segment((0, 0), pins[0], "DRIVE")
    hole(pins[0], satellite + 5 * k, "MASTER")
    for i in range(7):
        start, end = pins[i], pins[i + 7]
        angle = math.pi / 2 + math.tau * i / 7
        segment((0, 0), rotate(size, 0, angle), "AXES")
        if i:
            segment(pins[0], start, "AXES")
        segment(start, end, "MASTER" if not i else "LINKS")
        hole(start, (8.05 if not i else 3.1) * k, "PIN_CENTRES")
        hole(end, 4.05 * k, "PIN_CENTRES")
        contour = [(-8, -20), (23, -20), (24, -19), (24, 19), (23, 20), (-8, 20)]
        space.add_lwpolyline([rotate(x*k, y*k, angle, end) for x, y in contour],
                             close=True, dxfattribs=attrs("PISTONS"))
        for x in (9, 13, 17):
            segment(rotate(x*k, -20*k, angle, end),
                    rotate(x*k, 20*k, angle, end), "PISTONS")
        bx, by = rotate(1.024*size, 0, angle)
        note(bx - size*.014, by - size*.013, f"B{i+1}")
    note(-size, size * 1.135, "01   FIRST POSE  /  CENTRE DISTANCES  /  mm", 1.18)
    note(-size, -1.115*size, f"R {r:.5g}   |   MASTER {master:.5g}   |   LINK {slave:.5g}"
         f"   |   PIN CIRCLE R {satellite:.5g}")
    note(-size, -1.185*size, "REFERENCE ONLY   /   OUTLINES AND BORE DIAMETERS ARE ILLUSTRATIVE", .85)

    # Closed contours for the two blanks. The large end of the master
    # rod carries six satellite holes on the same fitted pitch circle.
    base = 1.48 * size
    for is_master, y0 in [(True, .48 * size), (False, -.36 * size)]:
        length = master if is_master else slave
        layer = "MASTER_BLANK" if is_master else "LINK_BLANK"
        left = satellite + 5*k if is_master else 5.5*k
        right = (8 if is_master else 6.7) * k
        hl = (12 if is_master else 3.9) * k
        hr = (5 if is_master else 4.5) * k
        a, b = math.asin(hl/left), math.asin(hr/right)
        x1 = math.sqrt(left**2 - hl**2)
        x2 = length - math.sqrt(right**2 - hr**2)
        neck = (5.6 if is_master else 3.15) * k
        if x1 >= x2:
            raise ValueError("拟合得到的分销圆与连杆长度不适合生成示意轮廓")
        # Bulges preserve the eye arcs as true arcs in a closed polyline.
        def pos(x, y, bulge=0):
            return (base+x, y0+y, bulge)
        contour = [pos(x1, hl, math.tan((math.pi-a)/2)), pos(x1, -hl),
                   pos(x1+(x2-x1)*.18, -neck), pos(x2-(x2-x1)*.14, -neck),
                   pos(x2, -hr, math.tan((math.pi-b)/2)), pos(x2, hr),
                   pos(x2-(x2-x1)*.14, neck), pos(x1+(x2-x1)*.18, neck)]
        space.add_lwpolyline(contour, "xyb", close=True, dxfattribs=attrs(layer))
        hole((base, y0), (8.05 if is_master else 3.1) * k, layer)
        hole((base+length, y0), 4.05*k, layer)
        if is_master:
            for i in range(1, 7):
                hole(rotate(satellite, 0, math.tau*i/7, (base, y0)), 3.1*k, layer)
        margin, gap = 4*k, .39*neck
        if x2-x1 > 4*margin:
            q, w = x1+margin, x2-margin
            space.add_lwpolyline([(base+x, y0+y) for x, y in (
                (q, 0), (q+gap, gap), (w-gap, gap), (w, 0),
                (w-gap, -gap), (q+gap, -gap))], close=True, dxfattribs=attrs(layer))
        caption = "02   MASTER   x 1" if is_master else "03   LINK   x 6"
        note(base-left, y0+left+.1*size, caption, 1.15)
        note(base-left, y0-left-.12*size, f"PIN DISTANCE   {length:.6g} mm")
    doc.set_modelspace_vport(height=size*2.65, center=(.71*size, 0))
    doc.saveas(path)


def write_preview(out_dir, data):
    """Save first pose & link profiles and a local, offline motion inspector."""
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    rows = [row for row in data["frames"] if row["split"] != "duplicate"]
    cfg = {key: data["film"][key] for key in
           ("O_px", "R_px", "R_mm", "master_mm", "slave_mm", "satellite_mm")}
    frames = [{"a": row["theta_deg"], "t": row["split"] == "test",
               "o": row["obs"], "m": row["film"], "e": row.get("equal_rods_B")}
              for row in rows]
    interval = data.get("source", {}).get("frame_duration_ms") or 100
    serial = json.dumps({"model": cfg, "frames": frames, "ms": interval}, separators=(",", ":"),
                        ensure_ascii=True, allow_nan=False).replace("<", r"\u003c")
    _layout(folder / "radial.dxf", cfg, rows[0])
    (folder / "radial.html").write_text(_PAGE.replace("__DATA__", serial), encoding="utf-8")


_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>七缸星形机构 · 运动复核</title>
<style>
*{box-sizing:border-box}html,body{margin:0}body{color:#102641;background:#eef3fb;font:clamp(13px,1.17vw,25px)/1.43 "Segoe UI","Microsoft YaHei",sans-serif;--blue:#1458d6;--hot:#ed7e18;--mist:#647792;--line:#d9e3f0;font-variant-numeric:tabular-nums}
button,a,input{font:inherit;cursor:pointer}button,a{border:0;background:none;color:inherit;white-space:nowrap}svg{width:1.15em;height:1.15em;vertical-align:middle;stroke:currentColor;stroke-width:2;fill:none;stroke-linecap:round;stroke-linejoin:round}
main{display:grid;height:100svh;min-height:40em;grid-template-rows:auto minmax(0,1fr) auto;max-width:2300px;margin:auto}
header,footer,.row,.btn,.tabs{display:flex;align-items:center}header{padding:1.02em 2.24em;gap:.82em}
h1,h2,p{margin:0}h1{font-size:1.41em;letter-spacing:-.02em}h2{font-size:1.21em;font-weight:700}
.brand{display:grid;place-items:center;background:var(--blue);color:white;width:2.35em;height:2.35em;border-radius:.69em}.brand svg{width:1.65em;height:1.65em}
header small{color:#536989;padding-left:1.15em;border-left:1px solid #c7d5e7;font-size:.91em;white-space:nowrap}
.btn{gap:.5em;padding:.64em 1em;border-radius:.55em;color:var(--blue);font-size:.87em;font-weight:650;background:white;border:1px solid #cdddf5;justify-content:center;text-decoration:none}.btn:hover{background:#deebff}.btn:active{background:#c4d8fc}
main>section{display:grid;grid-template-columns:1.52fr 1fr;margin:0 2.2em;gap:1.08em}
article,aside,footer{background:white;border:1px solid var(--line);border-radius:1.05em;box-shadow:0 .13em .3em #183d6204}
article{position:relative;min-width:0;overflow:hidden;display:flex;flex-direction:column;background-color:#fafcff;background-image:radial-gradient(circle,#c7d7eb99 .65px,transparent .9px);background-size:1.22em 1.22em}
.toolbar{position:relative;z-index:1;justify-content:space-between;padding:1.13em 1.18em 0;gap:.4em}
.tabs{padding:.22em;border-radius:.69em;background:#e7effc;gap:.18em}
.tabs button{font-size:.88em;font-weight:650;padding:.55em 1.05em;color:#57708c;border-radius:.55em}
.tabs button[aria-pressed=true],#focus[aria-pressed=true]{background:var(--blue);color:white;box-shadow:0 .2em .6em #1359cd24}
#view{display:block;position:absolute;inset:1.3em 0 .6em;width:100%;height:calc(100% - 1.9em)}
.tip{display:flex;gap:1.1em;align-items:center;position:absolute;bottom:1.2em;left:1.48em;font-size:.83em;font-weight:560;color:#324e6b}
.key{width:.92em;height:.92em;display:inline-block;vertical-align:-.08em;margin-right:.35em}
.dot{border:.18em solid #ed7e18;border-radius:50%}.cross{position:relative}.cross:after,.cross:before{content:"";display:block;background:#155ce1;position:absolute;left:0;right:0;top:41%;bottom:41%}.cross:before{transform:rotate(90deg)}
#degree{position:absolute;right:1.27em;bottom:.86em;font-weight:680;color:#355787}
aside{padding:1.25em 1.55em;min-width:0;display:flex;flex-direction:column;justify-content:space-between}
.between{justify-content:space-between}.dim,small{color:var(--mist)}small{font-size:.84em}.num{font-family:"Segoe UI",Arial,sans-serif;font-weight:650;letter-spacing:-.035em}
#count{font-size:.84em;color:#50698b}.summary{display:grid;grid-template-columns:1fr 1fr;margin:.5em 0}
.measure{font-size:2.42em;line-height:1.19}#mean{color:var(--blue)}.unit{margin-left:.35em;color:var(--mist);font-weight:500;font-size:.93em}
.summary>div+div{padding-left:1.5em;border-left:1px solid var(--line)}.line{border-top:1px solid var(--line);margin:.28em 0}
.graph{display:block;margin:.2em 0 .15em;width:100%;height:4.28em;cursor:pointer}#readout{font-size:.88em;font-weight:650}
#pins{display:grid;grid-template-columns:repeat(7,1fr);gap:.3em;margin:.58em 0 .3em}
#pins button{padding:.4em 0;background:#f1f5fc;border:1.5px solid transparent;border-radius:.53em}
#pins button[aria-pressed=true]{background:#e8f1ff;border-color:#3877ee;color:var(--blue)}
#pins button:hover{border-color:#90b2eb}#pins span{font-weight:600;font-size:.8em;display:block;color:var(--mist)}
#pins b{font-size:.98em}.minor{font-size:.88em}#lengths{display:grid;grid-template-columns:1fr 1fr;gap:.45em 1.6em;margin:.61em 0 .3em;font-size:.93em}
#lengths>div{display:flex;justify-content:space-between}.footnote{color:#647792;font-size:.8em;line-height:1.6}
footer{margin:1em 2.2em 1.39em;padding:1em 1.37em;gap:1.24em}
#play{display:grid;place-items:center;background:var(--blue);border-radius:50%;height:2.87em;aspect-ratio:1;color:white}
#play:hover{background:#003eaa}#play svg{width:1.25em;height:1.25em;fill:currentColor}
.time{flex:1;position:relative}.time .row{font-size:.8em;color:#55708c;padding:0 .25em;margin-top:.3em}
#seek{display:block;appearance:none;width:100%;margin:0;padding:0;border-radius:.8em;height:.46em}
#seek::-webkit-slider-thumb{appearance:none;background:var(--blue);box-shadow:0 1px 5px #04399566;border:.2em solid white;width:1.21em;height:1.21em;border-radius:50%}
#seek::-moz-range-thumb{background:var(--blue);border:.2em solid white;border-radius:50%}
.frame{font-size:1.01em;font-weight:600;min-width:6.75em;text-align:right}
#speed{color:#345473;border:1px solid #d8e0ef;border-radius:.44em;padding:.4em .77em;min-width:4.25em;font-size:.89em}
#stage{font-size:.85em;color:var(--blue);background:#eef4ff;padding:.27em .65em;border-radius:.43em;font-weight:600}
@media(max-width:900px) and (max-aspect-ratio:1.25){main{height:auto;padding-bottom:6em}header small{display:none}main>section{grid-template-columns:1fr;margin:0 .85em}article{height:min(93vw,80vh);min-height:335px}header{padding:1em}footer{position:fixed;bottom:0;left:0;right:0;z-index:2;gap:.55em;margin:.4em;padding:.8em;box-shadow:0 -4px 18px #1a2a4514}.frame{min-width:4.8em;font-size:.85em}.time .row{font-size:.72em}.line{margin:.7em 0}#speed{min-width:3em;padding:.25em}.toolbar{padding:.7em}aside{padding:1.2em}.tip{font-size:.72em}h1{font-size:1.18em}}
</style></head><body><main>
<header><div class="brand"><svg viewBox="0 0 32 32"><path d="M16 3L27 9.5V22.5L16 29 5 22.5V9.5ZM5 9.5L16 16 27 9.5M16 16V29"/></svg></div>
<h1>七缸星形机构</h1><small>solidworks-from-image　 /　 radial　 ·　 销心轨迹复核</small>
<a href="radial.dxf" class="btn" style="margin-left:auto" download><svg viewBox="0 0 24 24"><path d="M12 3V16M7 11L12 16 17 11M4 16V21H20V16"/></svg>下载 DXF</a></header>
<section><article>
<div class="row toolbar"><div class="tabs"><button id="proper">一主六副</button><button id="equal">等长直连</button></div>
<button class="btn" id="focus"><svg viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="M15 15L21 21M7 10H13M10 7V13"/></svg><span>放大偏差</span></button></div>
<canvas id="view" aria-label="机构姿态及七个活塞销，点击缸号选择测点"></canvas>
<div class="tip"><span><i class="key dot"></i>原图销心</span><span><i class="key cross"></i>模型预测</span></div><span id="degree"></span>
</article>
<aside>
<div class="row between"><h2>后半圈验证</h2><span id="count"></span></div>
<div class="summary"><div><small>平均偏差</small><div><b class="measure num" id="mean"></b><span class="unit">px</span></div></div><div><small>最大偏差</small><div><b class="measure num" id="max"></b><span class="unit">px</span></div></div></div>
<div class="line"></div>
<div><div class="row between"><h2>各缸当前偏差</h2><small>像素</small></div><div id="pins"></div></div>
<div><div class="row between"><span id="readout"></span><small id="range"></small></div><canvas id="chart" class="graph" aria-label="各帧销心偏差，点击跳转"></canvas></div>
<div class="line"></div>
<div><div class="row between"><h2>建模尺寸</h2><small>毫米</small></div><div id="lengths"></div></div>
<p class="footnote">曲柄半径由输入指定。偏差按原图计算，只核对平面轨迹。</p>
</aside></section>
<footer><button id="play" title="播放或暂停（空格）"></button>
<span class="frame"><span id="now"></span><span class="dim" id="total"></span></span>
<div class="time"><input id="seek" type="range" min="0" value="0" step="1" aria-label="选择帧"><div class="row between"><span id="fitted"></span><span id="tested"></span></div></div>
<span id="stage"></span><button id="speed" title="切换回放速度">1×</button></footer>
</main>
<script>
'use strict';
const {model:M,frames:F,ms}=__DATA__;
const $=id=>document.getElementById(id),qp=new URLSearchParams(location.search);
const C='#1159de',H='#ef801c',N='#173354',S='#7f99b9';
const TAU=2*Math.PI,{sin,cos,hypot,atan2}=Math;
const vals=(n,fn)=>Array.from({length:n},(_,i)=>fn(i));
const count=F.length,test=F.filter(f=>f.t),split=F.findIndex(f=>f.t);
const full=F.every(f=>Array.isArray(f.e)&&f.e.length===7);
const clamp=(x,m)=>Math.max(0,Math.min(m,Math.trunc(Number(x)||0)));
const mm=v=>Number(v.toFixed(3)).toString();
let pos=qp.has('frame')?clamp(qp.get('frame'),count-1):split,
    pin=clamp((Number(qp.get('pin'))||4)-1,6),equal=full&&qp.get('mode')==='equal',
    zoom=qp.get('zoom')==='1',speed=1,playing=false,stamp=0,clicks=[];
const pred=(f,i)=>equal?f.e[i]:f.m[i+7],actual=(f,i)=>f.o[i+7];
function err(f,i){let [x,y]=pred(f,i),[a,b]=actual(f,i);return hypot(x-a,y-b)}
const maxOf=seq=>seq.reduce((a,b)=>Math.max(a,b),0);
const minOf=seq=>seq.reduce((a,b)=>Math.min(a,b),Infinity);
const radii=F.flatMap(f=>f.m.slice(7).map(([x,y])=>hypot(x-M.O_px[0],y-M.O_px[1])));
const R=maxOf(radii),K=245/R;
const screen=([x,y])=>[(x-M.O_px[0])*K,(y-M.O_px[1])*K];
function scale(canvas){
 let d=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;
 if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){canvas.width=Math.round(w*d);canvas.height=Math.round(h*d)}
 let c=canvas.getContext('2d');c.setTransform(d,0,0,d,0,0);c.clearRect(0,0,w,h);return [c,w,h]
}
function line(c,P,color,width=1,dash=[]){
 c.beginPath();P.forEach((p,i)=>i===0?c.moveTo(...p):c.lineTo(...p));c.lineWidth=width;c.strokeStyle=color;c.setLineDash(dash);c.stroke();c.setLineDash([])
}
function circ(c,[x,y],r,fill,stroke,width=1){
 c.beginPath();c.arc(x,y,r,0,TAU);
 if(fill){c.fillStyle=fill;c.fill()}
 if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke()}
}
function box(c,x,y,w,h,r,fill,stroke,width=1){
 c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=fill;c.fill();
 if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke()}
}
function label(c,t,[x,y],sz,color,weight=600,align='center'){
 c.font=weight+' '+sz+'px "Segoe UI","Microsoft YaHei",sans-serif';c.fillStyle=color;c.textAlign=align;c.textBaseline='middle';c.fillText(t,x,y)
}
function cross(c,[x,y],width=9){
 for(let n of [0,1])for(let [color,w]of [['#fff',4.3],[C,2.65]])
  line(c,[[x-n*width,y-(1-n)*width],[x+n*width,y+(1-n)*width]],color,w)
}
function target(c,p,r=12){circ(c,p,r,'#fafcff','#fff',5);circ(c,p,r,null,H,3)}
function metal(c,x1,x2,stops){
 let g=c.createLinearGradient(x1,0,x2,0);stops.forEach((col,j)=>g.addColorStop(j/(stops.length-1),col));return g
}
function cylinder(c,f,i,r){
 let a=TAU*i/7,p=screen(actual(f,i)),d=hypot(...p);
 c.save();c.rotate(-a);
 let active=i===pin;
 let start=minOf(radii)*K-19,span=287-start;
 box(c,-46,-282,92,span,9,active?'#e4efff':'#edf3fb',active?'#93b8f9':'#cbdcf1',1.6);
 for(let s of [-1,1]){
  box(c,s>0?37:-46,-274,9,span-6,3,active?'#95b9fa':'#c6d7ec');
  for(let n=0;n<9;n++)line(c,[[38*s,-263+n*9],[51*s,-263+n*9]],active?'#7ea7ee':'#b4c9e3',3)
 }
 line(c,[[0,-49],[0,-286]],'#a4bad3',1.2,[6,6]);
 c.translate(0,-d);
 box(c,-33,-32,66,57,6,metal(c,-33,33,['#5f799c','#d9e9fe','#f6fbff','#a8c2e3','#7694b8']),N,1.6)
 for(let j=0;j<3;j++)box(c,-33,-27+j*5,66,2.8,.7,j===2?'#3669ab':'#335271');
 box(c,-27,17,54,3,1.4,'#415e86');
 c.restore();
}
function rod(c,a,b,main){
 c.save();c.translate(...a);c.rotate(atan2(b[1]-a[1],b[0]-a[0]));
 let d=hypot(b[1]-a[1],b[0]-a[0]),w=main?27:19;
 let shade=main?'#ad5318':'#193c78',bright=main?'#f79c3e':'#497fd5',mid=main?'#da6917':'#225dba';
 line(c,[[0,0],[d,0]],shade,w+3);line(c,[[0,0],[d,0]],bright,w);
 line(c,[[w*.9,0],[d-17,0]],mid,w*.44);
 line(c,[[w*.95,-w*.31],[d-19,-w*.31]],'#ffffff7d',1.7);
 circ(c,[d,0],15,bright,shade,2);circ(c,[d,0],12,'#edf5ff',shade,1);
 c.restore()
}
function magnify(c,X,Y,r,f){
 let p=actual(f,pin),q=pred(f,pin),v=err(f,pin);
 // Keep the magnifier's field of view fixed while changing hypotheses.
 let span=Math.max(1,Math.ceil(maxOf(F.map(f=>{
   let [x,y]=actual(f,pin),[a,b]=f.m[pin+7],[d,e]=full?f.e[pin]:[a,b];
   return 1.12*Math.max(hypot(x-a,y-b),hypot(x-d,y-e))
 }))));
 let step=r/span;
 c.save();c.translate(X,Y);
 circ(c,[0,0],r+6,'#fff','#ccdbf0',1.5);
 circ(c,[0,0],r,'#f5f9ff','#99b8e6',1);c.clip();
 for(let i=-6;i<=6;i++){
  let x=i*r/5;line(c,[[x,-r],[x,r]],i?'#dae5f3':'#9db7d9',1);
  line(c,[[-r,x],[r,x]],i?'#dae5f3':'#9db7d9',1)
 }
 let vxy=[(q[0]-p[0])*step,(q[1]-p[1])*step];
 target(c,[0,0],Math.min(r*.18,13));line(c,[[0,0],vxy],N,1.8,[3,2]);cross(c,vxy,Math.min(10,r*.15));c.restore();
 label(c,(pin+1)+' 号缸  ·  '+v.toFixed(2)+' px',[X,Y-r-24],Math.min(16.8,r*.231),N,650)
 label(c,'每格 '+Number((span/5).toFixed(2))+' px',[X,Y+r+23],Math.min(14,r*.226),'#5f7a9d',500)
}
function draw(){
 const [c,w,h]=scale($('view')),f=F[pos];
 let rad=Math.min(h/705,w/(zoom?1020:705)),ox=w*(zoom?.36:.5),oy=h*.526;
 c.lineCap=c.lineJoin='round';clicks=[];
 c.save();c.translate(ox,oy);c.scale(rad,rad)
 circ(c,[0,0],287,'#f5f9ff','#d9e5f4',1.25)
 for(let i=0;i<112;i++){let a=i*TAU/112,b=i%4?282:276;line(c,[[b*sin(a),b*cos(a)],[286*sin(a),286*cos(a)]],'#d4e1f0',i%4?1:1.8)}
 for(let i=0;i<7;i++)cylinder(c,f,i);
 let crank=screen(f.m[0]),sc=K*M.R_px;
 circ(c,[0,0],sc,null,'#97aeca',1.6);
 line(c,[[-sc-14,0],[sc+14,0]],'#d6e1f0',1.1,[3,4]);line(c,[[0,-sc-14],[0,sc+14]],'#d6e1f0',1.1,[3,4]);
 let trail=Math.round(count/6);
 for(let n=trail;n>=1;n--){
  let j=(pos-n+count)%count;
  line(c,[screen(F[j].m[0]),screen(F[(j+1)%count].m[0])],'rgba(238,135,36,'+(1-n/trail)+')',4);
 }
 line(c,[[0,0],crank],N,24);line(c,[[0,0],crank],'#6788ac',19);circ(c,[0,0],16,'#c5d5ec',N,2);circ(c,[0,0],8,N);
 let pitch=hypot(screen(f.m[1])[0]-crank[0],screen(f.m[1])[1]-crank[1]);
 rod(c,crank,screen(pred(f,0)),true);
 if(!equal){
  circ(c,crank,pitch+11,'#f29228','#a4541b',2.2);
  circ(c,crank,pitch+6,null,'#ffc984',1.4);circ(c,crank,pitch-5,null,'#c26b24',1.5);
 }
 for(let i=1;i<7;i++)rod(c,equal?crank:screen(f.m[i]),screen(pred(f,i)),false);
 if(!equal)for(let i=1;i<7;i++){
  const a=screen(f.m[i]);circ(c,a,9.5,'#d6e7fa',N,1.5);circ(c,a,4.5,N)
 }
 circ(c,crank,14,'#ffbe64','#98451d',1.9);circ(c,crank,9,'#673a2a');circ(c,crank,4,'#ffdf9e');
 for(let i=0;i<7;i++){
  const q=screen(pred(f,i)),p=screen(actual(f,i)),a=i*TAU/7;
  let labelPt=[-313*sin(a),-313*cos(a)];
  clicks.push({i,x:ox+rad*labelPt[0],y:oy+rad*labelPt[1]});
  clicks.push({i,x:ox+rad*p[0],y:oy+rad*p[1]});
  circ(c,labelPt,18,i===pin?C:'#e6effb',i===pin?C:'#ccdef5',1);
  label(c,i+1,labelPt,21,i===pin?'#fff':'#4b698e',700);
  if(i===pin)circ(c,p,26,'#1358e011',C,1.8);
  target(c,p,10);cross(c,q,7)
 }
 c.restore();
 if(zoom)magnify(c,w*.831,h*.51,Math.min(w*.132,h*.235),f);
 $('degree').textContent=Number(f.a.toFixed(1))+'°';
}
function chart(){
 const [c,w,h]=scale($('chart'));
 let errors=F.map(f=>err(f,pin)),peak=maxOf(errors),dx=w/(count-1),maxY=Math.max(.1,Math.ceil(peak*10)/10);
 $('range').textContent='峰值 '+peak.toFixed(2)+' px';
 $('readout').textContent=(pin+1)+' 号缸  ·  全程偏差';
 const y=v=>h-7-(h-16)*v/maxY;
 box(c,0,0,w,h,6,'#f7f9fd');
 box(c,dx*(split-.5),0,w-dx*(split-.5),h,3,'#ecf4ff');
 line(c,[[dx*(split-.5),0],[dx*(split-.5),h]],'#7ba2d7',1,[3,4]);
 let curve=errors.map((e,i)=>[dx*i,y(e)]);
 line(c,curve,C,1.6);
 line(c,[[pos*dx,0],[pos*dx,h]],N,1);
 circ(c,[pos*dx,y(errors[pos])],4.2,H,'#fff',1.35)
}
function show(){
 let f=F[pos],v=Math.round(pos/(count-1)*10000)/100;
 $('seek').value=pos;
 $('seek').style.background='linear-gradient(to right,#175fec '+v+'%,#cfddf1 '+v+'%)';
 $('now').textContent=String(pos+1).padStart(String(count).length,'0');
 $('stage').textContent=f.t?'验证段':'拟合段';
 $('proper').setAttribute('aria-pressed',!equal);$('equal').setAttribute('aria-pressed',equal);
 $('focus').setAttribute('aria-pressed',zoom);
 for(let i=0;i<7;i++){
  let b=$('pins').children[i];b.setAttribute('aria-pressed',pin===i);
  b.lastElementChild.textContent=err(f,i).toFixed(2)
 }
 draw();chart()
}
function mode(direct){
 equal=full&&direct;
 let errors=test.flatMap(f=>vals(7,i=>err(f,i)));
 $('mean').textContent=(errors.reduce((a,b)=>a+b,0)/errors.length).toFixed(2);
 $('max').textContent=maxOf(errors).toFixed(2);
 $('lengths').replaceChildren();
 for(let [name,n]of [['曲柄半径',M.R_mm],[equal?'直连孔距':'主杆孔距',M.master_mm],
           ...equal?[]:[['副杆孔距',M.slave_mm],['分销圆半径',M.satellite_mm]]]){
  let row=document.createElement('div'),d=document.createElement('span'),b=document.createElement('b');
  d.className='dim';d.textContent=name;b.textContent=mm(n);row.append(d,b);$('lengths').append(row)
 }
 show()
}
function setFrame(n){pos=clamp(n,count-1);show()}
function tick(time){
 if(!playing)return;
 let k=Math.floor((time-stamp)*speed/ms);
 if(k>0){stamp+=k*ms/speed;setFrame((pos+k)%count)}
 requestAnimationFrame(tick)
}
function play(on){
 if(on===playing&&on)return;playing=on;stamp=performance.now();
 $('play').setAttribute('aria-label',on?'暂停':'播放');
 $('play').innerHTML='<svg viewBox="0 0 24 24">'+(on?'<path d="M6 4H9V20H6ZM15 4H18V20H15Z"/>':'<path d="M5 4L20 12 5 20Z"/>')+'</svg>';
 if(on)requestAnimationFrame(tick)
}
for(let i=0;i<7;i++){
 const b=document.createElement('button');b.innerHTML='<span>'+(i+1)+' 缸</span><b></b>';b.onclick=()=>{pin=i;show()};$('pins').append(b)
}
$('view').onclick=e=>{let rect=e.target.getBoundingClientRect(),q=clicks.find(p=>hypot(e.clientX-rect.left-p.x,e.clientY-rect.top-p.y)<22);if(q){pin=q.i;show()}};
$('view').onmousemove=e=>{let r=e.target.getBoundingClientRect();e.target.style.cursor=clicks.some(q=>hypot(e.clientX-r.left-q.x,e.clientY-r.top-q.y)<22)?'pointer':''};
$('count').textContent=test.length+' 帧  ·  '+test.length*7+' 个测点';
$('seek').max=count-1;$('seek').oninput=e=>{play(false);setFrame(e.target.value)};
$('seek').onpointerdown=()=>play(false);
$('total').textContent=' / '+count+' 帧';
$('chart').onclick=e=>{play(false);setFrame(Math.round((count-1)*e.offsetX/e.target.clientWidth))};
$('fitted').textContent='拟合  1 – '+split;$('tested').textContent='验证  '+(split+1)+' – '+count;
$('proper').onclick=()=>mode(false);$('equal').onclick=()=>mode(true);$('equal').hidden=!full;
$('focus').onclick=()=>{zoom=!zoom;show()};
$('play').onclick=()=>play(!playing);
$('speed').onclick=()=>{speed=speed===1?.5:speed===.5?2:1;stamp=performance.now();$('speed').textContent=speed+'×'};
window.onkeydown=e=>{
 if(e.target.matches('button,input,a'))return;
 if(e.key===' '){e.preventDefault();play(!playing)}
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();play(false);setFrame(pos+(e.key==='ArrowLeft'?-1:1))}
};
window.onresize=show;
mode(equal);play(qp.get('play')==='1')
</script></body></html>"""
