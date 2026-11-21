import { useMemo, useState, useCallback } from 'react';

import { isEqual } from 'src/utils/helper';

// ----------------------------------------------------------------------

// `defaultState` (opcional) es el estado al que vuelve `onResetState` y contra el que se calcula
// `canReset`; por defecto es `initialState`. Sirve para arrancar con valores que vienen de la URL sin
// que "limpiar filtros" vuelva a ellos.
export function useSetState(initialState, defaultState = initialState) {
  const [state, set] = useState(initialState);

  const canReset = !isEqual(state, defaultState);

  const setState = useCallback((updateState) => {
    set((prevValue) => ({ ...prevValue, ...updateState }));
  }, []);

  const setField = useCallback(
    (name, updateValue) => {
      setState({
        [name]: updateValue,
      });
    },
    [setState]
  );

  const onResetState = useCallback(() => {
    set(defaultState);
  }, [defaultState]);

  const memoizedValue = useMemo(
    () => ({
      state,
      setState,
      setField,
      onResetState,
      canReset,
    }),
    [canReset, onResetState, setField, setState, state]
  );

  return memoizedValue;
}
