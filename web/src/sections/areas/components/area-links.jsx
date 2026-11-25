import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';

import { RouterLink } from 'src/routes/components';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------
// Links from a landing page to the screens of its area (secondary actions: `soft`).
// links = [{ key, label, href }]

export function AreaLinks({ links, sx }) {
  if (!links.length) return null;

  return (
    <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', mb: 3, ...sx }}>
      {links.map((link) => (
        <Button
          key={link.key}
          component={RouterLink}
          href={link.href}
          variant="soft"
          color="inherit"
          size="small"
          endIcon={<Iconify icon="eva:arrow-ios-forward-fill" width={16} />}
        >
          {link.label}
        </Button>
      ))}
    </Stack>
  );
}
