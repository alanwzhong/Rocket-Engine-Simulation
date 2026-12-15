// Each obstacle row crosses the ship's plane once. Integrate lateral travel before scoring it.
export function crossing(gates, mission, assist=false) {
  const spacing=(3.25-mission*.105)*(assist?1.6:1);
  let lane=0, x=0, passed=0, remaining=spacing, result=null;
  return {
    get x() {return x;},
    get lane() {return lane;},
    get passed() {return passed;},
    get seconds() {return remaining;},
    get fraction() {return remaining/spacing;},
    get next() {return gates[passed];},
    move(value) {if(!result) lane=Math.max(-1,Math.min(1,lane+value));},
    tick(dt) {
      if(result) return result;
      x+=Math.sign(lane-x)*Math.min(Math.abs(lane-x),dt*3.2);
      remaining-=dt;
      if(remaining<=0) {
        if(Math.abs(x-gates[passed])>.38) result="hit";
        else if(++passed===gates.length) result="clear";
        else remaining+=spacing;
      }
      return result;
    },
  };
}
