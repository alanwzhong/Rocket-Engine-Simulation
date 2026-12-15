import {activity} from "./activities.js";

export const briefings={
  power:{
    goal:"Upload 100 data units in 18 seconds. Keep cabin heat between 30% and 85%.",
    context:"Neptune receives little sunlight. On the night side, the battery supplies just 100 W to share among three systems.",
    controls:"The heater offsets heat loss at 35 W. The radio sends data. Science instruments use the remaining watts to collect it. If either radio or science gets too little power, the upload slows.",
    cue:"If cabin heat rises, lower the heater. If the upload stalls, check how much power is left for science.",
  },
  entry:{
    goal:"Finish the descent in 20 seconds without exceeding 100% shield heat.",
    context:"Earth’s atmosphere slows the capsule. Air compressed in front of it heats up, and the heat shield protects the crew.",
    controls:"A larger entry angle makes the descent steeper and faster. The shield heats up faster, too. A shallow angle gives it more time to cool, but you can skip out of the atmosphere.",
    cue:"If heat climbs too quickly, lower the angle. If descent progress lags, raise it a little.",
  },
};

export function briefingText(kind) {
  const b=briefings[kind];
  return `<p><strong>${b.goal}</strong></p><p>${b.context}</p><p>${b.controls}</p><p>${b.cue}</p>`;
}

// Share the live controls' keys and ranges. Only the chosen settings carry into the timed run.
export function prepare(kind,prior) {
  const {throttle,cool,angle}=activity(kind);
  return kind==="power"?{throttle:prior?.throttle??throttle,cool:prior?.cool??cool}:{angle:prior?.angle??angle};
}

export function tunePower(settings,key,value) {
  settings[key]=value;
  if(settings.throttle+settings.cool>100) settings[key==="cool"?"throttle":"cool"]=100-value;
}

export function preview(settings) {
  if("angle" in settings) {
    const seconds=300/settings.angle;
    const heat=28+140-8.4*seconds;
    if(seconds>20) return "Too shallow · descent would take "+seconds.toFixed(1)+" s";
    if(heat>100) return "Too steep · the shield would overheat";
    return `Estimated descent ${seconds.toFixed(1)} s · final heat ${Math.round(heat)}%`;
  }
  const science=100-settings.throttle-settings.cool;
  const drift=settings.throttle-35;
  return `Science ${science} W · cabin ${drift>0?"warming":drift<0?"cooling":"steady"} · ${!science||!settings.cool?"upload stalled":science<settings.cool*1.3?"collection limits upload":"radio limits upload"}`;
}
