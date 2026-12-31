import { Navigate } from 'react-router-dom';

import { paths } from 'src/routes/paths';

import { partnerLoginHref } from 'src/utils/partners';

// ----------------------------------------------------------------------

// /aliados/login: el inicio de sesión de siempre (con recuperación de contraseña), presentado como portal de aliados
// y de vuelta a /aliados al entrar.
export default function Page() {
  return <Navigate to={partnerLoginHref(paths.auth.amplify.signIn)} replace />;
}
