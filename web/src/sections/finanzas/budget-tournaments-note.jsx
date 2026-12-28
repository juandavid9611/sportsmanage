import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Link from '@mui/material/Link';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { Iconify } from 'src/components/iconify';

import { FinanceTournamentChargesListDialog } from './finance-tournament-charges-list-dialog';

// ----------------------------------------------------------------------
// Lo que se movió por torneos en el mes. Va fuera de las cuentas del presupuesto del club, pero a la vista.

export function BudgetTournamentsNote({ received, spent, unlinked, looseCharges }) {
  const { t } = useTranslation();
  const [listing, setListing] = useState(false);
  if (!received && !spent && !looseCharges.length) return null;
  return (
    <Card sx={{ p: 2.5, boxShadow: 'none', bgcolor: 'background.neutral' }}>
      <Stack
        spacing={2}
        direction={{ xs: 'column', sm: 'row' }}
        alignItems={{ xs: 'flex-start', sm: 'center' }}
      >
        <Iconify
          icon="solar:cup-star-bold-duotone"
          width={28}
          sx={{ flexShrink: 0, color: 'text.secondary' }}
        />
        <Box sx={{ flexGrow: 1 }}>
          <Typography variant="subtitle2">{t('label_budget_tournaments_apart')}</Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {t('label_budget_tournaments_apart_amounts', {
              received: fCurrency(received),
              spent: fCurrency(spent),
            })}
            {unlinked > 0 && ` ${t('label_budget_tournaments_unlinked', { count: unlinked })}`}
          </Typography>
          {looseCharges.length > 0 && (
            <Typography variant="body2" sx={{ mt: 0.5 }}>
              {`${t('label_budget_tournaments_loose', { count: looseCharges.length })} `}
              <Link component="button" variant="subtitle2" onClick={() => setListing(true)}>
                {t('label_budget_tournaments_loose_view')}
              </Link>
            </Typography>
          )}
        </Box>
        <Button
          variant="soft"
          component={RouterLink}
          href={paths.dashboard.finanzas.tournaments}
          sx={{ flexShrink: 0 }}
        >
          {t('label_budget_tournaments_view')}
        </Button>
      </Stack>
      {listing && (
        <FinanceTournamentChargesListDialog
          open
          title={t('label_budget_tournaments_loose_title')}
          hint={t('label_budget_tournaments_loose_hint')}
          looseCharges={looseCharges}
          onClose={() => setListing(false)}
        />
      )}
    </Card>
  );
}
