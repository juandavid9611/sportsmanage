import { Text, View, Image, StyleSheet } from '@react-pdf/renderer';

// ----------------------------------------------------------------------
// Shared by the week and session PDFs. Only imported from them, so @react-pdf/renderer stays out of the main bundle.
// Texts arrive translated: this tree is rendered outside the app's providers.

export const C = { text: '#1C252E', muted: '#637381', line: '#C4CDD5', soft: '#F4F6F8' };

const s = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingBottom: 8, marginBottom: 10, borderBottomWidth: 3 },
  logo: { width: 40, height: 40, marginRight: 10, objectFit: 'contain' },
  title: { fontSize: 16, fontFamily: 'Helvetica-Bold', maxLines: 2, textOverflow: 'ellipsis' },
  sub: { fontSize: 9, color: C.muted, marginTop: 3 },
  club: { fontSize: 10, fontFamily: 'Helvetica-Bold', textAlign: 'right' },
  status: { fontSize: 9, color: C.muted, marginTop: 3, textAlign: 'right' },
  noteLabel: { fontSize: 8, color: C.muted },
  noteLine: { height: 18, borderBottomWidth: 0.75, borderBottomColor: C.line },
});

// `club`: { name, category, logo (PNG data url or null), color }
export function PdfHeader({ club, title, subtitle, status }) {
  return (
    <View style={[s.header, { borderBottomColor: club.color }]}>
      {!!club.logo && <Image src={club.logo} style={s.logo} />}
      <View style={{ flex: 1, paddingRight: 12 }}>
        <Text style={s.title}>{title}</Text>
        {!!subtitle && <Text style={s.sub}>{subtitle}</Text>}
      </View>
      <View style={{ maxWidth: 190 }}>
        <Text style={s.club}>{club.name}</Text>
        <Text style={s.status}>{[club.category, status].filter(Boolean).join(' · ')}</Text>
      </View>
    </View>
  );
}

export function PdfNotes({ label, lines, style }) {
  return (
    <View style={style} wrap={false}>
      <Text style={s.noteLabel}>{label}</Text>
      {Array.from({ length: lines }, (_, index) => (
        <View key={index} style={s.noteLine} />
      ))}
    </View>
  );
}
