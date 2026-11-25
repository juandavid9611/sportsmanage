import { info, error, primary, success, warning, secondary } from 'src/theme/core/palette';

// ----------------------------------------------------------------------

export const CALENDAR_COLOR_OPTIONS = [
  primary.main,
  secondary.main,
  info.main,
  info.darker,
  success.main,
  warning.main,
  error.main,
  error.darker,
];

// The colour of an event without a picked colour: the one of its category (utils/club-event-view CATEGORY_PALETTE).
export const CATEGORY_COLORS = {
  match: primary.main,
  training: info.main,
  friendly: success.main,
  other: secondary.main,
};
