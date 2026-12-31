import Card from '@mui/material/Card';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Divider from '@mui/material/Divider';
import Typography from '@mui/material/Typography';

import { fDateTime } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';
import { orderStatus, whatsappHref, orderWhatsappText } from 'src/utils/partner-shop';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

function ContactLine({ icon, children, href }) {
  return (
    <Stack direction="row" spacing={1} alignItems="center" sx={{ minWidth: 0 }}>
      <Iconify icon={icon} width={18} sx={{ color: 'text.disabled', flexShrink: 0 }} />
      {href ? (
        <Link href={href} target="_blank" rel="noopener" variant="body2" noWrap>
          {children}
        </Link>
      ) : (
        <Typography variant="body2" noWrap>
          {children}
        </Typography>
      )}
    </Stack>
  );
}

// Un pedido como tarjeta (se lee bien en el celular). `showBuyer`: datos de contacto del jugador (aliado y admin);
// `showPartner`: a qué aliado se le pidió (jugador y admin). `actions`: botones del que lo mira.
export function PartnerOrderCard({ order, showBuyer, showPartner, actions }) {
  const status = orderStatus(order.status);
  const { buyer } = order;
  const wa = showBuyer ? whatsappHref(buyer?.phone, orderWhatsappText(order)) : null;

  return (
    <Card sx={{ p: { xs: 2, md: 2.5 } }}>
      <Stack spacing={2}>
        <Stack direction="row" alignItems="flex-start" spacing={1.5}>
          <Stack spacing={0.25} sx={{ flexGrow: 1, minWidth: 0 }}>
            <Typography variant="subtitle1" noWrap>
              {showPartner ? order.partnerName : buyer?.name}
            </Typography>
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              Pedido {order.number} · {fDateTime(order.createdAt)}
            </Typography>
          </Stack>
          <Label
            color={status.color}
            variant="soft"
            startIcon={<Iconify icon={status.icon} />}
            sx={{ flexShrink: 0 }}
          >
            {status.label}
          </Label>
        </Stack>

        {showBuyer && (
          <Stack
            spacing={0.75}
            sx={{ p: 1.5, borderRadius: 1, bgcolor: (t) => t.palette.background.neutral }}
          >
            {showPartner && <ContactLine icon="solar:user-bold-duotone">{buyer?.name}</ContactLine>}
            {buyer?.team && (
              <ContactLine icon="solar:users-group-rounded-bold-duotone">{buyer.team}</ContactLine>
            )}
            {buyer?.phone && (
              <ContactLine icon="logos:whatsapp-icon" href={wa}>
                {buyer.phone}
              </ContactLine>
            )}
            {buyer?.email && (
              <ContactLine icon="solar:letter-bold-duotone" href={`mailto:${buyer.email}`}>
                {buyer.email}
              </ContactLine>
            )}
          </Stack>
        )}

        <Stack spacing={1}>
          {order.items.map((item) => (
            <Stack key={item.productId} direction="row" spacing={1.5} alignItems="baseline">
              <Typography variant="body2" sx={{ flexGrow: 1 }}>
                {item.quantity} × {item.name}
              </Typography>
              <Typography variant="body2" sx={{ color: 'text.secondary', flexShrink: 0 }}>
                {fCurrency(item.lineTotal)}
              </Typography>
            </Stack>
          ))}
          {order.notes && (
            <Typography variant="body2" sx={{ color: 'text.secondary', fontStyle: 'italic' }}>
              “{order.notes}”
            </Typography>
          )}
        </Stack>

        <Divider sx={{ borderStyle: 'dashed' }} />

        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={1.5}
          alignItems={{ xs: 'stretch', sm: 'center' }}
        >
          <Stack sx={{ flexGrow: 1 }}>
            <Typography variant="subtitle1">{fCurrency(order.total)}</Typography>
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              Pago coordinado con el aliado
            </Typography>
            {order.clubEarnings > 0 && (
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                Ganancia del club: {fCurrency(order.clubEarnings)}
              </Typography>
            )}
          </Stack>
          {actions}
        </Stack>
      </Stack>
    </Card>
  );
}
