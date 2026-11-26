import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Table from '@mui/material/Table';
import TableRow from '@mui/material/TableRow';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';

import { Label } from 'src/components/label';
import { Scrollbar } from 'src/components/scrollbar';

import { InsightStatList } from './insight-stats-card';

// ----------------------------------------------------------------------
// One ranking / table card (cardsToView output, kind 'ranking'): optional summary stats, then the rows.

export function InsightRankingCard({ card, sx }) {
  const { t } = useTranslation();

  return (
    <Card sx={{ height: 1, ...sx }}>
      <CardHeader title={card.title} />

      {card.stats.length > 0 && (
        <Box sx={{ px: 3, pt: 2 }}>
          <InsightStatList stats={card.stats} />
        </Box>
      )}

      {card.rows.length === 0 ? (
        <Typography variant="body2" sx={{ color: 'text.secondary', px: 3, py: 3 }}>
          {t('insight_no_rows')}
        </Typography>
      ) : (
        <Scrollbar sx={{ mt: 1 }}>
          <Table size="small" sx={{ minWidth: 320 }}>
            <TableHead>
              <TableRow>
                <TableCell>{t('insight_column_name')}</TableCell>
                {card.columns.map((column) => (
                  <TableCell key={column.key} align={column.format === 'flag' ? 'left' : 'right'}>
                    {column.format === 'flag' ? '' : column.label}
                  </TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {card.rows.map((row) => (
                <TableRow key={row.id}>
                  <TableCell sx={{ maxWidth: 200 }}>
                    <Typography variant="body2" noWrap>
                      {row.name}
                    </Typography>
                  </TableCell>
                  {row.values.map((value) => (
                    <TableCell key={value.key} align={value.format === 'flag' ? 'left' : 'right'}>
                      {value.format === 'flag' ? (
                        value.value && <Label color="error">{value.value}</Label>
                      ) : (
                        value.value
                      )}
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Scrollbar>
      )}
    </Card>
  );
}
