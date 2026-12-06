FROM cgr.dev/chainguard/wolfi-base@sha256:24f549a7fcace88e69b9557941168c74645688ecc4acf7fb6d734a6b74e9019d AS apk-tools

# Keep the PostgreSQL server, collation libraries and physical data layout
# while upgrading the two OpenSSL libraries through the signed repository.
# ldconfig's auxiliary cache contains filesystem identities from the builder.
FROM cgr.dev/chainguard/postgres@sha256:adbf3d8db097696ed6e997b108b51393786be999c04d543502f8959e1bafa8de AS postgres
RUN --mount=from=apk-tools,source=/,target=/tmp/wolfi \
    LD_LIBRARY_PATH=/tmp/wolfi/usr/lib /tmp/wolfi/usr/bin/apk add --no-cache \
        openssl-4.0-libcrypto=4.0.4-r0 openssl-4.0-libssl=4.0.4-r0 \
    && rm -f /var/cache/ldconfig/aux-cache

# Retain Redis 8.10.3's AOF/RDB compatibility during rollback. The mount
# supplies the package manager only during the build.
FROM cgr.dev/chainguard/redis@sha256:26bb2dd4412f902f3decd44fba5dfaef4360d97004d44f6cff7f28d6aba19c48 AS redis
USER 0
RUN --mount=from=apk-tools,source=/,target=/tmp/wolfi \
    LD_LIBRARY_PATH=/tmp/wolfi/usr/lib /tmp/wolfi/usr/bin/apk add --no-cache \
        openssl-4.0-libcrypto=4.0.4-r0 openssl-4.0-libssl=4.0.4-r0 \
    && rm -f /var/cache/ldconfig/aux-cache
USER 65532
