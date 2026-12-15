import * as T from "./vendor/three.module.min.js";
import {worlds, earth} from "./expedition.js";
import {group} from "./models.js";

// Seeded surface detail keeps each world recognizable between visits.
function texture(index) {
  let seed = index + 142;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const canvas = document.createElement("canvas");
  canvas.width = 768;
  canvas.height = 384;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = worlds[index].color;
  ctx.fillRect(0,0,768,384);
  const bands = [2,3,4,7,8].includes(index);
  for (let i=0;i<(bands ? 160 : 2100);i++) {
    const x = random()*768, y = random()*384;
    const r = 1+random()**4*20;
    ctx.fillStyle = (random()<.5 ? "rgba(255,245,220," : "rgba(20,20,45,") + random()*.23 + ")";
    if (bands) {
      ctx.beginPath();
      for(let x=0;x<=768;x+=4) ctx.lineTo(x,y+Math.sin(x*.025+i)*2);
      ctx.lineTo(768,y+r*.62);
      ctx.lineTo(0,y+r*.62);
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.arc(x,y,r,0,Math.PI*2);
      ctx.fill();
      if (index===0 || index===6) {
        ctx.strokeStyle="rgba(255,255,255,.22)";
        ctx.stroke();
      }
    }
  }
  if (index===2 || index===4) {
    for(let i=0;i<7;i++) {
      ctx.fillStyle=index===2 ? "rgba(171,58,21,.3)" : "rgba(10,19,90,.3)";
      ctx.beginPath();
      ctx.ellipse(220,242,46-i*5,20-i*2,0,0,Math.PI*2);
      ctx.fill();
    }
  }
  if (index===earth) {
    for(let i=0;i<13;i++) {
      let x=random()*768, y=random()*300+40;
      for(let j=0;j<35;j++) {
        ctx.fillStyle=j%2 ? "#629455" : "#88a55d";
        ctx.beginPath();
        ctx.arc(x,y,random()*24,0,Math.PI*2);
        ctx.fill();
        x+=random()*30-15;
        y+=random()*28-14;
      }
    }
    for(let i=0;i<250;i++) {
      ctx.fillStyle="rgba(255,255,255,.48)";
      ctx.beginPath();
      ctx.ellipse(random()*768,random()*384,random()*65,random()*6,-.18,0,Math.PI*2);
      ctx.fill();
    }
  }
  const map=new T.CanvasTexture(canvas);
  map.colorSpace=T.SRGBColorSpace;
  return map;
}

export function solarSystem(scene) {
  const sky=group(scene);
  const points = [];
  for(let i=0;i<6600;i++) {
    const p = new T.Vector3().randomDirection().multiplyScalar(850+Math.random()*350);
    points.push(p.x,p.y,p.z);
  }
  const geometry = new T.BufferGeometry();
  geometry.setAttribute("position",new T.Float32BufferAttribute(points,3));
  const stars=new T.Points(geometry,new T.PointsMaterial({color:0xcfecff,size:1.7,sizeAttenuation:false}));
  sky.add(stars);
  const locations=[
    [0,0,-105,9],[-83,12,-166,14],[103,16,-254,28],[-172,-12,-315,23],[75,45,-435,19],
    [0,0,36,20],[156,-15,-19,9],[-139,17,4,15],[238,-30,-333,17],[-185,9,-478,7],[45,20,241,39],[148,24,-244,6],[-118,-7,-309,8],
  ];
  const bodies=worlds.map((world,i) => {
    const body=group(sky);
    const [x,y,z,r]=locations[i];
    const map=texture(i);
    body.userData={home:new T.Vector3(x,y,z),r};
    const material=i===10 ? new T.MeshBasicMaterial({map}) : new T.MeshStandardMaterial({map,roughness:1});
    const sphere=new T.Mesh(new T.SphereGeometry(1,64,48),material);
    sphere.rotation.z=.19;
    body.add(sphere);
    if(i===3 || i===8) {
      for(let j=0;j<7;j++) {
        const ring=new T.Mesh(new T.RingGeometry(1.19+j*.105,1.275+j*.105,100),
          new T.MeshBasicMaterial({color:world.color,side:T.DoubleSide,transparent:true,opacity:(.35+j%3*.24)*(i===8?.35:1)}));
        ring.rotation.x=1.26;
        ring.rotation.y=-.23;
        body.add(ring);
      }
    }
    return body;
  });
  function restore() {
    bodies.forEach(b=>{
      b.position.copy(b.userData.home);
      b.scale.setScalar(b.userData.r);
      b.visible=true;
    });
  }
  restore();
  return {sky,bodies,stars,restore};
}
