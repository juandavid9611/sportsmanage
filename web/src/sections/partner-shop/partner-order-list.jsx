import { useState } from 'react';

import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import Stack from '@mui/material/Stack';

import { countByStatus, ORDER_STATUSES } from 'src/utils/partner-shop';

import { Label } from 'src/components/label';
import { EmptyContent } from 'src/components/empty-content';

import { PartnerOrderCard } from './partner-order-card';

// ----------------------------------------------------------------------

// Pedidos con pestañas por estado. `renderActions(order)` pone los botones de cada tarjeta.
export function PartnerOrderList({
  orders,
  showBuyer,
  showPartner,
  renderActions,
  emptyTitle,
  emptyText,
}) {
  const [tab, setTab] = useState('all');
  const counts = countByStatus(orders);
  const shown = tab === 'all' ? orders : orders.filter((o) => o.status === tab);

  return (
    <Stack spacing={2.5}>
      <Tabs
        value={tab}
        onChange={(_, value) => setTab(value)}
        variant="scrollable"
        allowScrollButtonsMobile
      >
        {[{ value: 'all', label: 'Todos', color: 'default' }, ...ORDER_STATUSES].map((s) => (
          <Tab
            key={s.value}
            value={s.value}
            label={s.label}
            iconPosition="end"
            icon={
              <Label variant={tab === s.value ? 'filled' : 'soft'} color={s.color}>
                {counts[s.value]}
              </Label>
            }
          />
        ))}
      </Tabs>

      {shown.length ? (
        shown.map((order) => (
          <PartnerOrderCard
            key={order.id}
            order={order}
            showBuyer={showBuyer}
            showPartner={showPartner}
            actions={renderActions?.(order)}
          />
        ))
      ) : (
        <EmptyContent
          filled
          title={tab === 'all' ? emptyTitle : 'Sin pedidos en este estado'}
          description={tab === 'all' ? emptyText : undefined}
          sx={{ py: 8 }}
        />
      )}
    </Stack>
  );
}
