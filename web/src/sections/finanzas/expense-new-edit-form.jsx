import dayjs from 'dayjs';
import { z as zod } from 'zod';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';
import { zodResolver } from '@hookform/resolvers/zod';
import { useRef, useMemo, useState, useEffect, useCallback } from 'react';

import Card from '@mui/material/Card';
import Link from '@mui/material/Link';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';
import { isAccountActive } from 'src/utils/bank-account';

import { useGetBankAccounts } from 'src/actions/bankAccounts';
import { useGetFinanceTournaments } from 'src/actions/finance-tournaments';
import { useGetBudgetItems, useGetBudgetQuantities } from 'src/actions/budgets';
import { createExpense, updateExpense, processExpenseProofImages } from 'src/actions/expenses';

import { toast } from 'src/components/snackbar';
import { Form, Field } from 'src/components/hook-form';

import { defaultCategoryId } from './club-finance';
import { useClubFinance } from './use-club-finance';
import { clubToday } from './finance-summary-params';
import { expenseDateFor, proposedExpenseTotal } from './budget-logic';
import { EXPENSE_CATEGORY_OPTIONS as CATEGORY_OPTIONS } from './expense-categories';
import {
  tournamentLineOptions,
  initialTournamentSelection,
} from './finance-tournament-logic';

// ----------------------------------------------------------------------

const TEAM_OPTIONS = ['masculino', 'femenino', 'master', 'general'];

function getExpenseSchema(t) {
  return zod.object({
    team: zod.string().min(1),
    // Categoría del club (workspace) donde queda el egreso: por defecto la actual; se puede cambiar.
    workspace_id: zod.string().min(1, { message: t('category_required') }),
    category: zod.string().min(1, { message: t('title_required') }),
    subcategory: zod.string().optional(),
    detail: zod.string().min(1, { message: t('title_required') }),
    beneficiary_name: zod.string().optional(),
    expense_date: zod.union([zod.string(), zod.number()]),
    total_amount: zod.number().int().positive(),
    // Vínculo opcional a un ítem del presupuesto: es lo que hace que este egreso cuente como
    // "gastado" de ese ítem en Finanzas > Presupuesto. budget_quantity = unidades que cubre.
    budget_item_id: zod.string().optional(),
    budget_quantity: zod.number().int().min(0).optional(),
    // Cuenta del club de donde saldrá el dinero (opcional; el pago puede usar otra).
    account_id: zod.string().optional(),
    // Torneo de Finanzas al que pertenece el gasto y línea de costo (opcionales): así cuenta como
    // "gastado" en Finanzas > Torneos (detalle del torneo).
    tournament_id: zod.string().optional(),
    tournament_line_id: zod.string().optional(),
    proof_images: zod.array(zod.any()).optional(),
  });
}

export function ExpenseNewEditForm({ currentExpense }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { categories, categoryNameOf, selectedWorkspaceId } = useClubFinance();
  const { budgetItems } = useGetBudgetItems();
  const { bankAccounts, bankAccountsLoading } = useGetBankAccounts();
  // Torneos de Finanzas (Finanzas > Torneos). Si la lista falla (p. ej. la tabla aún no está
  // desplegada) el formulario sigue funcionando sin el campo.
  const { financeTournaments, financeTournamentsLoading, financeTournamentsError } =
    useGetFinanceTournaments();
  const [searchParams] = useSearchParams();
  // Al crear desde "Registrar egreso" de un torneo de Finanzas la URL trae ?tournament_id=…&tournament_line_id=…
  const [initialTournament] = useState(() =>
    initialTournamentSelection({
      expense: currentExpense,
      query: {
        tournament_id: searchParams.get('tournament_id') || '',
        tournament_line_id: searchParams.get('tournament_line_id') || '',
      },
      tournaments: [],
    })
  );

  const schema = useMemo(() => getExpenseSchema(t), [t]);

  const methods = useForm({
    mode: 'all',
    resolver: zodResolver(schema),
    defaultValues: {
      team: currentExpense?.team || 'general',
      workspace_id: defaultCategoryId({
        current: currentExpense?.workspace_id,
        selectedId: selectedWorkspaceId,
        categories,
      }),
      category: currentExpense?.category || '',
      subcategory: currentExpense?.subcategory || '',
      detail: currentExpense?.detail || '',
      beneficiary_name: currentExpense?.beneficiary_name || '',
      expense_date: currentExpense?.expense_date
        ? dayjs(currentExpense.expense_date).valueOf()
        : // Desde el seguimiento de un mes la URL trae ?mes=YYYY-MM: el egreso queda en ese mes.
          dayjs(expenseDateFor(searchParams.get('mes'), clubToday())).valueOf(),
      total_amount: currentExpense?.total_amount || 0,
      // Desde el presupuesto la URL trae ?budget_item_id=…
      budget_item_id: currentExpense?.budget_item_id || searchParams.get('budget_item_id') || '',
      budget_quantity: currentExpense?.budget_quantity || 0,
      account_id: currentExpense?.account_id || '',
      tournament_id: initialTournament.tournamentId,
      tournament_line_id: initialTournament.lineId,
      proof_images: currentExpense?.proof_images || [],
    },
  });

  const {
    handleSubmit,
    setValue,
    getValues,
    watch,
    formState: { isSubmitting },
  } = methods;

  const proofImages = watch('proof_images');
  const watchedCategory = watch('category');
  const watchedWorkspaceId = watch('workspace_id');

  // Si la categoría actual todavía no había cargado al abrir el formulario, se propone en cuanto llega.
  useEffect(() => {
    if (!watchedWorkspaceId) {
      const fallback = defaultCategoryId({ selectedId: selectedWorkspaceId, categories });
      if (fallback) setValue('workspace_id', fallback);
    }
  }, [watchedWorkspaceId, selectedWorkspaceId, categories, setValue]);
  const watchedAccountId = watch('account_id');
  const watchedBudgetItemId = watch('budget_item_id');
  const watchedBudgetQuantity = watch('budget_quantity');
  // Precio del concepto en el mes del egreso (cada mes del presupuesto guarda el suyo); si no tiene, el del catálogo.
  const watchedDate = dayjs(watch('expense_date'));
  const { budgetQuantities, budgetQuantitiesLoading } = useGetBudgetQuantities(
    watchedBudgetItemId && watchedDate.isValid() ? watchedDate.format('YYYY-MM') : null
  );
  const watchedTournamentId = watch('tournament_id');
  const watchedTournamentLineId = watch('tournament_line_id');
  const tournamentLines = tournamentLineOptions(financeTournaments, watchedTournamentId);
  const selectedTournamentLine = tournamentLines.find((line) => line.id === watchedTournamentLineId);

  // Torneo / línea que ya no existen (o un enlace viejo): se limpian cuando la lista ya cargó.
  useEffect(() => {
    // Si la lista no cargó (error) no se toca nada: no se quita un vínculo por un fallo de red.
    if (financeTournamentsLoading || financeTournamentsError || !watchedTournamentId) return;
    if (!financeTournaments.some((tournament) => tournament.id === watchedTournamentId)) {
      setValue('tournament_id', '');
      setValue('tournament_line_id', '');
    } else if (watchedTournamentLineId && !selectedTournamentLine) {
      setValue('tournament_line_id', '');
    }
  }, [
    financeTournaments,
    financeTournamentsLoading,
    financeTournamentsError,
    watchedTournamentId,
    watchedTournamentLineId,
    selectedTournamentLine,
    setValue,
  ]);

  // Al elegir una línea sin categoría de gasto todavía, se propone la de la línea.
  useEffect(() => {
    if (selectedTournamentLine && !watchedCategory) {
      setValue('category', selectedTournamentLine.category, { shouldValidate: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watchedTournamentLineId, selectedTournamentLine]);

  // Ítems de la categoría elegida. Si el egreso ya está ligado a un ítem desactivado se sigue
  // ofreciendo, para que editarlo no borre el vínculo en silencio.
  const categoryBudgetItems = budgetItems.filter(
    (item) =>
      item.category === watchedCategory && (item.is_active || item.id === currentExpense?.budget_item_id)
  );
  // Cuentas activas del club. Si el egreso ya tiene una cuenta que se desactivó después se sigue
  // ofreciendo, para que editarlo no la borre en silencio (la API acepta reenviar la ya guardada).
  const accountOptions = bankAccounts.filter(
    (account) => isAccountActive(account) || account.id === currentExpense?.account_id
  );
  // Cambiar la cuenta de un egreso ya aprobado lo devuelve a pendiente (la API pide aprobarlo otra vez).
  const accountChangeNeedsReapproval =
    currentExpense?.status === 'aprobado' && watchedAccountId !== (currentExpense.account_id || '');
  const selectedBudgetItem = categoryBudgetItems.find((item) => item.id === watchedBudgetItemId);

  const budgetPrice =
    budgetQuantities.find((row) => row.item_id === watchedBudgetItemId)?.unit_cost ??
    selectedBudgetItem?.unit_cost;

  // Un ítem que llega por la URL trae su categoría de gasto y su categoría del club.
  useEffect(() => {
    const linked = budgetItems.find((item) => item.id === watchedBudgetItemId);
    if (linked && !watchedCategory) {
      setValue('category', linked.category, { shouldValidate: true });
      setValue('workspace_id', linked.workspace_id);
    }
  }, [budgetItems, watchedBudgetItemId, watchedCategory, setValue]);

  // Cambió la categoría y el ítem elegido ya no pertenece a ella: se limpia el vínculo.
  // (Con los ítems todavía cargando no se limpia nada.)
  useEffect(() => {
    if (budgetItems.length && watchedCategory && watchedBudgetItemId && !selectedBudgetItem) {
      setValue('budget_item_id', '');
      setValue('budget_quantity', 0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watchedCategory]);

  // Al elegir un ítem la cantidad parte en 1 y el total se precalcula (costo x cantidad). Un total escrito a mano
  // (el precio real pudo ser distinto) no se vuelve a tocar, aunque cambien la fecha, el ítem o la cantidad.
  const proposedTotal = useRef(currentExpense?.total_amount || 0);
  useEffect(() => {
    if (!selectedBudgetItem || budgetQuantitiesLoading) return;
    // Editando un egreso ya guardado no se pisa su total (pudo ajustarse a mano) hasta que cambie
    // el ítem o la cantidad.
    if (
      currentExpense &&
      watchedBudgetItemId === (currentExpense.budget_item_id || '') &&
      watchedBudgetQuantity === (currentExpense.budget_quantity || 0)
    ) {
      return;
    }
    if (!(watchedBudgetQuantity > 0)) {
      setValue('budget_quantity', 1);
      return;
    }
    const total = proposedExpenseTotal({
      total: getValues('total_amount'),
      proposed: proposedTotal.current,
      price: budgetPrice,
      quantity: watchedBudgetQuantity,
    });
    if (total === null) return;
    proposedTotal.current = total;
    setValue('total_amount', total, { shouldValidate: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedBudgetItem?.id, watchedBudgetQuantity, budgetPrice, budgetQuantitiesLoading]);

  // Creating isn't atomic (create → upload comprobantes → update). If a step
  // after the create fails, the expense already exists — this remembers its
  // id so retrying the same Save click updates it instead of creating a
  // second, duplicate expense.
  const [createdId, setCreatedId] = useState(null);
  const effectiveExpense = currentExpense || (createdId ? { id: createdId } : null);

  const handleRemoveFile = useCallback(
    (inputFile) => {
      setValue(
        'proof_images',
        proofImages?.filter((file) => file !== inputFile)
      );
    },
    [proofImages, setValue]
  );

  const handleRemoveAllFiles = useCallback(() => {
    setValue('proof_images', [], { shouldValidate: true });
  }, [setValue]);

  const onSubmit = handleSubmit(async (data) => {
    const {
      proof_images: images,
      budget_item_id: budgetItemId,
      account_id: accountId,
      workspace_id: workspaceId,
      tournament_id: tournamentId,
      tournament_line_id: tournamentLineId,
      ...rest
    } = data;
    const basePayload = {
      ...rest,
      // Cuenta prevista de pago: null (no undefined) para que al editar se pueda quitar.
      // El pago (ExpenseMarkPaidDialog) puede usar otra y entonces queda la del pago.
      account_id: accountId || null,
      // null (no undefined) para que al editar se pueda quitar el vínculo.
      budget_item_id: budgetItemId || null,
      budget_quantity: budgetItemId && rest.budget_quantity > 0 ? rest.budget_quantity : null,
      // null (no undefined) para que al editar se pueda quitar el vínculo con el torneo.
      tournament_id: tournamentId || null,
      tournament_line_id: (tournamentId && tournamentLineId) || null,
      expense_date: dayjs(data.expense_date).format('YYYY-MM-DD'),
    };

    try {
      let expenseId = effectiveExpense?.id;
      const isRetryOrEdit = !!expenseId;

      if (!expenseId) {
        const created = await createExpense(basePayload, workspaceId);
        expenseId = created.id;
        // Remembered so that if anything below fails, clicking Save again
        // retries against this same expense instead of creating another one.
        setCreatedId(expenseId);
      }

      const newFiles = images?.filter((image) => image instanceof File);
      if (isRetryOrEdit || newFiles?.length) {
        const uploadedPaths = await processExpenseProofImages(expenseId, images);
        // workspace_id en el cuerpo = mover el egreso de categoría (si no cambió, no pasa nada).
        await updateExpense(expenseId, {
          ...basePayload,
          workspace_id: workspaceId,
          proof_images: uploadedPaths,
        });
      }

      toast.success(t(currentExpense ? 'update_success' : 'create_success'));
      router.push(paths.dashboard.finanzas.root);
    } catch (error) {
      toast.error(error.message);
    }
  });

  return (
    <Form methods={methods} onSubmit={onSubmit}>
      <Card sx={{ p: 3 }}>
        <Stack spacing={3}>
          <Field.Select
            name="workspace_id"
            label={t('label_finance_category')}
            helperText={t('label_finance_category_helper')}
          >
            {categories.map((category) => (
              <MenuItem key={category.id} value={category.id}>
                {category.name}
              </MenuItem>
            ))}
            {/* La categoría guardada aunque ya no esté en la lista (p. ej. aún cargando). */}
            {watchedWorkspaceId && !categories.some((category) => category.id === watchedWorkspaceId) && (
              <MenuItem value={watchedWorkspaceId}>
                {categoryNameOf(watchedWorkspaceId) || watchedWorkspaceId}
              </MenuItem>
            )}
          </Field.Select>

          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
            <Field.Select name="team" label={t('label_expense_team')} sx={{ flex: 1 }}>
              {TEAM_OPTIONS.map((team) => (
                <MenuItem key={team} value={team}>
                  {t(`label_expense_team_${team}`)}
                </MenuItem>
              ))}
            </Field.Select>

            <Field.DatePicker name="expense_date" label={t('label_expense_date')} sx={{ flex: 1 }} />
          </Stack>

          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
            <Field.Select name="category" label={t('label_expense_category')} sx={{ flex: 1 }}>
              {CATEGORY_OPTIONS.map((category) => (
                <MenuItem key={category} value={category}>
                  {category}
                </MenuItem>
              ))}
            </Field.Select>

            <Field.Text name="subcategory" label={t('label_expense_subcategory')} sx={{ flex: 1 }} />
          </Stack>

          {categoryBudgetItems.length > 0 && (
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
              <Field.Select
                name="budget_item_id"
                label={t('label_budget_item_link')}
                sx={{ flex: 1 }}
              >
                <MenuItem value="">—</MenuItem>
                {categoryBudgetItems.map((item) => (
                  <MenuItem key={item.id} value={item.id}>
                    {item.name}
                    {/* El presupuesto es del club: se aclara si el ítem es de otra categoría. */}
                    {item.workspace_id !== watchedWorkspaceId && categoryNameOf(item.workspace_id)
                      ? ` · ${categoryNameOf(item.workspace_id)}`
                      : ''}{' '}
                    ({fCurrency(item.unit_cost)})
                  </MenuItem>
                ))}
              </Field.Select>

              {watchedBudgetItemId && (
                <Field.Text
                  name="budget_quantity"
                  type="number"
                  label={t('label_budget_item_quantity')}
                  helperText={t('label_budget_item_quantity_helper')}
                  inputProps={{ min: 1 }}
                  sx={{ flex: 1 }}
                />
              )}
            </Stack>
          )}

          {(financeTournaments.length > 0 || watchedTournamentId) && (
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}>
              <Field.Select
                name="tournament_id"
                label={t('label_expense_tournament')}
                helperText={t('label_expense_tournament_helper')}
                sx={{ flex: 1 }}
              >
                <MenuItem value="">—</MenuItem>
                {financeTournaments.map((tournament) => (
                  <MenuItem key={tournament.id} value={tournament.id}>
                    {tournament.name}
                    {categoryNameOf(tournament.workspace_id)
                      ? ` · ${categoryNameOf(tournament.workspace_id)}`
                      : ''}
                    {tournament.status === 'cerrado' ? ' (cerrado)' : ''}
                  </MenuItem>
                ))}
              </Field.Select>

              {watchedTournamentId && (
                <Field.Select
                  name="tournament_line_id"
                  label={t('label_expense_tournament_line')}
                  helperText={tournamentLines.length ? '' : t('label_expense_tournament_no_lines')}
                  disabled={!tournamentLines.length}
                  sx={{ flex: 1 }}
                >
                  <MenuItem value="">—</MenuItem>
                  {tournamentLines.map((line) => (
                    <MenuItem key={line.id} value={line.id}>
                      {line.name} ({fCurrency(line.amount)}
                      {line.per_player ? ` ${t('label_expense_tournament_per_player')}` : ''})
                    </MenuItem>
                  ))}
                </Field.Select>
              )}
            </Stack>
          )}

          <Stack spacing={1.5}>
            <Field.Select
              name="account_id"
              label={t('label_expense_planned_account')}
              helperText={t('label_expense_planned_account_helper')}
            >
              <MenuItem value="">—</MenuItem>
              {accountOptions.map((account) => (
                <MenuItem key={account.id} value={account.id}>
                  {account.name}
                  {isAccountActive(account) ? '' : ` (${t('inactive')})`}
                </MenuItem>
              ))}
            </Field.Select>

            {accountChangeNeedsReapproval && (
              <Alert severity="warning">{t('label_expense_account_reapproval')}</Alert>
            )}

            {!bankAccountsLoading && !accountOptions.length && (
              <Alert severity="info">
                {t('label_expense_no_accounts')}{' '}
                <Link component={RouterLink} href={paths.dashboard.finanzas.accounts} underline="always">
                  {t('label_expense_create_account_link')}
                </Link>
              </Alert>
            )}
          </Stack>

          <Field.Text name="detail" label={t('label_expense_detail')} />

          <Field.Text name="beneficiary_name" label={t('label_beneficiary')} />

          <Field.Text
            name="total_amount"
            type="number"
            label={t('label_total_amount')}
            inputProps={{ min: 0 }}
          />

          <Stack spacing={1.5}>
            <Typography variant="subtitle2">{t('label_proof_images')}</Typography>
            <Field.Upload
              multiple
              thumbnail
              name="proof_images"
              maxSize={3145728}
              onRemove={handleRemoveFile}
              onRemoveAll={handleRemoveAllFiles}
              accept={{ 'image/jpeg': [], 'image/png': [], 'image/webp': [] }}
            />
          </Stack>
        </Stack>
      </Card>

      <Stack direction="row" spacing={2} justifyContent="flex-end" sx={{ mt: 3 }}>
        <Button
          variant="outlined"
          color="inherit"
          onClick={() => router.push(paths.dashboard.finanzas.root)}
        >
          {t('label_close')}
        </Button>

        <LoadingButton type="submit" variant="contained" loading={isSubmitting}>
          {t(currentExpense ? 'label_save' : 'label_add_expense')}
        </LoadingButton>
      </Stack>
    </Form>
  );
}
