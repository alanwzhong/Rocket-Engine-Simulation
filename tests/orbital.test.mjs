import assert from "node:assert/strict";
import test from "node:test";
import {crossing} from "../viz/orbital/crossing.js";
import {attempt, available, canFly, fit, loadProgress, missions, mount, required, worlds} from "../viz/orbital/expedition.js";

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
