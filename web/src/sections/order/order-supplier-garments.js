// Garments of one order line for the supplier export (pure, no imports; `node --test`).

export const numberOrEmpty = (value) => {
  if (value === null || value === undefined || value === '') return '';
  const n = Number(value);
  return Number.isNaN(n) ? value : n;
};

// A combo expands into one garment per chosen item (uniform, jacket...); items with nothing chosen
// (e.g. the registration) are not garments. The number is the one printed on the garment: only
// the uniform carries it (the API writes the line's jersey number into the uniform's `number`
// value; an order from before the jersey numbers keeps the number typed on the uniform).
export function lineGarments(item) {
  if (item.combo?.length) {
    return item.combo
      .filter((sel) => sel.values?.length)
      .map((sel) => {
        const v = Object.fromEntries(sel.values.map((x) => [x.fieldKey, x.value]));
        return {
          combo: item.name || '',
          product: v.product || sel.productName || sel.itemName || '',
          size: v.size ?? '',
          sleeve: v.sleeve ?? '',
          jerseyName: v.name ?? '',
          jerseyNumber: numberOrEmpty(v.number),
          quantity: item.quantity || 1,
        };
      });
  }
  return [
    {
      combo: '',
      product: item.name || '',
      size: item.size || '',
      sleeve: item.colors?.[0] || '',
      jerseyName: '',
      jerseyNumber: '',
      quantity: item.quantity || 0,
    },
  ];
}
