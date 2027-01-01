// Fixed data of the tactical board: pitches, tools and formations. No dependencies, so `node --test` can load it.
//
// All shapes on the board (players, equipment, zones) are drawn as plain
// SVG primitives defined in this file — no third-party icon set or asset
// pack is used for the diagram itself, since equivalents from tactics
// software like TacticalPad are copyrighted and can't be reused here.

// The pitches of the first drawings: 105 x 68 m, and "half" as a crop of the same scale. New ones are in pitches.js.
const METERS_PER_UNIT = 105 / 680;
export const PITCH = {
  full: { width: 680, height: 440, metersPerUnit: METERS_PER_UNIT },
  half: { width: 340, height: 440, metersPerUnit: METERS_PER_UNIT },
};

export const SWATCH_COLORS = [
  '#ffca28',
  '#ff7043',
  '#ef5350',
  '#ec407a',
  '#ab47bc',
  '#42a5f5',
  '#26c6da',
  '#66bb6a',
];

export const DEFAULT_ZONE_COLOR = '#ab47bc';
export const DEFAULT_MARKER_COLOR = SWATCH_COLORS[0];

export const TOKEN_TYPES = [
  { type: 'player_own', color: '#1565c0', icon: 'mdi:account', labelKey: 'label_player_own' },
  {
    type: 'player_rival',
    color: '#c62828',
    icon: 'mdi:account-outline',
    labelKey: 'label_player_rival',
  },
  { type: 'goalkeeper', color: '#f9a825', icon: 'mdi:account-star', labelKey: 'label_goalkeeper' },
  { type: 'player_c', color: '#6a1b9a', icon: 'mdi:account', labelKey: 'label_player_c' },
  { type: 'player_d', color: '#ef6c00', icon: 'mdi:account', labelKey: 'label_player_d' },
  { type: 'joker', color: '#00838f', icon: 'mdi:account-convert', labelKey: 'label_joker' },
  { type: 'referee', color: '#212121', icon: 'mdi:whistle', labelKey: 'label_referee' },
  { type: 'cone', color: '#fb8c00', icon: 'mdi:triangle-outline', labelKey: 'label_cone' },
  { type: 'ball', color: '#212121', icon: 'mdi:soccer', labelKey: 'label_ball' },
  {
    type: 'mini_goal',
    color: '#eceff1',
    icon: 'emojione-monotone:goal-net',
    labelKey: 'label_mini_goal',
  },
  { type: 'hurdle', color: '#e64a19', icon: 'mdi:fence', labelKey: 'label_hurdle' },
  { type: 'pole', color: '#fbc02d', icon: 'mdi:map-marker', labelKey: 'label_pole' },
  { type: 'ladder', color: '#fdd835', icon: 'mdi:ladder', labelKey: 'label_ladder' },
  { type: 'marker', color: DEFAULT_MARKER_COLOR, icon: 'mdi:circle', labelKey: 'label_marker' },
  { type: 'agility_ring', color: '#f9a825', icon: 'mdi:vector-circle-variant', labelKey: 'label_agility_ring' },
  { type: 'mat', color: '#1e88e5', icon: 'mdi:rectangle-outline', labelKey: 'label_mat' },
  { type: 'dummy', color: '#e65100', icon: 'mdi:human', labelKey: 'label_dummy' },
  { type: 'goal_f7', color: '#eceff1', icon: 'emojione-monotone:goal-net', labelKey: 'label_goal_f7' },
  { type: 'goal_f11', color: '#eceff1', icon: 'emojione-monotone:goal-net', labelKey: 'label_goal_f11' },
  { type: 'plate', color: '#fdd835', icon: 'mdi:circle-slice-8', labelKey: 'label_plate' },
  { type: 'rebounder', color: '#26a69a', icon: 'mdi:wall', labelKey: 'label_rebounder' },
  { type: 'bibs', color: '#d81b60', icon: 'mdi:tshirt-crew', labelKey: 'label_bibs' },
];

export const ZONE_TYPES = [
  { type: 'zone_rect', color: DEFAULT_ZONE_COLOR, icon: 'mdi:square-outline', labelKey: 'label_zone_rect' },
  {
    type: 'zone_circle',
    color: DEFAULT_ZONE_COLOR,
    icon: 'mdi:circle-outline',
    labelKey: 'label_zone_circle',
  },
  {
    type: 'zone_polygon',
    color: DEFAULT_ZONE_COLOR,
    icon: 'mdi:vector-polygon',
    labelKey: 'label_zone_polygon',
  },
];

// How close (in percent-of-pitch units) a click has to land to the first
// point of a free-drawn zone to close it, instead of adding another vertex.
export const POLYGON_CLOSE_THRESHOLD = 4;

export const ARROW_TYPES = [
  { type: 'run', color: '#212121', icon: 'solar:route-bold-duotone', labelKey: 'label_arrow_run' },
  {
    type: 'pass',
    color: '#1565c0',
    dash: '6 4',
    icon: 'eva:arrow-forward-fill',
    labelKey: 'label_arrow_pass',
  },
  {
    type: 'dribble',
    color: '#e65100',
    zigzag: true,
    icon: 'mdi:soccer',
    labelKey: 'label_arrow_dribble',
  },
  {
    type: 'air_pass',
    color: '#4fc3f7',
    dash: '2 5',
    icon: 'mdi:arrow-top-right-bold-outline',
    labelKey: 'label_arrow_air_pass',
  },
  { type: 'shot', color: '#c62828', width: 4, icon: 'mdi:arrow-right-bold', labelKey: 'label_arrow_shot' },
  { type: 'press', color: '#6a1b9a', head: 'bar', icon: 'mdi:arrow-collapse-right', labelKey: 'label_arrow_press' },
  // Joins two people and follows them.
  { type: 'link', color: '#fdd835', head: 'none', icon: 'mdi:vector-line', labelKey: 'label_arrow_link' },
  { type: 'measure', color: '#455a64', dash: '5 4', icon: 'mdi:ruler', labelKey: 'label_arrow_measure' },
];


export const ARROW_WIDTHS = [1.5, 2.5, 4];

// Stored as one more token: it moves, turns and grows like the rest.
export const TEXT_CONFIG = { type: 'text', color: '#ffffff', icon: 'mdi:format-text', labelKey: 'label_text' };

export const FREEHAND_CONFIG = { type: 'freehand', color: '#212121', icon: 'solar:pen-bold', labelKey: 'label_freehand' };

export const CATEGORIES = [
  { key: 'players', labelKey: 'label_category_players', tools: TOKEN_TYPES.slice(0, 7).map((i) => i.type) },
  { key: 'equipment', labelKey: 'label_category_equipment', tools: TOKEN_TYPES.slice(7).map((i) => i.type) },
  { key: 'zones', labelKey: 'label_category_zones', tools: ZONE_TYPES.map((i) => i.type) },
  {
    key: 'arrows',
    labelKey: 'label_category_arrows',
    tools: [...ARROW_TYPES.map((i) => `arrow_${i.type}`), 'freehand', 'text'],
  },
];

export const TOKEN_MAP = Object.fromEntries([...TOKEN_TYPES, TEXT_CONFIG].map((item) => [item.type, item]));
export const ZONE_MAP = Object.fromEntries(ZONE_TYPES.map((item) => [item.type, item]));
export const ARROW_MAP = Object.fromEntries(ARROW_TYPES.map((item) => [item.type, item]));
export const ZONE_STYLE_OPTIONS = [
  { value: 'solid', icon: 'mdi:square', labelKey: 'label_zone_style_solid' },
  { value: 'outline', icon: 'mdi:square-outline', labelKey: 'label_zone_style_outline' },
  { value: 'hatch', icon: 'mdi:texture-box', labelKey: 'label_zone_style_hatch' },
];
export const TOOL_CONFIG = {
  ...TOKEN_MAP,
  ...ZONE_MAP,
  ...Object.fromEntries(ARROW_TYPES.map((item) => [`arrow_${item.type}`, item])),
  freehand: FREEHAND_CONFIG,
};

// Every person: they have a number, a name, a colour and where they look.
export const PLAYER_TYPES = ['player_own', 'player_rival', 'player_c', 'player_d', 'goalkeeper', 'joker', 'referee'];
// Those who take up the space of an exercise.
export const isPlaying = (token) => PLAYER_TYPES.includes(token.type) && token.type !== 'referee';


export const TOKEN_RADIUS = 10;
export const BALL_RADIUS = 6.5;
export const EMPTY_ARRAY = [];
export const EMPTY_DIAGRAM = {
  pitchMode: 'half',
  tokens: EMPTY_ARRAY,
  arrows: EMPTY_ARRAY,
  zones: EMPTY_ARRAY,
  drawings: EMPTY_ARRAY,
};
