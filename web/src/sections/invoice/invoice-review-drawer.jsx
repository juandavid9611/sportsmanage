import { mutate } from 'swr';
import { useTranslation } from 'react-i18next';
import { useRef, useMemo, useState, useEffect } from 'react';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Avatar from '@mui/material/Avatar';
import Drawer from '@mui/material/Drawer';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import CircularProgress from '@mui/material/CircularProgress';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { endpoints } from 'src/utils/axios';
import { fCurrency } from 'src/utils/format-number';

import { useGetPaymentRequest } from 'src/actions/paymentRequest';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Scrollbar } from 'src/components/scrollbar';
import { Lightbox, useLightBox } from 'src/components/lightbox';

import { useInvoiceReview } from './use-invoice-review';
import { InvoiceSubmissionReview } from './invoice-submission-review';
import { InvoiceInstallmentsSummary } from './invoice-installments-summary';

// ----------------------------------------------------------------------

const STATUS_COLOR = {
  paid: 'success',
  pending: 'warning',
  overdue: 'error',
  approval_pending: 'secondary',
  partial: 'info',
};

// Panel lateral de revisión de comprobantes (solo admin) en la lista de cobros: se revisa sin salir de la
// lista ni perder los filtros. `nextId` es el siguiente cobro por revisar de la lista actual (o null);
// `onOpenInvoice(id)` cambia el cobro del panel y `onClose` lo cierra.
export function InvoiceReviewDrawer({ invoiceId, pendingCount, nextId, onOpenInvoice, onClose }) {
  const { t } = useTranslation();
  const open = !!invoiceId;

  const paperRef = useRef(null);

  // El panel no es modal (variant="persistent": sin fondo que tape la lista): las filas siguen recibiendo
  // clic y pasar a otro cobro solo cambia el panel. Como no es modal, el foco se maneja a mano: al abrir
  // pasa al panel y al cerrar vuelve a donde estaba.
  useEffect(() => {
    if (!open) return undefined;
    const previous = document.activeElement;
    paperRef.current?.focus();
    return () => {
      if (previous instanceof HTMLElement) previous.focus();
    };
  }, [open]);

  return (
    <Drawer
      variant="persistent"
      open={open}
      anchor="right"
      PaperProps={{
        ref: paperRef,
        tabIndex: -1,
        onKeyDown: (event) => {
          if (event.key === 'Escape') onClose();
        },
        sx: { width: { xs: 1, sm: 480, md: 560 }, outline: 'none' },
      }}
    >
      <Stack direction="row" alignItems="center" spacing={1.5} sx={{ py: 2, pl: 2.5, pr: 1.5 }}>
        <Typography variant="h6" sx={{ flexGrow: 1 }}>
          {t('label_review_panel_title')}
        </Typography>

        {pendingCount > 0 && (
          <Label color="warning" variant="filled">
            {t('label_review_pending_count', { count: pendingCount })}
          </Label>
        )}

        <IconButton onClick={onClose} aria-label={t('label_close')}>
          <Iconify icon="mingcute:close-line" />
        </IconButton>
      </Stack>

      <Divider />

      {/* Se monta solo con un cobro: el estado del formulario de revisión se reinicia al cambiar de cobro. */}
      {invoiceId && (
        <ReviewContent
          key={invoiceId}
          invoiceId={invoiceId}
          nextId={nextId}
          onOpenInvoice={onOpenInvoice}
          onClose={onClose}
        />
      )}
    </Drawer>
  );
}

// ----------------------------------------------------------------------

function ReviewContent({ invoiceId, nextId, onOpenInvoice, onClose }) {
  const { t } = useTranslation();

  const {
    paymentRequest: invoice,
    paymentRequestLoading,
    paymentRequestError,
    paymentRequestValidating,
  } = useGetPaymentRequest(invoiceId);

  const reviewState = useInvoiceReview(invoice);
  const { pendingSubmissions, installmentsEnabled, remainingBalance, paidAmount } = reviewState;

  // Comprobantes que no cargaron (URL firmada vencida, o PDF/HEIC que <img> no muestra).
  const [failedSrcs, setFailedSrcs] = useState(() => new Set());

  const receipts = useMemo(
    () =>
      pendingSubmissions.flatMap((submission) =>
        (submission.images || []).map((src, index) => ({
          key: `${submission.id}-${index}`,
          src,
        }))
      ),
    [pendingSubmissions]
  );
  // El visor solo recibe los que sí se pueden mostrar.
  const slides = useMemo(
    () => receipts.filter((receipt) => !failedSrcs.has(receipt.src)).map(({ src }) => ({ src })),
    [receipts, failedSrcs]
  );
  const lightbox = useLightBox(slides);

  const markFailed = (src) => setFailedSrcs((prev) => new Set(prev).add(src));

  // Vuelve a pedir el cobro: la API responde con URLs firmadas nuevas (duran unos 15 minutos).
  const reloadInvoice = () => {
    setFailedSrcs(new Set());
    mutate(
      (key) =>
        typeof key === 'string' && key.startsWith(`${endpoints.paymentRequests}/${invoiceId}`)
    );
  };

  // Salta al siguiente cobro por revisar de la lista; sin más, avisa y cierra el panel.
  const goNext = (targetId) => {
    if (targetId) {
      onOpenInvoice(targetId);
      return;
    }
    toast.info(t('label_review_none_left'));
    onClose();
  };

  // El siguiente se calcula antes de enviar: al refrescarse la lista el cobro revisado puede salir del
  // filtro (pestaña "Aprobando") y la posición ya no sería la misma.
  const handleReview = async (submissionId, approve, amount, accountId) => {
    const target = nextId;
    const ok = await reviewState.review(submissionId, approve, amount, accountId);
    if (ok) goNext(target);
  };

  if (paymentRequestLoading || (!invoice && !paymentRequestError)) {
    return (
      <Stack alignItems="center" justifyContent="center" sx={{ flexGrow: 1, p: 5 }}>
        <CircularProgress />
      </Stack>
    );
  }

  if (paymentRequestError || !invoice) {
    return (
      <Stack spacing={2} sx={{ p: 2.5 }}>
        <Alert severity="error">{t('label_review_load_error')}</Alert>
        <Button variant="soft" onClick={onClose}>
          {t('label_close')}
        </Button>
      </Stack>
    );
  }

  const player = invoice.paymentRequestTo;

  return (
    <>
      <Scrollbar sx={{ flexGrow: 1 }}>
        <Stack spacing={3} sx={{ p: 2.5 }}>
          <Stack spacing={1.5}>
            <Stack direction="row" alignItems="center" spacing={2}>
              <Avatar alt={player?.name}>{player?.name?.charAt(0).toUpperCase()}</Avatar>
              <Stack sx={{ minWidth: 0, flexGrow: 1 }}>
                <Typography variant="subtitle1" noWrap>
                  {player?.name}
                </Typography>
                {player?.email && (
                  <Typography variant="caption" noWrap sx={{ color: 'text.secondary' }}>
                    {player.email}
                  </Typography>
                )}
              </Stack>
              <Label variant="soft" color={STATUS_COLOR[invoice.status] || 'default'}>
                {t(invoice.status)}
              </Label>
            </Stack>

            <Stack>
              <Typography variant="subtitle2">{invoice.concept}</Typography>
              {invoice.description && (
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {invoice.description}
                </Typography>
              )}
            </Stack>
          </Stack>

          <Stack
            spacing={0.75}
            sx={{ p: 2, borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}
          >
            <AmountRow label={t('total')} value={fCurrency(invoice.totalAmount)} />
            <AmountRow label={t('label_installments_paid_so_far')} value={fCurrency(paidAmount)} />
            <AmountRow
              label={t('label_remaining_balance')}
              value={fCurrency(remainingBalance)}
              strong
            />
          </Stack>

          {installmentsEnabled && (
            <InvoiceInstallmentsSummary
              maxInstallments={invoice.maxInstallments}
              submissions={invoice.submissions}
              remainingBalance={remainingBalance}
            />
          )}

          {pendingSubmissions.length === 0 ? (
            <Typography variant="body2" sx={{ color: 'text.disabled' }}>
              {t('label_installments_none_to_review')}
            </Typography>
          ) : (
            <Stack spacing={2}>
              <Typography variant="subtitle2">{t('label_installments_to_review')}</Typography>

              {receipts.length > 0 ? (
                <Stack spacing={1.5}>
                  {receipts.map((receipt) =>
                    failedSrcs.has(receipt.src) ? (
                      <Alert key={receipt.key} severity="warning">
                        {t('label_review_image_failed')}
                        <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
                          <Button
                            size="small"
                            color="inherit"
                            variant="outlined"
                            disabled={paymentRequestValidating}
                            onClick={reloadInvoice}
                          >
                            {t('label_review_reload')}
                          </Button>
                          <Button
                            size="small"
                            color="inherit"
                            variant="outlined"
                            component="a"
                            href={receipt.src}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            {t('label_review_open_receipt')}
                          </Button>
                        </Stack>
                      </Alert>
                    ) : (
                      <Box
                        key={receipt.key}
                        component="img"
                        alt={t('label_review_receipt')}
                        src={receipt.src}
                        onClick={() => lightbox.onOpen(receipt.src)}
                        onError={() => markFailed(receipt.src)}
                        sx={{
                          width: 1,
                          maxHeight: 520,
                          borderRadius: 1,
                          cursor: 'zoom-in',
                          objectFit: 'contain',
                          bgcolor: (theme) => theme.palette.background.neutral,
                          transition: (theme) => theme.transitions.create('opacity'),
                          '&:hover': { opacity: 0.85 },
                        }}
                      />
                    )
                  )}
                </Stack>
              ) : (
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {t('label_review_no_images')}
                </Typography>
              )}

              {pendingSubmissions.map((submission) => (
                <InvoiceSubmissionReview
                  key={submission.id}
                  submission={submission}
                  installmentsEnabled={installmentsEnabled}
                  isLast={reviewState.isLast}
                  remainingBalance={remainingBalance}
                  usesAccounts={reviewState.usesAccounts}
                  bankAccounts={reviewState.bankAccounts}
                  accountsReady={reviewState.accountsReady}
                  accountsError={reviewState.accountsError}
                  lastAccountId={invoice.accountId}
                  loading={reviewState.reviewingId === submission.id}
                  onApprove={(submissionId, amount, accountId) =>
                    handleReview(submissionId, true, amount, accountId)
                  }
                  onReject={(submissionId) => handleReview(submissionId, false)}
                />
              ))}
            </Stack>
          )}
        </Stack>
      </Scrollbar>

      <Divider />

      <Stack direction="row" spacing={1.5} justifyContent="space-between" sx={{ p: 2 }}>
        <Button
          component={RouterLink}
          href={paths.dashboard.admin.invoice.edit(invoice.id)}
          variant="soft"
          startIcon={<Iconify icon="solar:pen-bold" />}
        >
          {t('label_review_open_invoice')}
        </Button>

        <Button
          variant="contained"
          disabled={!nextId || !!reviewState.reviewingId}
          onClick={() => goNext(nextId)}
          endIcon={<Iconify icon="eva:arrow-ios-forward-fill" />}
        >
          {t('label_review_next')}
        </Button>
      </Stack>

      {/* El visor se pinta en un portal, pero sus eventos suben por el árbol de React hasta el panel: sin esto
          Escape cerraría también el panel. El visor ya atendió la tecla antes de que llegue aquí. */}
      <Box onKeyDown={(event) => event.stopPropagation()}>
        <Lightbox
          index={lightbox.selected}
          slides={slides}
          open={lightbox.open}
          close={lightbox.onClose}
        />
      </Box>
    </>
  );
}

function AmountRow({ label, value, strong }) {
  return (
    <Stack direction="row" justifyContent="space-between" spacing={2}>
      <Typography variant={strong ? 'subtitle2' : 'body2'}>{label}</Typography>
      <Typography variant={strong ? 'subtitle2' : 'body2'}>{value}</Typography>
    </Stack>
  );
}
