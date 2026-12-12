# This complete, verified toolchain is also used for production static builds.
FROM docker.io/library/alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf AS toolchain
# Install the signed Node package so the image scanner can identify it.
RUN apk add --no-cache nodejs=24.24.0-r0 \
    icu-data-full=78.1-r0 icu-libs=78.1-r0 libstdc++=15.2.0-r5 \
    libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 \
    busybox=1.37.0-r32 busybox-binsh=1.37.0-r32 ssl_client=1.37.0-r32 \
    && addgroup -g 1000 node \
    && adduser -D -u 1000 -G node -h /home/node node
# Keep the toolchain target standalone for deploy's sealed empty build context.
RUN <<'PNPM' node --input-type=module
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const version = '12.27.0';
// Digests of the native archives from the signed, immutable upstream release.
const releaseDigests = {
  arm64: '8182e2397e5bfc81b6db60713330774332f35e680f1dcf838a28a479f6302a29',
  x64: '6e4c6b73b212e31e934eca04574bf59d693f8bd3482c3b74307a46f6f1e53a79',
};
const digest = releaseDigests[process.arch];
const destination = '/opt/pnpm';

if (process.platform !== 'linux' || !digest) {
  throw new Error('The pinned pnpm toolchain requires Linux x64 or arm64.');
}

const releaseUrl = `https://github.com/pnpm/pnpm/releases/download/v${version}/pnpm-linux-${process.arch}-musl.tar.gz`;
const signal = AbortSignal.timeout(90_000);
const releaseResponse = await fetch(releaseUrl, { redirect: 'manual', signal });
const assetUrl = new URL(releaseResponse.headers.get('location') ?? releaseUrl, releaseUrl);
if (assetUrl.origin !== 'https://release-assets.githubusercontent.com' && assetUrl.href !== releaseUrl) {
  throw new Error('Unexpected pnpm release asset origin.');
}
const asset = assetUrl.href === releaseUrl
  ? releaseResponse
  : await fetch(assetUrl, { redirect: 'error', signal });
if (!asset.ok) throw new Error(`pnpm download failed (${asset.status}).`);

const chunks = [];
const hash = createHash('sha256');
let size = 0;
for await (const chunk of asset.body) {
  size += chunk.length;
  if (size > 32 * 1024 * 1024) throw new Error('pnpm release archive is too large.');
  hash.update(chunk);
  chunks.push(chunk);
}
if (hash.digest('hex') !== digest) throw new Error('pnpm release archive integrity mismatch.');

const scratch = mkdtempSync(join(tmpdir(), 'birja-pnpm-'));
try {
  const archive = join(scratch, 'pnpm.tar.gz');
  writeFileSync(archive, Buffer.concat(chunks, size), { mode: 0o600 });
  mkdirSync(destination, { recursive: true });
  execFileSync('tar', ['-xzf', archive, '-C', destination], { stdio: 'inherit' });
  const installed = execFileSync(join(destination, 'pnpm'), ['--version'], { encoding: 'utf8' });
  if (installed.trim() !== version) throw new Error('Unexpected installed pnpm version.');
} finally {
  rmSync(scratch, { recursive: true, force: true });
}
PNPM
ENV PATH="/opt/pnpm:$PATH"

FROM toolchain AS dev

WORKDIR /app
RUN chown node:node /app
USER node

COPY --chown=node:node package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts

COPY --chown=node:node . .

EXPOSE 5173
CMD ["pnpm", "run", "dev", "--host", "0.0.0.0", "--port", "5173", "--strictPort"]
