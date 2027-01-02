import { useRef, useEffect, useCallback } from 'react';

// ----------------------------------------------------------------------

// Beeps made by the browser itself: no file to download at the pitch. A phone only lets them sound after a touch.
export function useBeeps(enabled) {
  const contextRef = useRef(null);

  useEffect(() => () => contextRef.current?.close(), []);

  const unlock = useCallback(() => {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    if (!contextRef.current || contextRef.current.state === 'closed') contextRef.current = new Context();
    if (contextRef.current.state !== 'running') contextRef.current.resume().catch(() => {});
  }, []);

  const beep = useCallback(
    // `tones`: [frequency, seconds] one after the other.
    (tones, vibration) => {
      if (vibration) navigator.vibrate?.(vibration);
      const context = contextRef.current;
      if (!enabled || context?.state !== 'running') return;
      let at = context.currentTime;
      tones.forEach(([frequency, seconds]) => {
        const oscillator = context.createOscillator();
        const gain = context.createGain();
        oscillator.type = 'square';
        oscillator.frequency.value = frequency;
        gain.gain.setValueAtTime(0.35, at);
        gain.gain.exponentialRampToValueAtTime(0.001, at + seconds);
        oscillator.connect(gain).connect(context.destination);
        oscillator.start(at);
        oscillator.stop(at + seconds);
        at += seconds + 0.06;
      });
    },
    [enabled]
  );

  return { unlock, beep };
}

// Keeps the screen on. The browser lets go of it each time the page is hidden, so it is asked for again.
export function useScreenOn() {
  useEffect(() => {
    let lock = null;
    let left = false;
    const ask = async () => {
      if (document.visibilityState !== 'visible' || !navigator.wakeLock) return;
      try {
        const granted = await navigator.wakeLock.request('screen');
        if (left) granted.release();
        else lock = granted;
      } catch (error) {
        // Low battery, or not allowed: the session works the same.
        console.warn(error);
      }
    };
    ask();
    document.addEventListener('visibilitychange', ask);
    return () => {
      left = true;
      document.removeEventListener('visibilitychange', ask);
      lock?.release();
    };
  }, []);
}
