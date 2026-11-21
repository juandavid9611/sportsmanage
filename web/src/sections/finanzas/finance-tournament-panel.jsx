import { useMemo, useState, useEffect } from 'react';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Menu from '@mui/material/Menu';
import Table from '@mui/material/Table';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TableRow from '@mui/material/TableRow';
import Grid from '@mui/material/Unstable_Grid2';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import TableContainer from '@mui/material/TableContainer';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';

import {
  deleteFinanceTournament,
  updateFinanceTournament,
  useGetFinanceTournamentSummary,
} from 'src/actions/finance-tournaments';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';
import { ConfirmDialog } from 'src/components/custom-dialog';

import { useClubFinance } from './use-club-finance';
import { OptionalDateField } from './finance-tournament-new-dialog';
import { FinanceTournamentLineDialog } from './finance-tournament-line-dialog';
import { FinanceTournamentChargesDialog } from './finance-tournament-charges-dialog';
import { FinanceTournamentChargesListDialog } from './finance-tournament-charges-list-dialog';
import {
  percentOf,
  removeLine,
  upsertLine,
  profitColor,
  spentByLine,
  isDraftDirty,
  isLocalLineId,
  statusPayload,
  canOfferDelete,
  draftToPayload,
  computeExpected,
  tournamentToDraft,
  tournamentFormError,
  MAX_TOURNAMENT_LINES,
  tournamentExpenseHref,
  tournamentStatusOption,
  TOURNAMENT_STATUS_OPTIONS,
} from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Detalle de un torneo de Finanzas (solo admins de finanzas del club). El admin edita un borrador
// (datos del torneo + líneas de costo) y lo guarda de una vez; el "Esperado" se recalcula en vivo
// con los jugadores esperados. El "Real" viene del resumen de la API: lo cobrado (cobros del
// torneo) y los egresos ligados al torneo / a cada línea.

const outlined = { boxShadow: 'none', border: (t) => `1px solid ${t.palette.divider}` };

export function FinanceTournamentPanel({ tournament }) {
  const router = useRouter();
  const tournamentId = tournament.id;
  const { categories, categoryNameOf } = useClubFinance();
  const { summary, summaryError } = useGetFinanceTournamentSummary(tournamentId);

  // `base` = la versión guardada de la que salió el borrador. Si otro admin guarda (o SWR trae una
  // revisión nueva) y no hay cambios locales, el borrador se rehace; si los hay, se avisa.
  const [base, setBase] = useState(tournament);
  const [draft, setDraft] = useState(() => tournamentToDraft(tournament));
  const [saving, setSaving] = useState(false);
  const [lineDialog, setLineDialog] = useState({ open: false, line: null });
  const [chargesOpen, setChargesOpen] = useState(false);
  const [chargesListOpen, setChargesListOpen] = useState(false);
  const [statusAnchor, setStatusAnchor] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const dirty = isDraftDirty(draft, base);
  const stale = tournament.revision !== base.revision;

  useEffect(() => {
    if (tournament.revision === base.revision || dirty) return;
    setBase(tournament);
    setDraft(tournamentToDraft(tournament));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tournament.revision]);

  const players = Number(draft.expectedPlayers) || 0;
  const expected = useMemo(
    () => computeExpected({ pricePerPlayer: draft.pricePerPlayer, lines: draft.lines, players }),
    [draft, players]
  );
  const spent = useMemo(() => spentByLine(summary), [summary]);
  const status = tournamentStatusOption(tournament.status);
  const closed = tournament.status === 'cerrado';
  const price = Number(tournament.price_per_player) || 0;
  const canCharge = !dirty && !closed && price > 0;
  const real = summary?.real;

  const setField = (key) => (value) => setDraft((prev) => ({ ...prev, [key]: value }));

  const handleSave = async () => {
    const problem = tournamentFormError(draft);
    if (problem) {
      toast.error(problem);
      return;
    }
    try {
      setSaving(true);
      const saved = await updateFinanceTournament(tournamentId, draftToPayload(draft));
      setBase(saved);
      setDraft(tournamentToDraft(saved));
      toast.success('Torneo guardado');
    } catch (error) {
      toast.error(
        error.status === 409
          ? 'Otro admin cambió el torneo mientras editabas. Descarta tus cambios para ver la versión nueva.'
          : error.message || 'No se pudo guardar'
      );
    } finally {
      setSaving(false);
    }
  };

  const handleDiscard = () => {
    setBase(tournament);
    setDraft(tournamentToDraft(tournament));
  };

  const handleStatus = async (value) => {
    setStatusAnchor(null);
    if (value === tournament.status) return;
    try {
      await updateFinanceTournament(tournamentId, statusPayload(tournament, value));
      toast.success(`Torneo ${tournamentStatusOption(value).label.toLowerCase()}`);
    } catch (error) {
      toast.error(
        error.status === 409
          ? 'Otro admin cambió el torneo. Recarga e inténtalo de nuevo.'
          : error.message || 'No se pudo cambiar el estado'
      );
    }
  };

  const handleDelete = async () => {
    try {
      setDeleting(true);
      await deleteFinanceTournament(tournamentId);
      toast.success('Torneo borrado');
      router.push(paths.dashboard.finanzas.tournaments);
    } catch (error) {
      toast.error(
        error.status === 409
          ? 'El torneo tiene cobros o egresos vinculados (aunque estén cancelados o rechazados): no se puede borrar. Ciérralo en su lugar.'
          : error.message || 'No se pudo borrar'
      );
      setConfirmDelete(false);
    } finally {
      setDeleting(false);
    }
  };

  const subtitle = [
    categoryNameOf(tournament.workspace_id),
    tournament.start_date &&
      `${fDate(tournament.start_date)}${tournament.end_date ? ` – ${fDate(tournament.end_date)}` : ''}`,
  ]
    .filter(Boolean)
    .join(' · ');

  const chargeHint = dirty
    ? 'Guarda los cambios primero'
    : closed
      ? 'El torneo está cerrado: reábrelo para generar cobros'
      : price <= 0
        ? 'Define un precio por jugador mayor a cero y guarda'
        : '';

  return (
    <Stack spacing={3}>
      {/* Encabezado: estado y acciones */}
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        alignItems={{ xs: 'stretch', md: 'center' }}
        justifyContent="space-between"
        spacing={2}
      >
        <Stack direction="row" alignItems="center" spacing={1.5} sx={{ minWidth: 0 }}>
          <Tooltip title={dirty ? 'Guarda los cambios primero' : 'Cambiar estado'}>
            <span>
              <Chip
                variant="soft"
                color={status.color}
                label={status.label}
                disabled={dirty}
                onClick={(event) => setStatusAnchor(event.currentTarget)}
                onDelete={(event) => setStatusAnchor(event.currentTarget)}
                deleteIcon={<Iconify icon="eva:arrow-ios-downward-fill" width={16} />}
              />
            </span>
          </Tooltip>
          {subtitle && (
            <Typography variant="body2" sx={{ color: 'text.secondary' }} noWrap>
              {subtitle}
            </Typography>
          )}
        </Stack>

        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
          <Button
            variant="soft"
            size="small"
            onClick={() => setChargesListOpen(true)}
            startIcon={<Iconify icon="solar:bill-list-bold" />}
          >
            Ver cobros
          </Button>
          <Button
            variant="soft"
            size="small"
            component={RouterLink}
            href={tournamentExpenseHref(paths.dashboard.finanzas.new, tournamentId)}
            startIcon={<Iconify icon="solar:wallet-money-bold" />}
          >
            Registrar egreso
          </Button>
          <Tooltip title={chargeHint}>
            <span>
              <Button
                variant="contained"
                size="small"
                disabled={!canCharge}
                onClick={() => setChargesOpen(true)}
                startIcon={<Iconify icon="solar:users-group-rounded-bold" />}
              >
                Generar cobros
              </Button>
            </span>
          </Tooltip>
          {canOfferDelete(summary) && (
            <Tooltip title="Borrar torneo (no tiene cobros ni egresos)">
              <IconButton
                size="small"
                onClick={() => setConfirmDelete(true)}
                sx={{ color: 'text.disabled', '&:hover': { color: 'error.main' } }}
              >
                <Iconify icon="solar:trash-bin-trash-bold" width={20} />
              </IconButton>
            </Tooltip>
          )}
        </Stack>
      </Stack>

      <Menu anchorEl={statusAnchor} open={!!statusAnchor} onClose={() => setStatusAnchor(null)}>
        {TOURNAMENT_STATUS_OPTIONS.map((option) => (
          <MenuItem
            key={option.value}
            selected={option.value === tournament.status}
            onClick={() => handleStatus(option.value)}
          >
            {option.label}
          </MenuItem>
        ))}
      </Menu>

      {closed && (
        <Alert severity="info">
          El torneo está cerrado. Sigue mostrando lo esperado y lo real; los egresos tardíos se
          pueden seguir registrando.
        </Alert>
      )}

      {/* Esperado vs Real */}
      <Grid container spacing={2}>
        <Grid xs={12} md={6}>
          <Card sx={{ ...outlined, p: 2.5, height: 1 }}>
            <Typography variant="overline" sx={{ color: 'text.secondary' }}>
              Esperado
            </Typography>
            <Stack spacing={1.25} sx={{ mt: 1.5 }}>
              <StatRow
                label={`Ingreso (${players} × ${fCurrency(draft.pricePerPlayer) || '$0'})`}
                value={expected.income}
              />
              <StatRow label="Costos" value={expected.costs} />
              <Divider sx={{ borderStyle: 'dashed' }} />
              <StatRow label="Utilidad esperada" value={expected.profit} emphasis signed />
              <StatRow
                label="Precio de equilibrio por jugador"
                value={expected.breakEvenPrice}
                hint={
                  expected.breakEvenPrice === null
                    ? 'Define los jugadores esperados'
                    : 'Lo mínimo que debe pagar cada jugador para no perder'
                }
              />
            </Stack>
          </Card>
        </Grid>

        <Grid xs={12} md={6}>
          <Card sx={{ ...outlined, p: 2.5, height: 1 }}>
            <Typography variant="overline" sx={{ color: 'text.secondary' }}>
              Real a la fecha
            </Typography>
            {summaryError ? (
              <Typography variant="body2" sx={{ mt: 2, color: 'error.main' }}>
                No se pudo cargar lo real: {summaryError.message}
              </Typography>
            ) : !real ? (
              <Box sx={{ py: 3 }}>
                <LinearProgress />
              </Box>
            ) : (
              <Stack spacing={1.25} sx={{ mt: 1.5 }}>
                <Box>
                  <StatRow
                    label="Recaudado"
                    value={real.collected}
                    suffix={` de ${fCurrency(expected.income) || '$0'} esperado`}
                  />
                  <LinearProgress
                    variant="determinate"
                    color="success"
                    value={percentOf(real.collected, expected.income)}
                    sx={{ height: 8, borderRadius: 1, mt: 0.75 }}
                  />
                  <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                    {real.charges_count
                      ? `${real.paid_full_charges} de ${real.charges_count} cobros pagados completos · cobrado ${fCurrency(real.billed) || '$0'} · pendiente ${fCurrency(real.pending) || '$0'}`
                      : 'Todavía no hay cobros del torneo'}
                  </Typography>
                </Box>
                <Box>
                  <StatRow
                    label="Gastado"
                    value={real.spent}
                    suffix={` de ${fCurrency(expected.costs) || '$0'} presupuestado`}
                  />
                  <LinearProgress
                    variant="determinate"
                    color={Number(real.spent) > expected.costs ? 'error' : 'primary'}
                    value={percentOf(real.spent, expected.costs)}
                    sx={{ height: 8, borderRadius: 1, mt: 0.75 }}
                  />
                  <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                    {real.expenses_count
                      ? `${real.expenses_count} ${real.expenses_count === 1 ? 'egreso' : 'egresos'}${
                          Number(real.unassigned_spent)
                            ? ` · ${fCurrency(real.unassigned_spent)} sin línea de costo`
                            : ''
                        }`
                      : 'Sin egresos registrados para el torneo'}
                  </Typography>
                </Box>
                <Divider sx={{ borderStyle: 'dashed' }} />
                <StatRow label="Utilidad real" value={real.profit} emphasis signed />
              </Stack>
            )}
          </Card>
        </Grid>
      </Grid>

      {/* Datos del torneo */}
      <Card sx={{ ...outlined, p: 2.5 }}>
        <Typography variant="subtitle1" sx={{ mb: 2 }}>
          Datos del torneo
        </Typography>
        <Grid container spacing={2}>
          <Grid xs={12} md={6}>
            <TextField
              fullWidth
              size="small"
              label="Nombre"
              value={draft.name}
              onChange={(event) => setField('name')(event.target.value)}
              inputProps={{ maxLength: 120 }}
            />
          </Grid>
          <Grid xs={12} md={6}>
            <TextField
              select
              fullWidth
              size="small"
              label="Categoría (opcional)"
              value={draft.workspaceId}
              onChange={(event) => setField('workspaceId')(event.target.value)}
            >
              <MenuItem value="">Sin categoría</MenuItem>
              {categories.map((category) => (
                <MenuItem key={category.id} value={category.id}>
                  {category.name}
                </MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <OptionalDateField
              label="Inicio (opcional)"
              value={draft.startDate}
              onChange={setField('startDate')}
            />
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <OptionalDateField
              label="Fin (opcional)"
              value={draft.endDate}
              onChange={setField('endDate')}
              minDate={draft.startDate}
            />
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <NumberField
              fullWidth
              size="small"
              label="Jugadores esperados"
              value={draft.expectedPlayers}
              onChange={(value) => setField('expectedPlayers')(Math.trunc(value))}
            />
          </Grid>
          <Grid xs={12} sm={6} md={3}>
            <NumberField
              fullWidth
              size="small"
              label="Precio por jugador"
              value={draft.pricePerPlayer}
              onChange={setField('pricePerPlayer')}
            />
          </Grid>
          <Grid xs={12}>
            <TextField
              fullWidth
              size="small"
              label="Notas (opcional)"
              value={draft.notes}
              onChange={(event) => setField('notes')(event.target.value)}
              inputProps={{ maxLength: 280 }}
            />
          </Grid>
        </Grid>
      </Card>

      {/* Líneas de costo */}
      <Card sx={{ ...outlined }}>
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={2}
          alignItems={{ xs: 'stretch', sm: 'center' }}
          justifyContent="space-between"
          sx={{ p: 2.5 }}
        >
          <Box>
            <Typography variant="subtitle1">Costos del torneo</Typography>
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              Fijos (inscripción, DT) o por jugador (uniformes, seguro).
            </Typography>
          </Box>
          <Button
            variant="soft"
            size="small"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={() => setLineDialog({ open: true, line: null })}
            disabled={draft.lines.length >= MAX_TOURNAMENT_LINES}
          >
            Agregar costo
          </Button>
        </Stack>

        <TableContainer sx={{ overflowX: 'auto' }}>
          <Table size="small" sx={{ minWidth: 720 }}>
            <TableHead>
              <TableRow>
                <TableCell>Costo</TableCell>
                <TableCell>Tipo</TableCell>
                <TableCell align="right">Monto</TableCell>
                <TableCell align="right">Presupuestado</TableCell>
                <TableCell sx={{ minWidth: 180 }}>Gastado</TableCell>
                <TableCell align="right" sx={{ width: 120 }} />
              </TableRow>
            </TableHead>
            <TableBody>
              {expected.lines.length === 0 && (
                <TableRow>
                  <TableCell
                    colSpan={6}
                    sx={{ py: 4, textAlign: 'center', color: 'text.secondary' }}
                  >
                    Sin costos todavía. Ej.: inscripción, DT, arbitraje, transporte, uniformes.
                  </TableCell>
                </TableRow>
              )}
              {expected.lines.map((line) => {
                const lineSpent = spent[line.id]?.spent || 0;
                const over = lineSpent > line.expected_total;
                const saved = !isLocalLineId(line.id);
                return (
                  <TableRow key={line.id} hover>
                    <TableCell>
                      <Typography variant="subtitle2">{line.name}</Typography>
                      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                        {line.category}
                        {line.notes ? ` · ${line.notes}` : ''}
                      </Typography>
                    </TableCell>
                    <TableCell>
                      <Chip
                        size="small"
                        variant="soft"
                        color={line.per_player ? 'info' : 'default'}
                        label={line.per_player ? 'Por jugador' : 'Fijo'}
                      />
                    </TableCell>
                    <TableCell align="right">{fCurrency(line.amount)}</TableCell>
                    <TableCell align="right">
                      <Typography variant="subtitle2">
                        {fCurrency(line.expected_total) || '$0'}
                      </Typography>
                      {line.per_player && (
                        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                          × {players}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell>
                      {saved ? (
                        <>
                          <LinearProgress
                            variant="determinate"
                            color={over ? 'error' : 'primary'}
                            value={percentOf(lineSpent, line.expected_total)}
                            sx={{ height: 6, borderRadius: 1, mb: 0.5 }}
                          />
                          <Typography
                            variant="caption"
                            sx={{ color: over ? 'error.main' : 'text.secondary' }}
                          >
                            {fCurrency(lineSpent) || '$0'} de{' '}
                            {fCurrency(line.expected_total) || '$0'}
                          </Typography>
                        </>
                      ) : (
                        <Typography variant="caption" sx={{ color: 'text.disabled' }}>
                          Sin guardar
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                      {saved && (
                        <Tooltip title="Registrar egreso de este costo">
                          <IconButton
                            size="small"
                            component={RouterLink}
                            href={tournamentExpenseHref(
                              paths.dashboard.finanzas.new,
                              tournamentId,
                              line.id
                            )}
                          >
                            <Iconify icon="solar:wallet-money-bold" width={18} />
                          </IconButton>
                        </Tooltip>
                      )}
                      <Tooltip title="Editar">
                        <IconButton
                          size="small"
                          onClick={() => setLineDialog({ open: true, line })}
                        >
                          <Iconify icon="solar:pen-bold" width={18} />
                        </IconButton>
                      </Tooltip>
                      <Tooltip title="Quitar">
                        <IconButton
                          size="small"
                          onClick={() =>
                            setDraft((prev) => ({
                              ...prev,
                              lines: removeLine(prev.lines, line.id),
                            }))
                          }
                          sx={{ '&:hover': { color: 'error.main' } }}
                        >
                          <Iconify icon="solar:trash-bin-trash-bold" width={18} />
                        </IconButton>
                      </Tooltip>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      </Card>

      {dirty && (
        <Card
          sx={{
            ...outlined,
            position: 'sticky',
            bottom: 16,
            zIndex: 2,
            p: 2,
            bgcolor: (t) => t.palette.background.neutral,
          }}
        >
          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            spacing={1.5}
            alignItems={{ xs: 'stretch', sm: 'center' }}
            justifyContent="space-between"
          >
            <Alert severity="warning" sx={{ py: 0, bgcolor: 'transparent' }}>
              {stale
                ? 'Otro admin guardó cambios mientras editabas: descarta los tuyos para ver la versión nueva.'
                : 'Hay cambios sin guardar. Los egresos de un costo quitado pasan a "sin línea".'}
            </Alert>
            <Stack direction="row" spacing={1} justifyContent="flex-end">
              <Button variant="soft" color="inherit" onClick={handleDiscard}>
                Descartar
              </Button>
              <LoadingButton variant="contained" loading={saving} onClick={handleSave}>
                Guardar cambios
              </LoadingButton>
            </Stack>
          </Stack>
        </Card>
      )}

      {lineDialog.open && (
        <FinanceTournamentLineDialog
          open
          line={lineDialog.line}
          players={players}
          onClose={() => setLineDialog({ open: false, line: null })}
          onSave={(line) => {
            setDraft((prev) => ({ ...prev, lines: upsertLine(prev.lines, line) }));
            setLineDialog({ open: false, line: null });
          }}
        />
      )}

      {chargesOpen && (
        <FinanceTournamentChargesDialog
          open
          tournament={tournament}
          onClose={() => setChargesOpen(false)}
          onShowCharges={() => {
            setChargesOpen(false);
            setChargesListOpen(true);
          }}
        />
      )}

      {chargesListOpen && (
        <FinanceTournamentChargesListDialog
          open
          tournament={tournament}
          onClose={() => setChargesListOpen(false)}
        />
      )}

      <ConfirmDialog
        open={confirmDelete}
        onClose={() => setConfirmDelete(false)}
        title="Borrar torneo"
        content={`¿Borrar "${tournament.name}"? No tiene cobros ni egresos; esta acción no se puede deshacer.`}
        action={
          <LoadingButton
            variant="contained"
            color="error"
            loading={deleting}
            onClick={handleDelete}
          >
            Borrar
          </LoadingButton>
        }
      />
    </Stack>
  );
}

// ----------------------------------------------------------------------

function StatRow({ label, value, hint, suffix = '', emphasis = false, signed = false }) {
  const number = Number(value) || 0;
  const color = signed ? profitColor(number) : 'text.primary';
  return (
    <Box>
      <Stack direction="row" justifyContent="space-between" alignItems="baseline" spacing={2}>
        <Typography
          variant={emphasis ? 'subtitle2' : 'body2'}
          sx={{ color: emphasis ? 'text.primary' : 'text.secondary' }}
        >
          {label}
        </Typography>
        <Typography
          variant={emphasis ? 'h6' : 'subtitle2'}
          sx={{ color, textAlign: 'right', whiteSpace: 'nowrap' }}
        >
          {value === null || value === undefined ? '—' : fCurrency(number) || '$0'}
          {suffix && (
            <Box component="span" sx={{ typography: 'caption', color: 'text.secondary' }}>
              {suffix}
            </Box>
          )}
        </Typography>
      </Stack>
      {hint && (
        <Typography variant="caption" sx={{ color: 'text.disabled' }}>
          {hint}
        </Typography>
      )}
    </Box>
  );
}
