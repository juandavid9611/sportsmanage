// Builds an .xlsx in the browser and downloads it. exceljs is loaded on demand (large bundle).
//
// sheets: [{ name, columns: [{ header, key, width, money? }], rows, totalRow? }]
// `money` columns get a thousands format; `totalRow` is appended in bold after the rows.

const HEADER_FILL = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFDCE6F1' } };
const MONEY_FORMAT = '#,##0';

export async function downloadExcel({ fileName, sheets }) {
  const { default: ExcelJS } = await import('exceljs');

  const workbook = new ExcelJS.Workbook();
  workbook.created = new Date();

  sheets.forEach(({ name, columns, rows, totalRow }) => {
    const sheet = workbook.addWorksheet(name);
    sheet.columns = columns.map(({ header, key, width }) => ({ header, key, width }));
    sheet.addRows(rows);

    if (totalRow) {
      const row = sheet.addRow(totalRow);
      row.font = { bold: true };
      row.border = { top: { style: 'thin' } };
    }

    columns.forEach((col, index) => {
      if (col.money) sheet.getColumn(index + 1).numFmt = MONEY_FORMAT;
    });

    const header = sheet.getRow(1);
    header.font = { bold: true };
    header.alignment = { vertical: 'middle', horizontal: 'center', wrapText: true };
    header.height = 30;
    header.eachCell((cell) => {
      cell.fill = HEADER_FILL;
      cell.border = { bottom: { style: 'medium' } };
    });
    sheet.views = [{ state: 'frozen', ySplit: 1 }];
    sheet.autoFilter = { from: { row: 1, column: 1 }, to: { row: 1, column: columns.length } };
  });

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
}

export const todayIso = () => new Date().toISOString().slice(0, 10);
