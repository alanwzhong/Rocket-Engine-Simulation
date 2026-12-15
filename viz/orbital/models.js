import * as T from "./vendor/three.module.min.js";

const alloy = 0xd9e5ef, orange = 0xff5414, steel = 0x40526a, dark = 0x182941, gold = 0xffac37;
const materials = new Map();

function surface(color) {
  if (color.isMaterial) return color;
  if (!materials.has(color)) materials.set(color, new T.MeshStandardMaterial({
    color, roughness: .47, metalness: color === steel || color === dark ? .55 : .14,
  }));
  return materials.get(color);
}

export function group(parent, x = 0, y = 0, z = 0) {
  const g = new T.Group();
  parent.add(g);
  g.position.set(x,y,z);
  return g;
}

function mesh(parent, geometry, color, x, y, z) {
  const obj = new T.Mesh(geometry, surface(color));
  obj.position.set(x,y,z);
  parent.add(obj);
  return obj;
}

function tube(parent, y, top, base, h, color, x = 0, z = 0) {
  return mesh(parent, new T.CylinderGeometry(top,base,h,48), color, x,y,z);
}

// Open fittings keep their hollow silhouette when seen from above or below in the tray.
function sleeve(parent,y,top,base,h,wall,color) {
  const edge=Math.min(.009,h*.15);
  const profile=[[base,-h/2+edge],[top,h/2-edge],[top-edge,h/2],[top-wall,h/2],
    [top-wall,h/2-edge],[base-wall,-h/2+edge],[base-wall,-h/2],[base-edge,-h/2],[base,-h/2+edge]];
  return mesh(parent,new T.LatheGeometry(profile.map(([r,z])=>new T.Vector2(r,z)),48),color,0,y,0);
}

function block(parent, x, y, z, w, h, d, color) {
  return mesh(parent, new T.BoxGeometry(w,h,d), color, x,y,z);
}

function glow(color) {
  return new T.MeshBasicMaterial({color});
}

function cap(parent, y, size) {
  const points = [[.73,0],[.69,.16],[.56,.48],[.36,.8],[.14,1.04],[.04,1.09],[0,1.1]];
  mesh(parent, new T.LatheGeometry(points.map(([x,h]) => new T.Vector2(x*size,h*size)),48),orange,0,y,0);
}

function plume(parent, y, scale) {
  const p = group(parent,0,y,0);
  p.userData.plume=true;
  p.scale.setScalar(scale);
  for (const [r,h,color,opacity] of [[.46,2.5,0xff6814,.46],[.37,2.2,0xffbf32,.85],[.29,1.85,0xfffbed,1]]) {
    tube(p,-h/2,r,.01,h,new T.MeshBasicMaterial({color,transparent:true,opacity,depthWrite:false}));
  }
  return p;
}

export function vehicle(scene) {
  const root = group(scene);
  const hull = group(root);
  const engine = group(root);
  const slots = [group(engine,0,-1.42),group(engine,0,-1.97),group(engine,0,-2.48),
    ...Array.from({length:5}, () => group(hull)),
    ...Array.from({length:5}, () => group(engine)),
    group(engine,-.83,-1.39,.12),group(engine,0,-1.22),group(engine,.83,-1.4,.12)];
  tube(hull,.05,.88,.88,2.44,alloy);
  tube(hull,1.68,.73,.88,.85,alloy);
  cap(hull,2.1,1);
  for (const [y,r,h,c] of [[2.1,.742,.055,steel],[1.2,.89,.28,orange],[.99,.89,.035,dark],
    [.15,.889,.025,steel],[-.87,.89,.27,orange],[-1.1,.896,.14,steel],[-1.19,.77,.09,dark]]) {
    tube(hull,y,r,r,h,c);
  }
  for (let i = 0; i < 20; i++) {
    const rail = group(hull);
    rail.rotation.y = i*Math.PI/10;
    for (const y of [-.67,.24,1.19]) {
      block(rail,0,y,.881,.035,.035,.018,steel);
    }
    if (i%5 === 2) block(rail,0,-.25,.88,.055,1.65,.045,alloy);
    if (i%2 === 0) block(rail,0,-1.1,.888,.13,.13,.035,dark);
  }
  for (const angle of [0,Math.PI]) {
    const window = group(hull,0,.66);
    window.rotation.y = angle;
    for (const [r,z,col] of [[.36,.827,steel],[.313,.87,alloy],[.28,.9,dark],[.248,.92,0x0486cd]]) {
      tube(window,0,r,r,.064,col,0,z).rotation.x = Math.PI/2;
    }
    mesh(window,new T.SphereGeometry(.24,32,14),new T.MeshPhongMaterial({
      color:0x008add,shininess:100,specular:0xffffff,
    }),0,0,.94).scale.z=.41;
    for (let i=0;i<10;i++) {
      mesh(window,new T.SphereGeometry(.016,8,6),dark,.324*Math.sin(i*.628),.324*Math.cos(i*.628),.9);
    }
    for (let i=-1;i<=1;i++) block(window,i*.14,-.96,.88,.078,.38,.035,orange).rotation.z=-.34;
  }

  const [core,cooling,bell,fins,boosters,panels,antenna,ion] = slots;
  tube(core,0,.71,.56,.52,steel);
  tube(core,.18,.74,.74,.11,orange);
  tube(core,-.22,.65,.65,.1,dark);
  for (let i=0;i<14;i++) {
    const pipe = group(core);
    pipe.rotation.y=i*Math.PI/7;
    tube(pipe,0,.053,.053,.33,i%2 ? gold : alloy,0,.644).rotation.x=.18;
  }
  tube(core,-.55,.49,.34,.59,dark);
  for (let i=-2;i<=2;i++) sleeve(cooling,i*.096,.574+i*.02,.574+i*.02,.066,.104,i===0 ? glow(0x39e9fc) : 0x219ecc);
  sleeve(bell,.02,.345,.65,.71,.05,steel);
  for (let i=0;i<4;i++) sleeve(bell,.24-i*.14,.406+i*.06,.422+i*.06,.038,.032,alloy);
  sleeve(bell,-.325,.668,.668,.083,.08,dark);
  sleeve(bell,-.37,.614,.614,.018,.035,orange);

  const flames = [plume(bell,-.38,1)];
  for (const side of [-1,1]) {
    const fin = new T.Shape();
    fin.moveTo(.75,.04);
    fin.bezierCurveTo(1.65,-.88,1.72,-1.29,1.77,-2.16);
    fin.lineTo(1.5,-2.12);
    fin.quadraticCurveTo(1.38,-1.56,.74,-1.39);
    fin.closePath();
    const blade = mesh(fins,new T.ExtrudeGeometry(fin,{depth:.14,bevelThickness:.04,bevelSize:.04,bevelSegments:3}),orange,0,0,-.07);
    blade.scale.x = side;
    const pod = group(boosters,side*1.06,-.43,.32);
    cap(pod,.97,.43);
    tube(pod,0,.31,.31,1.95,alloy);
    tube(pod,-.59,.32,.32,.24,orange);
    tube(pod,-1,.325,.325,.14,dark);
    tube(pod,-1.21,.17,.29,.32,steel);
    flames.push(plume(pod,-1.37,.53));
    const wing = group(panels,side*1.68,.34,-.32);
    block(wing,0,0,0,1.95,.06,.09,steel);
    block(wing,side*.33,0,0,1.57,.87,.1,alloy);
    for (let a=-2;a<=2;a++) for (let b=-1;b<=1;b++) {
      block(wing,side*.33+a*.30,b*.27,0,.28,.245,.12,0x2348a5);
    }
  }
  tube(antenna,1.82,.034,.049,1.87,alloy,.86);
  tube(antenna,1.06,.08,.14,.27,steel,.86);
  tube(antenna,2.61,.098,.069,.13,gold,.86);
  mesh(antenna,new T.SphereGeometry(.12,16,12),glow(0xff3530),.86,2.76,0);
  sleeve(ion,-2.78,.69,.69,.14,.092,glow(0x54f5ff));
  const [impeller,film,extension,bearings,insert,pump,injector,valves]=slots.slice(8);
  tube(pump,0,.29,.29,.53,steel);
  tube(pump,-.25,.32,.32,.1,alloy);
  tube(pump,.225,.32,.32,.1,orange);
  tube(pump,0,.2,.2,.26,alloy,0,.22).rotation.x=Math.PI/2;
  tube(pump,0,.14,.14,.28,dark,0,.23).rotation.x=Math.PI/2;
  tube(injector,0,.8,.8,.088,gold);
  tube(injector,.044,.69,.69,.008,steel);
  for(let i=0;i<19;i++) {
    const r=i<12?.54:i<18?.28:0, a=i*Math.PI/(i<12?6:3);
    tube(injector,.052,.068,.068,.02,gold,r*Math.cos(a),r*Math.sin(a));
    tube(injector,.064,.042,.042,.008,dark,r*Math.cos(a),r*Math.sin(a));
  }
  for(let i=0;i<12;i++) {
    const port=group(injector);
    port.rotation.y=Math.PI*i/6;
    block(port,0,0,.8,.09,.09,.06,steel);
  }
  for(const side of [-1,1]) {
    tube(valves,0,.102,.102,.57,alloy,side*.06,side*.14);
    tube(valves,.06,.15,.15,.2,side===1?orange:0x2999ee,side*.06,side*.14);
    tube(valves,-.31,.064,.064,.53,steel,-.18,side*.14).rotation.z=Math.PI/2;
  }
  tube(impeller,-1.39,.153,.153,.08,gold,-.83,.51).rotation.x=Math.PI/2;
  for(let i=0;i<6;i++) block(impeller,-.83,-1.39,.56,.026,.27,.03,steel).rotation.z=i*Math.PI/6;
  sleeve(film,-1.72,.72,.72,.09,.127,0x13b7ee);
  sleeve(extension,-2.94,.69,.88,.25,.069,steel);
  sleeve(extension,-3.07,.9,.9,.066,.095,gold);
  tube(bearings,-1.39,.22,.22,.1,orange,-.83,.48).rotation.x=Math.PI/2;
  tube(bearings,-1.39,.16,.16,.11,dark,-.83,.48).rotation.x=Math.PI/2;
  for(let i=0;i<10;i++) {
    const a=i*Math.PI/5;
    mesh(bearings,new T.SphereGeometry(.027,10,8),alloy,-.83+.186*Math.cos(a),-1.39+.186*Math.sin(a),.535);
  }
  sleeve(insert,-1.28,.82,.82,.046,.128,glow(0x9ffdef));
  for(const [ring,y,r] of [[film,-1.72,.72],[insert,-1.28,.82],[ion,-2.78,.69]]) {
    for(let i=0;i<12;i++) {
      const a=i*Math.PI/6;
      tube(ring,y+.01,.032,.032,.135,ring===ion?steel:alloy,r*.94*Math.cos(a),r*.94*Math.sin(a));
    }
  }
  // Test sleeves and bands live outside the flight inventory and are hidden on leaving the stand.
  const liner=group(engine),channels=group(engine),valveSet=group(engine);
  tube(liner,-1.58,.73,.72,.09,alloy);
  tube(liner,-1.34,.76,.76,.05,alloy);
  for(let i=-2;i<=2;i++) tube(channels,-1.97+i*.096,.59+i*.02,.59+i*.02,.055,alloy);
  for(const side of [-1,1]) {
    tube(valveSet,-1.34,.158,.158,.115,alloy,.83+side*.06,.12+side*.14);
  }
  const labParts={liner,channels,valves:valveSet};
  const accents={pump:impeller.children[0],film:film.children[0],extension:extension.children[1],
    bearings:bearings.children[0],injector:insert.children[0]};
  const stockMaterials=new Map(Object.values(accents).map(m=>[m,m.material]));
  function dress(options={}) {
    for(const [mesh,original] of stockMaterials) mesh.material=original;
    for(const [slot,part] of Object.entries(labParts)) {
      part.visible=!!options[slot];
      if(part.visible) part.children.forEach(m=>m.material=surface(options[slot].color));
    }
    for(const [slot,mesh] of Object.entries(accents)) {
      if(options[slot]) mesh.material=surface(options[slot].color);
    }
  }
  dress();
  return {root,hull,engine,slots,flames,dress};
}

export function hangar(scene) {
  const room=group(scene);
  const light=glow(0xb9eeff), amber=glow(0xffb652);
  block(room,0,-3.54,0,50,.3,45,0x213348);
  block(room,0,3,-10,42,18,.4,0x30435a);
  for (let i=-9;i<=9;i++) {
    block(room,i*2,3,-9.6,.16,18,.3,0x182b40);
    block(room,i*2,-3.38,0,.025,.01,38,steel);
    block(room,0,-3.38,i*2,38,.01,.025,steel);
    if (Math.abs(i)>1) {
      block(room,i*2,4,-9.35,1.62,.17,.18,light);
      block(room,i*2,1,-9.35,1.44,2.45,.18,0x46617e);
      block(room,i*2,1,-9.2,.06,2.45,.18,steel);
    }
  }
  for (let i=0;i<16;i++) block(room,0,-3+i*.49,-9,6,.47,.3,0x425876);
  for (const side of [-1,1]) {
    for (let i=0;i<5;i++) {
      const x=side*(3.22+4.1*i);
      block(room,x,2,-8.5,.45,13,.8,steel);
      block(room,x,1,-8,.09,8,.08,light);
      for(let j=0;j<3;j++) block(room,x,-2.7+j*.45,-8,.49,.21,.09,gold);
    }
    for (let i=0;i<4;i++) {
      block(room,side*6.2,4.7,1-i*4,.35,.19,3.5,light);
      block(room,side*6.2,1,1-i*4,.24,8,.24,steel);
    }
    block(room,side*6,-1.06,-6,5.5,.28,1.6,dark);
    block(room,side*6,-.26,-5.24,5.5,.07,.07,gold);
    for(let i=0;i<12;i++) block(room,side*(3.3+i*.49),-.6,-5.24,.044,.72,.044,steel);
  }
  block(room,0,4.69,-7,24,.42,.56,0xc47728);
  for(let i=-7;i<=7;i++) block(room,i*1.5,4.69,-6.7,.8,.09,.03,amber);
  tube(room,-3.25,3.22,3.45,.28,dark);
  tube(room,-3.082,3.1,3.1,.07,steel);
  for (const r of [1.53,2.73,3.13]) {
    mesh(room,new T.TorusGeometry(r,.027,8,100),r===3.13 ? amber : alloy,0,-3.03,0).rotation.x=Math.PI/2;
  }
  for (let i=0;i<48;i++) {
    const mark=group(room,0,-3.031);
    mark.rotation.y=i*Math.PI/24;
    block(mark,0,0,2.92,.19,.024,.26,i%2 ? dark : gold).rotation.y=.25;
  }
  return room;
}

export function launchSite(scene) {
  const pad=group(scene);
  const land=0x62995d;
  tube(pad,-3.89,300,300,1,land);
  tube(pad,-3.19,4,4.7,.51,steel);
  block(pad,0,-3.36,0,9,.04,120,0x728594);
  for(let i=0;i<36;i++) {
    const a = i*2.4, r=62+25*Math.sin(i*3.7);
    mesh(pad,new T.ConeGeometry(15,9+i%9,7),i%2 ? 0x608379 : 0x6f9272,r*Math.cos(a),-1,r*Math.sin(a));
    const cloud=group(pad,40*Math.cos(a),9+i%7*4,40*Math.sin(a));
    for(let j=-1;j<=1;j++) {
      mesh(cloud,new T.DodecahedronGeometry(3-Math.abs(j)),alloy,j*3,0,0).scale.y=.5;
    }
  }
  for(const side of [-1,1]) {
    for(let i=0;i<6;i++) {
      block(pad,side*(7+i*3),-2,-16,2.8,3+i%3,4,alloy);
      block(pad,side*(7+i*3),-1.7,-13.94,2.4,.45,.1,steel);
    }
    block(pad,side*3.25,1,-2,.22,9,.22,orange);
    for(let i=0;i<8;i++) block(pad,side*3.25,i-2,-2,.4,.12,.4,alloy);
  }
  return pad;
}
