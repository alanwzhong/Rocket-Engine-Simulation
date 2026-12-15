import * as T from "./vendor/three.module.min.js";
import {group} from "./models.js";

export function debrisField(scene) {
  const root=group(scene);
  root.visible=false;
  const rock=new T.DodecahedronGeometry(1,0);
  const ice=new T.MeshStandardMaterial({color:0x91bed8,flatShading:true,roughness:.36});
  const amber=new T.MeshBasicMaterial({color:0xff9446});
  const mint=new T.MeshBasicMaterial({color:0x4cffe1});
  const path=new T.MeshBasicMaterial({color:0x428da8,transparent:true,opacity:.45});
  const rows=Array.from({length:3},()=>[-1,0,1].map(lane=>{
    const cell=group(root,lane*3.7,0);
    const chunk=group(cell);
    for(let i=0;i<5;i++) {
      const b=new T.Mesh(rock,ice);
      b.position.set(Math.sin(i*2.4)*.64,Math.cos(i*2.4)*.74,Math.sin(i)*.45);
      b.scale.set(.85,.94,.76);
      b.rotation.set(i,i*.9,0);
      chunk.add(b);
    }
    const halo=new T.Mesh(new T.TorusGeometry(1.58,.052,6,48),mint);
    cell.add(halo);
    return {lane,cell,chunk,halo};
  }));
  for(const lane of [-1,0,1]) {
    const stripe=new T.Mesh(new T.BoxGeometry(.042,.042,69),path);
    stripe.position.set(lane*3.7,-1.65,-33);
    root.add(stripe);
  }
  const belt=new T.InstancedMesh(rock,ice,300);
  const piece=new T.Object3D();
  for(let i=0;i<300;i++) {
    piece.position.set((i%2?1:-1)*(7+(i*7.13)%33),Math.sin(i)*2.6-1,-(i*12.31)%67);
    piece.rotation.set(i,i*2,0);
    piece.scale.setScalar(.16+(i*.327)%1);
    piece.updateMatrix();
    belt.setMatrixAt(i,piece.matrix);
  }
  root.add(belt);
  return {root,draw(course,gates,time) {
    rows.forEach((row,k)=>row.forEach(({lane,cell,chunk,halo})=>{
      const clear=gates[course.passed+k];
      cell.visible=clear!==undefined;
      cell.position.z=-20*(course.fraction+k);
      chunk.visible=lane!==clear;
      chunk.rotation.set(time*.3+lane,time*.21,time*.33);
      halo.material=chunk.visible?amber:mint;
    }));
    belt.position.z=(time*6)%6;
  }};
}
