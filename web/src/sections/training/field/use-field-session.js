import { useRef, useState, useEffect } from 'react';

import { localDay } from 'src/utils/training-week';
import {
  planOf,
  phaseAt,
  isRunning,
  NEW_TIMER,
  secondsOf,
  skipPhase,
  pauseTimer,
  startTimer,
  timedMinutes,
} from 'src/utils/training-timer';

import { useBeeps, useScreenOn } from './use-field-signals';

// ----------------------------------------------------------------------

const TICK = 200;
const SOUND_KEY = 'training-field-sound';
const SIGNALS = {
  work: [[[880, 0.45]], 400],
  rest: [[[440, 0.25], [440, 0.25]], [200, 100, 200]],
  done: [[[660, 0.2], [660, 0.2], [990, 0.6]], [300, 100, 300, 100, 600]],
};

const read = (key) => {
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
};
const write = (key, value) => {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch (error) {
    // Without space or in private mode it still works, it is only not kept.
    console.warn(error);
  }
};

// The state of a training at the pitch. It is kept in the phone: a reload or a call does not lose the clock.
// The series chosen stay for the next time; the clocks are only of their day.
export function useFieldSession(session) {
  const { exercises } = session;
  const key = `training-field-${session.id}`;
  const today = localDay(Date.now());
  const [state, setState] = useState(() => {
    const kept = read(key);
    const sameDay = kept?.day === today;
    return {
      day: today,
      plans: kept?.plans || {},
      timers: (sameDay && kept.timers) || {},
      index: sameDay ? Math.min(kept.index || 0, exercises.length) : 0,
    };
  });
  const [sound, setSound] = useState(() => read(SOUND_KEY) !== false);
  const [now, setNow] = useState(Date.now());
  const { unlock, beep } = useBeeps(sound);
  useScreenOn();

  useEffect(() => write(key, state), [key, state]);

  const idOf = (index) => exercises[index].id || String(index);
  const rows = exercises.map((exercise, index) => {
    const plan = state.plans[idOf(index)] || planOf(exercise);
    const timer = state.timers[idOf(index)];
    const seconds = secondsOf(timer || NEW_TIMER, plan, now);
    return { exercise, plan, timer, seconds, phase: phaseAt(plan, seconds), running: isRunning(timer) };
  });
  const runningIndex = rows.findIndex((row) => row.running);
  const running = rows[runningIndex];

  useEffect(() => {
    if (runningIndex < 0) return undefined;
    setNow(Date.now());
    const interval = setInterval(() => setNow(Date.now()), TICK);
    return () => clearInterval(interval);
  }, [runningIndex]);

  const setTimer = (index, change) =>
    setState((prev) => ({
      ...prev,
      timers: { ...prev.timers, [idOf(index)]: change(prev.timers[idOf(index)] || NEW_TIMER) },
    }));

  // Signals: each change of phase, and the last three seconds.
  const heardRef = useRef(null);
  const phase = running?.phase;
  const second = phase ? Math.ceil(phase.left) : null;
  const moment = phase ? `${runningIndex}-${phase.kind}-${phase.set}` : null;
  useEffect(() => {
    const before = heardRef.current;
    heardRef.current = moment && { moment, index: runningIndex };
    if (!moment) return;
    if (before && before.index === runningIndex && before.moment !== moment) beep(...SIGNALS[phase.kind]);
    if (phase.kind === 'done') setTimer(runningIndex, (timer) => pauseTimer(timer, running.plan, Date.now()));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moment]);
  useEffect(() => {
    if (second >= 1 && second <= 3) beep([[660, 0.1]]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [second]);

  const pauseAll = (timers, time) =>
    Object.fromEntries(
      exercises.flatMap((_, index) => {
        const timer = timers[idOf(index)];
        if (!timer) return [];
        return [[idOf(index), isRunning(timer) ? pauseTimer(timer, rows[index].plan, time) : timer]];
      })
    );

  return {
    rows,
    now,
    sound,
    unlock,
    index: state.index,
    runningIndex,
    minutes: timedMinutes(rows, now),
    toggleSound: () => {
      write(SOUND_KEY, !sound);
      setSound(!sound);
    },
    goTo: (index) => setState((prev) => ({ ...prev, index })),
    // Only one clock at a time.
    start: (index) => {
      const time = Date.now();
      setNow(time);
      setState((prev) => {
        const timers = pauseAll(prev.timers, time);
        return { ...prev, timers: { ...timers, [idOf(index)]: startTimer(timers[idOf(index)] || NEW_TIMER, time) } };
      });
    },
    pause: () => setState((prev) => ({ ...prev, timers: pauseAll(prev.timers, Date.now()) })),
    skip: (index) => {
      setNow(Date.now());
      setTimer(index, (timer) => skipPhase(timer, rows[index].plan, Date.now()));
    },
    restart: (index) => setTimer(index, () => NEW_TIMER),
    setPlan: (index, plan) => setState((prev) => ({ ...prev, plans: { ...prev.plans, [idOf(index)]: plan } })),
  };
}
