import assert from "node:assert/strict";
import test from "node:test";
import {answer, canFly, fit, loadProgress, missions, mount, worlds} from "../viz/orbital/expedition.js";

function assembled() {
  const save = loadProgress();
  for (let i = 0; i < 3; i++) assert.ok(fit(save, i));
  assert.ok(mount(save));
  return save;
}

test("a complete mounted engine is required and removing any engine part detaches it", () => {
  for (let i = 0; i < 3; i++) {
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

test("every destination gates its own reward and sandbox survives a reload", () => {
  let save = assembled();
  for (const [i, mission] of missions.entries()) {
    assert.equal(canFly(save, i, true), false);
    assert.equal(canFly(save, i + 1, false), false);
    assert.equal(fit(save, i + 3), false);
    assert.equal(answer(save, i, (mission.correct + 1) % 3), false);
    assert.equal(save.completed, i);
    assert.ok(answer(save, i, mission.correct));
    assert.ok(answer(save, i, mission.correct));
    assert.equal(save.completed, i + 1);
    assert.ok(fit(save, i + 3));
    save = loadProgress(JSON.parse(JSON.stringify(save)));
    assert.ok(save.fitted[i + 3]);
  }
  assert.ok(worlds.every((_, i) => canFly(save, i, true)));
  assert.equal(canFly(save, worlds.length, true), false);
  assert.equal(canFly(save, missions.length, false), false);
  assert.equal(answer(save, -1, 0), false);
});

test("invalid saves cannot install locked upgrades or mount a partial engine", () => {
  for (const input of [null, {}, {completed: -1, mounted: true, fitted: [true, false, true, true]}]) {
    const save = loadProgress(input);
    assert.equal(save.mounted, false);
    assert.equal(save.fitted[3], false);
    assert.equal(canFly(save, 0, true), false);
  }
});
