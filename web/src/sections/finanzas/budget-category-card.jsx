import { useId } from 'react';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Collapse from '@mui/material/Collapse';
import ButtonBase from '@mui/material/ButtonBase';
import Typography from '@mui/material/Typography';

import { varAlpha } from 'src/theme/styles';

import { Iconify } from 'src/components/iconify';

import { categoryIcon } from './budget-labels';

// ----------------------------------------------------------------------
// Una categoría del presupuesto: cerrada muestra solo el total; al abrirla aparecen sus conceptos.

// En el celular el nombre y el detalle pueden ocupar dos líneas antes de cortarse.
const twoLines = {
  overflow: 'hidden',
  display: '-webkit-box',
  WebkitBoxOrient: 'vertical',
  WebkitLineClamp: { xs: '2', sm: '1' },
};

export function BudgetCategoryCard({
  category,
  title,
  caption,
  value,
  bar,
  color,
  open,
  onToggle,
  children,
}) {
  const contentId = useId();
  return (
    <Card>
      <ButtonBase
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={contentId}
        sx={{ width: 1, p: 2, display: 'block', textAlign: 'left' }}
      >
        <Stack direction="row" alignItems="center" spacing={2}>
          <Box
            sx={{
              width: 44,
              height: 44,
              flexShrink: 0,
              display: 'flex',
              borderRadius: 1.5,
              alignItems: 'center',
              justifyContent: 'center',
              color,
              bgcolor: (theme) => varAlpha(theme.vars.palette.grey['500Channel'], 0.12),
            }}
          >
            <Iconify icon={categoryIcon(category)} width={24} />
          </Box>
          <Box sx={{ flexGrow: 1, minWidth: 0 }}>
            <Typography variant="subtitle1" sx={twoLines}>
              {title}
            </Typography>
            <Typography variant="body2" sx={{ ...twoLines, color: 'text.secondary' }}>
              {caption}
            </Typography>
          </Box>
          <Box sx={{ textAlign: 'right', flexShrink: 0 }}>{value}</Box>
          <Iconify
            icon="eva:arrow-ios-downward-fill"
            sx={{
              flexShrink: 0,
              color: 'text.disabled',
              transition: 'transform .2s',
              transform: open ? 'rotate(180deg)' : 'none',
            }}
          />
        </Stack>
        {bar}
      </ButtonBase>
      <Collapse in={open} id={contentId} unmountOnExit>
        <Box sx={{ px: 2, pb: 2 }}>{children}</Box>
      </Collapse>
    </Card>
  );
}
