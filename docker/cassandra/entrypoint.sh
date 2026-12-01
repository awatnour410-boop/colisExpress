#!/bin/bash
# Active l'authentification et les autorisations de Cassandra (exigence E11),
# puis lance le point d'entrée officiel de l'image cassandra:5.0.
set -e
CONF=/etc/cassandra/cassandra.yaml
sed -i -E 's/^authenticator:.*/authenticator: PasswordAuthenticator/' "$CONF"
sed -i -E 's/^authorizer:.*/authorizer: CassandraAuthorizer/' "$CONF"
exec docker-entrypoint.sh "$@"
