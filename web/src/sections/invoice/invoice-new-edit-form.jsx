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
  Button,
  Divider,
  Container,
  TextField,
  Typography,
  CardHeader,
  InputAdornment,
} from '@mui/material';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { fCurrency } from 'src/utils/format-number';
import { today, fIsAfter, fDateTime } from 'src/utils/format-time';
import { uploadAll, uploadGate, describeUploadFailure } from 'src/utils/upload-errors';
import { contentTypeFor, RECEIPT_ACCEPT, assertReceiptFile } from 'src/utils/upload-content-type';

import { useGetUsers } from 'src/actions/user';
import { uploadFileToS3 } from 'src/actions/filesS3';
import { useWorkspace } from 'src/workspace/workspace-provider';
import {
  submitPaymentProof,
  updatePaymentRequest,
  createPaymentRequests,
  generatePresignedUrls,
  reviewPaymentSubmission,
} from 'src/actions/paymentRequest';

import { Image } from 'src/components/image';
import { toast } from 'src/components/snackbar';
import { Lightbox, useLightBox } from 'src/components/lightbox';
import { Form, Field, schemaHelper } from 'src/components/hook-form';

import { InvoiceNewEditStatusDate } from './invoice-new-edit-status-date';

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

    try {
      if (currentInvoice) {
        await updatePaymentRequest(
          currentInvoice.id,
          data,
          selectedWorkspace?.id,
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

  // El backend de payment_requests habla camelCase: paidAmount,
  // allowInstallments, maxInstallments, y el detalle trae `submissions` con
  // { id, amount, fileNames, images (URLs firmadas), status }. La lista no
  // trae `submissions`, solo el GET por id.
  const paidAmount = currentInvoice?.paidAmount || 0;
  const remainingBalance = Math.max((currentInvoice?.totalAmount || 0) - paidAmount, 0);
  const installmentsEnabled = !!currentInvoice?.allowInstallments;
  const isFullyPaid = currentInvoice?.status === 'paid' || remainingBalance <= 0;
  const pendingSubmissions = (currentInvoice?.submissions || []).filter(
    (submission) => submission.status === 'pending_review'
  );
  const pendingSubmittedTotal = pendingSubmissions.reduce((sum, s) => sum + (s.amount || 0), 0);
  // Lo que de verdad se puede volver a abonar: el saldo menos lo que ya se
  // subió y está esperando revisión. Sin restar esto, dos abonos pendientes
  // podrían sumar más que la deuda real una vez el admin apruebe los dos.
  const availableToSubmit = Math.max(remainingBalance - pendingSubmittedTotal, 0);
  const hasPendingReview = pendingSubmissions.length > 0;

  // En la última cuota (la que cierra maxInstallments) el monto no se elige:
  // tiene que ser todo lo que falta. Cuentan los abonos aprobados y los que
  // esperan revisión; uno rechazado libera su cuota.
  const usedInstallments = (currentInvoice?.submissions || []).filter(
    (submission) => submission.status !== 'rejected'
  ).length;
  const isLastInstallment =
    installmentsEnabled &&
    !!currentInvoice?.maxInstallments &&
    usedInstallments >= currentInvoice.maxInstallments - 1;

  // Con cuotas se puede seguir subiendo comprobantes aunque ya haya imágenes
  // de abonos anteriores, mientras quede saldo libre (no comprometido en un
  // abono que ya está esperando que lo revisen).
  const showUpload = installmentsEnabled
    ? !isFullyPaid && availableToSubmit > 0
    : !currentInvoice?.images?.length;

  const [installmentAmount, setInstallmentAmount] = useState(String(availableToSubmit));
  const [reviewingId, setReviewingId] = useState(null);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    setInstallmentAmount(String(availableToSubmit));
  }, [availableToSubmit]);

  const parsedInstallment = Number(installmentAmount);
  const installmentError = (() => {
    if (!installmentsEnabled) return '';
    if (!Number.isInteger(parsedInstallment) || parsedInstallment <= 0) {
      return t('label_installment_min');
    }
    if (parsedInstallment > availableToSubmit) return t('label_installment_max');
    if (isLastInstallment && parsedInstallment !== availableToSubmit) {
      return t('label_installment_last');
    }
    return '';
  })();

  const handleReviewSubmission = useCallback(
    async (submissionId, approve) => {
      setReviewingId(submissionId);
      try {
        await reviewPaymentSubmission(
          currentInvoice.id,
          submissionId,
          approve,
          selectedWorkspace?.id,
          currentInvoice.orderId
        );
        toast.success(t(approve ? 'label_installment_approved' : 'label_installment_rejected'));
      } catch (error) {
        toast.error(error.message);
      } finally {
        setReviewingId(null);
      }
    },
    [currentInvoice?.id, currentInvoice?.orderId, selectedWorkspace?.id, t]
  );

  const uploadErrorMessage = useCallback(
    (error) => (
        describeUploadFailure(error, { online: navigator.onLine, t }) ||
        error?.message ||
        t('label_file_upload_error')
      ),
    [t]
  );

  const handleUploadFiles = useCallback(
    async (event) => {
      // Evita el doble envío: con los reintentos (hasta ~4 s) un segundo toque
      // podría duplicar el abono.
      const gate = uploadGate({ uploading, installmentError });
      if (gate === 'busy') return;
      if (gate === 'invalid') {
        toast.error(installmentError);
        return;
      }
      setUploading(true);
      // Si el fallo ocurre antes de toast.promise (p. ej. un archivo no válido) hay
      // que avisarlo en el catch; si ocurre dentro, toast.promise ya lo avisó.
      let notified = false;
      // Step 4: Wait for all uploads to complete
      try {
        // La API rechaza (409) nombres de archivo ya usados en el cobro, así
        // que cada comprobante sube con un prefijo de fecha y hora.
        const stamp = new Date().toISOString().replace(/\D/g, '').slice(0, 14);
        const files = values.images.map((file) => {
          // HEIC/HEIF no se aceptan en comprobantes (la vista previa no los soporta).
          assertReceiptFile(file);
          // En iPhone file.type puede venir vacío: el tipo se deduce de la extensión
          // ANTES de pedir las URLs y es el mismo que usa uploadFileToS3 en el PUT.
          // Una extensión desconocida se rechaza aquí con un mensaje claro.
          return new File([file], `${stamp}-${file.name}`, { type: contentTypeFor(file) });
        });

        // Step 2: Request pre-signed URLs for each file from the backend
        const response = await generatePresignedUrls(values.id, files, selectedWorkspace?.id);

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
        // Sin cuotas el abono es el saldo completo (un solo paso, como el viejo
        // request_approval); con cuotas, lo que el jugador escribió.
        await submitPaymentProof(
          values.id,
          { amount: installmentsEnabled ? parsedInstallment : remainingBalance, fileNames },
          selectedWorkspace?.id,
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
      selectedWorkspace?.id,
      currentInvoice?.orderId,
      installmentError,
      installmentsEnabled,
      parsedInstallment,
      remainingBalance,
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
                    sx={{ p: 2, borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}
                  >
                    <Typography variant="body2">
                      {t('label_installments_paid_so_far')}: {fCurrency(paidAmount)}
                    </Typography>
                    {hasPendingReview && (
                      <Typography variant="body2">
                        {t('label_installments_in_review')}: {fCurrency(pendingSubmittedTotal)}
                      </Typography>
                    )}
                    <Typography variant="subtitle2">
                      {t('label_remaining_balance')}: {fCurrency(availableToSubmit)}
                    </Typography>
                  </Stack>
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
                      <Stack
                        key={submission.id}
                        spacing={1.5}
                        sx={{ p: 2, borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}
                      >
                        <Typography variant="subtitle2">{fCurrency(submission.amount)}</Typography>
                        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
                          {(submission.fileNames || []).map((name, index) => (
                            <Chip
                              key={name}
                              size="small"
                              variant="soft"
                              label={name}
                              {...(submission.images?.[index] && {
                                component: 'a',
                                href: submission.images[index],
                                target: '_blank',
                                rel: 'noopener noreferrer',
                                clickable: true,
                              })}
                            />
                          ))}
                        </Stack>
                        <Stack direction="row" spacing={1} justifyContent="flex-end">
                          <Button
                            variant="soft"
                            color="error"
                            disabled={reviewingId === submission.id}
                            onClick={() => handleReviewSubmission(submission.id, false)}
                          >
                            {t('label_installment_reject')}
                          </Button>
                          <LoadingButton
                            variant="contained"
                            loading={reviewingId === submission.id}
                            onClick={() => handleReviewSubmission(submission.id, true)}
                          >
                            {t('label_installment_approve')}
                          </LoadingButton>
                        </Stack>
                      </Stack>
                    ))}
                  </Stack>
                )}

                <Typography variant="subtitle2">{t('images')}</Typography>
                {currentInvoice?.images.length > 0 && (
                  <Grid container>
                    <Grid sx={{ mx: 'auto' }}>{renderGallery}</Grid>
                  </Grid>
                )}
                {installmentsEnabled && isUser && !isFullyPaid && (
                  <TextField
                    size="small"
                    type="number"
                    label={t('label_installment_amount')}
                    inputProps={{ min: 1, step: 1 }}
                    value={installmentAmount}
                    onChange={(event) => setInstallmentAmount(event.target.value)}
                    disabled={isLastInstallment || uploading}
                    error={!!installmentError}
                    helperText={installmentError || `${t('label_remaining_balance')}: ${fCurrency(availableToSubmit)}`}
                    InputLabelProps={{ shrink: true }}
                    InputProps={{
                      startAdornment: <InputAdornment position="start">$</InputAdornment>,
                    }}
                  />
                )}
                {showUpload && (
                  <Field.Upload
                    multiple
                    thumbnail
                    name="images"
                    accept={RECEIPT_ACCEPT}
                    maxSize={3145728}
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
