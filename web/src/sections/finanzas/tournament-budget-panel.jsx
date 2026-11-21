import { useMemo, useState, useEffect } from 'react';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Link from '@mui/material/Link';
import Table from '@mui/material/Table';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import TableRow from '@mui/material/TableRow';
import Grid from '@mui/material/Unstable_Grid2';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import TableContainer from '@mui/material/TableContainer';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import {
  saveTournamentBudget,
  useGetTournamentBudget,
  useGetTournamentBudgetSummary,
} from 'src/actions/tournament-budget';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';

import { TournamentBudgetLineDialog } from './tournament-budget-line-dialog';
import { TournamentChargesDialog } from './tournament-budget-charges-dialog';
import {
  percentOf,
  removeLine,
  upsertLine,
  spentByLine,
  isDraftDirty,
  budgetToDraft,
  isLocalLineId,
  draftToPayload,
  computeExpected,
  tournamentChargesHref,
  tournamentExpenseHref,
} from './tournament-budget-logic';

// ----------------------------------------------------------------------
// Presupuesto de un torneo del club (Finanzas > Torneos > detalle; solo admins de finanzas del club).
// El admin edita un borrador (precio por jugador + líneas de costo) y lo guarda de una vez; el
// "Esperado" se recalcula en vivo con la plantilla actual. La plantilla es de solo lectura aquí: el
// número de jugadores sale del resumen de la API y se edita en Torneos del Club. El "Real" también
// viene del resumen: lo cobrado a la plantilla (cobros del torneo) y los egresos ligados al torneo /
// a cada línea.

const outlined = { boxShadow: 'none', border: (t) => `1px solid ${t.palette.divider}` };

export function TournamentBudgetPanel({ tournament }) {
  const tournamentId = tournament.id;
  const { budget, budgetLoading, budgetError } = useGetTournamentBudget(tournamentId);
  const { summary, summaryError } = useGetTournamentBudgetSummary(tournamentId);

  const [draft, setDraft] = useState(() => budgetToDraft(budget));
  const [saving, setSaving] = useState(false);
  const [lineDialog, setLineDialog] = useState({ open: false, line: null });
  const [chargesOpen, setChargesOpen] = useState(false);

  // El borrador se rehace al cambiar de torneo o cuando lo guardado cambia de revisión (al guardar,
  // u otro admin). Revalidar sin cambios (p. ej. al volver a la pestaña) no pisa lo que se edita.
  const revisionKey = `${tournamentId}:${budget ? budget.revision : 'loading'}`;
  useEffect(() => {
    if (budget) setDraft(budgetToDraft(budget));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [revisionKey]);

  const players = summary?.players ?? 0;
  const playersWithUser = summary?.players_with_user ?? 0;
  const expected = useMemo(
    () => computeExpected({ pricePerPlayer: draft.pricePerPlayer, lines: draft.lines, players }),
    [draft, players]
  );
  const spent = useMemo(() => spentByLine(summary), [summary]);
  const dirty = !!budget && isDraftDirty(draft, budget);
  const canCharge = !!budget?.configured && Number(budget.price_per_player) > 0 && !dirty;

  if (budgetError || summaryError) {
    return <EmptyContent filled title="No se pudo cargar el presupuesto" sx={{ py: 6 }} />;
  }
  // Sin el resumen no se sabe cuántos jugadores hay y el esperado saldría en cero.
  if (budgetLoading || !budget || !summary) return <LoadingScreen />;

  const handleSave = async () => {
    try {
      setSaving(true);
      await saveTournamentBudget(tournamentId, draftToPayload(draft));
      toast.success('Presupuesto guardado');
    } catch (error) {
      toast.error(
        error.status === 409
          ? 'Otro admin cambió el presupuesto mientras editabas. Descartá tus cambios para ver la versión nueva.'
          : error.message || 'No se pudo guardar'
      );
    } finally {
      setSaving(false);
    }
  };

  const real = summary?.real;

  return (
    <Stack spacing={3}>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        alignItems={{ xs: 'stretch', sm: 'center' }}
        justifyContent="space-between"
        spacing={2}
      >
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="subtitle1">Presupuesto del torneo</Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {players} {players === 1 ? 'jugador' : 'jugadores'} en la plantilla
            {players !== playersWithUser && ` (${players - playersWithUser} sin usuario)`}
            {' · '}
            <Link
              component={RouterLink}
              href={paths.dashboard.clubTournaments}
              color="inherit"
              underline="always"
            >
              Editar plantilla en Torneos del Club
            </Link>
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
          <Button
            variant="soft"
            size="small"
            component={RouterLink}
            href={tournamentChargesHref(paths.dashboard.admin.invoice.root, tournament.name)}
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
          <Tooltip
            title={
              canCharge
                ? ''
                : dirty
                  ? 'Guardá el presupuesto primero'
                  : 'Definí un precio por jugador y guardá el presupuesto'
            }
          >
            <span>
              <Button
                variant="contained"
                size="small"
                disabled={!canCharge}
                onClick={() => setChargesOpen(true)}
                startIcon={<Iconify icon="solar:users-group-rounded-bold" />}
              >
                Generar cobros a la plantilla
              </Button>
            </span>
          </Tooltip>
        </Stack>
      </Stack>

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
                    ? 'Agregá jugadores a la plantilla'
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
            {!real ? (
              <Box sx={{ py: 3 }}>
                <LinearProgress />
              </Box>
            ) : (
              <Stack spacing={1.25} sx={{ mt: 1.5 }}>
                <Box>
                  <StatRow
                    label="Recaudado"
                    value={real.collected}
                    suffix={real.billed ? ` de ${fCurrency(real.billed)}` : ''}
                  />
                  <LinearProgress
                    variant="determinate"
                    color="success"
                    value={percentOf(real.collected, real.billed)}
                    sx={{ height: 8, borderRadius: 1, mt: 0.75 }}
                  />
                  <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                    {real.charged_players
                      ? `${real.paid_full_players} de ${players} jugadores pagaron completo · pendiente ${fCurrency(real.pending) || '$0'}`
                      : 'Todavía no hay cobros del torneo'}
                  </Typography>
                </Box>
                <StatRow
                  label="Gastado"
                  value={real.spent}
                  hint={
                    real.unassigned_spent
                      ? `${fCurrency(real.unassigned_spent)} sin línea de costo`
                      : real.expenses_count
                        ? ''
                        : 'Sin egresos registrados para el torneo'
                  }
                />
                <Divider sx={{ borderStyle: 'dashed' }} />
                <StatRow label="Utilidad real" value={real.profit} emphasis signed />
              </Stack>
            )}
          </Card>
        </Grid>
      </Grid>

      <Card sx={{ ...outlined }}>
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={2}
          alignItems={{ xs: 'stretch', sm: 'center' }}
          justifyContent="space-between"
          sx={{ p: 2.5 }}
        >
          <NumberField
            size="small"
            label="Precio por jugador"
            value={draft.pricePerPlayer}
            onChange={(value) => setDraft((prev) => ({ ...prev, pricePerPlayer: value }))}
            helperText="Lo que se le cobra a cada jugador de la plantilla"
            sx={{ maxWidth: { sm: 260 } }}
          />
          <Button
            variant="soft"
            size="small"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={() => setLineDialog({ open: true, line: null })}
            disabled={draft.lines.length >= 50}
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
                        <Tooltip title="Registrar egreso de esta línea">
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

        {dirty && (
          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            spacing={1.5}
            alignItems={{ xs: 'stretch', sm: 'center' }}
            justifyContent="space-between"
            sx={{ p: 2, bgcolor: (t) => t.palette.background.neutral }}
          >
            <Alert severity="warning" sx={{ py: 0, bgcolor: 'transparent' }}>
              Hay cambios sin guardar. Los egresos de una línea quitada pasan a &quot;sin
              línea&quot;.
            </Alert>
            <Stack direction="row" spacing={1} justifyContent="flex-end">
              <Button
                variant="soft"
                color="inherit"
                onClick={() => setDraft(budgetToDraft(budget))}
              >
                Descartar
              </Button>
              <LoadingButton variant="contained" loading={saving} onClick={handleSave}>
                Guardar presupuesto
              </LoadingButton>
            </Stack>
          </Stack>
        )}
      </Card>

      {lineDialog.open && (
        <TournamentBudgetLineDialog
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
        <TournamentChargesDialog
          open
          tournament={tournament}
          price={Number(budget.price_per_player) || 0}
          playersWithUser={playersWithUser}
          guests={players - playersWithUser}
          onClose={() => setChargesOpen(false)}
        />
      )}
    </Stack>
  );
}

// ----------------------------------------------------------------------

function StatRow({ label, value, hint, suffix = '', emphasis = false, signed = false }) {
  const number = Number(value) || 0;
  const color =
    signed && number !== 0 ? (number < 0 ? 'error.main' : 'success.main') : 'text.primary';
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
