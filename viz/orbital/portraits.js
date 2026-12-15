import * as T from "./vendor/three.module.min.js";
import {required} from "./expedition.js";

// Keep the tray, the moving thumbnail and the installed part on the same geometry.
export function partCopy(slot) {
  const model=slot.clone();
  model.visible=true;
  model.scale.setScalar(1);
  const exhaust=[];
  model.traverse(child=>{if(child.userData.plume) exhaust.push(child);});
  for(const flame of exhaust) flame.removeFromParent();
  return model;
}

function portrait(slots,i) {
  const pivot=new T.Group();
  if(i===slots.length) {
    for(const index of required) pivot.add(partCopy(slots[index]));
  } else {
    const model=partCopy(slots[i]);
    // Bring paired hardware together for the close-up, leaving its flight spacing unchanged.
    if(i===3 || i===4 || i===5) {
      const inset={3:.65,4:.67,5:1.04}[i];
      model.children[0].position.x+=inset;
      model.children[1].position.x-=inset;
    }
    pivot.add(model);
  }
  pivot.rotation.y=i===15?-.85:[4,5,8,11].includes(i)?-.25:-.46;
  pivot.rotation.x=[9,12,14].includes(i) ? .67 : i===2 ? -.32 : i===10 ? -.19 : .34;
  const bounds=new T.Box3().setFromObject(pivot,true);
  const size=bounds.getSize(new T.Vector3());
  const scale=1.83/Math.max(size.x,size.y);
  pivot.scale.setScalar(scale);
  pivot.position.copy(bounds.getCenter(new T.Vector3())).multiplyScalar(-scale);
  return pivot;
}

// Draw the entire sheet in one offscreen pass and reuse it for every hangar visit.
export function makePortraits(renderer,slots) {
  const size=160, columns=5, rows=Math.ceil((slots.length+1)/columns);
  const w=columns*size,h=rows*size;
  const target=new T.WebGLRenderTarget(w,h,{samples:4});
  target.texture.colorSpace=T.SRGBColorSpace;
  const scene=new T.Scene();
  const camera=new T.OrthographicCamera(0,columns*2,rows*2,0,.1,40);
  camera.position.z=15;
  const light=new T.DirectionalLight(0xfff4df,3.15), rim=new T.DirectionalLight(0xa4daff,3.7);
  light.position.set(-3,6,4);
  rim.position.set(4,2,-3);
  scene.add(light,rim,new T.HemisphereLight(0xf1faff,0xc7ccff,1.8));
  for(let i=0;i<=slots.length;i++) {
    const model=portrait(slots,i);
    model.position.x+=2*(i%columns)+1;
    model.position.y+=2*(rows-1-Math.floor(i/columns))+1;
    scene.add(model);
  }
  const pixels=new Uint8Array(w*h*4);
  const color=renderer.getClearColor(new T.Color()),alpha=renderer.getClearAlpha();
  renderer.setRenderTarget(target);
  renderer.setClearColor(0,0);
  renderer.render(scene,camera);
  renderer.readRenderTargetPixels(target,0,0,w,h,pixels);
  renderer.setRenderTarget(null);
  renderer.setClearColor(color,alpha);
  target.dispose();
  const canvas=document.createElement("canvas");
  canvas.width=w;
  canvas.height=h;
  const ctx=canvas.getContext("2d"), image=ctx.createImageData(w,h);
  for(let i=0;i<h;i++) image.data.set(pixels.subarray(i*w*4,(i+1)*w*4),(h-i-1)*w*4);
  ctx.putImageData(image,0,0);
  const sheet=canvas.toDataURL();
  document.documentElement.style.setProperty("--part-sheet","url("+sheet+")");
  return index=>{
    const n=index<0?slots.length:index;
    const x=100*(n%columns)/(columns-1), y=100*Math.floor(n/columns)/(rows-1);
    return `<span class="partIcon" aria-hidden="true"><i style="background-position:${x}% ${y}%;background-size:${columns*100}% ${rows*100}%"></i></span>`;
  };
}
