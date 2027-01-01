import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { useRef, useState, useEffect, useCallback } from 'react';

import Box from '@mui/material/Box';

import { sessionMinutes } from 'src/utils/training-week';
import { fDate, fTime, fDateTime } from 'src/utils/format-time';
import { clubColor, drawnFrames, exportFileName } from 'src/utils/training-pdf';

import { useWorkspace } from 'src/workspace/workspace-provider';

import { toast } from 'src/components/snackbar';

import { useAuthContext } from 'src/auth/hooks';

import { download } from '../download';
import { TacticalBoard } from '../tactical-board';
import { blockRange } from '../season/season-options';
import { seasonPdfData } from '../season/season-pdf-data';
import { readDiagram, isNewerDiagram } from '../diagram-schema';

// ----------------------------------------------------------------------

const LOGO_SIZE = 240;
const LOGO_TIMEOUT_MS = 5000;

// The logo as PNG, the only format every PDF accepts. Without it (missing, or its server does not allow reading it)
// the PDF still comes out, with the name of the club.
async function loadLogo(url) {
  if (!url) return null;
  try {
    const response = await fetch(url, { cache: 'reload', signal: AbortSignal.timeout(LOGO_TIMEOUT_MS) });
    if (!response.ok) return null;
    const source = URL.createObjectURL(await response.blob());
    try {
      const image = new Image();
      image.src = source;
      await image.decode();
      const scale = LOGO_SIZE / Math.max(image.width, image.height, 1);
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round((image.width || LOGO_SIZE) * scale));
      canvas.height = Math.max(1, Math.round((image.height || LOGO_SIZE) * scale));
      canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL('image/png');
    } finally {
      URL.revokeObjectURL(source);
    }
  } catch (error) {
    console.warn('Club logo not available for the PDF', error);
    return null;
  }
}

// Draws every board off screen once and hands back their images.
function BoardPrinter({ boards, onDone }) {
  const refs = useRef([]);
  useEffect(() => {
    let active = true;
    Promise.all(refs.current.map((board) => board.getPngDataUrl())).then(
      (images) => active && onDone(null, images),
      (error) => active && onDone(error)
    );
    return () => {
      active = false;
    };
  }, [onDone]);

  return createPortal(
    <Box aria-hidden sx={{ top: 0, left: -9999, width: 680, position: 'fixed', pointerEvents: 'none' }}>
      {boards.map((board, index) => (
        <TacticalBoard
          key={index}
          readOnly
          value={board}
          ref={(api) => {
            if (api) refs.current[index] = api;
          }}
        />
      ))}
    </Box>,
    document.body
  );
}

// ----------------------------------------------------------------------

// `printer` must be rendered by whoever uses the hook.
export function useTrainingPdf() {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { selectedWorkspace } = useWorkspace();
  const [exporting, setExporting] = useState(false);
  const [job, setJob] = useState(null);

  const account = user?.accounts?.[user?.activeAccountId];

  const print = (boards) =>
    boards.length
      ? new Promise((resolve, reject) => {
          setJob({ boards, onDone: (error, images) => (error ? reject(error) : resolve(images)) });
        }).finally(() => setJob(null))
      : [];

  const getClub = async () => ({
    name: account?.name || '',
    category: selectedWorkspace?.name || '',
    color: clubColor(account?.branding),
    logo: await loadLogo(account?.branding?.logo_url),
  });

  const run = async (build) => {
    setExporting(true);
    try {
      await build();
    } catch (error) {
      console.error(error);
      toast.error(t('label_pdf_export_error'));
    } finally {
      setExporting(false);
    }
  };

  const exportSession = (session, author) =>
    run(async () => {
      const exercises = (session.exercises || []).map((exercise) => {
        const newer = isNewerDiagram(exercise.diagram);
        const { pitchMode, pitch, frames } = readDiagram(exercise.diagram);
        return { exercise, newer, boards: newer ? [] : drawnFrames(frames).map((frame) => ({ pitchMode, pitch, ...frame })) };
      });
      const [{ pdf }, { SessionPdfDocument }, club, images] = await Promise.all([
        import('@react-pdf/renderer'),
        import('./session-pdf-document'),
        getClub(),
        print(exercises.flatMap((item) => item.boards)),
      ]);
      let next = 0;
      const items = exercises.map(({ exercise, newer, boards }) => {
        next += boards.length;
        return { exercise, newer, images: images.slice(next - boards.length, next) };
      });
      const minutes = sessionMinutes(session);
      const blob = await pdf(
        <SessionPdfDocument
          t={t}
          club={club}
          items={items}
          author={author}
          title={session.title || t('training_week_default_session')}
          subtitle={[
            session.date && fDateTime(session.date),
            session.location,
            session.teamGroup,
            minutes > 0 && t('training_week_minutes', { count: minutes }),
          ]
            .filter(Boolean)
            .join(' · ')}
          status={session.status && session.status !== 'approved' ? t(`status_${session.status}`) : ''}
          objective={session.objective}
        />
      ).toBlob();
      download(blob, exportFileName(session.title, 'sesion'));
    });

  // One drawing, a picture per step. `diagram`: { pitchMode, pitch, frames }
  const exportSteps = (name, { pitchMode, pitch, frames }, author) =>
    run(async () => {
      const [{ pdf }, { StepsPdfDocument }, club, images] = await Promise.all([
        import('@react-pdf/renderer'),
        import('./session-pdf-document'),
        getClub(),
        print(drawnFrames(frames).map((frame) => ({ pitchMode, pitch, ...frame }))),
      ]);
      const blob = await pdf(<StepsPdfDocument t={t} club={club} title={name} author={author} images={images} />).toBlob();
      download(blob, exportFileName(name, 'jugada'));
    });

  const exportWeek = (week, authorName) =>
    run(async () => {
      const [{ pdf }, { WeekPdfDocument }, club] = await Promise.all([
        import('@react-pdf/renderer'),
        import('./week-pdf-document'),
        getClub(),
      ]);
      const noon = (day) => `${day}T12:00:00`;
      const plan = Object.fromEntries((week.plan || []).map((day) => [day.date, day]));
      const days = week.days.map((day) => {
        const { orientation, load } = plan[day.date] || {};
        return {
          date: day.date,
          title: fDate(noon(day.date), 'ddd D MMM'),
          matchLabel: day.matchLabel || '',
          isMatch: day.matchOffset === 0,
          matches: day.matches.map((match) => (match.allDay ? match.title : `${match.title} · ${fTime(match.start)}`)),
          focus: [
            orientation && t(`training_orientation_${orientation}`),
            load && `${t('training_week_load')}: ${t(`training_load_${load}`)}`,
          ]
            .filter(Boolean)
            .join(' · '),
          sessions: week.sessions
            .filter((session) => session.day === day.date)
            .map((session) => ({
              ...session,
              detail: [
                fTime(session.date),
                sessionMinutes(session) > 0 && t('training_week_minutes', { count: sessionMinutes(session) }),
                session.location,
              ]
                .filter(Boolean)
                .join(' · '),
            })),
        };
      });
      const fields = [
        ['training_week_objective', week.objective],
        ['training_week_match_plan', week.matchPlan],
        ['training_week_principles', week.principles],
        ['training_week_set_pieces', week.setPieces],
      ]
        .filter(([, value]) => value?.trim())
        .map(([label, value]) => ({ label: t(label), value: value.trim() }));
      const blob = await pdf(
        <WeekPdfDocument
          t={t}
          club={club}
          days={days}
          fields={fields}
          title={t('training_pdf_week_title', {
            from: fDate(noon(week.startDate), 'D MMM'),
            to: fDate(noon(week.endDate), 'D MMM YYYY'),
          })}
          author={authorName}
          subtitle={[
            week.type && t(`training_week_type_${week.type}`),
            t('training_week_summary', {
              count: week.sessions.length,
              minutes: week.sessions.reduce((total, session) => total + sessionMinutes(session), 0),
            }),
          ]
            .filter(Boolean)
            .join(' · ')}
          status={t(`training_week_status_${week.status}`)}
        />
      ).toBlob();
      download(blob, exportFileName(`${t('training_pdf_week_file')}_${week.startDate}`, 'semana'));
    });

  // `matches`: the ones of the calendar, as useGetSeasonMatches answers them.
  const exportSeason = (plan, matches, authorName) =>
    run(async () => {
      const [{ pdf }, { SeasonPdfDocument }, club] = await Promise.all([
        import('@react-pdf/renderer'),
        import('./season-pdf-document'),
        getClub(),
      ]);
      const blob = await pdf(
        <SeasonPdfDocument
          t={t}
          club={club}
          title={plan.name}
          author={authorName}
          subtitle={[blockRange(plan), plan.stage && t(`season_stage_${plan.stage}`)]
            .filter(Boolean)
            .join(' · ')}
          status={t(`training_week_status_${plan.status}`)}
          season={seasonPdfData(plan, matches, t)}
        />
      ).toBlob();
      download(blob, exportFileName(plan.name, 'temporada'));
    });

  const handleDone = useCallback((error, images) => job?.onDone(error, images), [job]);
  const printer = job && <BoardPrinter boards={job.boards} onDone={handleDone} />;

  return { exporting, exportWeek, exportSeason, exportSteps, exportSession, printer };
}
