import { z as zod } from 'zod';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMemo, useState, useEffect, useCallback } from 'react';

import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import { LoadingButton } from '@mui/lab';
import MenuItem from '@mui/material/MenuItem';
import {
  Box,
  Chip,
  Grid,
  Avatar,
  Divider,
  Container,
  Typography,
  CardHeader,
  InputAdornment,
} from '@mui/material';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { fCurrency } from 'src/utils/format-number';
import { today, fIsAfter, fDateTime } from 'src/utils/format-time';
import { uploadAll, uploadGate, describeUploadFailure } from 'src/utils/upload-errors';
import { compressReceiptImage, MAX_RECEIPT_INPUT_BYTES } from 'src/utils/image-compress';
import { contentTypeFor, RECEIPT_ACCEPT, assertReceiptFile } from 'src/utils/upload-content-type';

import { useGetUsers } from 'src/actions/user';
import { uploadFileToS3 } from 'src/actions/filesS3';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetFinanceTournaments } from 'src/actions/finance-tournaments';
import {
  submitPaymentProof,
  updatePaymentRequest,
  createPaymentRequests,
  generatePresignedUrls,
} from 'src/actions/paymentRequest';

import { Image } from 'src/components/image';
import { toast } from 'src/components/snackbar';
import { Lightbox, useLightBox } from 'src/components/lightbox';
import { Form, Field, schemaHelper } from 'src/components/hook-form';

import { TOURNAMENTS } from '../finanzas/budget-logic';
import { useInvoiceReview } from './use-invoice-review';
import { useClubFinance } from '../finanzas/use-club-finance';
import { getReviewAccountError } from './installment-amounts';
import { InvoiceSubmissionReview } from './invoice-submission-review';
import { InvoiceNewEditStatusDate } from './invoice-new-edit-status-date';
import { InvoiceInstallmentsSummary } from './invoice-installments-summary';
import { tournamentStatusOption } from '../finanzas/finance-tournament-logic';

export function getNewInvoiceSchema(t) {
  return zod
    .object({
      concept: zod.string().min(1, { message: t('concept_required') }),
      description: zod.string().min(1, { message: t('description_required') }),
      createDate: schemaHelper.date({
        message: { required_error: t('create_date_required') },
      }),
      dueDate: schemaHelper.date({
        message: { required_error: t('due_date_required') },
      }),
      status: zod.string().min(1, { message: t('status_required') }),
      category: zod.string().min(1, { message: t('category_required') }),
      group: zod.string().min(1, { message: t('group_required') }),
      paymentRequestTo: zod
        .any()
        .array()
        .min(1, { message: t('payment_request_to_required') }),
      userPrice: zod.number().min(1, { message: t('user_price_required') }),
      overduePrice: zod.number(),
      accountId: zod.string().optional(),
      tournamentId: zod.string().optional(),
      allowInstallments: zod.boolean().optional(),
      maxInstallments: zod.number().optional(),
    })
    .refine((data) => !fIsAfter(data.createDate, data.dueDate), {
      message: t('due_date_before_create_date'),
      path: ['dueDate'],
    })
    .refine(
      (data) =>
        !data.allowInstallments ||
        (Number.isInteger(data.maxInstallments) && data.maxInstallments >= 2),
      { message: t('label_max_installments_required'), path: ['maxInstallments'] }
    );
}

// ----------------------------------------------------------------------

export function InvoiceNewEditForm({ currentInvoice }) {
  const { t } = useTranslation();
  const router = useRouter();

  const slides = currentInvoice?.images?.map((slide) => ({ src: slide })) || [];
  const { selectedWorkspace, workspaceRole } = useWorkspace();

  const {
    selected: selectedImage,
    open: openLightbox,
    onOpen: handleOpenLightbox,
    onClose: handleCloseLightbox,
  } = useLightBox(slides);

  const isAdmin = workspaceRole === 'admin';
  const isUser = !isAdmin;

  const workspaceGroup = selectedWorkspace?.id;
  const { users } = useGetUsers(selectedWorkspace);
  const {
    usesAccounts,
    bankAccounts,
    accountsReady,
    accountsError,
    paidAmount,
    remainingBalance,
    installmentsEnabled,
    isFullyPaid,
    pendingSubmissions,
    pendingSubmittedTotal,
    hasPendingReview,
    isLast,
    reviewingId,
    review: handleReviewSubmission,
  } = useInvoiceReview(currentInvoice);

  const defaultValues = useMemo(
    () => ({
      concept: currentInvoice?.concept || '',
      description: currentInvoice?.description || '',
      id: currentInvoice?.id || null,
      createDate: currentInvoice?.createDate || today(),
      dueDate: currentInvoice?.dueDate || null,
      status: currentInvoice?.status || 'pending',
      category: currentInvoice?.category || 'Entrenos',
      paymentRequestTo: currentInvoice?.paymentRequestTo ? [currentInvoice.paymentRequestTo] : [],
      group: currentInvoice?.group || workspaceGroup,
      userPrice: currentInvoice?.totalAmount || 0,
      overduePrice: currentInvoice?.overduePrice || 0,
      images: currentInvoice?.images || [],
      // payment_requests habla camelCase (totalAmount, paymentRequestTo...);
      // la API no devuelve account_id en snake_case acá.
      accountId: currentInvoice?.accountId || '',
      tournamentId: currentInvoice?.tournamentId || '',
      allowInstallments: currentInvoice?.allowInstallments || false,
      maxInstallments: currentInvoice?.maxInstallments || 2,
    }),
    [currentInvoice, workspaceGroup]
  );

  const NewInvoiceSchema = useMemo(() => getNewInvoiceSchema(t), [t]);

  const methods = useForm({
    mode: 'all',
    resolver: zodResolver(NewInvoiceSchema),
    defaultValues,
  });

  const {
    watch,
    setValue,
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const values = watch();

  // Un cobro de torneo dice de cuál torneo de Finanzas es: así lo que pague el jugador suma en ese torneo.
  const { isFinanceAdmin, categoryNameOf } = useClubFinance();
  const canLinkTournament =
    isAdmin && isFinanceAdmin && (values.category === TOURNAMENTS || !!values.tournamentId);
  const { financeTournaments, financeTournamentsLoading, financeTournamentsError } =
    useGetFinanceTournaments(canLinkTournament);
  const tournamentsReady =
    canLinkTournament && !financeTournamentsLoading && !financeTournamentsError;

  useEffect(() => {
    if (!currentInvoice) {
      setValue('paymentRequestTo', []);
      if (workspaceGroup) {
        setValue('group', workspaceGroup);
      }
    }
  }, [currentInvoice, setValue, workspaceGroup]);

  const onSubmit = handleSubmit(async (data) => {
    data.createDate = fDateTime(data?.createDate, 'YYYY-MM-DDTHH:mm:ss');
    data.dueDate = fDateTime(data?.dueDate, 'YYYY-MM-DDTHH:mm:ss');
    // Solo tiene efecto al pasar el cobro a pagado — omitirlo en cualquier
    // otro guardado en vez de mandar un string vacío.
    data.accountId = data.status === 'paid' ? data.accountId || undefined : undefined;
    data.maxInstallments = data.allowInstallments ? data.maxInstallments : undefined;
    // '' desliga el cobro del torneo; si la lista no cargó no se manda y la API conserva lo que había.
    if (!tournamentsReady) data.tournamentId = undefined;

    // Marcar pagado a mano en un club con cuentas activas exige elegir la cuenta (igual que la API, 2026-12-01).
    const markingPaid =
      currentInvoice && data.status === 'paid' && currentInvoice.status !== 'paid';
    const accountError =
      markingPaid && usesAccounts ? getReviewAccountError(bankAccounts, data.accountId) : '';
    if (accountError) {
      methods.setError('accountId', { type: 'required', message: t(accountError) });
      toast.error(t(accountError));
      return;
    }

    try {
      if (currentInvoice) {
        await updatePaymentRequest(
          currentInvoice.id,
          data,
          // La categoría del cobro, no la activa: desde Finanzas se abren cobros de cualquiera.
          currentInvoice.group || selectedWorkspace?.id,
          currentInvoice.orderId
        );
        toast.success(t('update_success'));
      } else {
        await createPaymentRequests(data, selectedWorkspace?.id);
        toast.success(t('create_success'));
      }
    } catch (error) {
      toast.error(error.message);
    }
    router.push(paths.dashboard.admin.invoice.root);
  });

  // Solo hay un comprobante en revisión a la vez (la API responde 409 si ya hay uno). Con cuotas se puede
  // seguir subiendo comprobantes aunque ya haya imágenes de abonos anteriores, mientras quede saldo.
  const showUpload = installmentsEnabled
    ? !isFullyPaid && !hasPendingReview && remainingBalance > 0
    : !currentInvoice?.images?.length;

  const [uploading, setUploading] = useState(false);

  const uploadErrorMessage = useCallback(
    (error) =>
      describeUploadFailure(error, { online: navigator.onLine, t }) ||
      error?.message ||
      t('label_file_upload_error'),
    [t]
  );

  // La categoría del cobro, no la activa: desde Finanzas se abren cobros de cualquiera.
  const chargeWorkspaceId = currentInvoice?.group || selectedWorkspace?.id;

  const handleUploadFiles = useCallback(
    async (event) => {
      // Evita el doble envío: con los reintentos (hasta ~4 s) un segundo toque
      // podría duplicar el abono.
      if (uploadGate({ uploading }) === 'busy') return;
      setUploading(true);
      // Si el fallo ocurre antes de toast.promise (p. ej. un archivo no válido) hay
      // que avisarlo en el catch; si ocurre dentro, toast.promise ya lo avisó.
      let notified = false;
      // Step 4: Wait for all uploads to complete
      try {
        // La API rechaza (409) nombres de archivo ya usados en el cobro, así
        // que cada comprobante sube con un prefijo de fecha y hora.
        const stamp = new Date().toISOString().replace(/\D/g, '').slice(0, 14);
        const files = await Promise.all(
          values.images.map(async (original) => {
            // HEIC/HEIF no se aceptan en comprobantes (la vista previa no los soporta).
            assertReceiptFile(original);
            // Las capturas y fotos pesadas se reducen aquí, para que la persona no
            // tenga que hacerlo a mano. Los archivos livianos pasan sin cambios.
            const file = await compressReceiptImage(original);
            // En iPhone file.type puede venir vacío: el tipo se deduce de la extensión
            // ANTES de pedir las URLs y es el mismo que usa uploadFileToS3 en el PUT.
            // Una extensión desconocida se rechaza aquí con un mensaje claro.
            return new File([file], `${stamp}-${file.name}`, { type: contentTypeFor(file) });
          })
        );

        // Step 2: Request pre-signed URLs for each file from the backend
        const response = await generatePresignedUrls(values.id, files, chargeWorkspaceId);

        // Step 3: Upload each file to its respective pre-signed URL
        // allSettled: se espera a todos y, si alguno falla, se dice CUÁL (sin el prefijo de fecha).
        const allPromises = uploadAll(
          files,
          (file) => uploadFileToS3(file, response.urls[file.name]),
          (file) => file.name.slice(stamp.length + 1)
        );
        toast.promise(allPromises, {
          loading: t('label_loading'),
          success: () => t('label_all_files_uploaded'),
          error: (error) => uploadErrorMessage(error),
        });
        notified = true;
        // Hay que esperar a que de verdad terminen de subir antes de avisarle
        // al backend del abono — si no, el registro puede quedar apuntando a
        // archivos que todavía no existen en S3.
        await allPromises;
        notified = false; // lo que falle después (p. ej. el 409 del backend) se avisa en el catch
        const fileNames = files.map((file) => file.name);
        // El jugador solo sube el comprobante: no elige monto. El admin lo define al revisar.
        await submitPaymentProof(
          values.id,
          { fileNames },
          chargeWorkspaceId,
          currentInvoice?.orderId
        );
        router.push(paths.dashboard.user.invoice.invoiceList);
      } catch (error) {
        // error.code distingue red / http / read (CORS y red caída son iguales para fetch).
        console.error(t('label_file_upload_error'), error?.code, error);
        if (!notified) toast.error(uploadErrorMessage(error));
      } finally {
        setUploading(false);
      }
    },
    [
      uploading,
      values.images,
      values.id,
      router,
      chargeWorkspaceId,
      currentInvoice?.orderId,
      uploadErrorMessage,
      t,
    ]
  );

  const handleRemoveFile = useCallback(
    (inputFile) => {
      const filtered = values.images && values.images?.filter((file) => file !== inputFile);
      setValue('images', filtered);
    },
    [setValue, values.images]
  );

  const handleRemoveAllFiles = useCallback(() => {
    setValue('images', [], { shouldValidate: true });
  }, [setValue]);

  const renderGallery = currentInvoice?.images.length > 0 && (
    <>
      <Box
        gap={1}
        display="grid"
        gridTemplateColumns={{ xs: 'repeat(1, 1fr)', md: 'repeat(2, 1fr)' }}
        sx={{ mb: { xs: 3, md: 5 } }}
      >
        <Image
          alt={slides[0].src}
          src={slides[0].src}
          ratio="1/1"
          onClick={() => handleOpenLightbox(slides[0].src)}
          sx={{
            borderRadius: 2,
            cursor: 'pointer',
            transition: (theme) => theme.transitions.create('opacity'),
            '&:hover': { opacity: 0.8 },
          }}
        />

        <Box gap={1} display="grid" gridTemplateColumns="repeat(2, 1fr)">
          {slides.slice(1, 5).map((slide) => (
            <Image
              key={slide.src}
              alt={slide.src}
              src={slide.src}
              ratio="1/1"
              onClick={() => handleOpenLightbox(slide.src)}
              sx={{
                borderRadius: 2,
                cursor: 'pointer',
                transition: (theme) => theme.transitions.create('opacity'),
                '&:hover': { opacity: 0.8 },
              }}
            />
          ))}
        </Box>
      </Box>

      <Lightbox
        index={selectedImage}
        slides={slides}
        open={openLightbox}
        close={handleCloseLightbox}
      />
    </>
  );

  return (
    <Container sx={{ mt: 5, mb: 10 }}>
      <Form methods={methods}>
        <Stack spacing={{ xs: 3, md: 5 }} sx={{ mx: 'auto', maxWidth: { xs: 720, xl: 990 } }}>
          <Card>
            <InvoiceNewEditStatusDate
              disableFields={isUser}
              accountAlreadyPaid={currentInvoice?.status === 'paid'}
            />
            <Stack spacing={3} sx={{ p: 3 }}>
              <Box
                columnGap={2}
                rowGap={3}
                display="grid"
                gridTemplateColumns={{ xs: 'repeat(1, 1fr)', md: 'repeat(2, 1fr)' }}
              >
                <Field.Text name="concept" label={t('concept')} disabled={isUser} />

                <Field.Text name="description" label={t('description')} disabled={isUser} />

                <Field.Select
                  name="category"
                  label={t('category')}
                  InputLabelProps={{ shrink: true }}
                  disabled={isUser}
                >
                  {[
                    { value: 'Entrenos', label: 'category_trainings' },
                    { value: 'Sansiones', label: 'category_sanctions' },
                    { value: 'Indumentarias', label: 'category_gear' },
                    { value: 'Torneos', label: 'tournaments' },
                    { value: 'tournament_fine', label: 'category_tournament_fine' },
                  ].map((category) => (
                    <MenuItem
                      key={category.value}
                      value={category.value}
                      sx={{ textTransform: 'capitalize' }}
                    >
                      {t(category.label)}
                    </MenuItem>
                  ))}
                </Field.Select>

                {currentInvoice ? (
                  <Field.Text disabled name="group" value={t(currentInvoice?.group)} />
                ) : (
                  <Field.Text disabled name="group" value={t(workspaceGroup)} />
                )}

                {tournamentsReady && (financeTournaments.length > 0 || values.tournamentId) && (
                  <Field.Select
                    name="tournamentId"
                    label={t('label_invoice_tournament')}
                    helperText={t(
                      values.tournamentId
                        ? 'label_invoice_tournament_helper'
                        : 'label_invoice_tournament_missing'
                    )}
                    InputLabelProps={{ shrink: true }}
                    SelectProps={{ displayEmpty: true }}
                    sx={{ gridColumn: { md: '1 / -1' } }}
                  >
                    <MenuItem value="">{t('label_invoice_tournament_none')}</MenuItem>
                    {financeTournaments.map((tournament) => (
                      <MenuItem key={tournament.id} value={tournament.id}>
                        {[
                          tournament.name,
                          categoryNameOf(tournament.workspace_id),
                          tournament.status === 'cerrado' &&
                            t(tournamentStatusOption(tournament.status).labelKey),
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </MenuItem>
                    ))}
                  </Field.Select>
                )}
              </Box>

              {!currentInvoice ? (
                <Field.Autocomplete
                  multiple
                  name="paymentRequestTo"
                  placeholder={`${t('users')}...`}
                  disableCloseOnSelect
                  options={users}
                  getOptionLabel={(option) => option.name}
                  isOptionEqualToValue={(option, value) => option?.id === value?.id}
                  renderOption={(props, paymentRequestTo) => (
                    <li {...props} key={paymentRequestTo.id}>
                      <Avatar
                        key={paymentRequestTo.id}
                        alt={paymentRequestTo.avatarUrl}
                        src={paymentRequestTo.avatarUrl}
                        sx={{ mr: 1, width: 24, height: 24, flexShrink: 0 }}
                      />

                      {paymentRequestTo.name}
                    </li>
                  )}
                  renderTags={(selected, getTagProps) =>
                    selected.map((paymentRequestTo, index) => (
                      <Chip
                        {...getTagProps({ index })}
                        key={paymentRequestTo.id}
                        size="small"
                        variant="soft"
                        label={paymentRequestTo.name}
                        avatar={
                          <Avatar alt={paymentRequestTo.name} src={paymentRequestTo.avatarUrl} />
                        }
                      />
                    ))
                  }
                />
              ) : (
                <Field.Text
                  disabled
                  name="paymentRequestTo"
                  label={t('user')}
                  value={currentInvoice?.paymentRequestTo?.name || ''}
                />
              )}

              <Divider sx={{ borderStyle: 'dashed' }} />
              <Stack spacing={1}>
                <Typography variant="subtitle2">{t('price')}</Typography>
              </Stack>

              <Field.Text
                name="userPrice"
                label={t('regular_price')}
                placeholder="0.00"
                type="number"
                InputLabelProps={{ shrink: true }}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <Box component="span" sx={{ color: 'text.disabled' }}>
                        $
                      </Box>
                    </InputAdornment>
                  ),
                }}
                disabled={isUser}
              />

              <Field.Text
                name="overduePrice"
                label={t('overdue_price')}
                placeholder="0.00"
                type="number"
                InputLabelProps={{ shrink: true }}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <Box component="span" sx={{ color: 'text.disabled' }}>
                        $
                      </Box>
                    </InputAdornment>
                  ),
                }}
                disabled={isUser}
              />

              {isAdmin && (
                <Field.Checkbox name="allowInstallments" label={t('label_allow_installments')} />
              )}

              {isAdmin && values.allowInstallments && (
                <Field.Text
                  name="maxInstallments"
                  label={t('label_max_installments')}
                  type="number"
                  InputLabelProps={{ shrink: true }}
                  inputProps={{ min: 2, step: 1 }}
                />
              )}
            </Stack>

            {!isUser && (
              <Stack justifyContent="flex-end" direction="row" sx={{ pb: 2, px: 2 }}>
                <LoadingButton
                  size="large"
                  type="submit"
                  variant="contained"
                  loading={isSubmitting}
                  onClick={onSubmit}
                >
                  {currentInvoice ? t('update') : t('create')} & {t('send')}
                </LoadingButton>
              </Stack>
            )}
          </Card>

          {currentInvoice && (
            <Card>
              <CardHeader
                title={t('payment')}
                subheader={t('add_your_payment_vouchers')}
                sx={{ mb: 3 }}
              />

              <Divider />
              <Stack spacing={3} sx={{ p: 3 }}>
                {installmentsEnabled && (
                  <Stack
                    spacing={1}
                    sx={{
                      p: 2,
                      borderRadius: 1,
                      bgcolor: (theme) => theme.palette.background.neutral,
                    }}
                  >
                    <Typography variant="body2">
                      {t('label_installments_paid_so_far')}: {fCurrency(paidAmount)}
                    </Typography>
                    {hasPendingReview && pendingSubmittedTotal > 0 && (
                      <Typography variant="body2">
                        {t('label_installments_in_review')}: {fCurrency(pendingSubmittedTotal)}
                      </Typography>
                    )}
                    {hasPendingReview && pendingSubmittedTotal === 0 && (
                      <Typography variant="body2">
                        {t('label_installment_awaiting_review')}
                      </Typography>
                    )}
                    <Typography variant="subtitle2">
                      {t('label_remaining_balance')}: {fCurrency(remainingBalance)}
                    </Typography>
                  </Stack>
                )}

                {installmentsEnabled && (
                  <InvoiceInstallmentsSummary
                    maxInstallments={currentInvoice?.maxInstallments}
                    submissions={currentInvoice?.submissions}
                    remainingBalance={remainingBalance}
                  />
                )}

                {isAdmin && installmentsEnabled && pendingSubmissions.length === 0 && (
                  <Typography variant="body2" sx={{ color: 'text.disabled' }}>
                    {t('label_installments_none_to_review')}
                  </Typography>
                )}

                {isAdmin && pendingSubmissions.length > 0 && (
                  <Stack spacing={2}>
                    <Typography variant="subtitle2">{t('label_installments_to_review')}</Typography>
                    {pendingSubmissions.map((submission) => (
                      <InvoiceSubmissionReview
                        key={submission.id}
                        submission={submission}
                        installmentsEnabled={installmentsEnabled}
                        isLast={isLast}
                        remainingBalance={remainingBalance}
                        usesAccounts={usesAccounts}
                        bankAccounts={bankAccounts}
                        accountsReady={accountsReady}
                        accountsError={accountsError}
                        lastAccountId={currentInvoice?.accountId}
                        loading={reviewingId === submission.id}
                        onApprove={(submissionId, amount, bankAccountId) =>
                          handleReviewSubmission(submissionId, true, amount, bankAccountId)
                        }
                        onReject={(submissionId) => handleReviewSubmission(submissionId, false)}
                      />
                    ))}
                  </Stack>
                )}

                <Typography variant="subtitle2">{t('images')}</Typography>
                {currentInvoice?.images.length > 0 && (
                  <Grid container>
                    <Grid sx={{ mx: 'auto' }}>{renderGallery}</Grid>
                  </Grid>
                )}
                {isUser && showUpload && (
                  <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                    {t('label_installment_upload_hint')}
                  </Typography>
                )}
                {showUpload && (
                  <Field.Upload
                    multiple
                    thumbnail
                    name="images"
                    accept={RECEIPT_ACCEPT}
                    maxSize={MAX_RECEIPT_INPUT_BYTES}
                    disabled={uploading}
                    onRemove={handleRemoveFile}
                    onRemoveAll={handleRemoveAllFiles}
                    onUpload={handleUploadFiles}
                  />
                )}
              </Stack>
            </Card>
          )}
        </Stack>
      </Form>
    </Container>
  );
}
