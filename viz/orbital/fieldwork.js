import * as T from "./vendor/three.module.min.js";
import {group} from "./models.js";
import {paints} from "./program.js";

const white=0xe3ecf2,blue=0x204d96,orange=0xff721d,iron=0x24354a,amber=0xffbd55;
const mats=new Map();
function piece(parent,geo,c,x,y,z) {
  if(!mats.has(c)) mats.set(c,new T.MeshStandardMaterial({color:c,roughness:.72}));
  const obj=new T.Mesh(geo,mats.get(c));obj.position.set(x,y,z);parent.add(obj);return obj;
}
const box=(p,c,x,y,z,w,h,d)=>piece(p,new T.BoxGeometry(w,h,d),c,x,y,z);
const tube=(p,c,x,y,z,r,h,r2=r)=>piece(p,new T.CylinderGeometry(r,r2,h,24),c,x,y,z);
const ball=(p,c,x,y,z,r)=>piece(p,new T.SphereGeometry(r,20,14),c,x,y,z);
function panel(p,x,y,z) {
  box(p,white,x,y,z,2.6,1.28,.13);
  for(let i=-2;i<=2;i++) for(const side of [-1,1]) box(p,blue,x+i*.49,y+.3*side,z+.076,.455,.56,.05);
}
function person(p) {
  box(p,iron,0,0,-.23,.52,.8,.38);
  box(p,white,0,0,0,.6,.77,.4);
  box(p,blue,0,.06,.23,.34,.23,.08);
  ball(p,white,0,.68,0,.405);
  ball(p,0xe68920,0,.69,.18,.32);
  return [-1,1].map(d=>{
    const arm=group(p,d*.32,.25);
    tube(arm,white,0,-.28,0,.13,.68);
    ball(arm,iron,0,-.65,0,.123);
    tube(p,white,d*.18,-.62,0,.147,.63);
    box(p,iron,d*.18,-.98,.06,.28,.19,.43);
    return arm;
  });
}

export function fieldwork(scene) {
  const root=group(scene), ground=group(root);
  const floor=box(ground,white,0,-.35,-12,84,.65,65);
  const rocks=[];
  for(let i=1;i<105;i++) {
    const x=23*Math.sin(i*54.31),z=-1.4-(i*9.83)%24;
    const rock=piece(ground,new T.IcosahedronGeometry(1),white,x,-.18,z);
    rock.scale.set(1.25,.36+Math.abs(z)*.129,1).multiplyScalar(.4+(i*.71)%1.2);
    rock.rotation.y=i;
    rocks.push(rock);
  }
  const cracks=group(ground);
  for(let i=0;i<25;i++) box(cracks,blue,Math.sin(i*.8)*2+3,-.012,4-i*.63,.14,.02,1.65).rotation.y=-Math.cos(i*.8)*1.12;
  const rig=group(root),target=group(root),rover=group(rig),drone=group(rig),station=group(target);
  const astronaut=group(rig),pilot=group(target),arms=person(astronaut),stranded=person(pilot);
  const wheels=[],rotors=[];
  box(rover,white,0,.61,0,1.78,.58,1.2);
  box(rover,amber,0,.9,0,1.6,.15,1.1);
  tube(rover,iron,.57,1.24,0,.062,.69);
  box(rover,white,.57,1.59,0,.54,.3,.34);
  for(const d of [-1,1]) {
    for(const i of [-1,0,1]) {
      const wheel=group(rover,i*.76,.31,d*.65);
      tube(wheel,iron,0,0,0,.335,.27).rotation.x=Math.PI/2;
      tube(wheel,white,0,0,d*.13,.19,.07).rotation.x=Math.PI/2;
      box(wheel,orange,0,0,d*.175,.25,.07,.05);
      wheels.push(wheel);
    }
    for(const z of [-1,1]) {
      const rotor=group(drone,d*.92,.28,z*.59);
      tube(rotor,iron,0,0,0,.1,.33);
      box(rotor,white,0,.19,0,1.38,.035,.15);
      rotors.push(rotor);
    }
    box(drone,iron,0,.13,d*.59,2,.12,.09);
    box(station,iron,d*2.6,0,0,5,.21,.22);
    panel(station,d*3.4,.03,0);
  }
  box(drone,amber,0,0,0,1.18,.48,1.48);
  ball(drone,iron,0,-.22,.44,.26);
  tube(station,white,0,0,0,.87,2.45);
  tube(station,iron,0,1.33,0,.74,.33);
  tube(station,blue,0,0,0,.91,.46);
  const pad=group(target);
  tube(pad,iron,0,.01,0,2,.14);
  tube(pad,amber,0,.1,0,1.85,.065);
  tube(pad,iron,0,.16,0,1.6,.065);
  const marker=new T.Mesh(new T.TorusGeometry(1,.057,8,48),new T.MeshBasicMaterial({color:0x5cffe5}));
  target.add(marker);
  const chute=group(rig);
  piece(chute,new T.SphereGeometry(2.9,32,16,0,Math.PI*2,0,Math.PI/2),orange,0,3,0).scale.y=.54;
  for(let i=0;i<8;i++) {
    const line=group(chute);line.rotation.y=i*Math.PI/4;
    tube(line,white,1.42,1.53,0,.023,4).rotation.z=-.77;
  }
  const trail=group(rig);
  for(let i=0;i<35;i++) tube(trail,i%2?orange:amber,Math.sin(i)*.79,1.7,Math.cos(i)*.79,.01,3,.09);
  root.visible=false;
  function draw(a,ship,camera,space,index) {
    const {t,kind,x,y,tx,ty}=a;
    const drive=kind==="mars"||kind==="europa",fly=kind==="titan",land=kind==="moon";
    const dock=kind==="dock",eva=kind==="rescue",entry=kind==="entry",venus=kind==="venus";
    ground.visible=drive||land||fly;
    cracks.visible=kind==="europa";
    const colors=kind==="mars"?[0xa74b2b,0x803622]:fly?[0x8f6635,0x785024]:land?[0x696f83,0x585d70]:[0x88a7bf,0xbcd6e4];
    floor.material.color.set(colors[0]);
    rocks[0].material.color.set(colors[1]);
    rover.visible=drive;drone.visible=fly;station.visible=dock;astronaut.visible=pilot.visible=eva;
    pad.visible=land;
    target.visible=drive||fly||land||dock||eva;
    target.position.set(tx,dock?1.2:eva?1:ty,0);
    marker.position.y=dock?1.6:drive?.16:land?.27:0;
    marker.rotation.x=land||drive||dock?-Math.PI/2:0;
    marker.scale.setScalar((land?1.76:1)+Math.sin(t*4)*.07);
    rig.position.set(x,drive?0:eva?y*.7+1:fly?y:0,0);
    if(venus||entry) rig.position.set(0,entry?4:1+Math.min(4,y*.005),0);
    chute.visible=venus&&a.shield;
    trail.visible=entry;
    trail.rotation.z=-(a.angle||0)*.01;
    trail.children.forEach((m,i)=>m.scale.y=.3+a.heat*.011+Math.sin(t*13+i)*.18);
    wheels.forEach(w=>w.rotation.z=-x*3);
    rotors.forEach((r,i)=>r.rotation.y=t*(i%2?39:-39));
    drone.rotation.z=-a.vx*.04;
    astronaut.rotation.z=-a.vx*.12;
    pilot.rotation.z=t*.4;
    for(const [i,d] of [-1,1].entries()) {
      arms[i].rotation.z=d*(.72+.27*Math.sin(t*3));
      stranded[i].rotation.z=d*(1.7+.45*Math.sin(t*6));
    }
    ship.root.visible=!(eva||drive||fly);
    ship.root.scale.setScalar(land?.44:.33);
    ship.root.rotation.set(0,-.21,entry?Math.PI-a.angle*.01:0);
    ship.root.position.set(x,land?1.5+y*.29:dock?3.85+y*.52:4,0);
    if(entry||venus) ship.root.position.copy(rig.position);
    ship.flames[0].visible=!!a.firing;
    ship.flames[0].scale.y=.49;
    const distance=Math.max(land?24:21,23/camera.aspect);
    camera.position.set(0,7,distance);
    camera.lookAt(0,land?5:drive?2:4,0);
    space.stars.position.copy(camera.position);
    space.bodies.forEach((b,i)=>{
      b.visible=i===(land?5:kind==="europa"?2:index);
      b.position.set(ground.visible?15:0,ground.visible?15:-41,-54);
      b.scale.setScalar(ground.visible?6:46);
      if(ground.visible&&i===index) b.visible=false;
    });
    scene.background.set(kind==="mars"?0x873b28:fly||venus?0x886035:entry?0x265989:0x06112a);
    if(entry&&a.flight.motion) camera.position.x+=.06*Math.sin(t*58);
  }
  // The terrain has independent colors so its palette never tints the vehicle.
  floor.material=floor.material.clone();
  const rockMaterial=rocks[0].material.clone();
  rocks.forEach(r=>r.material=rockMaterial);
  return {root,draw};
}

export function personalize(ship) {
  const paint=new T.MeshStandardMaterial({roughness:.4,metalness:.19});
  ship.hull.traverse(m=>{
    if(m.isMesh && m.material.color.getHex()===0xff5414) m.material=paint;
  });
  const badge=group(ship.hull,-.04,-.31,.9);
  box(badge,iron,0,0,0,.66,.4,.06);
  const bands=group(badge),star=group(badge),orbit=group(badge);
  for(let i=-1;i<=1;i++) box(bands,white,i*.15,0,.04,.08,.28,.03).rotation.z=-.3;
  for(let i=0;i<3;i++) box(star,amber,0,0,.04,.07,.32,.04).rotation.z=i*Math.PI/3;
  piece(orbit,new T.TorusGeometry(.135,.018,6,32),white,0,0,.04).scale.y=.65;
  ball(orbit,amber,.1,.06,.05,.046);
  const frame=group(ship.hull);
  for(const d of [-1,1]) {
    tube(frame,white,d*.83,-.25,-.26,.235,1.45);
    tube(frame,blue,d*.83,.54,-.26,.065,.23,.235);
  }
  const stage=group(ship.root);
  tube(stage,iron,0,-3.12,0,.78,.7,.95);
  tube(stage,amber,0,-3.05,0,.85,.14);
  tube(stage,iron,0,-3.69,0,.47,.51,.74);
  stage.visible=false;
  return {stage,apply(p){
    paint.color.set(paints[p.paint]);
    ship.hull.scale.x=ship.hull.scale.z=[1,1.06,.88][p.frame];
    frame.visible=p.frame===1;
    [bands,star,orbit].forEach((b,i)=>b.visible=i===p.flag);
    stage.visible=false;
  }};
}
