// Score each row at the ship, then let it keep travelling past the chase camera.
export const rowSpacing=30;
export const cameraDepth=12;
export const laneWidth=3.7;
export const rowDepth=(distance,index)=>distance-(index+1)*rowSpacing;

export function crossing(gates, mission, assist=false, agility=1) {
  const spacing=(3.25-mission*.105)*(assist?1.6:1);
  const speed=rowSpacing/spacing;
  let lane=0, x=0, passed=0, elapsed=0, result=null;
  return {
    get x() {return x;},
    get lane() {return lane;},
    get passed() {return passed;},
    get seconds() {return passed===gates.length?0:Math.max(0,(passed+1)*spacing-elapsed);},
    get distance() {return elapsed*speed;},
    get elapsed() {return elapsed;},
    get next() {return gates[passed];},
    move(value) {
      if(!result && passed<gates.length) lane=Math.max(-1,Math.min(1,lane+value));
    },
    tick(dt) {
      if(result) return result;
      elapsed+=dt;
      x+=Math.sign(lane-x)*Math.min(Math.abs(lane-x),dt*3.2*agility);
      if(passed===gates.length) {
        if(rowDepth(elapsed*speed,passed-1)>cameraDepth+2) result="clear";
        return result;
      }
      if(elapsed>=(passed+1)*spacing) {
        if(Math.abs(x-gates[passed])>.38) result="hit";
        else passed++;
      }
      return result;
    },
  };
}
