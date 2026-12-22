import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Button from '@mui/material/Button';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';
import CardActionArea from '@mui/material/CardActionArea';

import { paths } from 'src/routes/paths';

import { linkStatusChip, partnerTypeLabel } from 'src/utils/partners';

import { useGetPartners } from 'src/actions/partners';
import { DashboardContent } from 'src/layouts/dashboard';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { PartnerManageDialog } from '../partner-manage-dialog';
import { PartnerNewEditDialog } from '../partner-new-edit-dialog';

// ----------------------------------------------------------------------

function PartnerCard({ partner, onOpen }) {
  const { t } = useTranslation();
  const chip = linkStatusChip(partner.linkStatus);
  const pending = partner.invitations.filter((inv) => inv.status === 'pending').length;

  return (
    <Card sx={{ height: 1 }}>
      <CardActionArea onClick={onOpen} sx={{ p: 2.5, height: 1, alignItems: 'flex-start' }}>
        <Stack spacing={2}>
          <Stack direction="row" spacing={1.5} alignItems="center">
            <Avatar
              src={partner.logoUrl || undefined}
              alt={partner.name}
              sx={{ width: 48, height: 48, bgcolor: 'primary.lighter', color: 'primary.dark' }}
            >
              {partner.name.charAt(0).toUpperCase()}
            </Avatar>
            <Stack sx={{ minWidth: 0 }}>
              <Typography variant="subtitle1" noWrap>
                {partner.name}
              </Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t(partnerTypeLabel(partner.type))}
              </Typography>
            </Stack>
          </Stack>

          {partner.description && (
            <Typography
              variant="body2"
              sx={{
                color: 'text.secondary',
                display: '-webkit-box',
                WebkitLineClamp: 2,
                WebkitBoxOrient: 'vertical',
                overflow: 'hidden',
              }}
            >
              {partner.description}
            </Typography>
          )}

          <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
            <Label variant="soft" color={chip.color}>
              {t(chip.label)}
            </Label>
            <Label
              variant="soft"
              color="default"
              startIcon={<Iconify icon="solar:users-group-rounded-bold" />}
            >
              {partner.users.length} {partner.users.length === 1 ? 'usuario' : 'usuarios'}
            </Label>
            {!!pending && (
              <Label variant="soft" color="warning">
                {pending} {pending === 1 ? 'invitación pendiente' : 'invitaciones pendientes'}
              </Label>
            )}
          </Stack>
        </Stack>
      </CardActionArea>
    </Card>
  );
}

// Aliados del club (empresas con convenio). Solo para administradores: crear, activar/desactivar e invitar.
export function PartnerListView() {
  const { user } = useAuthContext();
  const clubName = user?.accounts?.[user?.activeAccountId]?.name;
  const { partners, partnersLoading, partnersError, partnersEmpty } = useGetPartners();

  const [editOpen, setEditOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [selectedId, setSelectedId] = useState(null);

  // Se toma de la lista para que el diálogo muestre siempre lo último después de cada acción.
  const selected = partners.find((partner) => partner.id === selectedId) ?? null;

  const openNew = () => {
    setEditing(null);
    setEditOpen(true);
  };

  if (partnersLoading) return <LoadingScreen />;

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading="Aliados"
        links={[{ name: 'Inicio', href: paths.dashboard.root }, { name: 'Aliados' }]}
        action={
          <Button
            variant="contained"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={openNew}
          >
            Nuevo aliado
          </Button>
        }
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3, maxWidth: 720 }}>
        Las empresas con convenio o patrocinio entran a su propio portal con un usuario aparte. Los
        aliados comerciales publican productos y reciben pedidos; los de salud registran la
        rehabilitación de los jugadores que el club les remita. Nunca ven el resto de la información
        del club.
      </Typography>

      {partnersError && (
        <EmptyContent
          filled
          title="No se pudieron cargar los aliados"
          description={partnersError.message}
        />
      )}

      {!partnersError && partnersEmpty && (
        <EmptyContent
          filled
          title="Aún no hay aliados"
          description="Crea el primero para invitar a sus usuarios."
          action={
            <Button variant="contained" sx={{ mt: 2 }} onClick={openNew}>
              Nuevo aliado
            </Button>
          }
          sx={{ py: 10 }}
        />
      )}

      <Grid container spacing={3}>
        {partners.map((partner) => (
          <Grid key={partner.id} xs={12} sm={6} md={4}>
            <PartnerCard partner={partner} onOpen={() => setSelectedId(partner.id)} />
          </Grid>
        ))}
      </Grid>

      <PartnerNewEditDialog
        open={editOpen}
        onClose={() => setEditOpen(false)}
        currentPartner={editing}
        onSaved={(saved) => {
          if (!editing && saved?.id) setSelectedId(saved.id);
        }}
      />

      <PartnerManageDialog
        open={!!selected && !editOpen}
        onClose={() => setSelectedId(null)}
        partner={selected}
        clubName={clubName}
        onEdit={() => {
          setEditing(selected);
          setEditOpen(true);
        }}
      />
    </DashboardContent>
  );
}
