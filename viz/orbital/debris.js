import * as T from "./vendor/three.module.min.js";
import {cameraDepth, laneWidth, rowDepth, rowSpacing} from "./crossing.js";
import {missions} from "./expedition.js";
import {group} from "./models.js";

// Distort shared vertices identically so the facets stay joined as the rock tumbles.
function asteroid(seed) {
  const shape=new T.IcosahedronGeometry(1,1);
  const p=shape.attributes.position;
  for(let i=0;i<p.count;i++) {
    const x=p.getX(i), y=p.getY(i), z=p.getZ(i);
    const r=1+.15*Math.sin(4*x+seed)*Math.cos(5*z-2*y)+.12*Math.sin(5*y+3*z+seed);
    p.setXYZ(i,x*r,y*r*.86,z*r*.94);
  }
  shape.computeVertexNormals();
  return shape;
}

const horizon=90;
const maxRows=Math.max(...missions.map(m=>m.gates?.length??0));
const extent=maxRows*rowSpacing+horizon;
const smooth=T.MathUtils.smoothstep;

export function debrisField(scene) {
  const root=group(scene);
  root.visible=false;
  const shapes=[asteroid(2),asteroid(5),asteroid(9)];
  const ice=new T.MeshStandardMaterial({color:0xb4d6ea,flatShading:true,roughness:.72});
  const stone=new T.MeshStandardMaterial({color:0x8095ab,flatShading:true,roughness:.91});
  const hoop=new T.TorusGeometry(1.58,.052,6,56);
  const path=new T.MeshBasicMaterial({color:0x428da8,transparent:true,opacity:.45});
  for(const lane of [-1,0,1]) {
    const stripe=new T.Mesh(new T.BoxGeometry(.042,.042,82),path);
    stripe.position.set(lane*laneWidth,-1.65,-35);
    root.add(stripe);
  }

  // Each row keeps its own shape, spin and position, including after the score changes.
  const rows=Array.from({length:maxRows},(_,index)=>{
    const row=group(root);
    const amber=new T.MeshBasicMaterial({color:0xff9446,transparent:true,depthWrite:false});
    const mint=new T.MeshBasicMaterial({color:0x4cffe1,transparent:true,depthWrite:false});
    const cells=[-1,0,1].map(lane=>{
      const n=index*3+lane+1;
      const halo=new T.Mesh(hoop,mint);
      halo.position.x=lane*laneWidth;
      row.add(halo);
      const chunk=group(row,halo.position.x);
      const body=new T.Mesh(shapes[n%3],ice);
      body.scale.set(1.19,1.31,.95);
      chunk.add(body);
      for(let j=0;j<3;j++) {
        const chip=new T.Mesh(shapes[(n+j)%3],stone);
        const angle=j*2.21+n;
        chip.position.set(1.16*Math.cos(angle),1.15*Math.sin(angle),.3*Math.sin(5*n+j));
        chip.scale.setScalar(.16+.09*j);
        chunk.add(chip);
      }
      return {lane,chunk,halo,n};
    });
    return {row,cells,amber,mint};
  });

  // Populate the full route once. Draw the visible slice in three batches.
  let seed=7907;
  const random=()=>(seed=seed*16807%2147483647)/2147483647;
  const piece=new T.Object3D();
  const belt=shapes.map(shape=>{
    const rocks=Array.from({length:350},(_,i)=>{
      const near=i%4===0;
      const size=near ? .32+random()*.86 : .11+random()**2*1.35;
      const x=(random()<.5?-1:1)*(near?6.1+size+random()*3:10+random()*32);
      const y=near?random()*7-2.7:random()*7-4+.065*x;
      return {x,y,start:cameraDepth-random()*(extent+cameraDepth),size,
        spin:(random()<.5?-1:1)*(.16+random()*.57),angle:random()*6.28};
    });
    const mesh=new T.InstancedMesh(shape,stone,rocks.length);
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
    mesh.frustumCulled=false;
    root.add(mesh);
    return {rocks,mesh};
  });

  return {root,draw(course,gates) {
    const {distance,elapsed}=course;
    rows.forEach(({row,cells,amber,mint},index)=>{
      const z=rowDepth(distance,index);
      row.visible=index<gates.length && z>-horizon && z<cameraDepth+2;
      if(!row.visible) return;
      row.position.z=z;
      const emergence=smooth(z,-horizon,-59);
      amber.opacity=mint.opacity=emergence*(1-smooth(z,0,3.5));
      for(const {lane,chunk,halo,n} of cells) {
        chunk.visible=lane!==gates[index];
        halo.material=chunk.visible?amber:mint;
        halo.visible=amber.opacity>0;
        chunk.scale.setScalar(emergence);
        chunk.rotation.set(n+elapsed*(.21+n%4*.07),n*.83+elapsed*(n%2 ? .55 : -.45),elapsed*.23+n);
      }
    });
    for(const {mesh,rocks} of belt) {
      let count=0;
      for(const rock of rocks) {
        const z=rock.start+distance;
        if(z<=-horizon || z>cameraDepth+2) continue;
        const {x,y,size,spin,angle}=rock;
        piece.position.set(x,y,z);
        piece.rotation.set(angle+elapsed*spin,angle*.7+elapsed*spin*.47,angle*.52-elapsed*spin*.36);
        piece.scale.setScalar(size*smooth(z,-horizon,-62));
        piece.updateMatrix();
        mesh.setMatrixAt(count++,piece.matrix);
      }
      mesh.count=count;
      mesh.instanceMatrix.needsUpdate=true;
    }
  }};
}
