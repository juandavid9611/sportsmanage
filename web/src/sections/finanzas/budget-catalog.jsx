import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import CardHeader from '@mui/material/CardHeader';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';

import { fCurrency } from 'src/utils/format-number';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';

// ----------------------------------------------------------------------
// Catálogo de ítems fijos: se define una vez y cada mes solo se eligen los que aplican.

export function BudgetCatalog({ items, categoryNameOf, onAdd, onEdit, onDeactivate, onReactivate }) {
  const { t } = useTranslation();

  const sorted = [...items].sort((a, b) => Number(b.is_active) - Number(a.is_active));

  return (
    <Card>
      <CardHeader
        title={t('label_budget_tab_items')}
        subheader={t('label_budget_catalog_hint')}
        action={
          <Button
            variant="contained"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={onAdd}
          >
            {t('label_budget_item_add')}
          </Button>
        }
        sx={{ mb: 1 }}
      />

      {sorted.length === 0 ? (
        <EmptyContent
          title={t('label_budget_empty_items_title')}
          description={t('label_budget_empty_items_desc')}
          sx={{ py: 8 }}
        />
      ) : (
        <Stack divider={<Divider sx={{ borderStyle: 'dashed' }} />} sx={{ px: { xs: 2, sm: 3 }, pb: 1 }}>
          {sorted.map((item) => (
            <Stack
              key={item.id}
              direction="row"
              alignItems="center"
              spacing={2}
              sx={{ py: 1.75, opacity: item.is_active ? 1 : 0.6 }}
            >
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Stack direction="row" alignItems="center" spacing={1}>
                  <Typography variant="subtitle2" noWrap>
                    {item.name}
                  </Typography>
                  {!item.is_active && (
                    <Label variant="soft">{t('label_budget_item_inactive')}</Label>
                  )}
                  {categoryNameOf?.(item.workspace_id) && (
                    <Label variant="soft" color="default">
                      {categoryNameOf(item.workspace_id)}
                    </Label>
                  )}
                </Stack>
                <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                  {item.category}
                </Typography>
              </Box>

              <Typography variant="subtitle2" sx={{ whiteSpace: 'nowrap' }}>
                {fCurrency(item.unit_cost)}
              </Typography>

              <Stack direction="row">
                <Tooltip title={t('label_budget_item_edit')}>
                  <IconButton onClick={() => onEdit(item)}>
                    <Iconify icon="solar:pen-bold" />
                  </IconButton>
                </Tooltip>

                {item.is_active ? (
                  <Tooltip title={t('label_budget_item_deactivate')}>
                    <IconButton color="error" onClick={() => onDeactivate(item)}>
                      <Iconify icon="solar:trash-bin-trash-bold" />
                    </IconButton>
                  </Tooltip>
                ) : (
                  <Tooltip title={t('label_budget_item_reactivate')}>
                    <IconButton color="success" onClick={() => onReactivate(item)}>
                      <Iconify icon="solar:restart-bold" />
                    </IconButton>
                  </Tooltip>
                )}
              </Stack>
            </Stack>
          ))}
        </Stack>
      )}
    </Card>
  );
}
