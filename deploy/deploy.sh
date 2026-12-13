#!/bin/bash
# Copy the project to the Lightsail instance and rebuild and restart it there.
# Run from the project folder:  deploy/deploy.sh
# The first time, run deploy/create_server_secrets.sh before this.
set -euo pipefail

PROFILE=pfai-deploy          # the coursework account, never the default profile
REGION=eu-west-2
INSTANCE=pfai-basket
KEY=~/.ssh/pfai-lightsail
FOLDER=pfai-basket           # on the server, in the ubuntu user's home folder

aws() { command aws --profile "$PROFILE" --region "$REGION" "$@"; }

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
read -r -p "Deploy to AWS account $ACCOUNT with profile $PROFILE? [y/N] " answer
[ "$answer" = "y" ] || { echo "Stopped."; exit 1; }

HOST=$(aws lightsail get-instance --instance-name "$INSTANCE" \
  --query instance.publicIpAddress --output text)
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new"

# .dockerignore already lists what must never leave this computer: git history, the
# report, course materials, local secrets. rsync never deletes an excluded file, so the
# server's own secrets.toml and deploy/.env survive --delete.
rsync -az --delete -e "$SSH" --exclude-from=.dockerignore ./ "ubuntu@$HOST:$FOLDER/"

$SSH "ubuntu@$HOST" "cd $FOLDER \
  && test -f .streamlit/secrets.toml && test -f deploy/.env \
  && docker compose -f deploy/compose.yml up -d --build --remove-orphans \
  && docker image prune -f >/dev/null"
echo "Deployed. The app is at https://$HOST.sslip.io"
