import { Text, View, Page, Document, StyleSheet } from '@react-pdf/renderer';

import { careerDate, scoreLabel, seasonsLabel, careerSections } from 'src/utils/career-view';

// ----------------------------------------------------------------------
// Lazy-loaded on export click only (see career-view.jsx) so @react-pdf/renderer never ships in the main bundle.
// `t` is passed in: this tree is rendered by react-pdf, outside the app's i18n provider.

const C = {
  primary: '#1C4ED8',
  text: '#1C252E',
  muted: '#637381',
  line: '#DFE3E8',
  soft: '#F4F6F8',
};

const s = StyleSheet.create({
  page: { padding: 32, fontSize: 9, fontFamily: 'Helvetica', color: C.text },
  header: {
    borderBottomWidth: 2,
    borderBottomColor: C.primary,
    paddingBottom: 10,
    marginBottom: 14,
  },
  kicker: { fontSize: 9, color: C.primary, textTransform: 'uppercase', letterSpacing: 1 },
  name: { fontSize: 20, fontFamily: 'Helvetica-Bold', marginTop: 4 },
  meta: { fontSize: 9, color: C.muted, marginTop: 3 },
  section: { fontSize: 12, fontFamily: 'Helvetica-Bold', marginTop: 14, marginBottom: 8 },
  tiles: { flexDirection: 'row', flexWrap: 'wrap', marginBottom: 6 },
  tile: {
    width: '19%',
    marginRight: '1%',
    marginBottom: 6,
    padding: 6,
    backgroundColor: C.soft,
    borderRadius: 4,
  },
  tileValue: { fontSize: 13, fontFamily: 'Helvetica-Bold' },
  tileLabel: { fontSize: 7, color: C.muted, marginTop: 2 },
  table: { borderTopWidth: 1, borderTopColor: C.line },
  row: {
    flexDirection: 'row',
    borderBottomWidth: 1,
    borderBottomColor: C.line,
    paddingVertical: 4,
  },
  head: { backgroundColor: C.soft, fontFamily: 'Helvetica-Bold' },
  compTitle: { fontSize: 10, fontFamily: 'Helvetica-Bold', marginTop: 10, marginBottom: 4 },
  footer: {
    position: 'absolute',
    bottom: 18,
    left: 32,
    right: 32,
    fontSize: 7,
    color: C.muted,
    textAlign: 'center',
  },
});

function Tiles({ items }) {
  return (
    <View style={s.tiles}>
      {items.map(([label, value]) => (
        <View key={label} style={s.tile}>
          <Text style={s.tileValue}>{String(value ?? 0)}</Text>
          <Text style={s.tileLabel}>{label}</Text>
        </View>
      ))}
    </View>
  );
}

// columns: [{ label, width, align, value(row) }]
function Table({ columns, rows }) {
  return (
    <View style={s.table}>
      <View style={[s.row, s.head]} fixed>
        {columns.map((c) => (
          <Text
            key={c.label}
            style={{ width: c.width, textAlign: c.align || 'left', paddingHorizontal: 3 }}
          >
            {c.label}
          </Text>
        ))}
      </View>
      {rows.map((r, i) => (
        <View key={i} style={s.row} wrap={false}>
          {columns.map((c) => (
            <Text
              key={c.label}
              style={{ width: c.width, textAlign: c.align || 'left', paddingHorizontal: 3 }}
            >
              {String(c.value(r) ?? '')}
            </Text>
          ))}
        </View>
      ))}
    </View>
  );
}

const resultText = (t, m) =>
  m.result ? `${t(`career_result_${m.result}_short`)} ${scoreLabel(m)}` : '-';

function statusText(t, m) {
  if (m.lineupStatus === 'starter') return t('career_starter');
  if (m.lineupStatus === 'sub') return t('career_sub');
  return m.calledUp ? t('career_called_up') : t('career_attended');
}

function PlayerSection({ t, player, withMatches }) {
  const tt = player.totals || {};
  const compColumns = [
    {
      label: t('career_col_competition'),
      width: '30%',
      value: (g) => g.name || t('career_no_competition'),
    },
    {
      label: t('career_col_category'),
      width: '16%',
      value: (g) => g.category || g.workspaceName || '',
    },
    { label: t('career_col_season'), width: '12%', value: (g) => seasonsLabel(g.totals) },
    {
      label: t('career_played_short'),
      width: '7%',
      align: 'center',
      value: (g) => g.totals.matchesPlayed,
    },
    {
      label: t('career_minutes_short'),
      width: '8%',
      align: 'center',
      value: (g) => g.totals.minutes,
    },
    { label: t('career_goals_short'), width: '7%', align: 'center', value: (g) => g.totals.goals },
    {
      label: t('career_assists_short'),
      width: '7%',
      align: 'center',
      value: (g) => g.totals.assists,
    },
    { label: t('career_mvp'), width: '6%', align: 'center', value: (g) => g.totals.mvp },
    {
      label: t('career_cards_short'),
      width: '7%',
      align: 'center',
      value: (g) => `${g.totals.yellowCards}/${g.totals.redCards}`,
    },
  ];
  const matchColumns = [
    { label: t('career_col_date'), width: '14%', value: (m) => careerDate(m.startAt) },
    { label: t('career_col_opponent'), width: '30%', value: (m) => m.opponent },
    {
      label: t('career_col_result'),
      width: '14%',
      align: 'center',
      value: (m) => resultText(t, m),
    },
    {
      label: t('career_col_status'),
      width: '15%',
      align: 'center',
      value: (m) => statusText(t, m),
    },
    {
      label: t('career_minutes_short'),
      width: '9%',
      align: 'center',
      value: (m) => m.minutes || '-',
    },
    { label: t('career_goals_short'), width: '9%', align: 'center', value: (m) => m.goals || '-' },
    {
      label: t('career_assists_short'),
      width: '9%',
      align: 'center',
      value: (m) => m.assists || '-',
    },
  ];
  return (
    <View>
      <Text style={s.section}>{t('career_as_player')}</Text>
      <Tiles
        items={[
          [t('career_competitions'), tt.competitions],
          [t('career_matches_played'), tt.matchesPlayed],
          [t('career_call_ups'), tt.calledUp],
          [t('career_starts'), tt.starts],
          [t('career_minutes'), tt.minutes],
          [t('career_goals'), tt.goals],
          [t('career_assists'), tt.assists],
          [t('career_mvp'), tt.mvp],
          [t('career_yellow_cards'), tt.yellowCards],
          [t('career_red_cards'), tt.redCards],
        ]}
      />
      <Table columns={compColumns} rows={player.competitions} />
      {withMatches &&
        player.competitions
          .filter((g) => g.matches.length)
          .map((g) => (
            <View key={g.competitionId || 'none'}>
              <Text style={s.compTitle}>{g.name || t('career_no_competition')}</Text>
              <Table columns={matchColumns} rows={g.matches} />
            </View>
          ))}
    </View>
  );
}

function CoachSection({ t, coach }) {
  const tt = coach.totals || {};
  const columns = [
    {
      label: t('career_col_competition'),
      width: '32%',
      value: (g) => g.name || t('career_no_competition'),
    },
    {
      label: t('career_col_category'),
      width: '16%',
      value: (g) => g.category || g.workspaceName || '',
    },
    { label: t('career_col_season'), width: '12%', value: (g) => seasonsLabel(g.totals) },
    {
      label: t('career_matches_coached_short'),
      width: '7%',
      align: 'center',
      value: (g) => g.totals.matches,
    },
    {
      label: t('career_result_win_short'),
      width: '6%',
      align: 'center',
      value: (g) => g.totals.wins,
    },
    {
      label: t('career_result_draw_short'),
      width: '6%',
      align: 'center',
      value: (g) => g.totals.draws,
    },
    {
      label: t('career_result_loss_short'),
      width: '6%',
      align: 'center',
      value: (g) => g.totals.losses,
    },
    {
      label: t('career_goals_diff_short'),
      width: '8%',
      align: 'center',
      value: (g) => `${g.totals.goalsFor}:${g.totals.goalsAgainst}`,
    },
    { label: '%', width: '7%', align: 'center', value: (g) => `${g.totals.pointsPct}%` },
  ];
  return (
    <View>
      <Text style={s.section}>{t('career_as_coach')}</Text>
      <Tiles
        items={[
          [t('career_competitions'), tt.competitions],
          [t('career_matches_coached'), tt.matches],
          [t('career_wins'), tt.wins],
          [t('career_draws'), tt.draws],
          [t('career_losses'), tt.losses],
          [t('career_goals_for'), tt.goalsFor],
          [t('career_goals_against'), tt.goalsAgainst],
          [t('career_points_pct'), `${tt.pointsPct || 0}%`],
          [t('career_win_pct'), `${tt.winPct || 0}%`],
          [t('career_matches_with_result'), tt.matchesWithResult],
        ]}
      />
      <Table columns={columns} rows={coach.competitions} />
    </View>
  );
}

export function CareerPdfDocument({ t, career, person, showPlayer, showCoach }) {
  const { player, coach } = careerSections(career);
  const seasons = seasonsLabel(showPlayer ? player.totals : coach.totals);
  const workspaces = [...player.workspaces, ...coach.workspaces]
    .map((w) => w.name)
    .filter((name, i, all) => name && all.indexOf(name) === i);
  const generated = careerDate(career?.generatedAt);

  return (
    <Document title={`${t('career_title')} - ${person?.name || ''}`}>
      <Page size="A4" style={s.page}>
        <View style={s.header}>
          <Text style={s.kicker}>{t('career_title')}</Text>
          <Text style={s.name}>{person?.name || ''}</Text>
          <Text style={s.meta}>
            {[
              person?.shirtNumber ? `#${person.shirtNumber}` : null,
              workspaces.join(' · ') || null,
              seasons ? `${t('career_col_season')}: ${seasons}` : null,
            ]
              .filter(Boolean)
              .join('   |   ')}
          </Text>
        </View>

        {showPlayer && <PlayerSection t={t} player={player} withMatches />}
        {showCoach && <CoachSection t={t} coach={coach} />}

        <Text
          style={s.footer}
          fixed
          render={({ pageNumber, totalPages }) =>
            `${t('career_pdf_footer', { date: generated })}   ·   ${pageNumber}/${totalPages}`
          }
        />
      </Page>
    </Document>
  );
}
