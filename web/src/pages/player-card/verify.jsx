import { Helmet } from 'react-helmet-async';
import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import { CONFIG } from 'src/config-global';
import { AuthCenteredLayout } from 'src/layouts/auth-centered';

import { PlayerCardVerifyView } from 'src/sections/player-card/view';

// ----------------------------------------------------------------------

export default function PlayerCardVerifyPage() {
  const { t } = useTranslation();
  const { accountId, userId, token } = useParams();
  const metadata = { title: `${t('player_card_verify_title')} | ${CONFIG.site.name}` };

  return (
    <>
      <Helmet>
        <title>{metadata.title}</title>
        <meta name="robots" content="noindex" />
      </Helmet>

      <AuthCenteredLayout>
        <PlayerCardVerifyView accountId={accountId} userId={userId} token={token} />
      </AuthCenteredLayout>
    </>
  );
}
