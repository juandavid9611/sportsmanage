import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Dialog from '@mui/material/Dialog';
import Button from '@mui/material/Button';
import Switch from '@mui/material/Switch';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import { useTheme } from '@mui/material/styles';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import useMediaQuery from '@mui/material/useMediaQuery';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import FormControlLabel from '@mui/material/FormControlLabel';

import { useCopyToClipboard } from 'src/hooks/use-copy-to-clipboard';

import {
  userStatusChip,
  linkStatusChip,
  partnerTypeLabel,
  invitationShareText,
  invitationStatusChip,
} from 'src/utils/partners';

import {
  invitePartnerUser,
  setPartnerUserStatus,
  setPartnerLinkStatus,
  resendPartnerInvitation,
  revokePartnerInvitation,
} from 'src/actions/partners';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

function Section({ title, children, action }) {
  return (
    <Stack spacing={1.5}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1}>
        <Typography variant="subtitle2">{title}</Typography>
        {action}
      </Stack>
      {children}
    </Stack>
  );
}

function Row({ primary, secondary, chip, actions }) {
  const { t } = useTranslation();
  return (
    <Stack
      direction={{ xs: 'column', sm: 'row' }}
      alignItems={{ xs: 'flex-start', sm: 'center' }}
      spacing={1}
      sx={{ p: 1.5, borderRadius: 1.5, bgcolor: (th) => th.palette.background.neutral }}
    >
      <Box sx={{ flexGrow: 1, minWidth: 0 }}>
        <Typography variant="body2" noWrap>
          {primary}
        </Typography>
        {secondary && (
          <Typography variant="caption" sx={{ color: 'text.secondary' }} noWrap component="div">
            {secondary}
          </Typography>
        )}
      </Box>
      <Stack direction="row" alignItems="center" spacing={0.5}>
        {chip && (
          <Label variant="soft" color={chip.color}>
            {t(chip.label)}
          </Label>
        )}
        {actions}
      </Stack>
    </Stack>
  );
}

// Gestión de un aliado desde el club: activarlo o desactivarlo, quién tiene acceso y las invitaciones pendientes.
export function PartnerManageDialog({ open, onClose, partner, clubName, onEdit }) {
  const theme = useTheme();
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'));
  const { copy } = useCopyToClipboard();

  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(null);
  const [confirmDisable, setConfirmDisable] = useState(false);
  const [revoking, setRevoking] = useState(null); // invitación a anular, pendiente de confirmar
  const { t } = useTranslation();

  if (!partner) return null;

  const active = partner.linkStatus === 'active';
  const linkChip = linkStatusChip(partner.linkStatus);

  const run = async (key, fn, success) => {
    setBusy(key);
    try {
      await fn();
      if (success) toast.success(success);
      return true;
    } catch (error) {
      toast.error(error?.message || 'No se pudo completar la acción');
      return false;
    } finally {
      setBusy(null);
    }
  };

  const onInvite = async () => {
    const ok = await run(
      'invite',
      () => invitePartnerUser(partner.id, email.trim()),
      'Invitación creada. Comparte el enlace con la persona.'
    );
    if (ok) setEmail('');
  };

  const onToggleLink = async () => {
    if (active) {
      setConfirmDisable(true);
      return;
    }
    await run(
      'link',
      () => setPartnerLinkStatus(partner.id, 'active'),
      'Aliado activado en el club'
    );
  };

  const shareText = (inv) =>
    invitationShareText(t, { partnerName: partner.name, clubName, url: inv.inviteUrl });

  const onCopy = async (inv) => {
    const ok = await copy(inv.inviteUrl);
    if (ok) toast.success('Enlace copiado');
    else toast.error('No se pudo copiar el enlace');
  };

  return (
    <>
      <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" fullScreen={fullScreen}>
        <DialogTitle sx={{ pb: 1 }}>
          <Stack
            direction="row"
            alignItems="center"
            spacing={1}
            sx={{ flexWrap: 'wrap', rowGap: 1 }}
          >
            <Box component="span" sx={{ mr: 'auto' }}>
              {partner.name}
            </Box>
            <Label variant="soft" color="info">
              {t(partnerTypeLabel(partner.type))}
            </Label>
            <Label variant="soft" color={linkChip.color}>
              {t(linkChip.label)}
            </Label>
          </Stack>
        </DialogTitle>

        <DialogContent>
          <Stack spacing={3} sx={{ pt: 1 }}>
            <Section
              title="Acceso al club"
              action={
                partner.ownedByThisClub && (
                  <Button
                    size="small"
                    variant="soft"
                    color="inherit"
                    startIcon={<Iconify icon="solar:pen-bold" />}
                    onClick={onEdit}
                  >
                    Editar datos
                  </Button>
                )
              }
            >
              <FormControlLabel
                control={
                  <Switch checked={active} onChange={onToggleLink} disabled={busy === 'link'} />
                }
                label={
                  active
                    ? 'Activo: sus usuarios pueden entrar al portal'
                    : 'Desactivado: nadie del aliado puede entrar'
                }
              />
              {partner.type === 'salud' && (
                <Alert severity="info" variant="outlined">
                  Las fisioterapeutas solo verán a los jugadores que el club les remita y que hayan
                  autorizado compartir su información de salud.
                </Alert>
              )}
            </Section>

            <Divider sx={{ borderStyle: 'dashed' }} />

            <Section title={`Usuarios (${partner.users.length})`}>
              {!partner.users.length && (
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  Aún no hay usuarios. Invita a las personas del aliado con su correo.
                </Typography>
              )}
              {!active && !!partner.users.length && (
                <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                  Con el aliado desactivado nadie entra. El interruptor indica quién recupera el
                  acceso al reactivarlo: apágalo para quien ya no trabaje con el aliado.
                </Typography>
              )}
              {partner.users.map((user) => {
                // Aliado activo: el interruptor da o quita el acceso ya. Desactivado: decide quién vuelve al reactivar.
                const enabled = active ? user.status === 'active' : !!user.returnsOnReactivation;
                const tooltip = active
                  ? (enabled && 'Quitar acceso') || 'Dar acceso'
                  : (enabled && 'No devolverle el acceso al reactivar') ||
                    'Devolverle el acceso al reactivar';
                const done = active
                  ? (enabled && 'Acceso retirado') || 'Acceso activado'
                  : (enabled && 'No recuperará el acceso al reactivar') ||
                    'Recuperará el acceso al reactivar';
                return (
                  <Row
                    key={user.userId}
                    primary={user.name}
                    secondary={
                      !active && enabled ? `${user.email} · vuelve al reactivar` : user.email
                    }
                    chip={userStatusChip(user.status)}
                    actions={
                      <Tooltip title={tooltip}>
                        <span>
                          <Switch
                            size="small"
                            checked={enabled}
                            disabled={busy === user.userId}
                            onChange={() =>
                              run(
                                user.userId,
                                () => setPartnerUserStatus(partner.id, user.userId, !enabled),
                                done
                              )
                            }
                          />
                        </span>
                      </Tooltip>
                    }
                  />
                );
              })}
            </Section>

            <Divider sx={{ borderStyle: 'dashed' }} />

            <Section title="Invitar a una persona">
              <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
                <TextField
                  size="small"
                  fullWidth
                  type="email"
                  label="Correo de la persona"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  disabled={!active}
                  helperText="Debe ser un correo distinto al de cualquier jugador o entrenador del club."
                />
                <LoadingButton
                  variant="contained"
                  onClick={onInvite}
                  loading={busy === 'invite'}
                  disabled={!active || !email.trim()}
                  sx={{ flexShrink: 0, alignSelf: { xs: 'stretch', sm: 'flex-start' } }}
                >
                  Invitar
                </LoadingButton>
              </Stack>

              {partner.invitations.map((inv) => (
                <Row
                  key={inv.id}
                  primary={inv.email}
                  secondary={
                    inv.status === 'pending'
                      ? 'Comparte el enlace para que cree su contraseña'
                      : 'Reenvíala para generar un enlace nuevo'
                  }
                  chip={invitationStatusChip(inv.status)}
                  actions={
                    <>
                      {inv.inviteUrl && (
                        <>
                          <Tooltip title="Copiar enlace">
                            <IconButton size="small" onClick={() => onCopy(inv)}>
                              <Iconify icon="solar:copy-bold" />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="Enviar por WhatsApp">
                            <IconButton
                              size="small"
                              component="a"
                              href={`https://wa.me/?text=${encodeURIComponent(shareText(inv))}`}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              <Iconify icon="ic:baseline-whatsapp" />
                            </IconButton>
                          </Tooltip>
                        </>
                      )}
                      <Tooltip title="Reenviar (nuevo enlace)">
                        <span>
                          <IconButton
                            size="small"
                            disabled={!active || busy === `resend-${inv.id}`}
                            onClick={() =>
                              run(
                                `resend-${inv.id}`,
                                () => resendPartnerInvitation(partner.id, inv.id),
                                'Invitación renovada'
                              )
                            }
                          >
                            <Iconify icon="solar:restart-bold" />
                          </IconButton>
                        </span>
                      </Tooltip>
                      <Tooltip title="Anular invitación">
                        <span>
                          <IconButton
                            size="small"
                            color="error"
                            disabled={busy === `revoke-${inv.id}`}
                            onClick={() => setRevoking(inv)}
                          >
                            <Iconify icon="solar:trash-bin-trash-bold" />
                          </IconButton>
                        </span>
                      </Tooltip>
                    </>
                  }
                />
              ))}
            </Section>
          </Stack>
        </DialogContent>

        <DialogActions>
          <Button variant="soft" color="inherit" onClick={onClose}>
            Cerrar
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog
        open={confirmDisable}
        onClose={() => setConfirmDisable(false)}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle>¿Desactivar a {partner.name}?</DialogTitle>
        <DialogContent>
          <Typography variant="body2">
            Ninguno de sus usuarios podrá entrar al portal de aliados de este club hasta que lo
            actives de nuevo. No se borra ningún dato.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button variant="soft" color="inherit" onClick={() => setConfirmDisable(false)}>
            Cancelar
          </Button>
          <LoadingButton
            variant="contained"
            color="error"
            loading={busy === 'link'}
            onClick={async () => {
              const ok = await run(
                'link',
                () => setPartnerLinkStatus(partner.id, 'disabled'),
                'Aliado desactivado'
              );
              if (ok) setConfirmDisable(false);
            }}
          >
            Desactivar
          </LoadingButton>
        </DialogActions>
      </Dialog>

      <Dialog open={!!revoking} onClose={() => setRevoking(null)} maxWidth="xs" fullWidth>
        <DialogTitle>¿Anular la invitación?</DialogTitle>
        <DialogContent>
          <Typography variant="body2">
            El enlace enviado a {revoking?.email} dejará de funcionar. Si después quieres darle
            acceso, tendrás que invitarlo de nuevo.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button variant="soft" color="inherit" onClick={() => setRevoking(null)}>
            Cancelar
          </Button>
          <LoadingButton
            variant="contained"
            color="error"
            loading={busy === `revoke-${revoking?.id}`}
            onClick={async () => {
              const ok = await run(
                `revoke-${revoking.id}`,
                () => revokePartnerInvitation(partner.id, revoking.id),
                'Invitación anulada'
              );
              if (ok) setRevoking(null);
            }}
          >
            Anular
          </LoadingButton>
        </DialogActions>
      </Dialog>
    </>
  );
}
