import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';

import { Label } from 'src/components/label';

// ----------------------------------------------------------------------
// One stats card (cardsToView output, kind 'stats'): a grid of label / value pairs.

export function InsightStatList({ stats }) {
  const visible = stats.filter((stat) => stat.format !== 'flag' || stat.value);

  return (
    <Box
      sx={{
        display: 'grid',
        gap: 2,
        gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', sm: 'repeat(3, minmax(0, 1fr))' },
      }}
    >
      {visible.map((stat) =>
        stat.format === 'flag' ? (
          <Box key={stat.key} sx={{ display: 'flex', alignItems: 'center' }}>
            <Label color="error">{stat.value}</Label>
          </Box>
        ) : (
          <Box key={stat.key} sx={{ minWidth: 0 }}>
            <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block' }} noWrap>
              {stat.label}
            </Typography>
            <Typography variant="h6" sx={{ wordBreak: 'break-word' }}>
              {stat.value}
            </Typography>
          </Box>
        )
      )}
    </Box>
  );
}

export function InsightStatsCard({ card, sx }) {
  return (
    <Card sx={{ height: 1, ...sx }}>
      <CardHeader title={card.title} />
      <Box sx={{ p: 3 }}>
        <InsightStatList stats={card.stats} />
      </Box>
    </Card>
  );
}
