import { Text, View, Page, Document, StyleSheet } from '@react-pdf/renderer';

import { C, PdfMark, PdfHeader } from './pdf-parts';

// ----------------------------------------------------------------------
// The season on landscape pages: the timeline first, then the model, the objectives and one row per mesocycle.

const BLOCK_COLOR = {
  general: '#CAFDF5',
  specific: '#FFF5CC',
  transition: '#D3FCD2',
  introductory: '#CAFDF5',
  development: '#DDE6F5',
  precompetitive: '#FFF5CC',
  competitive: '#FFE1D6',
  recovery: '#D3FCD2',
};
const LOAD = {
  low: { height: 5, color: '#77ED8B' },
  medium: { height: 10, color: '#FFD666' },
  high: { height: 15, color: '#FFAC82' },
};

const s = StyleSheet.create({
  page: { padding: 24, paddingBottom: 32, fontSize: 8, fontFamily: 'Helvetica', color: C.text },
  bold: { fontFamily: 'Helvetica-Bold' },
  muted: { fontSize: 7, color: C.muted },
  heading: { fontSize: 11, fontFamily: 'Helvetica-Bold', marginTop: 12, marginBottom: 6 },
  row: { flexDirection: 'row', alignItems: 'center', marginBottom: 3 },
  rowLabel: { width: 66, fontSize: 7, color: C.muted },
  scale: { flex: 1, position: 'relative' },
  block: { position: 'absolute', top: 0, bottom: 0, paddingRight: 1 },
  blockText: { fontSize: 7, padding: 3, maxLines: 1, textOverflow: 'ellipsis' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', marginHorizontal: -3 },
  cell: { width: '33.33%', padding: 3 },
  box: { padding: 6, borderRadius: 4, backgroundColor: C.soft },
  text: { lineHeight: 1.3 },
  line: {
    flexDirection: 'row',
    paddingVertical: 4,
    borderBottomWidth: 0.75,
    borderBottomColor: C.line,
  },
  footer: { position: 'absolute', bottom: 14, right: 24, fontSize: 7, color: C.muted },
});

// Every `left` and `width` is a percentage of the season.
const place = ({ left, width }) => ({ left: `${left}%`, width: `${width}%` });

function Row({ label, height, children }) {
  return (
    <View style={s.row}>
      <Text style={s.rowLabel}>{label}</Text>
      <View style={[s.scale, { height }]}>{children}</View>
    </View>
  );
}

const bars = (blocks, color) =>
  blocks.map((block) => (
    <View key={block.id} style={[s.block, place(block)]}>
      <View style={{ flex: 1, borderRadius: 2, backgroundColor: color || BLOCK_COLOR[block.type] }}>
        <Text style={s.blockText}>{block.name}</Text>
      </View>
    </View>
  ));

// `season`: what seasonPdfData answers.
export function SeasonPdfDocument({ club, title, author, subtitle, status, season, t }) {
  const { months, periods, mesocycles, loads, matches, evaluations, fields, objectives } = season;
  return (
    <Document title={title}>
      <Page size="A4" orientation="landscape" style={s.page}>
        <PdfHeader club={club} title={title} author={author} subtitle={subtitle} status={status} />

        <View wrap={false}>
          <Row label="" height={10}>
            {months.map((month) => (
              <Text
                key={month.name + month.left}
                style={[s.muted, { position: 'absolute' }, place(month)]}
              >
                {month.name}
              </Text>
            ))}
          </Row>
          <Row label={t('season_macrocycle')} height={16}>
            <View style={{ flex: 1, borderRadius: 2, backgroundColor: C.text }}>
              <Text style={[s.blockText, { color: '#FFFFFF' }]}>{title}</Text>
            </View>
          </Row>
          {periods.length > 0 && (
            <Row label={t('season_periods')} height={16}>
              {bars(periods, C.soft)}
            </Row>
          )}
          <Row label={t('season_mesocycles')} height={20}>
            {bars(mesocycles)}
          </Row>
          {loads.length > 0 && (
            <Row label={t('training_week_load')} height={16}>
              {loads.map((week) => (
                <View
                  key={week.left}
                  style={[{ position: 'absolute', bottom: 0, paddingHorizontal: 1 }, place(week)]}
                >
                  <View
                    style={{
                      height: LOAD[week.load].height,
                      backgroundColor: LOAD[week.load].color,
                    }}
                  />
                </View>
              ))}
            </Row>
          )}
          {matches.length > 0 && (
            <Row label={t('season_matches')} height={8}>
              {matches.map((left, index) => (
                <View
                  key={index}
                  style={{
                    position: 'absolute',
                    top: 1,
                    left: `${left}%`,
                    width: 5,
                    height: 5,
                    borderRadius: 2.5,
                    backgroundColor: club.color,
                  }}
                />
              ))}
            </Row>
          )}
          {evaluations.length > 0 && (
            <Row label={t('season_evaluations')} height={8}>
              {evaluations.map((left) => (
                <View
                  key={left}
                  style={{
                    position: 'absolute',
                    top: 1,
                    left: `${left}%`,
                    width: 5,
                    height: 5,
                    backgroundColor: C.muted,
                  }}
                />
              ))}
            </Row>
          )}
        </View>

        {fields.length > 0 && (
          <>
            <Text style={s.heading} minPresenceAhead={50}>
              {t('season_model')}
            </Text>
            <View style={s.grid}>
              {fields.map((field) => (
                <View key={field.label} style={s.cell} wrap={field.value.length > 900}>
                  <View style={s.box}>
                    <Text style={[s.muted, { marginBottom: 2 }]}>{field.label}</Text>
                    <Text style={s.text}>{field.value}</Text>
                  </View>
                </View>
              ))}
            </View>
          </>
        )}

        {objectives.length > 0 && (
          <>
            <Text style={s.heading} minPresenceAhead={40}>
              {t('season_objectives')}
            </Text>
            {objectives.map((item) => (
              <View key={item.id} style={s.line} wrap={false}>
                <Text style={[s.muted, { width: 70 }]}>
                  {t(`season_dimension_${item.dimension}`)}
                </Text>
                <Text style={{ flex: 2, paddingRight: 8 }}>{item.text}</Text>
                <Text style={{ flex: 1.4, paddingRight: 8 }}>{item.indicator}</Text>
                <Text style={{ flex: 1 }}>{item.target}</Text>
              </View>
            ))}
          </>
        )}

        {mesocycles.length > 0 && (
          <>
            <Text style={s.heading} minPresenceAhead={50}>
              {t('season_mesocycles')}
            </Text>
            {mesocycles.map((block) => (
              <View key={block.id} style={s.line} wrap={false}>
                <View style={{ width: 150, paddingRight: 8 }}>
                  <Text style={s.bold}>{block.name}</Text>
                  <Text style={s.muted}>{block.detail}</Text>
                  <Text style={s.muted}>{block.status}</Text>
                </View>
                <View style={{ flex: 1.5, paddingRight: 8 }}>
                  <Text style={s.text}>{block.objective || t('season_mesocycle_empty')}</Text>
                  {!!block.principles && (
                    <Text style={[s.text, { marginTop: 2, color: C.muted }]}>
                      {block.principles}
                    </Text>
                  )}
                </View>
                <Text style={[s.text, { flex: 1 }]}>{block.content}</Text>
              </View>
            ))}
          </>
        )}

        <PdfMark bottom={12} />
        <Text
          fixed
          style={s.footer}
          render={({ pageNumber, totalPages }) =>
            totalPages > 1 ? `${pageNumber} / ${totalPages}` : ''
          }
        />
      </Page>
    </Document>
  );
}
