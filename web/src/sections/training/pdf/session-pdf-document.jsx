import { Text, View, Page, Image, Document, StyleSheet } from '@react-pdf/renderer';

import { C, PdfMark, PdfNotes, PdfHeader } from './pdf-parts';

// ----------------------------------------------------------------------

const s = StyleSheet.create({
  page: { padding: 32, paddingBottom: 44, fontSize: 10, fontFamily: 'Helvetica', color: C.text },
  objective: { padding: 8, borderRadius: 4, backgroundColor: C.soft, lineHeight: 1.4 },
  exercise: { marginTop: 16 },
  name: { fontSize: 12, fontFamily: 'Helvetica-Bold', paddingLeft: 6, borderLeftWidth: 3, marginBottom: 6 },
  instructions: { lineHeight: 1.4, marginBottom: 8 },
  row: { flexDirection: 'row', gap: 12, marginBottom: 8 },
  step: { fontSize: 8, color: C.muted, marginBottom: 3 },
  newer: { fontSize: 9, color: C.muted, marginBottom: 6 },
  page_number: { position: 'absolute', bottom: 20, left: 32, right: 32, fontSize: 8, color: C.muted, textAlign: 'right' },
});

function Drawings({ images, t }) {
  // One drawing goes next to the notes; a sequence goes two steps per row, with the notes below.
  if (images.length === 1) {
    return (
      <View style={s.row} wrap={false}>
        <Image src={images[0]} style={{ width: 330, height: 215, objectFit: 'contain' }} />
        <PdfNotes label={t('training_pdf_notes')} lines={11} style={{ flex: 1 }} />
      </View>
    );
  }
  const rows = Array.from({ length: Math.ceil(images.length / 2) }, (_, index) => images.slice(index * 2, index * 2 + 2));
  return (
    <>
      {rows.map((row, index) => (
        <View key={index} style={s.row} wrap={false}>
          {row.map((image, column) => (
            <View key={column} style={{ width: 259 }}>
              <Text style={s.step}>{t('training_pdf_step', { count: index * 2 + column + 1 })}</Text>
              <Image src={image} style={{ width: 259, height: 168, objectFit: 'contain' }} />
            </View>
          ))}
        </View>
      ))}
      <PdfNotes label={t('training_pdf_notes')} lines={3} />
    </>
  );
}

// `items`: [{ exercise, images (PNG data urls, one per drawn step), newer }]
export function SessionPdfDocument({ club, title, author, subtitle, status, objective, items, t }) {
  return (
    <Document title={title}>
      <Page size="A4" style={s.page}>
        <PdfHeader club={club} title={title} author={author} subtitle={subtitle} status={status} />
        {!!objective && <Text style={s.objective}>{objective}</Text>}

        {items.map(({ exercise, images, newer }, index) => (
          <View key={exercise.id} style={s.exercise}>
            <Text style={[s.name, { borderLeftColor: club.color }]} minPresenceAhead={90}>
              {[
                `${index + 1}. ${exercise.name || t('label_exercise')}`,
                Number(exercise.durationMinutes) > 0 &&
                  t('training_week_minutes', { count: Number(exercise.durationMinutes) }),
              ]
                .filter(Boolean)
                .join(' · ')}
            </Text>
            {!!exercise.instructions && <Text style={s.instructions}>{exercise.instructions}</Text>}
            {newer && <Text style={s.newer}>{t('training_diagram_newer')}</Text>}
            {images.length > 0 ? (
              <Drawings images={images} t={t} />
            ) : (
              <PdfNotes label={t('training_pdf_notes')} lines={4} />
            )}
          </View>
        ))}

        <PdfMark bottom={18} />
        <Text fixed style={s.page_number} render={({ pageNumber, totalPages }) => `${pageNumber} / ${totalPages}`} />
      </Page>
    </Document>
  );
}

// `images`: one per drawn step; none if nothing was drawn yet.
export function StepsPdfDocument({ club, title, author, images, t }) {
  return (
    <Document title={title}>
      <Page size="A4" style={s.page}>
        <PdfHeader club={club} title={title} author={author} />
        {images.length > 0 ? (
          <Drawings images={images} t={t} />
        ) : (
          <PdfNotes label={t('training_pdf_notes')} lines={11} />
        )}
        <PdfMark bottom={18} />
        <Text fixed style={s.page_number} render={({ pageNumber, totalPages }) => `${pageNumber} / ${totalPages}`} />
      </Page>
    </Document>
  );
}
