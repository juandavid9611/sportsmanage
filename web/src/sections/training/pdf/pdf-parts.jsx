import { Text, View, Image, StyleSheet } from '@react-pdf/renderer';

import { MARK, MARK_LOGO } from '../board/signature';

// ----------------------------------------------------------------------
// Shared by the week and session PDFs. Only imported from them, so @react-pdf/renderer stays out of the main bundle.
// Texts arrive translated: this tree is rendered outside the app's providers.

export const C = { text: '#1C252E', muted: '#637381', line: '#C4CDD5', soft: '#F4F6F8' };

const s = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingBottom: 8, marginBottom: 10, borderBottomWidth: 3 },
  logo: { width: 40, height: 40, marginRight: 10, objectFit: 'contain' },
  title: { fontSize: 16, fontFamily: 'Helvetica-Bold', maxLines: 2, textOverflow: 'ellipsis' },
  sub: { fontSize: 9, color: C.muted, marginTop: 3 },
  club: { fontSize: 10, fontFamily: 'Helvetica-Bold', marginBottom: 3 },
  author: { fontSize: 9, textAlign: 'right' },
  status: { fontSize: 9, color: C.muted, marginTop: 3, textAlign: 'right' },
  mark: { position: 'absolute', left: 0, right: 0, flexDirection: 'row', justifyContent: 'center', alignItems: 'center' },
  markLogo: { width: 11, height: 11, marginRight: 3 },
  markText: { fontSize: 7, color: C.muted },
  noteLabel: { fontSize: 8, color: C.muted },
  noteLine: { height: 18, borderBottomWidth: 0.75, borderBottomColor: C.line },
});

// `club`: { name, category, logo (PNG data url or null), color }. `author`: the name of who planned it.
export function PdfHeader({ club, title, author, subtitle, status }) {
  return (
    <View style={[s.header, { borderBottomColor: club.color }]}>
      {!!club.logo && <Image src={club.logo} style={s.logo} />}
      <View style={{ flex: 1, paddingRight: 12 }}>
        <Text style={s.club}>{club.name}</Text>
        <Text style={s.title}>{title}</Text>
        {!!subtitle && <Text style={s.sub}>{subtitle}</Text>}
      </View>
      <View style={{ maxWidth: 190, alignItems: 'flex-end' }}>
        {!!author && <Text style={s.author}>{author}</Text>}
        <Text style={s.status}>{[club.category, status].filter(Boolean).join(' · ')}</Text>
      </View>
    </View>
  );
}

// On every page, in the margin at the foot.
export function PdfMark({ bottom }) {
  return (
    <View fixed style={[s.mark, { bottom }]}>
      <Image src={MARK_LOGO} style={s.markLogo} />
      <Text style={s.markText}>{MARK}</Text>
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
