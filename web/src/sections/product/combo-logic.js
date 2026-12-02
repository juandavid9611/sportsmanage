// Combos de la tienda (pretemporada 2027). Reglas puras, sin React, para probarlas con `node --test`.
//
// Primero se crean los productos (Inscripción 2027, Uniforme, Medias, Chaqueta, Saco, Pantalón) con sus tallas;
// después el combo se arma con esos productos:
//   combo: { items: [{ key, name, productIds }], allowInstallments, maxInstallments, paymentDueDate }
// Un ítem sin productos existe solo en el combo (p. ej. la inscripción, que no se vende sola); con uno se
// incluye; con varios, quien compra elige uno (p. ej. Chaqueta o saco). La API devuelve
// en cada ítem `products: [{ id, name, sizes, colors, personalization, coverUrl }]` (`colors` = manga corta /
// larga en esta tienda). Al comprar, por ítem se envía { productId?, size?, color?, name? }: el producto si hay
// varios, la talla si el producto tiene tallas, y el nombre si el producto lo lleva (`personalization`, p. ej. el
// uniforme). El número del uniforme es el número de camiseta de la línea (`jerseyNumber`, se elige en la página
// del combo y se puede cambiar en el carrito, src/utils/jersey-numbers.js): la API lo imprime en el uniforme. La API valida lo mismo (services/combo_rules.py).
// Los textos se devuelven como llaves i18n (`label_combo_*`).

export const MAX_COMBO_ITEMS = 20;
export const MAX_PRODUCTS_PER_ITEM = 5;
export const MAX_INSTALLMENTS = 24;
export const PRINT_NAME_MAX = 15;
export const PRINT_NUMBER_MIN = 0;
export const PRINT_NUMBER_MAX = 99;

// The shop shows only published products, also to admins (the API returns drafts to admins for Productos).
export function publishedOnly(products) {
  return (products || []).filter((p) => (p.publish || 'published') === 'published');
}

export function isCombo(product) {
  return !!product?.combo?.items?.length;
}

// ----------------------------------------------------------------------
// Editor del admin

let seq = 0;
// `choice` = quien compra elige uno de varios productos (p. ej. Chaqueta o saco). Sin `choice`, el ítem es un
// solo producto (o ninguno: solo existe en el combo, como la inscripción).
export function newEditorItem(productIds = [], name = '', choice = productIds.length > 1) {
  seq += 1;
  return {
    localId: `ci_${Date.now().toString(36)}_${seq}`,
    key: '',
    name,
    productIds: [...productIds],
    choice,
  };
}

// "Agregar productos al combo": un ítem por producto, con el nombre del producto (no se repiten los que ya
// están como ítem de un solo producto).
export function addProductsAsItems(editor, productIds, products) {
  const already = new Set(
    (editor?.items || []).filter((item) => !item.choice).flatMap((item) => item.productIds || [])
  );
  const added = (productIds || [])
    .filter((id) => !already.has(id))
    .map((id) => newEditorItem([id], (products || []).find((p) => p.id === id)?.name || '', false));
  return { ...editor, items: [...(editor?.items || []), ...added] };
}

// "Separar": un ítem con varios productos pasa a ser un ítem por producto, en el mismo lugar.
export function splitItem(editor, localId, products) {
  const items = [];
  (editor?.items || []).forEach((item) => {
    if (item.localId !== localId || (item.productIds || []).length < 2) {
      items.push(item);
      return;
    }
    item.productIds.forEach((id, index) => {
      const name = (products || []).find((p) => p.id === id)?.name || '';
      // the first one keeps the stored key (orders already point at it)
      items.push({ ...newEditorItem([id], name, false), key: index === 0 ? item.key : '' });
    });
  });
  return { ...editor, items };
}

// Productos que se pueden meter en un combo: los del club que no son combos (ni el combo mismo).
export function componentOptions(products, selfId) {
  return (products || [])
    .filter((p) => p.id !== selfId && !isCombo(p))
    .sort((a, b) => (a.name || '').localeCompare(b.name || '', 'es'));
}

// Nombre sugerido para un ítem a partir de sus productos: "Chaqueta o Saco".
export function suggestItemName(productIds, products) {
  const names = (productIds || [])
    .map((id) => (products || []).find((p) => p.id === id)?.name)
    .filter(Boolean);
  if (names.length <= 1) return names[0] || '';
  return `${names.slice(0, -1).join(', ')} o ${names[names.length - 1]}`;
}

// Clave estable (minúsculas, números y _): de un nombre, única dentro de `taken`.
export function slugKey(text, taken = []) {
  const base =
    String(text || '')
      .normalize('NFD')
      .replace(/[̀-ͯ]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '')
      .slice(0, 34) || 'item';
  let key = base;
  let n = 2;
  while (taken.includes(key)) {
    key = `${base}_${n}`;
    n += 1;
  }
  return key;
}

export function comboToEditor(combo) {
  return {
    items: (combo?.items || []).map((item) => ({
      ...newEditorItem(item.productIds || [], item.name || ''),
      key: item.key,
    })),
    allowInstallments: !!combo?.allowInstallments,
    maxInstallments: combo?.maxInstallments || 3,
    paymentDueDate: combo?.paymentDueDate || '',
  };
}

// Editor -> `combo` del cuerpo de POST/PUT /products. Las claves guardadas se conservan (las órdenes viejas las
// usan); las nuevas salen del nombre.
export function editorToCombo(editor) {
  const taken = (editor?.items || []).map((item) => item.key).filter(Boolean);
  const items = (editor?.items || []).map((item) => {
    let { key } = item;
    if (!key) {
      key = slugKey(item.name, taken);
      taken.push(key);
    }
    // Without "the buyer picks" an item is one product (or none).
    const productIds = item.choice
      ? [...(item.productIds || [])]
      : (item.productIds || []).slice(0, 1);
    return { key, name: (item.name || '').trim(), productIds };
  });
  const allow = !!editor?.allowInstallments;
  return {
    items,
    allowInstallments: allow,
    maxInstallments: allow ? Number(editor.maxInstallments) || 0 : null,
    paymentDueDate: editor?.paymentDueDate || null,
  };
}

// Problema del editor (llave i18n + datos para el mensaje) o null.
export function comboEditorError(editor) {
  const items = editor?.items || [];
  if (!items.length) return { key: 'label_combo_error_no_items' };
  if (items.length > MAX_COMBO_ITEMS)
    return { key: 'label_combo_error_too_many', values: { max: MAX_COMBO_ITEMS } };
  const names = new Set();
  for (let i = 0; i < items.length; i += 1) {
    const item = items[i];
    const name = (item.name || '').trim();
    if (!name) return { key: 'label_combo_error_item_name', values: { n: i + 1 } };
    if (names.has(name.toLowerCase()))
      return { key: 'label_combo_error_item_repeated', values: { name } };
    names.add(name.toLowerCase());
    // No products = an item of the combo only (e.g. the registration, not sold alone).
    if ((item.productIds || []).length > MAX_PRODUCTS_PER_ITEM)
      return {
        key: 'label_combo_error_item_too_many_products',
        values: { name, max: MAX_PRODUCTS_PER_ITEM },
      };
  }
  if (editor.allowInstallments) {
    const max = Number(editor.maxInstallments);
    if (!Number.isInteger(max) || max < 2 || max > MAX_INSTALLMENTS)
      return { key: 'label_combo_error_installments', values: { max: MAX_INSTALLMENTS } };
  }
  if (editor.paymentDueDate && !/^\d{4}-\d{2}-\d{2}$/.test(editor.paymentDueDate))
    return { key: 'label_combo_error_due_date' };
  return null;
}

// ----------------------------------------------------------------------
// Compra

// Producto elegido en un ítem (el único, o el que eligió quien compra).
export function itemProduct(item, selection) {
  const products = item?.products || [];
  if (products.length === 1) return products[0];
  return products.find((p) => p.id === selection?.productId) || null;
}

// ¿El ítem pide algo? (elegir producto, talla, o nombre y número)
export function itemNeedsInput(item) {
  const products = item?.products || [];
  return (
    products.length > 1 ||
    products.some(
      (p) => (p.sizes || []).length > 0 || (p.colors || []).length > 0 || p.personalization
    )
  );
}

// Selecciones vacías {itemKey: {productId, size, color, name}}; lo único posible se preselecciona.
export function emptySelections(combo) {
  const out = {};
  (combo?.items || []).forEach((item) => {
    const products = item.products || [];
    const only = products.length === 1 ? products[0] : null;
    const sizes = only?.sizes || [];
    const colors = only?.colors || [];
    out[item.key] = {
      productId: only ? only.id : '',
      size: sizes.length === 1 ? sizes[0] : '',
      color: colors.length === 1 ? colors[0] : '',
      name: '',
    };
  });
  return out;
}

// Al cambiar de producto en un ítem (chaqueta -> saco) la talla elegida puede no existir: se limpia.
export function chooseProduct(selections, item, productId) {
  const product = (item.products || []).find((p) => p.id === productId);
  const sizes = product?.sizes || [];
  const colors = product?.colors || [];
  const current = selections?.[item.key] || {};
  const keep = (value, options) =>
    options.includes(value) ? value : (options.length === 1 && options[0]) || '';
  return {
    ...selections,
    [item.key]: {
      ...current,
      productId,
      size: keep(current.size, sizes),
      color: keep(current.color, colors),
    },
  };
}

// Errores por campo {`${itemKey}.product|size|color|name`: llave i18n} (vacío = todo bien).
export function selectionErrors(combo, selections) {
  const errors = {};
  (combo?.items || []).forEach((item) => {
    if (!(item.products || []).length) return; // combo only (e.g. the registration): nothing to choose
    const sel = selections?.[item.key] || {};
    const product = itemProduct(item, sel);
    if (!product) {
      errors[`${item.key}.product`] = 'label_combo_field_required';
      return;
    }
    const sizes = product.sizes || [];
    if (sizes.length && !sizes.includes(sel.size))
      errors[`${item.key}.size`] = 'label_combo_field_required';
    const colors = product.colors || [];
    if (colors.length && !colors.includes(sel.color))
      errors[`${item.key}.color`] = 'label_combo_field_required';
    if (product.personalization) {
      const name = String(sel.name ?? '').trim();
      if (!name) errors[`${item.key}.name`] = 'label_combo_field_required';
      else if (name.length > PRINT_NAME_MAX)
        errors[`${item.key}.name`] = 'label_combo_field_too_long';
    }
  });
  return errors;
}

// Lo que se envía a la API (solo lo que cada ítem pide).
export function selectionsPayload(combo, selections) {
  const out = {};
  (combo?.items || []).forEach((item) => {
    const sel = selections?.[item.key] || {};
    const product = itemProduct(item, sel);
    const entry = {};
    if ((item.products || []).length > 1 && product) entry.productId = product.id;
    if ((product?.sizes || []).length) entry.size = sel.size;
    if ((product?.colors || []).length) entry.color = sel.color;
    if (product?.personalization) entry.name = String(sel.name ?? '').trim();
    if (Object.keys(entry).length) out[item.key] = entry;
  });
  return out;
}

// Resumen para mostrar (carrito): [{itemName, productName, values: [{fieldKey, label, value}]}], todos los ítems.
export function selectionSummary(combo, payload) {
  return (combo?.items || []).map((item) => {
    const sel = payload?.[item.key] || {};
    const product = itemProduct(item, sel);
    const values = [];
    if ((item.products || []).length > 1 && product)
      values.push({ fieldKey: 'product', label: 'Prenda', value: product.name });
    if (sel.size) values.push({ fieldKey: 'size', label: 'Talla', value: sel.size });
    if (sel.color) values.push({ fieldKey: 'sleeve', label: 'Manga', value: sel.color });
    if (product?.personalization) values.push({ fieldKey: 'name', label: 'Nombre', value: sel.name });
    return { itemName: item.name, productName: product?.name || '', values };
  });
}

// La orden guardada trae `combo: [{itemName, productName, values: [{fieldKey, label, value}]}]`. Con número de
// camiseta en la línea (`jerseyNumber`) el número del uniforme es el mismo: se muestra una sola vez, aparte.
export function orderComboSummary(orderItem) {
  const hasJersey = orderItem?.jerseyNumber !== null && orderItem?.jerseyNumber !== undefined;
  return (orderItem?.combo || []).map((item) => ({
    itemName: item.itemName,
    productName: item.productName || '',
    values: (item.values || [])
      .filter((v) => !(hasJersey && v.fieldKey === 'number'))
      .map((v) => ({
        fieldKey: v.fieldKey,
        label: v.label,
        value: v.value,
      })),
  }));
}

// Cada combo es su propia línea del carrito (cantidad 1): la clave une producto y selecciones.
// With the jersey number chosen on the combo page, two combos that differ only in the number are two lines.
export function comboLineId(productId, selections, jerseyNumber) {
  const id = `${productId}::${JSON.stringify(sortKeys(selections || {}))}`;
  return Number.isInteger(jerseyNumber) ? `${id}#${jerseyNumber}` : id;
}

function sortKeys(value) {
  if (Array.isArray(value)) return value.map(sortKeys);
  if (value && typeof value === 'object') {
    return Object.keys(value)
      .sort()
      .reduce((acc, key) => ({ ...acc, [key]: sortKeys(value[key]) }), {});
  }
  return value;
}

// Clave de una línea del carrito: combos por `lineId`, productos normales por id (como antes).
export function cartKey(item) {
  return item?.lineId || item?.id;
}

// ¿Ya hay en el carrito una línea con la misma clave? (mismo combo, mismas selecciones y mismo número)
export function isLineInCart(items, line) {
  return (items || []).some((item) => cartKey(item) === cartKey(line));
}

const isShirtNumber = (n) => Number.isInteger(n) && n >= 0 && n <= 99;

// La línea del carrito de un combo configurado en su página, o { errorKey } (llave i18n) si falta algo:
// las selecciones (`label_combo_fill_all`) o el número de camiseta (`jerseyErrorKey` del tablero, o
// `label_combo_jersey_required` sin número).
export function comboCartLine({ productId, data, combo, selections, jerseyNumber, jerseyErrorKey }) {
  if (Object.keys(selectionErrors(combo, selections)).length) return { errorKey: 'label_combo_fill_all' };
  if (jerseyErrorKey || !isShirtNumber(jerseyNumber))
    return { errorKey: jerseyErrorKey || 'label_combo_jersey_required' };
  const payload = selectionsPayload(combo, selections);
  return {
    line: {
      ...data,
      quantity: 1,
      colors: [],
      size: '',
      subtotal: data.price,
      lineId: comboLineId(productId, payload, jerseyNumber),
      comboSelections: payload,
      comboSummary: selectionSummary(combo, payload),
      jerseyNumber,
    },
  };
}

// Cambia el número de la línea `key` del carrito y rehace su clave (que incluye el número). Si con el número nuevo
// la línea queda igual a OTRA del carrito, el cambio se rechaza ({ items sin cambios, errorKey }): nunca se juntan
// dos líneas en silencio. Devuelve también la clave nueva.
export function changeLineJerseyNumber(items, key, number) {
  const line = (items || []).find((item) => cartKey(item) === key && item.lineId);
  if (!line || !isShirtNumber(number)) return { items, key, errorKey: null };
  const lineId = comboLineId(line.id, line.comboSelections, number);
  if ((items || []).some((item) => item !== line && cartKey(item) === lineId))
    return { items, key, errorKey: 'label_jersey_number_duplicate_line' };
  return {
    items: items.map((item) => (item === line ? { ...item, jerseyNumber: number, lineId } : item)),
    key: lineId,
    errorKey: null,
  };
}

function withoutPrintedNumber(selections) {
  return Object.fromEntries(
    Object.entries(selections).map(([key, sel]) => {
      if (!sel || typeof sel !== 'object' || !('number' in sel)) return [key, sel];
      const rest = { ...sel };
      delete rest.number;
      return [key, rest];
    })
  );
}

// Línea de la orden (POST /orders) a partir de una línea del carrito.
export function orderLine(item) {
  return {
    productId: item.id,
    quantity: item.lineId ? 1 : item.quantity,
    ...(item.colors?.[0] && { color: item.colors[0] }),
    ...(item.size && { size: item.size }),
    // A cart saved before the jersey numbers may still carry the uniform `number`: the jersey number replaces it.
    ...(item.comboSelections && { comboSelections: withoutPrintedNumber(item.comboSelections) }),
    // A combo line carries its shirt number (required by the API); a simple product never does.
    ...(item.lineId && Number.isInteger(item.jerseyNumber) && { jerseyNumber: item.jerseyNumber }),
  };
}
