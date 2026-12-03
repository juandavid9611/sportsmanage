// ¿La cuenta del club está activa? Igual que la API (`bank.get("is_active") is False`): solo un `false` explícito
// la desactiva. Una fila vieja sin el campo cuenta como activa. Sin React para probarla con `node --test`.
export function isAccountActive(account) {
  return !!account && account.is_active !== false;
}
