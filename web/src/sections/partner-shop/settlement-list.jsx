import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Divider from '@mui/material/Divider';
import Typography from '@mui/material/Typography';

import { fCurrency } from 'src/utils/format-number';
import { monthLabel, settlementsByMonth } from 'src/utils/partner-shop';

// ----------------------------------------------------------------------

function detail(row) {
  const units = row.units === 1 ? '1 unidad entregada' : `${row.units} unidades entregadas`;
  const orders = row.orders === 1 ? '1 pedido' : `${row.orders} pedidos`;
  return `${units} en ${orders} · Cobrado a jugadores: ${fCurrency(row.sold)}`;
}

// Cuentas entre el club y los aliados, un bloque por mes. `forPartner`: lo mira el aliado ("Le debes al club").
export function SettlementList({ settlements, forPartner }) {
  return (
    <Stack spacing={2.5}>
      {settlementsByMonth(settlements).map(({ month, rows, total }) => (
        <Card key={month} sx={{ p: { xs: 2, md: 2.5 } }}>
          <Stack direction="row" spacing={2} alignItems="baseline" justifyContent="space-between">
            <Typography variant="subtitle1">{monthLabel(month)}</Typography>
            <Typography variant="h6">{fCurrency(total)}</Typography>
          </Stack>
          <Stack
            spacing={1.5}
            divider={<Divider sx={{ borderStyle: 'dashed' }} />}
            sx={{ mt: 1.5 }}
          >
            {rows.map((row) => (
              <Stack key={row.partnerId} spacing={0.25}>
                <Typography variant="body2">
                  {row.clubEarnings > 0 && forPartner && 'Le debes al club '}
                  {row.clubEarnings > 0 && !forPartner && `${row.partnerName} le debe al club `}
                  {row.clubEarnings > 0 ? (
                    <strong>{fCurrency(row.clubEarnings)}</strong>
                  ) : (
                    `${forPartner ? '' : `${row.partnerName}: `}Sin ganancia para el club`
                  )}
                </Typography>
                <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                  {detail(row)}
                </Typography>
              </Stack>
            ))}
          </Stack>
        </Card>
      ))}
    </Stack>
  );
}
