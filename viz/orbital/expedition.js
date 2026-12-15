// The order of the stops is also the unlock order. Part IDs are stable across saves.
export const parts = [
  ["Power core", "power", "Powers your engine"],
  ["Cooling ring", "ring", "Keeps the core cool"],
  ["Exhaust bell", "bell", "Directs the exhaust"],
  ["Vector fins", "fins", "Turn 35% faster"],
  ["Twin boosters", "boost", "Cruise 25% faster"],
  ["Solar wings", "solar", "Stronger boost"],
  ["Signal beacon", "signal", "Marks nearby worlds"],
  ["Ion drive", "ion", "Blue plume · +30% speed"],
];

export const missions = [
  {
    name: "Moon", title: "First steps", color: "#afb9c9",
    question: "What does the Moon orbit?", answers: ["Mars", "Earth", "Jupiter"], correct: 1,
    fact: "The Moon travels around Earth about once every 27 days.",
  },
  {
    name: "Mars", title: "Red horizons", color: "#dd754e",
    question: "Which nickname belongs to Mars?", answers: ["The Red Planet", "The Blue Planet", "The Ringed Planet"], correct: 0,
    fact: "Iron minerals in the dust on Mars rust, giving the planet its red color.",
  },
  {
    name: "Jupiter", title: "Giant leap", color: "#e2b289",
    question: "Which is the largest planet in our solar system?", answers: ["Earth", "Venus", "Jupiter"], correct: 2,
    fact: "More than 1,300 Earths could fit inside Jupiter.",
  },
  {
    name: "Saturn", title: "Through the rings", color: "#e6cc92",
    question: "What are Saturn’s rings mostly made of?", answers: ["Fire", "Chunks of ice", "Clouds of gas"], correct: 1,
    fact: "Saturn’s rings contain countless pieces of water ice, along with rock and dust.",
  },
  {
    name: "Neptune", title: "The final frontier", color: "#5278fa",
    question: "Which planet is farthest from the Sun?", answers: ["Neptune", "Earth", "Mercury"], correct: 0,
    fact: "Neptune is the outermost of the eight planets. One orbit takes about 165 Earth years.",
  },
];

// Distances, directions and sizes are compressed for short arcade flights.
export const worlds = [
  ...missions, {name: "Earth", color: "#268ce2"}, {name: "Mercury", color: "#b5a99f"},
  {name: "Venus", color: "#ffb253"}, {name: "Uranus", color: "#65dbe9"},
  {name: "Pluto", color: "#c3a68e"}, {name: "Sun", color: "#ffad32"},
];
export const earth = 5;

export function loadProgress(data = {}) {
  const completed = Number.isInteger(data?.completed) ? Math.max(0, Math.min(missions.length, data.completed)) : 0;
  const fitted = parts.map((_, i) => i < 3 + completed && data?.fitted?.[i] === true);
  return {
    completed, fitted, mounted: fitted.slice(0, 3).every(Boolean) && data?.mounted === true,
    sound: data?.sound !== false, motion: data?.motion !== false,
  };
}

export function fit(save, part, value = true) {
  if (!Number.isInteger(part) || part < 0 || part >= 3 + save.completed) return false;
  save.fitted[part] = value;
  if (part < 3 && !value) save.mounted = false;
  return true;
}

export function mount(save) {
  save.mounted = save.fitted.slice(0, 3).every(Boolean);
  return save.mounted;
}

export function canFly(save, index, sandbox) {
  if (!save.mounted || !Number.isInteger(index) || !worlds[index]) return false;
  if (sandbox) return save.completed === missions.length;
  return index < missions.length && index <= save.completed;
}

export function answer(save, index, choice) {
  if (!canFly(save, index, false) || choice !== missions[index].correct) return false;
  if (save.completed === index) save.completed++;
  return true;
}
