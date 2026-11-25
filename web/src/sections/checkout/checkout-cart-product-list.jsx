import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';

import { Scrollbar } from 'src/components/scrollbar';
import { TableHeadCustom } from 'src/components/table';

import { cartKey } from 'src/sections/product/combo-logic';

import { CheckoutCartProduct } from './checkout-cart-product';

// ----------------------------------------------------------------------

// label values below are i18n keys, resolved via t() inside TableHeadCustom.
const TABLE_HEAD = [
  { id: '', width: 88 },
  { id: 'product', label: 'product' },
  { id: 'price', label: 'price' },
  { id: 'quantity', label: 'label_quantity' },
  { id: 'totalAmount', label: 'label_total_price', align: 'right' },
];

// ----------------------------------------------------------------------

export function CheckoutCartProductList({
  products,
  onDelete,
  onIncreaseQuantity,
  onDecreaseQuantity,
}) {
  return (
    <Scrollbar>
      <Table sx={{ minWidth: 720 }}>
        <TableHeadCustom headLabel={TABLE_HEAD} />

        <TableBody>
          {products.map((row) => (
            <CheckoutCartProduct
              key={cartKey(row)}
              row={row}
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
