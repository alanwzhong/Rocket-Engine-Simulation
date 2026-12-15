import assert from "node:assert/strict";
import test from "node:test";
import {activities, activity, interact, orbitData, updateActivity} from "../viz/orbital/activities.js";
import {prepare, preview, tunePower} from "../viz/orbital/briefings.js";
import {cameraDepth, crossing, rowDepth, rowSpacing} from "../viz/orbital/crossing.js";
import {attempt, available, canFly, fit, loadProgress, missions, mount, required, worlds} from "../viz/orbital/expedition.js";
import {blueprint, debrief, diagnose, fitTest, loadDesign, newProgram, research, vehicleStats} from "../viz/orbital/program.js";
import {newFlight, updateShip} from "../viz/orbital/systems.js";

function assembled() {
  const save = loadProgress();
  for (const part of required) assert.ok(fit(save, part));
  assert.ok(mount(save));
  return save;
}

test("removing any engine component requires refitting and remounting", () => {
  assert.equal(required.length, 6);
  for (const i of required) {
    const save = assembled();
    assert.ok(canFly(save, 0, false));
    fit(save, i, false);
    assert.equal(save.mounted, false);
    assert.equal(mount(save), false);
    assert.equal(canFly(save, 0, false), false);
    fit(save, i);
    assert.equal(canFly(save, 0, false), false);
    assert.ok(mount(save));
  }
});

test("the entire science sequence gates each new part, including after reloading", () => {
  let save = assembled();
  assert.equal(missions.length, 10);
  for (const [i, mission] of missions.entries()) {
    assert.equal(canFly(save, i, true), false);
    assert.equal(canFly(save, i + 1, false), false);
    assert.equal(fit(save, mission.reward), false);
    const quiz = attempt(save, i);
    assert.equal(mission.questions.length, 2);
    for (const q of mission.questions) {
      assert.ok(q.hint && q.fact && q.answers[q.correct]);
      assert.equal(quiz.question, q);
      assert.equal(quiz.answer((q.correct + 1) % 3), false);
      assert.equal(save.completed, i);
      assert.ok(quiz.answer(q.correct));
    }
    assert.equal(save.completed, i + 1);
    assert.ok(fit(save, mission.reward));
    const replay = attempt(save, i);
    for (const q of mission.questions) assert.ok(replay.answer(q.correct));
    assert.equal(save.completed, i + 1);
    save = loadProgress(JSON.parse(JSON.stringify(save)));
    assert.ok(save.fitted[mission.reward]);
  }
  assert.ok(worlds.every((_, i) => canFly(save, i, true)));
  assert.equal(canFly(save, worlds.length, true), false);
  assert.equal(canFly(save, missions.length, false), false);
});

test("legacy mounted builds, upgrades and sandbox access survive migration", () => {
  const migrated = loadProgress({completed:5, mounted:true, fitted:Array(8).fill(true)});
  assert.ok(migrated.mounted && canFly(migrated, 10, true));
  assert.ok(available(migrated, 7));
  assert.ok(loadProgress(migrated).fitted[7]);
  assert.equal(canFly(loadProgress({...migrated,legacy:0}), 0, true), false);
});

test("invalid saves cannot install locked upgrades or mount a partial engine", () => {
  for (const input of [null, {}, {completed: -1, mounted: true, fitted: [true, false, true, true]}]) {
    const save = loadProgress(input);
    assert.equal(save.mounted, false);
    assert.equal(save.fitted[3], false);
    assert.equal(canFly(save, 0, true), false);
  }
});

test("crossings punish missed gaps and can be cleared with discrete moves on both speeds", () => {
  for (const [index, {gates}] of missions.entries()) {
    if (!gates) continue;
    const idle = crossing(gates, index);
    assert.equal(idle.tick(4), "hit");
    for (const slow of [false, true]) {
      const run = crossing(gates, index, slow);
      let result;
      for (let frame=0; frame<2000 && !result; frame++) {
        run.move(Math.sign(run.next-run.lane));
        result=run.tick(1/30);
      }
      assert.equal(result, "clear");
      assert.equal(run.passed, gates.length);
    }
  }
});

test("the tray respects campaign rewards and only replaces parts in their own slot", async () => {
  const {readFile} = await import("node:fs/promises");
  const {inventory, replaceItem} = await import("../viz/orbital/hardware.js");
  const catalog = JSON.parse(await readFile(new URL("../game/stand_parts.json", import.meta.url), "utf8"));
  const save = assembled();
  const items = inventory(catalog, save);
  assert.equal(items.size, 24);
  assert.equal([...items.values()].filter(item=>!item.unlock).length, 19);
  const initial = ["pump_eco","film_light"];
  assert.equal(replaceItem(items,initial,"pump_sport","film"), initial);
  assert.equal(replaceItem(items,initial,"pump","pump"), initial);
  const next = replaceItem(items,initial,"pump_sport","pump");
  assert.deepEqual(next, ["pump_sport","film_light"]);
  assert.deepEqual(initial, ["pump_eco","film_light"]);
  save.completed = 1;
  assert.deepEqual(replaceItem(inventory(catalog,save),next,"pump","pump"), ["pump","film_light"]);
  save.completed = missions.length;
  assert.ok([...inventory(catalog,save).values()].every(item=>!item.unlock));
});

test("every hangar thumbnail has visible hardware and leaves the original model untouched", async () => {
  const {Scene, Box3} = await import("../viz/orbital/vendor/three.module.min.js");
  const {vehicle} = await import("../viz/orbital/models.js");
  const {partCopy} = await import("../viz/orbital/portraits.js");
  const ship = vehicle(new Scene());
  for(const i of [...required,...missions.map(m=>m.reward)]) {
    const original = ship.slots[i];
    original.visible = false;
    original.scale.setScalar(.3);
    const preview = partCopy(original);
    assert.equal(preview.visible,true);
    assert.equal(preview.scale.x,1);
    assert.equal(new Box3().setFromObject(preview).isEmpty(),false);
    preview.traverse(node=>assert.ok(!node.userData.plume));
    assert.equal(original.visible,false);
    assert.equal(original.scale.x,.3);
  }
  assert.ok(ship.flames.every(flame=>flame.parent));
});

test("asteroids advance continuously through each gap and beyond the chase camera", async () => {
  const {Scene, Matrix4} = await import("../viz/orbital/vendor/three.module.min.js");
  const {debrisField} = await import("../viz/orbital/debris.js");
  const field = debrisField(new Scene());
  const rows = field.root.children.filter(child=>child.isGroup);
  const belt = field.root.children.filter(child=>child.isInstancedMesh);
  assert.ok(belt.length);
  const matrix = new Matrix4();
  const gates = missions[3].gates;
  for(const slow of [false,true]) {
    const run = crossing(gates,3,slow);
    const speed = rowSpacing/run.seconds;
    let previous = new Map(), result, seenPastCamera = 0;
    for(let frame=0;frame<1200 && !result;frame++) {
      const dt = [1/60,1/30,1/45,.075][frame%4];
      if(run.next!==undefined) run.move(Math.sign(run.next-run.lane));
      result = run.tick(dt);
      field.draw(run,gates);
      for(let i=0;i<gates.length;i++) {
        const z = rowDepth(run.distance,i);
        if(z>=0 && z<=cameraDepth) {
          assert.ok(rows[i].visible);
          assert.equal(rows[i].position.z,z);
        }
        if(z>cameraDepth && rows[i].visible) seenPastCamera |= 1<<i;
      }
      // Track individual rocks by their lateral coordinates as the visible set changes.
      const current = new Map();
      for(const batch of belt) for(let i=0;i<batch.count;i++) {
        batch.getMatrixAt(i,matrix);
        const [x,y,z] = matrix.elements.slice(12,15);
        const key = x+","+y;
        if(previous.has(key)) assert.ok(Math.abs(z-previous.get(key)-speed*dt)<.00002);
        else if(frame>0) assert.ok(z<-85);
        current.set(key,z);
      }
      for(const [key,z] of previous) if(!current.has(key)) assert.ok(z>cameraDepth);
      previous = current;
    }
    assert.equal(result,"clear");
    assert.equal(seenPastCamera,(1<<gates.length)-1);
  }
});

const engine = {thrust:17546, isp:277.6, vacuum:19838, vacIsp:314, pump:80, drop:4.77, wall:759, limit:800};
const pilot = (completed=0) => ({...assembled(), completed, program:newProgram(undefined, completed)});

test("a tested design survives edits, blueprint restore and a saved game round trip", () => {
  const save = pilot(1);
  const settings = {upgrades:["pump", "film_light"], fuel:"methane", cooling:true};
  fitTest(save, {flight:engine, settings});
  assert.ok(save.fitted[8]);
  assert.equal(save.fitted[9], false); // The light variant and mission reward are distinct.
  settings.upgrades.length = 0;
  const design = blueprint(save);
  save.program.engine.settings.fuel = "hydrogen";
  save.program.name = "Replacement";
  fit(save, 0, false);
  loadDesign(save, design);
  assert.equal(save.program.name, "Pioneer");
  assert.ok(save.mounted);
  const data = JSON.parse(JSON.stringify(save));
  const restored = {...loadProgress(data), program:newProgram(data.program)};
  assert.equal(restored.program.engine.settings.fuel, "methane");
  assert.deepEqual(restored.program.engine.settings.upgrades, ["pump", "film_light"]);
  assert.equal(vehicleStats(restored, {}).vacIsp, engine.vacIsp);
  assert.equal(restored.program.science, 2);
});

test("cargo and hardware shift balance and affect steering and liftoff", () => {
  const save = pilot(10);
  const empty = vehicleStats(save, engine);
  const cargo = vehicleStats(save, engine, 2);
  assert.equal(empty.mass, 1000);
  assert.equal(empty.balance, 0);
  assert.equal(cargo.mass, empty.mass + 130);
  assert.ok(cargo.balance > 0 && cargo.twr < empty.twr && cargo.agility < empty.agility);
  fit(save, 8);
  const upgraded = vehicleStats(save, engine);
  assert.ok(upgraded.balance < 0);
  fitTest(save, {flight:engine, settings:{upgrades:["pump"]}});
  assert.equal(vehicleStats(save, engine).mass, upgraded.mass);
});

test("research checks prerequisites and balances before charging once", () => {
  const save = pilot(3);
  const p = save.program;
  const initial = vehicleStats(save, engine);
  assert.equal(research(p, 2), false);
  assert.ok(research(p, 0));
  assert.equal(research(p, 0), false);
  p.credits = 179;
  assert.equal(research(p, 2), false);
  assert.equal(p.science, 5);
  p.credits++;
  assert.ok(research(p, 2));
  assert.equal(p.credits, 0);
  assert.equal(p.science, 3);
  const upgraded = vehicleStats(save, engine);
  assert.ok(upgraded.agility > initial.agility);
  assert.equal(upgraded.fuel, initial.fuel * 1.25);
});

test("manual pitch and staging, automatic staging and a failed liftoff", () => {
  const stats = vehicleStats(pilot(), engine);
  const auto = newFlight(stats, 0);
  const manual = {...newFlight(stats, 0), manual:true, pitch:22};
  const idle = {...newFlight(stats, 0), throttle:0};
  for (const f of [auto, manual, idle]) {
    for (let i=0; i<301; i++) updateShip(f, 1/60, i>=120, false, i<300, false);
  }
  assert.ok(auto.stage && auto.alt > manual.alt && manual.alt > 0);
  assert.ok(!manual.stage && manual.offset > auto.offset);
  assert.ok(manual.fuel < auto.fuel);
  assert.match(idle.fault, /No liftoff/);
});

test("boost recharges without rapid cycling, and a damaged pump can recover while coasting", () => {
  const f = {...newFlight(vehicleStats(pilot(), engine), 1), alt:20, charge:7, heat:99};
  updateShip(f, .05, true, true, false, false);
  assert.ok(f.damage && !f.boost);
  for (let i=0; i<55; i++) updateShip(f, .05, false, false, false, true);
  assert.ok(f.damage && f.charge>35);
  updateShip(f, .05, true, true, false, false);
  assert.ok(f.boost);
  for (let i=0; i<100; i++) updateShip(f, .05, false, false, false, true);
  assert.ok(!f.damage && f.peak>=98 && !f.fault);
  assert.equal(debrief(pilot(), f, true).stars, 2);
});

test("exhaustion and thermal faults end campaign flights while sandbox keeps flying", () => {
  const stats = vehicleStats(pilot(), engine);
  for (const sandbox of [false, true]) {
    const f = {...newFlight(stats, 0, -1, sandbox), fuel:.01};
    updateShip(f, .05, true, true, false, false);
    assert.equal(!!f.fault, !sandbox);
    assert.equal(f.fuel, sandbox ? .01 : 0);
    const hot = {...newFlight(stats, 0, -1, sandbox), heat:120};
    updateShip(hot, .05, true, true, false, false);
    assert.equal(!!hot.fault, !sandbox);
  }
});

test("contract payouts preserve campaign progress, personal best and the twenty-flight log", () => {
  const save = pilot();
  const f = newFlight(vehicleStats(save, engine, 0), 5, 0);
  const first = debrief(save, f, false);
  const improved = debrief(save, f, true);
  assert.equal(first.stars, 2);
  assert.equal(improved.stars, 3);
  assert.equal(improved.science, 1);
  assert.ok(improved.credits < first.credits);
  f.fuel = 20;
  for(let i=0; i<21; i++) assert.equal(debrief(save, f, true, 1).stars, 1);
  assert.equal(save.completed, 0);
  assert.equal(save.program.log.length, 20);
  assert.equal(save.program.stars.c0, 3);
  assert.deepEqual(save.program.contracts, [0]);
  assert.deepEqual(save.program.discoveries, [5]);
});

for (const kind of Object.keys(activities)) {
  test(kind + " demonstration finishes at both 20 and 60 frames per second", () => {
    for (const fps of [20,60]) {
      const a = activity(kind, newFlight(vehicleStats(pilot(), engine), 0), true);
      for (let i=0; i<fps*30 && !a.done && !a.failed; i++) updateActivity(a, 1/fps);
      assert.equal(a.failed, "");
      assert.ok(a.done && !a.precise);
    }
  });
}

test("unbraked landings and premature parachute deployment have recoverable failures", () => {
  const moon = activity("moon");
  for (let i=0; i<600; i++) updateActivity(moon, 1/60);
  assert.match(moon.failed, /contact speed/);
  const venus = activity("venus");
  interact(venus);
  assert.match(venus.failed, /load limit/);
  assert.equal(activity("venus").failed, "");
});

test("manual sampling requires a new site and a plane change has a real timing window", () => {
  const rover = activity("mars");
  updateActivity(rover, .05);
  rover.x = rover.tx;
  interact(rover);
  interact(rover);
  assert.equal(rover.count, 1);
  const flight = newFlight(vehicleStats(pilot(), engine), 8);
  const plane = activity("plane", flight);
  plane.angle = 60;
  assert.equal(orbitData(plane).ok, false);
  plane.t = Math.PI/1.05;
  assert.equal(orbitData(plane).ok, true);
  interact(plane);
  interact(plane);
  assert.equal(flight.fuel, 96);
});

test("a higher vacuum specific impulse lowers the required upper-stage propellant fraction", () => {
  const f = newFlight(vehicleStats(pilot(), engine), 9);
  const a = activity("reserve", f);
  const before = orbitData(a).goal;
  f.stats.vacIsp = 400;
  assert.ok(orbitData(a).goal < before);
  a.percent = 61;
  assert.equal(orbitData(a).ok, false);
  a.percent = Math.ceil(orbitData(a).goal);
  interact(a);
  assert.ok(a.burn);
  assert.equal(f.fuel, f.stats.fuel);
});

test("diagnostic rewards require matching conditions and pay once per fault", () => {
  const p = newProgram();
  const run = {settings:{fuel:"methane", altitude:20}, values:{thrust:17.5, wallLimit:800, wall:760}};
  diagnose(p, 0, run);
  assert.equal(p.science, 0);
  run.settings.altitude = 0;
  diagnose(p, 0, run);
  diagnose(p, 0, run);
  assert.equal(p.science, 1);
  run.values = {exit:108, ambient:101};
  diagnose(p, 1, run);
  run.values = {thrust:18.1, pump:96};
  diagnose(p, 2, run);
  assert.equal(p.science, 2);
  run.values.pump = 90;
  diagnose(p, 2, run);
  assert.equal(p.science, 3);
});

test("mass and balance affect lane changes while even a heavy build can clear every field", () => {
  const save = pilot(10);
  save.program.frame = 1;
  save.fitted.fill(true);
  const heavy = vehicleStats(save, engine);
  const scout = crossing([1], 3);
  const loaded = crossing([1], 3, false, heavy.agility);
  for (const run of [scout, loaded]) {
    run.move(1);
    run.tick(.1);
  }
  assert.ok(loaded.x < scout.x);
  for (const [i, {gates}] of missions.entries()) {
    if (!gates) continue;
    const run = crossing(gates, i, false, heavy.agility);
    let outcome;
    for (let frame=0; frame<1200 && !outcome; frame++) {
      if (run.next!==undefined) run.move(Math.sign(run.next-run.lane));
      outcome = run.tick(.05);
    }
    assert.equal(outcome, "clear");
  }
});

test("Neptune rehearsal keeps a 100 W budget and transfers settings without starting the clock", () => {
  const plan = prepare("power");
  tunePower(plan, "cool", 80);
  assert.equal(plan.throttle, 20);
  assert.match(preview(plan), /upload stalled/);
  tunePower(plan, "throttle", 35);
  assert.equal(plan.cool, 65);
  tunePower(plan, "cool", 30);
  assert.match(preview(plan), /Science 35 W · cabin steady/);
  const run = Object.assign(activity("power"), plan);
  assert.equal(run.t, 0);
  for(let i=0; i<360; i++) updateActivity(run, .05);
  assert.ok(run.done && !run.failed);
  assert.equal(run.heat, 60);
});

test("Earth rehearsal forecasts agree with constant-angle descents", () => {
  for(const angle of [8, 14, 16, 24, 37, 38, 55]) {
    const plan = prepare("entry", {angle});
    const run = Object.assign(activity("entry"), plan);
    for(let i=0; i<1300; i++) updateActivity(run, 1/60);
    if(run.done) {
      // The live run finishes on the next frame, while the preview uses continuous time.
      const forecast = preview(plan).match(/final heat (\d+)%/);
      assert.ok(forecast && Math.abs(Number(forecast[1])-run.heat)<1);
    } else if(run.failed.includes("overheated")) assert.match(preview(plan), /Too steep/);
    else {
      assert.match(run.failed, /skipped/);
      assert.match(preview(plan), /Too shallow/);
    }
  }
});
