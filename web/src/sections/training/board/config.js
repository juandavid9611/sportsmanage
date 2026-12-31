// Fixed data of the tactical board: pitches, tools and formations. No dependencies, so `node --test` can load it.
//
// All shapes on the board (players, equipment, zones) are drawn as plain
// SVG primitives defined in this file — no third-party icon set or asset
// pack is used for the diagram itself, since equivalents from tactics
// software like TacticalPad are copyrighted and can't be reused here.

export const PITCH = {
  full: { width: 680, height: 440 },
  half: { width: 340, height: 440 },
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
  { type: 'cone', color: '#fb8c00', icon: 'mdi:triangle-outline', labelKey: 'label_cone' },
  { type: 'ball', color: '#212121', icon: 'mdi:soccer', labelKey: 'label_ball' },
  {
    type: 'mini_goal',
    color: '#455a64',
    icon: 'emojione-monotone:goal-net',
    labelKey: 'label_mini_goal',
  },
  { type: 'hurdle', color: '#e64a19', icon: 'mdi:fence', labelKey: 'label_hurdle' },
  { type: 'pole', color: '#fbc02d', icon: 'mdi:map-marker', labelKey: 'label_pole' },
  { type: 'ladder', color: '#78909c', icon: 'mdi:ladder', labelKey: 'label_ladder' },
  { type: 'marker', color: DEFAULT_MARKER_COLOR, icon: 'mdi:circle', labelKey: 'label_marker' },
  { type: 'agility_ring', color: '#f9a825', icon: 'mdi:vector-circle-variant', labelKey: 'label_agility_ring' },
  { type: 'mat', color: '#6d4c41', icon: 'mdi:rectangle-outline', labelKey: 'label_mat' },
  { type: 'dummy', color: '#e65100', icon: 'mdi:human', labelKey: 'label_dummy' },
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
  { type: 'measure', color: '#455a64', dash: '5 4', icon: 'mdi:ruler', labelKey: 'label_arrow_measure' },
];

// Pitch px dimensions (PITCH, above) are drawn proportional to a real pitch
// of 105 x 68 m, with "half" just a 340px-wide crop of the same scale — so
// one meters-per-px factor converts a measured distance in either mode.
export const METERS_PER_PX = 105 / PITCH.full.width;

export const FREEHAND_CONFIG = { type: 'freehand', color: '#212121', icon: 'solar:pen-bold', labelKey: 'label_freehand' };

export const CATEGORIES = [
  { key: 'players', labelKey: 'label_category_players', tools: TOKEN_TYPES.slice(0, 3).map((i) => i.type) },
  { key: 'equipment', labelKey: 'label_category_equipment', tools: TOKEN_TYPES.slice(3).map((i) => i.type) },
  { key: 'zones', labelKey: 'label_category_zones', tools: ZONE_TYPES.map((i) => i.type) },
  {
    key: 'arrows',
    labelKey: 'label_category_arrows',
    tools: [...ARROW_TYPES.map((i) => `arrow_${i.type}`), 'freehand'],
  },
];

export const TOKEN_MAP = Object.fromEntries(TOKEN_TYPES.map((item) => [item.type, item]));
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

export const PLAYER_TYPES = ['player_own', 'player_rival', 'goalkeeper'];

// Preset formations: 10 outfield "player_own" slots + 1 goalkeeper, laid out
// in percent-of-pitch coordinates (x = depth from own goal, y = width).
export const FORMATIONS = {
  '4-3-3': [
    { type: 'goalkeeper', x: 8, y: 50 },
    { type: 'player_own', x: 26, y: 15 },
    { type: 'player_own', x: 26, y: 38 },
    { type: 'player_own', x: 26, y: 62 },
    { type: 'player_own', x: 26, y: 85 },
    { type: 'player_own', x: 50, y: 28 },
    { type: 'player_own', x: 50, y: 50 },
    { type: 'player_own', x: 50, y: 72 },
    { type: 'player_own', x: 76, y: 20 },
    { type: 'player_own', x: 76, y: 50 },
    { type: 'player_own', x: 76, y: 80 },
  ],
  '4-4-2': [
    { type: 'goalkeeper', x: 8, y: 50 },
    { type: 'player_own', x: 26, y: 15 },
    { type: 'player_own', x: 26, y: 38 },
    { type: 'player_own', x: 26, y: 62 },
    { type: 'player_own', x: 26, y: 85 },
    { type: 'player_own', x: 54, y: 15 },
    { type: 'player_own', x: 54, y: 38 },
    { type: 'player_own', x: 54, y: 62 },
    { type: 'player_own', x: 54, y: 85 },
    { type: 'player_own', x: 78, y: 35 },
    { type: 'player_own', x: 78, y: 65 },
  ],
  '3-5-2': [
    { type: 'goalkeeper', x: 8, y: 50 },
    { type: 'player_own', x: 26, y: 25 },
    { type: 'player_own', x: 26, y: 50 },
    { type: 'player_own', x: 26, y: 75 },
    { type: 'player_own', x: 52, y: 10 },
    { type: 'player_own', x: 52, y: 30 },
    { type: 'player_own', x: 52, y: 50 },
    { type: 'player_own', x: 52, y: 70 },
    { type: 'player_own', x: 52, y: 90 },
    { type: 'player_own', x: 78, y: 35 },
    { type: 'player_own', x: 78, y: 65 },
  ],
  '4-2-3-1': [
    { type: 'goalkeeper', x: 8, y: 50 },
    { type: 'player_own', x: 25, y: 15 },
    { type: 'player_own', x: 25, y: 38 },
    { type: 'player_own', x: 25, y: 62 },
    { type: 'player_own', x: 25, y: 85 },
    { type: 'player_own', x: 45, y: 35 },
    { type: 'player_own', x: 45, y: 65 },
    { type: 'player_own', x: 65, y: 20 },
    { type: 'player_own', x: 65, y: 50 },
    { type: 'player_own', x: 65, y: 80 },
    { type: 'player_own', x: 85, y: 50 },
  ],
};
export const TOKEN_RADIUS = 14;
export const BALL_RADIUS = 7;
export const EMPTY_ARRAY = [];
export const EMPTY_DIAGRAM = {
  pitchMode: 'half',
  tokens: EMPTY_ARRAY,
  arrows: EMPTY_ARRAY,
  zones: EMPTY_ARRAY,
  drawings: EMPTY_ARRAY,
};
