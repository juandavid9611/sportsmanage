import { Text, View, Image, StyleSheet } from '@react-pdf/renderer';

import { MARK, MARK_LOGO } from '../board/signature';

// ----------------------------------------------------------------------
// Shared by the week and session PDFs. Only imported from them, so @react-pdf/renderer stays out of the main bundle.
// Texts arrive translated: this tree is rendered outside the app's providers.

export const C = { text: '#1C252E', muted: '#637381', faint: '#919EAB', line: '#C4CDD5', soft: '#F4F6F8' };

const s = StyleSheet.create({
  header: { paddingBottom: 8, marginBottom: 10, borderBottomWidth: 0.75, borderBottomColor: C.line },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  logo: { width: 14, height: 14, marginRight: 5, objectFit: 'contain' },
  faint: { fontSize: 8, color: C.faint },
  title: { fontSize: 16, fontFamily: 'Helvetica-Bold', maxLines: 2, textOverflow: 'ellipsis' },
  sub: { fontSize: 9, color: C.muted, marginTop: 3 },
  status: { fontSize: 9, color: C.muted, textAlign: 'right' },
  mark: { position: 'absolute', left: 0, right: 0, flexDirection: 'row', justifyContent: 'center', alignItems: 'center' },
  markLogo: { width: 10, height: 10, marginRight: 3, opacity: 0.5 },
  markText: { fontSize: 7, color: C.faint },
  noteLabel: { fontSize: 8, color: C.muted },
  noteLine: { height: 18, borderBottomWidth: 0.75, borderBottomColor: C.line },
});

// `club`: { name, category, logo (PNG data url or null), color }. `author`: the name of who planned it.
export function PdfHeader({ club, title, author, subtitle, status }) {
  return (
    <View style={s.header}>
      <View style={[s.row, { marginBottom: 8 }]}>
        <View style={s.row}>
          {!!club.logo && <Image src={club.logo} style={s.logo} />}
          <Text style={s.faint}>{club.name}</Text>
        </View>
        <Text style={s.faint}>{author}</Text>
      </View>
      <View style={s.row}>
        <View style={{ flex: 1, paddingRight: 12 }}>
          <Text style={s.title}>{title}</Text>
          {!!subtitle && <Text style={s.sub}>{subtitle}</Text>}
        </View>
        <Text style={[s.status, { maxWidth: 190 }]}>{[club.category, status].filter(Boolean).join(' · ')}</Text>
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
