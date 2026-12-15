import * as T from "./vendor/three.module.min.js";
import {hangar, launchSite, vehicle} from "./models.js";
import {solarSystem} from "./space.js";
import {hardware, parts, ready, required, worlds} from "./expedition.js";
import {cameraDepth, laneWidth} from "./crossing.js";
import {debrisField} from "./debris.js";
import {makePortraits, partCopy} from "./portraits.js";
import {fieldwork,personalize} from "./fieldwork.js";
import {surface} from "./activities.js";
import {updateShip} from "./systems.js";
import {tint} from "./hardware.js";

const v = (x=0,y=0,z=0) => new T.Vector3(x,y,z);
const clamp = T.MathUtils.clamp;
const smooth = x => T.MathUtils.smoothstep(x,0,1);
const night = new T.Color(0x06112a);

export function createView(canvas, save, onArrival, onAttach, onCrossing, rating, onFault, sound, discover) {
  const renderer = new T.WebGLRenderer({canvas,antialias:true,alpha:false});
  renderer.setPixelRatio(Math.min(devicePixelRatio,1.75));
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera(42,1,.05,2000);
  const room = hangar(scene);
  const pad = launchSite(scene);
  const ship = vehicle(scene);
  const fieldScene=fieldwork(scene), style=personalize(ship);
  let trip,job;
  let portrait, placement=null;
  const hologram=new T.MeshPhongMaterial({color:0x76dcff,emissive:0x237cbb,transparent:true,
    opacity:.72,depthWrite:false,depthTest:false});
  function highlight(index,valid=false) {
    if(placement?.index!==index) {
      placement?.model?.removeFromParent();
      placement=null;
      if(index==null) return;
      const slot=ship.slots[index];
      const model=slot ? partCopy(slot) : null;
      if(model) {
        model.traverse(node=>{
          if(node.isMesh) {node.material=hologram;node.renderOrder=5;}
        });
        slot.parent.add(model);
      }
      placement={index,model};
    }
    if(!placement) return;
    placement.valid=valid;
    hologram.color.set(valid?0x88ffbb:0x76dcff);
    hologram.emissive.set(valid?0x279769:0x237cbb);
  }

  function overRocket(x,y) {
    // Project the assembly area at the current zoom, including space for the unfinished engine.
    const [cx,cy]=project(v());
    const scale=cy-project(v(0,1,0))[1];
    const [,top]=project(v(0,3.2+ship.hull.position.y,0));
    const [,bottom]=project(v(0,-2.97+ship.engine.position.y,0));
    if(Math.abs(x-cx)<=Math.max(55,scale*(y>cy?1.53:1.16)) && y>=top-14 && y<=bottom+20) return true;
    // Fins and panels can extend beyond the central drop area when viewed side-on.
    picker.setFromCamera({x:2*x/innerWidth-1,y:1-2*y/innerHeight},camera);
    const wings=ship.slots.slice(3,6).filter(part=>part.visible);
    if(placement?.model) wings.push(placement.model);
    return picker.intersectObjects(wings,true).some(hit=>!hit.object.parent.userData.plume);
  }

  const space = solarSystem(scene);
  const field = debrisField(scene);
  let course=null, replay=null, hudPassed=-1, hudLane=-1;
  const light = new T.DirectionalLight(0xffeed9,2.55);
  light.position.set(-6,8,4);
  const rim = new T.DirectionalLight(0x8fcaff,2.4);
  rim.position.set(3,1,-4);
  const hemi = new T.HemisphereLight(0xcfeaff,0xa39aaa,1.46);
  scene.add(light,rim,hemi);
  const keys = new Set();
  let mode="", paused=false, time=0, last=0, zoom=1, yaw=-.31, tilt=.13, drag;
  let elapsed=0, destination=0, auto=true, free=false, thrust=true, speed=0, distance=0;
  let departing=-1, engineDrag=null;
  const picker=new T.Raycaster();
  let fitting=-1, fitTime=0, attaching=false, orbiting=-1;
  const position=v(), heading=v(), look=v(), up=v(0,1,0), shipAxis=v(0,1,0);
  const right=v(), localUp=v(), tangent=v();
  const exhaust = new T.PointLight(0xff8423,16,7);
  ship.root.add(exhaust);
  exhaust.position.y=-3.7;
  const smoke=Array.from({length:38},(_,i)=>{
    const puff = new T.Mesh(new T.DodecahedronGeometry(1),new T.MeshLambertMaterial({color:0xd8deea}));
    pad.add(puff);
    return puff;
  });
  const streaks = new T.BufferGeometry();
  const vertices=new Float32Array(120*6);
  streaks.setAttribute("position",new T.BufferAttribute(vertices,3));
  const dust = new T.LineSegments(streaks,new T.LineBasicMaterial({color:0xb5e3ff,transparent:true,opacity:.7}));
  dust.frustumCulled=false;
  camera.add(dust);
  scene.add(camera);

  function resize() {
    const w=innerWidth,h=innerHeight;
    renderer.setSize(w,h,false);
    camera.aspect=w/h;
    camera.updateProjectionMatrix();
  }
  resize();
  window.addEventListener("resize",resize);

  function show(next, index=0, sandbox=false) {
    highlight(null);
    const prev=mode;
    mode=next;
    sound(0);
    fieldScene.root.visible=false;
    free=sandbox;
    keys.clear();
    paused=false;
    drag=engineDrag=null;
    room.visible=mode==="build" || mode==="stand";
    field.root.visible=mode==="crossing";
    ship.hull.visible=mode!=="stand";
    replay=null;
    pad.visible=false;
    ship.root.visible=room.visible || mode==="flight" || field.root.visible;
    space.sky.visible=["map","flight","quiz","reward","crossing","operation"].includes(mode);
    space.restore();
    dust.visible=false;
    camera.zoom=1;
    camera.clearViewOffset();
    scene.background=night.clone();
    scene.fog=null;
    ship.root.position.set(0,0,0);
    ship.root.rotation.set(0,0,0);
    ship.root.scale.setScalar(1);
    ship.hull.position.y=ship.engine.position.y=0;
    destination=index;
    exhaust.visible=false;
    ship.flames.forEach(p=>p.visible=false);
    sync();
    if(mode==="stand") {
      yaw=-.24;
      scene.fog=new T.FogExp2(0x142947,.025);
    }
    if(mode==="build") {
      portrait??=makePortraits(renderer,ship.slots);
      scene.fog=new T.FogExp2(0x172d4a,.044);
      if(prev!=="build") { zoom=1; yaw=-.31; tilt=.13; }
    }
    if(mode==="flight") {
      elapsed=0;
      position.set(0,0,0);
      speed=0;
      auto=thrust=true;
      orbiting=departing=-1;
      heading.copy(space.bodies[index].position).normalize();
    }
  }

  function sync(part=-1, mount=false) {
    style.apply(save.program);
    ship.dress();
    ship.slots.forEach((p,i)=>{p.visible=save.fitted[i];p.scale.setScalar(1);});
    if(save.program.engine && ready(save) && mode!=="stand") {
      const {settings}=save.program.engine;
      const options=rating().options;
      ship.dress(options);
      for(const i of hardware) ship.slots[i].visible=!!options[parts[i][3]];
      ship.slots[1].visible=settings.cooling;
      sizeBell(settings,options);
    }
    if(part>=0 || mount) {
      fitting=part;
      attaching=mount;
      fitTime=time;
    }
    ship.flames[0].children.forEach((m,i)=>m.material.color.set((save.fitted[7] ?
      [0x174aff,0x27f2ff,0xffffff] : [0xff6814,0xffbf32,0xfffbed])[i]));
  }

  function project(pos) {
    const p=pos.clone().project(camera);
    return [(p.x+1)*innerWidth/2,(1-p.y)*innerHeight/2,p.z];
  }

  function center(x,y) {
    const w=innerWidth,h=innerHeight;
    camera.setViewOffset(w,h,w/2-x,h/2-y,w,h);
  }

  function build() {
    const narrow = (innerWidth<=720 || innerWidth/innerHeight<=.75) && innerHeight>550;
    const height = innerHeight-(narrow?295:innerHeight<=550?125:178);
    const width = innerWidth-(narrow?15:innerHeight<=550?235:340);
    const span=Math.max(7.65*innerHeight/Math.max(210,height),6.3*innerHeight/Math.max(width,240))/zoom;
    const d=span/ (2*Math.tan(camera.fov*Math.PI/360));
    camera.position.set(0,d*Math.sin(tilt),d*Math.cos(tilt));
    camera.lookAt(0,0,0);
    center(narrow?innerWidth*.5:innerWidth*.5+105,innerHeight*.5-(narrow?59:4));
    ship.root.rotation.y=yaw+(drag || !save.motion ? 0 : Math.sin(time*.45)*.045);
    const anim=save.motion ? 1-smooth((time-fitTime)*1.9) : 0;
    if(!save.mounted) {
      ship.engine.position.y=placement?.index===-1 && placement.valid ? .38 : -.2+(engineDrag?.lift ?? 0);
      ship.hull.position.y=.38;
    } else {
      ship.engine.position.y=attaching ? -anim*.2 : 0;
      ship.hull.position.y=attaching ? anim*.38 : 0;
    }
    ship.slots.forEach((p,i)=>p.scale.setScalar(i===fitting ? 1-anim*.77 : 1));
    camera.updateMatrixWorld();
    ship.root.updateMatrixWorld();
    for(const i of required) {
      const slot=document.getElementById("slot"+i);
      if(!slot) continue;
      const [x,y]=project(ship.slots[i].getWorldPosition(v()));
      slot.style.left=x+"px";
      slot.style.top=(y-(i===14?23:0))+"px";
    }
  }

  function chart() {
    camera.position.set(0,0,12);
    camera.lookAt(0,0,0);
    camera.updateMatrixWorld();
    space.stars.position.copy(camera.position);
    space.bodies.forEach((b,i)=>{
      const el=document.getElementById("world"+i);
      b.visible=!!el;
      if(!el) return;
      const rect=el.getBoundingClientRect();
      const u=24*Math.tan(camera.fov*Math.PI/360)/innerHeight;
      b.position.set((rect.left+rect.width/2-innerWidth/2)*u,(innerHeight/2-rect.top-rect.height/2)*u,0);
      b.scale.setScalar(rect.width*u*(i===3?.32:.424));
    });
  }

  function steer(dx,dy) {
    if(elapsed<5 || paused || mode!=="flight") return;
    auto=false;
    if(orbiting>=0) {
      departing=orbiting;
      thrust=true;
      heading.negate();
      orbiting=-1;
      const visit=document.getElementById("visit");
      if(visit) visit.hidden=true;
    }
    const turn=(save.fitted[3] ? 1.35 : 1)*trip.stats.agility;
    const azimuth=Math.atan2(heading.x,-heading.z)+dx*turn;
    const pitch=clamp(Math.asin(heading.y)+dy*turn,-1.52,1.52);
    heading.set(Math.sin(azimuth)*Math.cos(pitch),Math.sin(pitch),-Math.cos(azimuth)*Math.cos(pitch));
  }

  function setCourse(index) {
    if(orbiting>=0 && orbiting!==index) departing=orbiting;
    destination=index;
    auto=thrust=true;
    orbiting=-1;
  }

  function flight(dt) {
    elapsed+=dt;
    const launch=elapsed<5;
    const burn=elapsed>2 && (launch || (thrust && orbiting<0));
    const f=trip;
    if(launch && auto===f.manual) {
      auto=!f.manual;
      document.querySelector('[data-action="pilot"]').classList.toggle("active",auto);
    }
    updateShip(f,dt,burn,keys.has("Space"),launch,!burn || !f.throttle);
    if(f.fault) {onFault(f.fault);return;}
    const boost=f.boost;
    f.render();
    sound(f.power);
    ship.root.visible=!f.cockpit;
    style.stage.visible=!f.stage||f.separation<1.25;
    style.stage.position.set(f.separation*1.8,-f.separation*8,0);
    style.stage.rotation.z=f.separation*.75;
    const engine=f.stats;
    if(f.samples.length<650 && elapsed>=f.samples.length*.12) {
      f.samples.push([+elapsed.toFixed(2),position.x,launch?f.alt*.05:position.y,position.z,
        Math.round(f.fuel/engine.fuel*100),Math.round(f.heat),f.throttle]);
    }
    const target=space.bodies[destination];
    const label=document.getElementById("stage");
    const hud=document.getElementById("hud");
    const aiming=document.getElementById("aim");
    const dial=document.getElementById("attitude");
    dial.hidden=launch;
    pad.visible=launch;
    space.sky.visible=!launch;
    exhaust.visible=burn&&f.power>0;
    ship.flames.forEach((p,i)=>{
      p.visible=burn&&f.power>0;
      p.scale.y=(i ? .53 : 1)*f.power*(1+.11*Math.sin(time*41));
    });
    dust.visible=!launch && speed>1;
    if(launch) {
      const t=Math.max(0,elapsed-2);
      const alt=f.alt,acceleration=f.acceleration||0;
      ship.root.position.set(f.offset,alt,0);
      ship.root.rotation.z=-f.pitch*Math.PI/180;
      camera.position.set(7,alt+1.9+t*1.75,11+t*1.8);
      camera.position.x+=f.offset;
      camera.lookAt(f.offset,alt,0);
      if(f.cockpit) {
        camera.position.set(f.offset,alt+2,0);
        camera.lookAt(f.offset+Math.sin(f.pitch*Math.PI/180),alt+3,-.35);
      }
      if(save.motion && t>0) camera.position.x+=.055*Math.sin(t*49)*f.power;
      scene.background.set(0x74c6ff).lerp(night,smooth(t/3));
      smoke.forEach((p,i)=>{
        const age=(t+i*.13)%1.9;
        p.visible=t>0;
        p.position.set(Math.sin(i*7)*age*4,age-3,Math.cos(i*7)*age*4);
        p.scale.setScalar(Math.min(1,t*2)*age*1.1);
      });
      label.textContent=elapsed<2 ? Math.ceil(3-elapsed*1.5) : "Liftoff";
      hud.textContent="ALT  "+Math.round(alt)+" m  ·  "+acceleration.toFixed(2)+" m/s² net";
      aiming.hidden=true;
      return;
    }

    scene.background.copy(night);
    const dx=+keys.has("KeyD")-keys.has("KeyA");
    const dy=+keys.has("KeyW")-keys.has("KeyS");
    if(dx || dy) steer(dx*dt*1.55,dy*dt*1.55);
    if(orbiting>=0) {
      // Orbit along a circle perpendicular to the original approach.
      const offset=v().subVectors(position,target.position);
      offset.applyAxisAngle(tangent,dt*.13);
      position.copy(target.position).add(offset);
      heading.copy(offset).normalize().negate();
    }
    look.subVectors(target.position,position);
    distance=look.length()-target.userData.r;
    if(auto && orbiting<0) {
      look.normalize();
      // Skirt another world if it lies between the ship and the selected destination.
      for(const b of space.bodies) {
        if(b===target) continue;
        const toBody=v().subVectors(b.position,position);
        const ahead=toBody.dot(look), radius=b.userData.r+9;
        if(ahead<=0 || ahead>distance || ahead>radius+26) continue;
        const offset=toBody.addScaledVector(look,-ahead);
        if(offset.length()<radius) {
          if(offset.lengthSq()<.001) offset.copy(up);
          look.multiplyScalar(Math.max(1,ahead-radius*.75)).addScaledVector(offset.normalize(),-radius).normalize();
        }
      }
      // A quaternion also turns cleanly when the new bearing is directly behind the ship.
      const q=new T.Quaternion().setFromUnitVectors(heading,look);
      heading.applyQuaternion(new T.Quaternion().slerp(q,Math.min(1,dt*5))).normalize();
    }
    const performance=clamp(engine.vacuum/19838*1000/engine.mass,.55,1.6)*(f.damage?.63:1)*(f.stage?1:.8);
    const velocity=24*performance*(f.throttle/100)*(save.fitted[4]?1.25:1)*(save.fitted[7]?1.3:1)*(boost?(save.fitted[5]?3:2):1);
    const braking=auto ? Math.min(velocity,Math.max(5,(distance-5)*2.3)) : velocity;
    speed=T.MathUtils.damp(speed,burn&&f.throttle?braking:speed,burn?5:.01,dt);
    position.addScaledVector(heading,speed*dt);
    for(const [i,b] of space.bodies.entries()) {
      const away=v().subVectors(position,b.position);
      const gap=away.length()-b.userData.r;
      if(i===departing && gap>8) departing=-1;
      if(orbiting<0 && i!==departing && gap<6.5 && (i===destination || (free && !auto))) {
        if(!free) {onArrival(); return;}
        if(destination!==i) document.querySelector("header h2").textContent=worlds[i].name;
        orbiting=destination=i;
        discover(i);
        tangent.crossVectors(away,Math.abs(away.clone().normalize().y)>.95 ? v(1,0,0) : up).normalize();
        heading.copy(away).normalize().negate();
        thrust=false;
        speed=0;
        auto=true;
      }
      if(gap<6.4) position.copy(b.position).addScaledVector(away.normalize(),b.userData.r+6.4);
    }
    ship.root.position.copy(position);
    ship.root.scale.setScalar(Math.min(.44,camera.aspect*.8));
    right.crossVectors(heading,up).normalize();
    localUp.crossVectors(right,heading).normalize();
    if(orbiting>=0) {
      const alongOrbit=v().crossVectors(heading,tangent);
      ship.root.quaternion.setFromUnitVectors(shipAxis,alongOrbit);
      camera.position.copy(position).addScaledVector(heading,-8).addScaledVector(alongOrbit,-3.5);
      camera.lookAt(position.clone().addScaledVector(heading,2.5));
    } else {
      ship.root.quaternion.setFromUnitVectors(shipAxis,heading);
      camera.position.copy(position).addScaledVector(heading,-7.6).addScaledVector(localUp,2.55);
      camera.lookAt(position.clone().addScaledVector(heading,3.3));
    }
    if(f.cockpit) {
      camera.position.copy(position);
      camera.lookAt(position.clone().add(heading));
    }
    if(save.motion && boost) camera.position.addScaledVector(right,.034*Math.sin(time*55));
    camera.updateMatrixWorld();
    space.stars.position.copy(position);
    if(dust.visible) {
      for(let i=0;i<120;i++) {
        const z=(i*3.437-time*(boost?22:12))%24;
        const a=i*34.23, r=1.4+i%7;
        vertices.set([r*Math.cos(a),r*Math.sin(a),-24-z,r*Math.cos(a),r*Math.sin(a),-24-z+(boost?2:.44)],i*6);
      }
      streaks.attributes.position.needsUpdate=true;
    }
    const [x,y,z]=project(space.bodies[destination].position);
    aiming.hidden=orbiting>=0;
    const bearing=(Math.round(T.MathUtils.radToDeg(Math.atan2(heading.x,-heading.z)))+360)%360;
    dial.style.setProperty("--pitch",Math.asin(heading.y)*34+"px");
    dial.style.setProperty("--bearing",-bearing+"deg");
    document.getElementById("bearing").textContent="HDG "+String(bearing).padStart(3,"0")+"°";
    aiming.style.left=clamp(x,48,innerWidth-48)+"px";
    aiming.style.top=clamp(y,128,innerHeight-150)+"px";
    aiming.classList.toggle("offcourse",z>1 || z<0);
    label.textContent=orbiting>=0 ? worlds[orbiting].name+" orbit" : !thrust ? "Coasting" : auto ? "Autopilot" : "Manual";
    hud.textContent=orbiting>=0 ? "Select Course or steer to leave" : Math.round(speed*100)+" km/s  ·  "+Math.max(0,Math.round((distance-6.5)*100))+" km left";
    const pilot=document.querySelector('[data-action="pilot"]');
    pilot.classList.toggle("active",auto);
    const power=document.querySelector('[data-action="thrust"]');
    power.classList.toggle("active",thrust);
    document.querySelectorAll(".marker").forEach(el=>{
      const i=+el.dataset.id;
      const [x,y,z]=project(space.bodies[i].position);
      el.hidden=orbiting>=0 || i===destination || z>1 || z<0 || x<35 || x>innerWidth-35 || y<108 || y>innerHeight-130;
      el.style.left=x+"px";
      el.style.top=y+"px";
    });
  }

  function preview(settings,items) {
    replay=null;
    const options=Object.fromEntries(items.map(item=>[item.slot,{...item,color:tint(item)}]));
    if(!settings.cooling) delete options.channels;
    ship.dress(options);
    ship.slots.forEach((p,i)=>p.visible=required.includes(i) || (hardware.includes(i) &&
      !!options[parts[i][3]]));
    ship.slots[1].visible=settings.cooling;
    ship.flames[0].visible=exhaust.visible=false;
    sizeBell(settings,options);
    ship.flames[0].children.forEach((m,i)=>m.material.color.set([0xff6814,0xffbf32,0xfffbed][i]));
  }

  function sizeBell(settings,options) {
    ship.slots[2].scale.x=ship.slots[2].scale.z=Math.sqrt(settings.ratio/8);
    ship.slots[10].scale.x=ship.slots[10].scale.z=
      ship.slots[2].scale.x*Math.sqrt((options.extension?.value || 2)/2);
  }

  function stand() {
    const mobile=innerWidth<=850 && innerHeight>550;
    const extent=mobile ? Math.max(4,innerHeight/57) : Math.max(5,3.3*innerHeight/(innerWidth*.39));
    const d=extent/(2*Math.tan(camera.fov*Math.PI/360));
    camera.position.set(0,d*.1,d);
    camera.lookAt(0,0,0);
    center(innerWidth*.5,mobile?161:innerHeight*.47);
    ship.root.position.y=2.28;
    ship.root.rotation.y=yaw+(save.motion?Math.sin(time*.65)*.09:0);
    let level=0;
    if(replay) {
      const t=(time-replay.start)/1.6;
      const k=replay.time.findIndex(s=>s>=t);
      if(k>=0) level=Math.max(0,replay.trace[k]/22);
      else replay=null;
    }
    exhaust.visible=ship.flames[0].visible=level>.01;
    ship.flames[0].scale.y=level*(.95+.05*Math.sin(time*35));
  }

  function crossing(dt) {
    const state=course.tick(dt);
    const gates=worlds[destination].gates;
    if(state) {onCrossing(state);return;}
    space.bodies.forEach((b,i)=>{
      b.visible=i===destination;
      b.position.set(17,9,-82);
      b.scale.setScalar(28);
    });
    // Widen the lens on phones to keep the same flyby distance.
    const zoom=Math.min(1,camera.aspect*.78);
    if(camera.zoom!==zoom) {
      camera.zoom=zoom;
      camera.updateProjectionMatrix();
    }
    camera.position.set(0,4.6+(1-zoom)*4,cameraDepth);
    camera.lookAt(0,.25,-7);
    space.stars.position.copy(camera.position);
    ship.root.position.set(course.x*laneWidth,0,0);
    ship.root.scale.setScalar(.39);
    ship.root.rotation.set(-Math.PI/2,(course.x-course.lane)*.33,0);
    ship.flames.forEach(f=>{f.visible=true;f.scale.y=.43;});
    field.draw(course,gates);
    const cleared=course.passed===gates.length;
    const clock=document.getElementById("gateTime");
    const seconds=cleared?"":course.seconds.toFixed(1)+" s";
    if(clock.textContent!==seconds) clock.textContent=seconds;
    if(hudPassed!==course.passed || hudLane!==course.lane) {
      hudPassed=course.passed;
      hudLane=course.lane;
      document.querySelector(".crossControls").inert=cleared;
      document.getElementById("gateCount").textContent="Gap "+Math.min(hudPassed+1,gates.length)+" / "+gates.length;
      document.getElementById("gap").textContent=cleared?"All clear":["Left","Center","Right"][course.next+1];
      document.querySelectorAll(".lane").forEach((e,i)=>{
        e.classList.toggle("clear",cleared || i===course.next+1);
        e.classList.toggle("here",i===hudLane+1);
      });
    }
  }

  function tick(now) {
    const dt=Math.min(mode==="crossing" ? .1 : .05,(now-last)/1000);
    last=now;
    requestAnimationFrame(tick);
    if(paused || mode==="menu" || !mode) return;
    time+=dt;
    if(mode==="build") build();
    if(mode==="map") chart();
    if(mode==="stand") stand();
    if(mode==="crossing" && course) crossing(dt);
    if(mode==="flight") flight(dt);
    if(mode==="operation" && job) {
      job.frame(dt);
      if(mode==="operation" && (surface.includes(job.kind) || ["entry","venus"].includes(job.kind))) {
        fieldScene.root.visible=true;
        fieldScene.draw(job,ship,camera,space,destination);
        sound(job.firing?.8:job.kind==="entry"?.32:0);
      }
    }
    if(mode==="quiz" || mode==="reward" || mode==="operation"&&!fieldScene.root.visible) {
      camera.position.set(0,0,12);
      camera.lookAt(0,0,0);
      space.bodies.forEach((b,i)=>{
        b.visible=i===destination;
        b.position.set(-4,0,0);
        b.scale.setScalar(3.5);
      });
    }
    if(save.motion && space.sky.visible) space.bodies.forEach(b=>b.children[0].rotation.y+=dt*.085);
    renderer.render(scene,camera);
  }
  requestAnimationFrame(tick);
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    if(mode==="build" && !save.mounted && ready(save)) {
      picker.setFromCamera({x:2*e.clientX/innerWidth-1,y:1-2*e.clientY/innerHeight},camera);
      if(picker.intersectObject(ship.engine,true).length) {
        const pixelsPerUnit=project(v())[1]-project(up)[1];
        engineDrag={start:e.clientY,scale:pixelsPerUnit,lift:0};
        return;
      }
    }
    drag=[e.clientX,e.clientY];
  };
  canvas.onpointerup=canvas.onpointercancel=e=>{
    if(e.type==="pointerup" && engineDrag?.lift>.25) {
      onAttach();
      // The player has already lifted the engine, so skip the button-driven animation.
      attaching=false;
    }
    drag=engineDrag=null;
  };
  canvas.onpointermove=e=>{
    if(engineDrag) {
      engineDrag.lift=clamp((engineDrag.start-e.clientY)/engineDrag.scale,0,.58);
      return;
    }
    if(!drag) return;
    const dx=e.clientX-drag[0], dy=e.clientY-drag[1];
    if(mode==="crossing") {
      if(Math.abs(dx)>30) course.move(Math.sign(dx));
      else drag[0]-=dx;
    } else if(mode==="stand") yaw+=dx*.012;
    else if(mode==="build") {
      yaw+=dx*.012;
      tilt=clamp(tilt+dy*.005,-.22,.39);
    } else if(mode==="flight") steer(dx*.006,-dy*.006);
    drag=[e.clientX,e.clientY];
  };
  function magnify(delta) { zoom=clamp(zoom+delta,.74,1.55); }
  canvas.onwheel=e=>{ if(mode==="build") magnify(-Math.sign(e.deltaY)*.08); };
  return {
    show,sync,keys,magnify,setCourse,preview,highlight,overRocket,
    portrait(index) {return portrait(index);},
    replay(run) {replay={...run,start:time};},
    crossing(run) {course=run;hudPassed=hudLane=-1;},
    takeoff(f) {trip=f;},
    operation(a) {job=a;},
    pause(value) {paused=value;keys.clear();if(value) sound(0);},
    get destination() {return destination;},
    get ready() {return elapsed>=5;},
    get orbiting() {return orbiting;},
    togglePilot() {
      if(elapsed<5) {
        trip.manual=!trip.manual;
        auto=!trip.manual;
        document.querySelector('[data-action="pilot"]').classList.toggle("active",auto);
        return;
      }
      if(orbiting>=0) steer(0,0);
      else auto=!auto;
    },
    toggleThrust() {
      if(elapsed<5) return;
      if(orbiting>=0) steer(0,0);
      else thrust=!thrust;
    },
    home() {yaw=-.31;tilt=.13;zoom=1;},
  };
}
