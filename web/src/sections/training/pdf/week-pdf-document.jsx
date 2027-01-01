import { Text, View, Page, Document, StyleSheet } from '@react-pdf/renderer';

import { fitDay, textOn } from 'src/utils/training-pdf';

import { C, PdfMark, PdfNotes, PdfHeader } from './pdf-parts';

// ----------------------------------------------------------------------
// The whole week on one landscape page. Long texts are cut with "…" and what does not fit is counted ("+3").

const oneLine = { maxLines: 1, textOverflow: 'ellipsis' };

const s = StyleSheet.create({
  page: { padding: 24, fontSize: 8, fontFamily: 'Helvetica', color: C.text },
  sheet: { height: 595 - 2 * 24 }, // A4 landscape without its margins
  plan: { flexDirection: 'row', gap: 6, marginBottom: 8 },
  field: { flex: 1, padding: 6, borderRadius: 4, backgroundColor: C.soft },
  label: { fontSize: 7, color: C.muted, marginBottom: 2 },
  value: { lineHeight: 1.3, maxLines: 4, textOverflow: 'ellipsis' },
  week: { flex: 1, flexDirection: 'row', gap: 4, marginBottom: 6 },
  day: { flex: 1, borderWidth: 0.75, borderColor: C.line, borderRadius: 4, overflow: 'hidden' },
  dayHead: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 4,
    paddingHorizontal: 5,
  },
  bold: { fontFamily: 'Helvetica-Bold' },
  body: { padding: 5 },
  focus: { fontSize: 7, color: C.muted, marginBottom: 4, ...oneLine },
  match: { fontFamily: 'Helvetica-Bold', marginBottom: 4, maxLines: 2, textOverflow: 'ellipsis' },
  session: { marginBottom: 5 },
  title: { fontFamily: 'Helvetica-Bold', maxLines: 2, textOverflow: 'ellipsis' },
  small: { fontSize: 7, color: C.muted, ...oneLine },
  exercise: { fontSize: 7, marginTop: 1.5, ...oneLine },
});

// `days`: [{ date, title, matchLabel, isMatch, matches: [text], focus, sessions: [{ id, title, detail, exercises }] }]
export function WeekPdfDocument({ club, title, author, subtitle, status, fields, days, t }) {
  const rows = days.length > 7 ? [days.slice(0, 7), days.slice(7)] : [days];
  const lines = rows.length > 1 ? 11 : 30;

  return (
    <Document title={title}>
      <Page size="A4" orientation="landscape" style={s.page}>
        <View style={s.sheet} wrap={false}>
          <PdfHeader club={club} title={title} author={author} subtitle={subtitle} status={status} />

          {fields.length > 0 && (
            <View style={s.plan}>
              {fields.map((field) => (
                <View key={field.label} style={s.field}>
                  <Text style={s.label}>{field.label}</Text>
                  <Text style={s.value}>{field.value}</Text>
                </View>
              ))}
            </View>
          )}

          {rows.map((row, index) => (
            <View key={index} style={s.week}>
              {row.map((day) => {
                const { items, hidden } = fitDay(day.sessions, lines - 3 * day.matches.length);
                const background = day.isMatch ? club.color : C.soft;
                return (
                  <View key={day.date} style={[s.day, day.isMatch && { borderColor: club.color }]}>
                    <View
                      style={[
                        s.dayHead,
                        { backgroundColor: background, color: textOn(background) },
                      ]}
                    >
                      <Text style={s.bold}>{day.title}</Text>
                      <Text>{day.matchLabel}</Text>
                    </View>
                    <View style={s.body}>
                      {!!day.focus && <Text style={s.focus}>{day.focus}</Text>}
                      {day.matches.map((match) => (
                        <Text key={match} style={s.match}>
                          {match}
                        </Text>
                      ))}
                      {items.map((item) => (
                        <View key={item.session.id} style={s.session}>
                          <Text style={s.title}>{item.session.title}</Text>
                          <Text style={s.small}>{item.session.detail}</Text>
                          {item.exercises.map((exercise, position) => (
                            <Text key={position} style={s.exercise}>
                              {`${position + 1}. ${exercise.name}`}
                            </Text>
                          ))}
                          {item.hidden > 0 && (
                            <Text style={s.small}>
                              {t('training_pdf_more_exercises', { count: item.hidden })}
                            </Text>
                          )}
                        </View>
                      ))}
                      {hidden > 0 && (
                        <Text style={s.small}>
                          {t('training_pdf_more_sessions', { count: hidden })}
                        </Text>
                      )}
                    </View>
                  </View>
                );
              })}
              {/* keeps the columns of a second row as wide as those of the first */}
              {rows.length > 1 &&
                Array.from({ length: 7 - row.length }, (_, empty) => (
                  <View key={empty} style={{ flex: 1 }} />
                ))}
            </View>
          ))}

          <PdfNotes label={t('training_pdf_notes')} lines={2} />
        </View>
        <PdfMark bottom={7} />
      </Page>
    </Document>
  );
}
