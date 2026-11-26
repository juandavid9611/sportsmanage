import { fDate } from 'src/utils/format-time';

import { PRODUCT_SIZE_OPTIONS } from 'src/_mock';

// Orders that will never be produced.
const EXCLUDED_STATUSES = new Set(['cancelled', 'refunded']);

// Money received. `pending` and `processing` are created but not paid yet.
const PAID_STATUSES = new Set(['paid', 'completed']);

export const isOrderPaid = (order) => PAID_STATUSES.has(order?.status);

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

const byText = (a, b) => (a || '').localeCompare(b || '', 'es', { sensitivity: 'base' });

// One row per garment line: what the supplier needs to make and label each piece.
export function buildSupplierRows(orders, workspaceNames = {}, scope = 'all') {
  const inScope = EXPORT_SCOPES[scope] || EXPORT_SCOPES.all;
  const rows = [];
  orders
    .filter((order) => !EXCLUDED_STATUSES.has(order.status) && inScope(order))
    .forEach((order) => {
      (order.items || []).forEach((item) => {
        rows.push({
          player: order.customer?.name || order.customer?.email || '',
          category: workspaceNames[order.workspaceId] || '',
          product: item.name || '',
          version: item.colors?.[0] || '',
          size: item.size || '',
          sleeve: item.sleeve || '',
          jerseyName: item.jerseyName || '',
          jerseyNumber: item.jerseyNumber ? Number(item.jerseyNumber) : '',
          quantity: item.quantity || 0,
          notes: item.notes || '',
          payment: isOrderPaid(order) ? 'paid' : 'pending',
          orderNumber: order.orderNumber || '',
          date: order.createdAt ? fDate(order.createdAt) : '',
          email: order.customer?.email || '',
          phone: order.customer?.phoneNumber || '',
        });
      });
    });

  return rows.sort(
    (a, b) =>
      byText(a.product, b.product) ||
      byText(a.category, b.category) ||
      (a.jerseyNumber === '' ? 1e9 : a.jerseyNumber) -
        (b.jerseyNumber === '' ? 1e9 : b.jerseyNumber) ||
      byText(a.player, b.player)
  );
}

// Units to produce per product / version / size / sleeve.
export function buildProductionTotals(rows) {
  const map = new Map();
  rows.forEach((r) => {
    const key = [r.product, r.version, r.size, r.sleeve].join('\u0000');
    const current = map.get(key) || {
      product: r.product,
      version: r.version,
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
      byText(a.version, b.version) ||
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
    { header: t('label_export_product'), key: 'product', width: 28 },
    { header: t('label_jersey_location'), key: 'version', width: 16 },
    { header: t('word_size'), key: 'size', width: 8 },
    { header: t('label_sleeve'), key: 'sleeve', width: 9 },
    { header: t('label_jersey_name'), key: 'jerseyName', width: 20 },
    { header: t('label_jersey_number'), key: 'jerseyNumber', width: 10 },
    { header: t('word_quantity'), key: 'quantity', width: 10 },
    { header: t('label_order_item_notes'), key: 'notes', width: 36 },
    { header: t('label_export_payment'), key: 'payment', width: 12 },
    { header: t('order'), key: 'orderNumber', width: 12 },
    { header: t('label_date'), key: 'date', width: 14 },
    { header: t('label_export_email'), key: 'email', width: 28 },
    { header: t('label_export_phone'), key: 'phone', width: 16 },
  ];
  detail.addRows(rows);
  styleSheet(detail);

  const summary = workbook.addWorksheet(t('label_export_sheet_totals'));
  summary.columns = [
    { header: t('label_export_product'), key: 'product', width: 28 },
    { header: t('label_jersey_location'), key: 'version', width: 16 },
    { header: t('word_size'), key: 'size', width: 8 },
    { header: t('label_sleeve'), key: 'sleeve', width: 9 },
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
