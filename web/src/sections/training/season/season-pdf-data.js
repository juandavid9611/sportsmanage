import { fDate } from 'src/utils/format-time';
import { countDays } from 'src/utils/training-week';
import { weeksOf, CONTENTS, monthsOf } from 'src/utils/training-season';

import { trainingDayText } from './season-summary';
import { noon, MOMENTS, blockRange, mesocycleName } from './season-options';

// ----------------------------------------------------------------------

// The texts and positions of the season PDF, ready to be drawn.
export function seasonPdfData(plan, matches, t) {
  const { startDate, endDate } = plan;
  const total = countDays(startDate, endDate);
  const leftOf = (day) => ((countDays(startDate, day) - 1) / total) * 100;
  const place = (block) => ({
    left: leftOf(block.startDate),
    width: (countDays(block.startDate, block.endDate) / total) * 100,
  });
  const inside = (day) => day >= startDate && day <= endDate;

  const fields = [
    [t('season_system'), [plan.system, plan.alternateSystem].filter(Boolean).join(' / ')],
    ...MOMENTS.map((moment) => [t(`season_moment_${moment}`), plan.principles[moment]]),
    [t('season_training_days'), plan.trainingDays.map(trainingDayText).join('\n')],
    [t('season_diagnosis'), plan.diagnosis],
  ]
    .filter(([, value]) => value?.trim())
    .map(([label, value]) => ({ label, value: value.trim() }));

  return {
    fields,
    months: monthsOf(startDate, endDate).map((month) => ({
      ...place(month),
      name: fDate(noon(month.startDate), 'MMM'),
    })),
    periods: plan.periods.map((period) => ({
      ...place(period),
      id: period.id,
      type: period.type,
      name: t(`season_period_${period.type}`),
    })),
    mesocycles: plan.mesocycles.map((block) => ({
      ...place(block),
      id: block.id,
      type: block.type,
      name: mesocycleName(block, t),
      detail: `${t(`season_mesocycle_${block.type}`)} · ${blockRange(block)}`,
      status: t(`season_status_${block.status}`),
      objective: block.objective,
      principles: block.principles,
      content: CONTENTS.filter((name) => block.content[name] > 0)
        .map((name) => `${t(`season_content_${name}`)} ${block.content[name]} %`)
        .join(' · '),
    })),
    // Beginners have no loads.
    loads:
      plan.stage === 'initiation'
        ? []
        : plan.mesocycles.flatMap((block) =>
            weeksOf(block.startDate, block.endDate)
              .map((week, index) => ({ ...place(week), load: block.loads[index] }))
              .filter((week) => week.load)
          ),
    matches: matches.filter((match) => inside(match.date)).map((match) => leftOf(match.date)),
    evaluations: plan.evaluationDates.filter(inside).map(leftOf),
    objectives: plan.objectives.filter((item) => item.text.trim()),
  };
}
