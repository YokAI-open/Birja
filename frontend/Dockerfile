# This complete, verified toolchain is also used for production static builds.
FROM cgr.dev/chainguard/wolfi-base@sha256:24f549a7fcace88e69b9557941168c74645688ecc4acf7fb6d734a6b74e9019d AS toolchain
RUN apk add --no-cache nodejs-24=24.22.3-r0 \
    icu79-data-full=79.1-r1 libicu79=79.1-r1 libstdc++=16.2.0-r2 \
    openssl-4.0-libcrypto=4.0.4-r0 openssl-4.0-libssl=4.0.4-r0 \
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
  arm64: '793a9f711e7fad7d13e2feacf2c561a18c86804d86e2cebc35a0d6f036733f8a',
  x64: '6b0aafd6ce9018203dc8121818f011f74a822dbc55c172f96061f67f9e0d2e0a',
};
const digest = releaseDigests[process.arch];
const destination = '/opt/pnpm';

if (process.platform !== 'linux' || !digest) {
  throw new Error('The pinned pnpm toolchain requires Linux x64 or arm64.');
}

const releaseUrl = `https://github.com/pnpm/pnpm/releases/download/v${version}/pnpm-linux-${process.arch}.tar.gz`;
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
