import * as T from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';

const $ = id => document.getElementById(id);
const { parts, instances, poses, link_mm, marks, tracked } = JSON.parse($('scene').textContent);
const unit = link_mm / 70; // Only offsets from the hand-traced 70 mm rig need scaling.
const rad = Math.PI / 180;
const vector = (x=0, y=0, z=0) => new T.Vector3(x, y, z).multiplyScalar(unit);
const canvas = document.querySelector('canvas');
const clip = $('clip');
canvas.before(clip);
clip.muted = true;
const renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.toneMapping = T.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.035;
const scene = new T.Scene();
const camera = new T.OrthographicCamera();
const pmrem = new T.PMREMGenerator(renderer);
const room = new RoomEnvironment();
scene.environment = pmrem.fromScene(room, .032).texture;
scene.environmentIntensity = .86;
room.dispose();
pmrem.dispose();

function light(x, y, z, power, color) {
  const lamp = new T.DirectionalLight(color, power);
  lamp.position.set(x,y,z);
  scene.add(lamp);
}
light(-2,5,4,2.12,0xfff8eb);
light(2,2,-5,3.12,0xcbe1ff);
light(1,0,3,.53,0xe8f3ff);
light(-2,-3,-3,.51,0xffffff);

function group(parent, name) {
  const obj = new T.Group();
  obj.name = name;
  parent.add(obj);
  return obj;
}

const rig = group(scene, 'OpenHand');
const groups = {};
for (const key of ['base','proximal','tip','housing','ram','wire']) groups[key] = group(rig, key);

function mesh(part) {
  const shape = new T.Shape();
  if (part.profile.r) {
    shape.absarc(0,0,part.profile.r,0,Math.PI*2,false);
  } else {
    part.profile.forEach(([x,y],i) => i ? shape.lineTo(x,y) : shape.moveTo(x,y));
    shape.closePath();
  }
  for (const [x,y,r] of part.holes) {
    const hole = new T.Path();
    hole.absarc(x,y,r,0,Math.PI*2,true);
    shape.holes.push(hole);
  }
  const id = Number(part.name.slice(1,3));
  const e = Math.min(part.bevel, part.depth*.32, [9,10,11,13,23,28,29].includes(id) ? .096*unit : Infinity);
  const geometry = new T.ExtrudeGeometry(shape, {
    steps:1, curveSegments:24, depth:part.depth-2*e, bevelEnabled:true,
    bevelThickness:e, bevelSize:e, bevelOffset:-e, bevelSegments:3
  });
  geometry.translate(0,0,e);
  const material = new T.MeshStandardMaterial({ color:part.color, metalness:part.metal, roughness:part.rough });
  return new T.Mesh(geometry, material);
}

const library = new Map(parts.map(p => [p.name, mesh(p)]));
const offsets = [];
for (const item of instances) {
  const id = Number(item.part.slice(1,3));
  const target = item.group === 'drive' ? ([11,12].includes(id) ? 'ram' : 'housing') :
    item.group === 'arm' ? 'proximal' : item.group;
  const obj = library.get(item.part).clone();
  obj.name = item.name;
  const [x,y,z] = item.rot;
  obj.setRotationFromMatrix(new T.Matrix4().set(...x,0,...y,0,...z,0,0,0,0,1));
  obj.position.fromArray(item.pos);
  groups[target].add(obj);
  const side = Math.sign(item.pos[2] + parts[id-1].depth/2);
  const gap = [17,22].includes(id) ? 58 : [24,25,26,27,29,30,31,33].includes(id) ? 87 : 30;
  const delta = vector(id>=20 && id<=22 ? 12 : 0, id>=6 && id<=16 ? 35 : 0, id>=5 ? side*gap : 0);
  const pin = id >= 28 && (item.group === 'arm' || item.group === 'tip');
  offsets.push({obj, base:obj.position.clone(), delta, pin});
}

// Wiring and the projected ball are visual references, excluded from GLB.
for (const side of [1,-1]) {
  for (const i of [0,1]) {
    const z = side*(17+3*i);
    const points = [
      vector(-135,26-i*4,side*17.5), vector(-143,25-i*3,z), vector(-149-i*3,18,z+side*2),
      vector(-142-i*4,8,z), vector(-130-5*i,6.8,side*15)
    ];
    const geometry = new T.TubeGeometry(new T.CatmullRomCurve3(points),40,.78*unit,10,false);
    const material = new T.MeshStandardMaterial({ color:[0x782c3b,0x453856][i], metalness:.23, roughness:.54 });
    groups.wire.add(new T.Mesh(geometry,material));
  }
}
const ball = new T.Mesh(new T.SphereGeometry(1,64,40),
  new T.MeshStandardMaterial({color:0x111724,roughness:.37,metalness:.13}));
scene.add(ball);

// assembly.json is rig.make(-56, -171), with two synchronous finger lanes.
const axis = new T.Vector3(0,0,1);
const rotate = (v,d) => v.clone().applyAxisAngle(axis,rad*d);
const Q = vector(-12.6,19.5), M = vector(-123.5,23.5), C = vector(70,0);
const Q0 = rotate(Q,-56), C0 = rotate(C,-56);
const direction = q => Math.atan2(q.y-M.y,q.x-M.x);
function pivot(g, initial, current, angle) {
  g.rotation.set(0,0,angle);
  g.position.copy(current).sub(initial.clone().applyAxisAngle(axis,angle));
}

function pose({alpha,beta}, spread) {
  const q = rotate(Q,alpha);
  const turn = direction(q)-direction(Q0);
  groups.proximal.rotation.z = (alpha+56)*rad;
  pivot(groups.tip, C0, rotate(C,alpha), (beta+171)*rad);
  pivot(groups.housing, M, M, turn);
  pivot(groups.ram, Q0, q, turn);
  for (const {obj,base,delta,pin} of offsets) {
    obj.position.copy(base).addScaledVector(delta,spread);
    // rig.make moves these pins to the rotated pivot but keeps their axes in the palm frame.
    if (pin) obj.rotation.z = -obj.parent.rotation.z;
  }
  groups.wire.visible = spread < .09;
}

const orbit = new OrbitControls(camera,canvas);
orbit.enablePan = false;
orbit.minZoom = .52;
orbit.maxZoom = 3.8;
let frame = 66, follow = false, active = false, touched = false, timer = 0, videoTimer;
const draw = () => renderer.render(scene,camera);
const centerX = 254, centerY = 337;
function overlay() {
  const mix = $('mix').valueAsNumber/100;
  canvas.style.opacity = follow ? mix : 1;
  clip.style.opacity = Math.min(1, 2*(1-mix));
  clip.hidden = !follow;
  $('A').hidden = $('C').hidden = !follow;
  if (!follow) return;
  // Use exactly the same orthographic pixel transform as the fitted model.
  const h = canvas.clientHeight;
  const scale = h / (camera.top-camera.bottom);
  const x = canvas.clientWidth/2 - centerX*scale;
  const y = h/2 - centerY*scale;
  Object.assign(clip.style, {
    left:x+'px', top:y+'px', width:464*scale+'px', height:848*scale+'px'
  });
  for (const [i,name] of ['A','C'].entries()) {
    const [u,v] = marks[frame][i];
    const size = Math.max(18,24*scale)+'px';
    Object.assign($(name).style, {
      left:(x+u*scale)+'px', top:(y+v*scale)+'px', width:size, height:size
    });
  }
}

function refresh() {
  const p = poses[frame];
  pose(p,follow ? 0 : $('spread').valueAsNumber/100);
  ball.visible = follow;
  if (follow) {
    rig.rotation.set(p.pitch*rad,p.yaw*rad,p.roll*rad,'ZXY');
    rig.position.set(p.origin[0],-p.origin[1],0);
    rig.scale.setScalar(p.scale); // pixels per actual mm
    ball.position.set(p.ballXY[0],-p.ballXY[1],-33);
    ball.scale.setScalar(p.ballRadius);
  } else {
    rig.rotation.set(0,0,.23);
    rig.position.set(0,0,0);
    rig.scale.setScalar(1);
  }
  $('num').textContent = String(frame+1).padStart(3,'0')+' / '+poses.length;
  $('slide').value = frame;
  $('angle').textContent = p.alpha.toFixed(1)+'°';
  $('angle2').textContent = p.beta.toFixed(1)+'°';
  overlay();
  draw();
}

function home() {
  const {clientWidth:w, clientHeight:h} = $('view');
  if (!w || !h) return;
  renderer.setPixelRatio(Math.min(2,window.devicePixelRatio));
  renderer.setSize(w,h,false);
  const ratio = w/h;
  const span = follow ? Math.max(420,490/ratio) : Math.max(235,373/ratio)*unit;
  camera.left = -span*ratio/2;
  camera.right = -camera.left;
  camera.bottom = -span/2;
  camera.top = span/2;
  camera.zoom = 1;
  camera.near = follow ? 1 : unit;
  camera.far = follow ? 4000 : 4000*unit;
  camera.updateProjectionMatrix();
  orbit.enabled = !follow;
  if (follow) {
    camera.position.set(centerX,-centerY,1100);
    camera.rotation.set(0,0,0);
  } else {
    orbit.target.copy(vector(-36,-18,0));
    camera.position.copy(vector(100,480,925));
    orbit.update();
  }
  $('mode').setAttribute('aria-pressed',String(follow));
  $('mode').textContent = follow ? '固定掌托' : '跟随手腕';
  $('home').disabled = $('spread').parentElement.hidden = follow;
  $('mix').parentElement.hidden = !follow;
  $('view').classList.toggle('lock',follow);
  $('title').textContent = follow ? '抓球回放' : '双指抓握';
  $('help').textContent = follow ? (tracked ? 'A、C 为原片跟踪点，拖动实拍与模型滑条核对两颗螺钉。' : 'A、C 为模型投影点，缺少原片跟踪数据。') : '拖动旋转视角　·　滚轮缩放　·　拖动下方时间轴逐帧查看';
  refresh();
}

function stop() {
  const align = active && follow;
  active = false;
  cancelAnimationFrame(timer);
  clip.pause();
  if (align) seek();
  if (videoTimer !== undefined) clip.cancelVideoFrameCallback(videoTimer);
  videoTimer = undefined;
  $('play').textContent = '播放抓握';
}
// A seek just inside the selected frame avoids resolving to the preceding sample.
function seek() {
  if (follow) clip.currentTime = (frame+.1)/30;
}
function syncFrame(now, metadata) {
  if (!active || !follow) return;
  frame = Math.min(179,metadata ? Math.round(metadata.mediaTime*30) : Math.floor(clip.currentTime*30));
  refresh();
  if (clip.requestVideoFrameCallback) videoTimer = clip.requestVideoFrameCallback(syncFrame);
  else timer = requestAnimationFrame(syncFrame);
}
clip.onended = () => {
  if (follow) { stop(); frame = 179; refresh(); }
};
$('play').onclick = () => {
  if (active) return stop();
  if (!touched || frame === poses.length-1) frame = 0;
  touched = active = true;
  const start = performance.now()-frame*1000/30;
  $('play').textContent = '暂停';
  if (follow) {
    seek();
    syncFrame();
    clip.play().catch(e => {
      if (e.name === 'AbortError') return;
      stop();
      $('status').textContent = '无法解码原片，请使用支持 H.264 的浏览器。';
    });
    return;
  }
  function tick(now) {
    frame = Math.min(poses.length-1,Math.floor(Math.max(0,now-start)*30/1000));
    refresh();
    if (frame === poses.length-1) stop();
    else timer = requestAnimationFrame(tick);
  }
  timer = requestAnimationFrame(tick);
};
$('slide').oninput = () => {
  stop();
  touched = true;
  frame = $('slide').valueAsNumber;
  seek();
  refresh();
};
$('spread').oninput = refresh;
$('mix').oninput = overlay;
$('mode').onclick = () => { stop(); follow = !follow; seek(); home(); };
$('home').onclick = home;
$('glb').onclick = async () => {
  stop();
  $('glb').disabled = true;
  $('status').textContent = '';
  try {
    // Export the assembled pose in the palm frame, regardless of view or explode slider.
    pose(poses[frame],0);
    const model = rig.clone();
    model.remove(model.getObjectByName('wire'));
    model.position.set(0,0,0);
    model.rotation.set(0,0,0);
    model.scale.setScalar(.001); // mm -> glTF metres
    const name = 'OpenHand-'+String(frame+1).padStart(3,'0')+'.glb';
    refresh();
    const bytes = await new GLTFExporter().parseAsync(model,{binary:true});
    const link = document.createElement('a');
    link.download = name;
    link.href = URL.createObjectURL(new Blob([bytes],{type:'model/gltf-binary'}));
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href),30000);
  } catch (e) {
    $('status').textContent = 'GLB 导出失败。'+e.message;
  } finally {
    $('glb').disabled = false;
  }
};
$('length').textContent = String(link_mm);
orbit.addEventListener('change',draw);
new ResizeObserver(home).observe($('view'));
$('status').textContent = '';
home();
