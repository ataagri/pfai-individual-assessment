#!/bin/bash
# Write the two secret files on the Lightsail instance, once, before the first deploy:
#   deploy/.env              database password and the site's address
#   .streamlit/secrets.toml  the Cognito login settings
# Values come from AWS or are generated here, travel over SSH, and are never printed.
# Refuses to overwrite: the database keeps its first password even if .env changes.
set -euo pipefail

PROFILE=pfai-deploy
REGION=eu-west-2
INSTANCE=pfai-basket
KEY=~/.ssh/pfai-lightsail
FOLDER=pfai-basket
USER_POOL_NAME=pfai-basket-users
CLIENT_NAME=pfai-basket-streamlit

aws() { command aws --profile "$PROFILE" --region "$REGION" "$@"; }

HOST=$(aws lightsail get-instance --instance-name "$INSTANCE" \
  --query instance.publicIpAddress --output text)
POOL_ID=$(aws cognito-idp list-user-pools --max-results 60 \
  --query "UserPools[?Name=='$USER_POOL_NAME'].Id | [0]" --output text)
CLIENT_ID=$(aws cognito-idp list-user-pool-clients --user-pool-id "$POOL_ID" \
  --query "UserPoolClients[?ClientName=='$CLIENT_NAME'].ClientId | [0]" --output text)
CLIENT_SECRET=$(aws cognito-idp describe-user-pool-client --user-pool-id "$POOL_ID" \
  --client-id "$CLIENT_ID" --query UserPoolClient.ClientSecret --output text)
# Hex only, so the password needs no escaping inside DATABASE_URL.
DB_PASSWORD=$(python3 -c "import secrets; print(secrets.token_hex(24))")
COOKIE_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
SITE="$HOST.sslip.io"

SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new ubuntu@$HOST"
$SSH "mkdir -p $FOLDER/deploy $FOLDER/.streamlit \
  && test ! -e $FOLDER/deploy/.env && test ! -e $FOLDER/.streamlit/secrets.toml" \
  || { echo "Stopped: the secret files already exist on the server."; exit 1; }

$SSH "umask 077 && cat > $FOLDER/deploy/.env" <<EOF
POSTGRES_PASSWORD=$DB_PASSWORD
SITE_ADDRESS=$SITE
EOF

$SSH "umask 077 && cat > $FOLDER/.streamlit/secrets.toml" <<EOF
[auth]
redirect_uri = "https://$SITE/oauth2callback"
cookie_secret = "$COOKIE_SECRET"
client_id = "$CLIENT_ID"
client_secret = "$CLIENT_SECRET"
server_metadata_url = "https://cognito-idp.$REGION.amazonaws.com/$POOL_ID/.well-known/openid-configuration"
EOF
echo "Secret files written on $HOST (readable by the ubuntu user only)."
