// Combos de la tienda (pretemporada 2027). Reglas puras, sin React, para probarlas con `node --test`.
//
// Un combo es un producto con `combo: { items, allowInstallments, maxInstallments, paymentDueDate }`. Cada ítem
// lleva los campos que la persona llena al comprar (la API valida lo mismo, services/combo_rules.py):
//   size / choice -> una de `options`; text -> máx. `maxLength` caracteres; number -> entero entre min y max.
// En el formulario del admin cada ítem se arma desde un "tipo" para no tener que pensar en campos sueltos:
//   included (Inscripción), garment (prenda con talla), choice (chaqueta o saco + talla),
//   uniform (talla camiseta, talla pantaloneta, nombre y número).
// Los textos se devuelven como llaves i18n (`label_combo_*`): los componentes las traducen con t().

export const DEFAULT_SIZES = ['XS', 'S', 'M', 'L', 'XL', 'XXL'];
export const COMBO_ITEM_TYPES = ['included', 'garment', 'choice', 'uniform'];
export const MAX_COMBO_ITEMS = 20;
export const MAX_INSTALLMENTS = 24;
const NAME_MAX = 12;
const NUMBER_MIN = 1;
const NUMBER_MAX = 99;

// ----------------------------------------------------------------------
// Editor del admin

let seq = 0;
function localId() {
  seq += 1;
  return `ci_${Date.now().toString(36)}_${seq}`;
}

export function newEditorItem(type = 'garment') {
  return {
    localId: localId(),
    key: '',
    name: '',
    type,
    sizes: [...DEFAULT_SIZES],
    choices: type === 'choice' ? ['Chaqueta', 'Saco'] : [],
    nameMaxLength: NAME_MAX,
    numberMin: NUMBER_MIN,
    numberMax: NUMBER_MAX,
  };
}

// "S, M ,L,,m" -> ['S', 'M', 'L'] (sin vacíos ni repetidos, respeta el orden).
export function parseOptions(text) {
  const out = [];
  String(text || '')
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean)
    .forEach((part) => {
      if (!out.includes(part)) out.push(part);
    });
  return out;
}

export function formatOptions(options) {
  return (options || []).join(', ');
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

function sizeField(key, label, sizes) {
  return { key, label, type: 'size', options: [...sizes] };
}

// Ítem del editor -> ítem de la API (sin `key`: la pone editorToCombo).
export function editorItemFields(item) {
  switch (item.type) {
    case 'garment':
      return [sizeField('talla', 'Talla', item.sizes)];
    case 'choice':
      return [
        { key: 'prenda', label: 'Prenda', type: 'choice', options: [...item.choices] },
        sizeField('talla', 'Talla', item.sizes),
      ];
    case 'uniform':
      return [
        sizeField('talla_camiseta', 'Talla camiseta', item.sizes),
        sizeField('talla_pantaloneta', 'Talla pantaloneta', item.sizes),
        {
          key: 'nombre',
          label: 'Nombre en la camiseta',
          type: 'text',
          maxLength: Number(item.nameMaxLength) || NAME_MAX,
        },
        {
          key: 'numero',
          label: 'Número',
          type: 'number',
          min: Number(item.numberMin) || 0,
          max: Number(item.numberMax) || NUMBER_MAX,
        },
      ];
    default:
      return [];
  }
}

// Ítem guardado -> ítem del editor. Reconoce los tipos que arma el editor; cualquier otra forma se conserva tal
// cual (`custom`) para no perder campos al editar.
export function apiItemToEditor(item) {
  const fields = item.fields || [];
  const base = { ...newEditorItem('included'), key: item.key, name: item.name || '' };
  const keys = fields.map((f) => `${f.key}:${f.type}`).join('|');
  const sizesOf = (key) => fields.find((f) => f.key === key)?.options || [...DEFAULT_SIZES];
  if (!fields.length) return base;
  if (keys === 'talla:size') return { ...base, type: 'garment', sizes: sizesOf('talla') };
  if (keys === 'prenda:choice|talla:size') {
    return {
      ...base,
      type: 'choice',
      choices: fields[0].options || [],
      sizes: sizesOf('talla'),
    };
  }
  if (keys === 'talla_camiseta:size|talla_pantaloneta:size|nombre:text|numero:number') {
    return {
      ...base,
      type: 'uniform',
      sizes: sizesOf('talla_camiseta'),
      nameMaxLength: fields[2].maxLength ?? NAME_MAX,
      numberMin: fields[3].min ?? NUMBER_MIN,
      numberMax: fields[3].max ?? NUMBER_MAX,
    };
  }
  return { ...base, type: 'custom', fields };
}

export function comboToEditor(combo) {
  return {
    items: (combo?.items || []).map(apiItemToEditor),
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
    return {
      key,
      name: (item.name || '').trim(),
      fields: item.type === 'custom' ? item.fields : editorItemFields(item),
    };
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
    const position = { n: i + 1 };
    if (!name) return { key: 'label_combo_error_item_name', values: position };
    if (names.has(name.toLowerCase()))
      return { key: 'label_combo_error_item_repeated', values: { name } };
    names.add(name.toLowerCase());
    if (['garment', 'choice', 'uniform'].includes(item.type) && !(item.sizes || []).length)
      return { key: 'label_combo_error_sizes', values: { name } };
    if (item.type === 'choice' && (item.choices || []).length < 2)
      return { key: 'label_combo_error_choices', values: { name } };
    if (item.type === 'uniform') {
      const low = Number(item.numberMin);
      const high = Number(item.numberMax);
      if (!Number.isInteger(low) || !Number.isInteger(high) || low < 0 || low > high || high > 999)
        return { key: 'label_combo_error_number_range', values: { name } };
      const max = Number(item.nameMaxLength);
      if (!Number.isInteger(max) || max < 1 || max > 40)
        return { key: 'label_combo_error_name_length', values: { name } };
    }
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

export function isCombo(product) {
  return !!product?.combo?.items?.length;
}

// Ítems con algo para llenar (los "incluidos" solo se muestran).
export function fillableItems(combo) {
  return (combo?.items || []).filter((item) => (item.fields || []).length > 0);
}

// Selecciones vacías {itemKey: {fieldKey: ''}}; una sola opción se preselecciona (p. ej. talla Única).
export function emptySelections(combo) {
  const out = {};
  fillableItems(combo).forEach((item) => {
    out[item.key] = {};
    item.fields.forEach((field) => {
      const only = (field.options || []).length === 1 ? field.options[0] : '';
      out[item.key][field.key] = only;
    });
  });
  return out;
}

// Errores por campo {`${itemKey}.${fieldKey}`: llave i18n} (vacío = todo bien). Mismas reglas que la API.
export function selectionErrors(combo, selections) {
  const errors = {};
  fillableItems(combo).forEach((item) => {
    item.fields.forEach((field) => {
      const id = `${item.key}.${field.key}`;
      const raw = selections?.[item.key]?.[field.key];
      const value = typeof raw === 'string' ? raw.trim() : raw;
      if (value === undefined || value === null || value === '') {
        errors[id] = 'label_combo_field_required';
        return;
      }
      if (
        (field.type === 'size' || field.type === 'choice') &&
        !(field.options || []).includes(value)
      )
        errors[id] = 'label_combo_field_option';
      if (field.type === 'text' && value.length > (field.maxLength || 40))
        errors[id] = 'label_combo_field_too_long';
      if (field.type === 'number') {
        const number = Number(value);
        if (!Number.isInteger(number) || number < field.min || number > field.max)
          errors[id] = 'label_combo_field_range';
      }
    });
  });
  return errors;
}

// Lo que se envía a la API: textos recortados y números como número.
export function selectionsPayload(combo, selections) {
  const out = {};
  fillableItems(combo).forEach((item) => {
    out[item.key] = {};
    item.fields.forEach((field) => {
      const raw = selections?.[item.key]?.[field.key];
      let value = typeof raw === 'string' ? raw.trim() : raw;
      if (field.type === 'number') value = Number(value);
      out[item.key][field.key] = value;
    });
  });
  return out;
}

// Resumen para mostrar (carrito, orden): [{itemName, values: [{label, value}]}], todos los ítems del combo.
export function selectionSummary(combo, selections) {
  return (combo?.items || []).map((item) => ({
    itemName: item.name,
    values: (item.fields || []).map((field) => ({
      label: field.label,
      value: selections?.[item.key]?.[field.key] ?? '',
    })),
  }));
}

// La orden guardada trae `combo: [{itemName, values: [{label, value}]}]`: mismo formato que selectionSummary.
export function orderComboSummary(orderItem) {
  return (orderItem?.combo || []).map((item) => ({
    itemName: item.itemName,
    values: (item.values || []).map((v) => ({ label: v.label, value: v.value })),
  }));
}

// Cada combo es su propia línea del carrito (cantidad 1): la clave une producto y selecciones.
export function comboLineId(productId, selections) {
  return `${productId}::${JSON.stringify(sortKeys(selections || {}))}`;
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

// Línea de la orden (POST /orders) a partir de una línea del carrito.
export function orderLine(item) {
  return {
    productId: item.id,
    quantity: item.lineId ? 1 : item.quantity,
    ...(item.colors?.[0] && { color: item.colors[0] }),
    ...(item.size && { size: item.size }),
    ...(item.comboSelections && { comboSelections: item.comboSelections }),
  };
}
