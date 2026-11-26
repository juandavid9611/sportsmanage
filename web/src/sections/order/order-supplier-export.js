import { fDate } from 'src/utils/format-time';

import { PRODUCT_SIZE_OPTIONS } from 'src/_mock';

// Orders that will never be produced.
const EXCLUDED_STATUSES = new Set(['cancelled', 'refunded']);

// Money received. `pending` and `processing` are created but not paid yet.
const PAID_STATUSES = new Set(['paid', 'completed']);

export const isOrderPaid = (order) => PAID_STATUSES.has(order?.status);

// Cancelled/refunded orders are never sent to the supplier.
export const isOrderExportable = (order) => !EXCLUDED_STATUSES.has(order?.status);

// Export scopes offered in the order list menu.
export const EXPORT_SCOPES = {
  all: () => true,
  unpaid: (order) => !isOrderPaid(order),
  paid: isOrderPaid,
};

const SIZE_ORDER = PRODUCT_SIZE_OPTIONS.map((o) => o.value);

const sizeRank = (size) => {
  const i = SIZE_ORDER.indexOf(size);
  return i === -1 ? SIZE_ORDER.length : i;
};

const byText = (a, b) => `${a ?? ''}`.localeCompare(`${b ?? ''}`, 'es', { sensitivity: 'base' });

const numberOrEmpty = (value) => {
  if (value === null || value === undefined || value === '') return '';
  const n = Number(value);
  return Number.isNaN(n) ? value : n;
};

// Garments of one order line. A combo expands into one garment per chosen item (uniform,
// jacket...); items with nothing chosen (e.g. the registration) are not garments.
function lineGarments(item) {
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

// One row per garment: what the supplier needs to make and label each piece.
export function buildSupplierRows(orders, workspaceNames = {}, scope = 'all') {
  const inScope = EXPORT_SCOPES[scope] || EXPORT_SCOPES.all;
  const rows = [];
  orders
    .filter((order) => !EXCLUDED_STATUSES.has(order.status) && inScope(order))
    .forEach((order) => {
      (order.items || []).forEach((item) => {
        lineGarments(item).forEach((garment) => {
          rows.push({
            player: order.customer?.name || order.customer?.email || '',
            category: workspaceNames[order.workspaceId] || '',
            ...garment,
            payment: isOrderPaid(order) ? 'paid' : 'pending',
            orderNumber: order.orderNumber || '',
            date: order.createdAt ? fDate(order.createdAt) : '',
            email: order.customer?.email || '',
            phone: order.customer?.phoneNumber || '',
          });
        });
      });
    });

  const num = (r) => (typeof r.jerseyNumber === 'number' ? r.jerseyNumber : 1e9);
  return rows.sort(
    (a, b) =>
      byText(a.product, b.product) ||
      byText(a.category, b.category) ||
      num(a) - num(b) ||
      byText(a.player, b.player)
  );
}

// Units to produce per product / size / sleeve.
export function buildProductionTotals(rows) {
  const map = new Map();
  rows.forEach((r) => {
    const key = [r.product, r.size, r.sleeve].join('\u0000');
    const current = map.get(key) || {
      product: r.product,
      size: r.size,
      sleeve: r.sleeve,
      quantity: 0,
    };
    current.quantity += r.quantity;
    map.set(key, current);
  });
  return [...map.values()].sort(
    (a, b) =>
      byText(a.product, b.product) ||
      sizeRank(a.size) - sizeRank(b.size) ||
      byText(a.size, b.size) ||
      byText(a.sleeve, b.sleeve)
  );
}

const HEADER_FILL = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFDCE6F1' } };

function styleSheet(sheet) {
  const header = sheet.getRow(1);
  header.font = { bold: true };
  header.alignment = { vertical: 'middle', horizontal: 'center', wrapText: true };
  header.height = 30;
  header.eachCell((cell) => {
    cell.fill = HEADER_FILL;
    cell.border = { bottom: { style: 'medium' } };
  });
  sheet.views = [{ state: 'frozen', ySplit: 1 }];
  sheet.autoFilter = { from: { row: 1, column: 1 }, to: { row: 1, column: sheet.columnCount } };
}

// Builds the .xlsx and triggers the download. exceljs is loaded on demand (large bundle).
export async function downloadSupplierExcel({ orders, workspaceNames, t, fileName, scope }) {
  const { default: ExcelJS } = await import('exceljs');

  const rows = buildSupplierRows(orders, workspaceNames, scope).map((r) => ({
    ...r,
    payment: t(r.payment === 'paid' ? 'label_export_payment_paid' : 'label_export_payment_pending'),
  }));
  const totals = buildProductionTotals(rows);

  const workbook = new ExcelJS.Workbook();
  workbook.created = new Date();

  const detail = workbook.addWorksheet(t('label_export_sheet_players'));
  detail.columns = [
    { header: t('label_export_player'), key: 'player', width: 30 },
    { header: t('category'), key: 'category', width: 16 },
    { header: t('label_export_combo'), key: 'combo', width: 22 },
    { header: t('label_export_product'), key: 'product', width: 26 },
    { header: t('word_size'), key: 'size', width: 8 },
    { header: t('label_export_sleeve'), key: 'sleeve', width: 14 },
    { header: t('label_export_jersey_name'), key: 'jerseyName', width: 18 },
    { header: t('label_jersey_number'), key: 'jerseyNumber', width: 10 },
    { header: t('word_quantity'), key: 'quantity', width: 10 },
    { header: t('label_export_payment'), key: 'payment', width: 12 },
    { header: t('order'), key: 'orderNumber', width: 14 },
    { header: t('label_date'), key: 'date', width: 14 },
    { header: t('label_export_email'), key: 'email', width: 28 },
    { header: t('label_export_phone'), key: 'phone', width: 16 },
  ];
  detail.addRows(rows);
  styleSheet(detail);

  const summary = workbook.addWorksheet(t('label_export_sheet_totals'));
  summary.columns = [
    { header: t('label_export_product'), key: 'product', width: 26 },
    { header: t('word_size'), key: 'size', width: 8 },
    { header: t('label_export_sleeve'), key: 'sleeve', width: 14 },
    { header: t('word_quantity'), key: 'quantity', width: 10 },
  ];
  summary.addRows(totals);
  const totalRow = summary.addRow({
    product: t('total'),
    quantity: totals.reduce((sum, r) => sum + r.quantity, 0),
  });
  totalRow.font = { bold: true };
  totalRow.border = { top: { style: 'thin' } };
  styleSheet(summary);

  const buffer = await workbook.xlsx.writeBuffer();
  const blob = new Blob([buffer], {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);

  return rows.length;
}
