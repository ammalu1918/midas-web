#!/bin/sh
# The midas working directory is a volume: the data stays, the code is linked in from the image.
set -eu
W=/data/midas
mkdir -p "$W/reports" "$W/predictions" "$W/backups"
for p in midas scripts pyproject.toml uv.lock; do
  ln -sfn "/opt/midas-src/$p" "$W/$p"
done
# The refresh reads its keys from midas/.env (`uv run --env-file .env`); write it from the environment.
umask 077
{
  for k in POLYGON_API_KEY SEC_USER_AGENT ANTHROPIC_API_KEY MIDAS_POLYGON_PER_MINUTE; do
    eval "v=\${$k:-}"
    v=$(printf '%s' "$v" | sed 's/\\/\\\\/g; s/"/\\"/g')
    [ -n "$v" ] && printf '%s="%s"\n' "$k" "$v"
  done
} > "$W/.env.new"
mv "$W/.env.new" "$W/.env"
exec "$@"
