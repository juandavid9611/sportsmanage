// Formations by format: from the back line to the attack, how many players in each line. The goalkeeper is added.
// `x` is the depth from the own goal and `y` the width, as a percentage of the pitch.

const SPREAD = { 1: [50], 2: [35, 65], 3: [22, 50, 78], 4: [15, 38, 62, 85], 5: [10, 30, 50, 70, 90] };
const DIAMOND = { widths: [[50], [25, 75], [50]] };

const LINES = {
  f11: {
    '4-3-3': [4, 3, 3],
    '4-4-2': [4, 4, 2],
    '4-2-3-1': [4, 2, 3, 1],
    '3-5-2': [3, 5, 2],
    '3-4-3': [3, 4, 3],
    '4-1-4-1': [4, 1, 4, 1],
    '5-3-2': [5, 3, 2],
    '4-4-2 ◆': [4, DIAMOND, 2],
  },
  f9: { '3-3-2': [3, 3, 2], '3-2-3': [3, 2, 3], '2-4-2': [2, 4, 2], '3-4-1': [3, 4, 1] },
  f8: { '3-3-1': [3, 3, 1], '2-4-1': [2, 4, 1], '3-2-2': [3, 2, 2], '2-3-2': [2, 3, 2] },
  f7: { '3-2-1': [3, 2, 1], '2-3-1': [2, 3, 1], '3-1-2': [3, 1, 2], '2-2-2': [2, 2, 2] },
  f5: { '1-2-1': [1, 2, 1], '2-2': [2, 2], '3-1': [3, 1], '2-1-1': [2, 1, 1] },
};

export const FORMATION_FORMATS = Object.keys(LINES);
export const formationNames = (format) => Object.keys(LINES[format] || {});

const GOALKEEPER_X = 8;
const [FIRST_LINE_X, LAST_LINE_X] = [26, 80];

// [{ x, y, goalkeeper }], or null if it does not exist.
export function formationSlots(format, name) {
  const lines = LINES[format]?.[name]?.flatMap((line) => (line === DIAMOND ? DIAMOND.widths : [SPREAD[line]]));
  if (!lines) return null;
  const step = (LAST_LINE_X - FIRST_LINE_X) / (lines.length - 1);
  return [
    { x: GOALKEEPER_X, y: 50, goalkeeper: true },
    ...lines.flatMap((ys, i) => ys.map((y) => ({ x: Math.round(FIRST_LINE_X + step * i), y, goalkeeper: false }))),
  ];
}
