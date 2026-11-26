// Human-readable personalisation of a cart/order line (jersey name/number, sleeve, notes).
// Returns '' when the line has none, so callers can skip rendering.
export function describePersonalization(item, t) {
  const parts = [];
  const name = item?.jerseyName?.trim();
  const number = item?.jerseyNumber?.trim();
  if (name || number) parts.push([name, number && `#${number}`].filter(Boolean).join(' '));
  if (item?.sleeve) parts.push(`${t('label_sleeve')} ${item.sleeve.toLowerCase()}`);
  if (item?.notes?.trim()) parts.push(item.notes.trim());
  return parts.join(' · ');
}

// Full variant line for an order item: size, jersey version, then the personalisation.
export function describeOrderLine(item, t) {
  return [
    item?.size && `${t('word_size')} ${item.size}`,
    item?.colors?.[0],
    describePersonalization(item, t),
  ]
    .filter(Boolean)
    .join(' · ');
}
