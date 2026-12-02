import { useTranslation } from 'react-i18next';

import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';

import { Scrollbar } from 'src/components/scrollbar';
import { TableHeadCustom } from 'src/components/table';

import { cartKey } from 'src/sections/product/combo-logic';

import { CheckoutCartProduct } from './checkout-cart-product';

// ----------------------------------------------------------------------

// label values below are i18n keys (translated here: TableHeadCustom only translates sortable heads). Same order as
// the cells of CheckoutCartProduct: product, price, quantity, total, delete.
const TABLE_HEAD = [
  { id: 'product', label: 'product' },
  { id: 'price', label: 'price' },
  { id: 'quantity', label: 'word_quantity' },
  { id: 'totalAmount', label: 'label_checkout_line_total', align: 'right' },
  { id: 'actions', label: '', width: 64 },
];

// ----------------------------------------------------------------------

// `jersey` = { board, loading, error, blocked: [cart keys], workspaceName } for the combo lines' numbers.
export function CheckoutCartProductList({
  products,
  jersey,
  onDelete,
  onIncreaseQuantity,
  onDecreaseQuantity,
  onChangeJerseyNumber,
}) {
  const { t } = useTranslation();
  return (
    <Scrollbar>
      <Table sx={{ minWidth: 720 }}>
        <TableHeadCustom
          headLabel={TABLE_HEAD.map((head) => ({
            ...head,
            label: head.label ? t(head.label) : '',
          }))}
        />

        <TableBody>
          {products.map((row) => (
            <CheckoutCartProduct
              key={cartKey(row)}
              row={row}
              jersey={jersey && { ...jersey, blocked: jersey.blocked.includes(cartKey(row)) }}
              onChangeJerseyNumber={(number) => onChangeJerseyNumber?.(cartKey(row), number)}
              onDelete={() => onDelete(cartKey(row))}
              onDecrease={() => onDecreaseQuantity(cartKey(row))}
              onIncrease={() => onIncreaseQuantity(cartKey(row))}
            />
          ))}
        </TableBody>
      </Table>
    </Scrollbar>
  );
}
