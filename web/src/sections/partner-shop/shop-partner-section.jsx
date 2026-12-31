import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Typography from '@mui/material/Typography';

import { BenefitProductGrid } from './benefit-product-grid';

// ----------------------------------------------------------------------

// Un aliado dentro de la Tienda: quién es y sus productos con el precio del convenio.
export function ShopPartnerSection({ partner, items }) {
  return (
    <Stack component="section" spacing={2.5}>
      <Stack direction="row" spacing={2} alignItems="center">
        <Avatar
          src={partner.logoUrl || undefined}
          alt={partner.name}
          sx={{ width: 48, height: 48, bgcolor: 'primary.lighter', color: 'primary.dark' }}
        >
          {partner.name.charAt(0).toUpperCase()}
        </Avatar>
        <Stack sx={{ minWidth: 0 }}>
          <Typography variant="h5">{partner.name}</Typography>
          {partner.description && (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {partner.description}
            </Typography>
          )}
        </Stack>
      </Stack>

      <BenefitProductGrid items={items} />
    </Stack>
  );
}
