#!/usr/bin/env bash
# The supported host entrypoint is /usr/local/sbin/birja-deploy. Install only
# after the separately approved host rollout and the exact source has passed
# test-rollback-db-security.sh (default AND supplied archive), all five offline
# regressions and review. --tested-source records that explicit attestation.
# The legacy checkout launcher is deliberately outside the sparse source set.
set -Eeuo pipefail
umask 077
exec python3 - "${BASH_SOURCE[0]}" "$@" <<'PY'
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True


def require(ok):
    if not ok:
        raise ValueError('guard')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def call(argv):
    r = subprocess.run(argv, capture_output=True, timeout=120, check=False)
    require(r.returncode == 0)
    return r.stdout.decode().strip()


def private(path, directory=False):
    require(path.is_absolute() and path == path.resolve())
    for p in [path, *path.parents]: require(not p.is_symlink())
    s = path.stat()
    require(s.st_uid == 0 and not s.st_mode & 0o022)
    require(stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))


def verify(release):
    private(release, True)
    require(re.fullmatch('[0-9a-f]{64}', release.name))
    manifest = release / 'MANIFEST.json'
    private(manifest)
    require(digest(manifest) == release.name)
    values = json.loads(manifest.read_text())
    require(set(values) == {'files','tested_source','profile'})
    require(values['profile'] == 'retained-deploy-v1')
    require(re.fullmatch('[0-9a-f]{40}', values['tested_source']))
    required = {'deploy/deploy.sh','deploy/deploy-entrypoint.sh','deploy/db-security.compose.yml',
                'deploy/db/pg_hba.conf','docker-compose.prod.yml',
                'deploy/check-nginx-config.sh','deploy/install-nginx.sh',
                'backend/Dockerfile','backend/uv.lock','backend/pyproject.toml',
                'frontend/Dockerfile','deploy/datastore-bindings.py'}
    require(required <= values['files'].keys())
    for name, sha in values['files'].items():
        require(not name.startswith('/') and '..' not in Path(name).parts)
        path = release/name
        private(path)
        require(digest(path) == sha)
    require({str(p.relative_to(release)) for p in release.rglob('*') if p.is_file()} == set(values['files']) | {'MANIFEST.json'})
    return values


def install(source, args):
    require(len(args) == 5 and args[:3] == ['--install','--approved-operation','install-retained-deploy'] and args[3] == '--tested-source')
    tested = args[4]
    require(re.fullmatch('[0-9a-f]{40}', tested))
    require(source == Path('/srv/birja/deploy/deploy-entrypoint.sh'))
    require(call(['git','-C','/srv/birja','rev-parse','HEAD']) == tested)
    require(not call(['git','-C','/srv/birja','status','--porcelain']))
    inherited = os.environ.get('BIRJA_BACKUP_LOCK_FD')
    if inherited is not None:
        helper = Path('/var/lib/birja/recovery/current').resolve()/'deploy/backup-snapshot.py'
        private(helper)
        spec = importlib.util.spec_from_file_location('backup_lock', helper)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        held = module.acquire_operation_lock(Path('/var/lock/birja-deploy.lock'), inherited)
    else:
        fd = os.open('/var/lock/birja-deploy.lock', os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW, 0o600)
        lock = os.fstat(fd)
        require(stat.S_ISREG(lock.st_mode) and lock.st_uid == 0 and not lock.st_mode & 0o022)
        fcntl.flock(fd, fcntl.LOCK_EX|fcntl.LOCK_NB)
    release = stage_ops(source.parent.parent, tested)
    activate_ops(release, install_launcher=True)
    print('retained_deploy_installed=true tested_source_attested=true')


def stage_ops(source, tested, *, bond=False, runtime_update=False, metal=False):
    base = Path('/var/lib/birja/ops')
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(base, True)
    releases = base/'releases'
    releases.mkdir(mode=0o700, exist_ok=True)
    private(releases, True)
    names = ['deploy/deploy.sh','deploy/deploy-entrypoint.sh','deploy/db-security.compose.yml',
             'docker-compose.prod.yml','deploy/db/pg_hba.conf',
             'deploy/check-nginx-config.sh','deploy/install-nginx.sh',
             'deploy/cloudflare-ips.sh','deploy/smoke-prod.sh',
             'deploy/configure-db.sh','deploy/provision-db-tls.sh',
             'deploy/backup-snapshot.py','deploy/db/bootstrap-roles.sql',
             'frontend/Dockerfile','deploy/datastore-bindings.py',
             'deploy/datastores/Dockerfile','deploy/datastores/build.sh']
    if bond or runtime_update or metal:
        names.append('deploy/bond-release-stage.py')
    if metal:
        names.append('deploy/metal-release-stage.py')
    if runtime_update or (bond and (source/'deploy/bond-runtime-update.py').is_file()):
        names.append('deploy/bond-runtime-update.py')
    names += call(['git','-C',str(source),'ls-files','deploy/nginx']).splitlines()
    names += call(['git','-C',str(source),'ls-files','backend']).splitlines()
    with tempfile.TemporaryDirectory(prefix='stage-', dir=base) as tmp:
        stage = Path(tmp)
        for name in names:
            original = source/name
            private(original)
            dest = stage/name
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(original, dest)
            dest.chmod(0o500 if name.endswith('.sh') else 0o400)
        # PostgreSQL70 reads this public policy through a directory bind mount.
        # Keep it root-owned and immutable, while allowing the service to read.
        (stage/'deploy/db').chmod(0o555)
        (stage/'deploy/db/pg_hba.conf').chmod(0o444)
        manifest = {'profile':'retained-deploy-v1','tested_source':tested,'files':{n:digest(stage/n) for n in sorted(names)}}
        (stage/'MANIFEST.json').write_text(json.dumps(manifest, sort_keys=True, separators=(',',':')))
        (stage/'MANIFEST.json').chmod(0o400)
        sha = digest(stage/'MANIFEST.json')
        release = releases/sha
        if not release.exists(): shutil.copytree(stage, release)
        verify(release)
    return release


def activate_ops(release, *, install_launcher=False):
    verify(release)
    base = release.parent.parent
    if install_launcher:
        configure_launcher()
    with tempfile.TemporaryDirectory(prefix='.activate-', dir=base) as directory:
        switch = Path(directory)/'current'
        switch.symlink_to(release)
        os.replace(switch, base/'current')
    fd = os.open(base, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def configure_launcher():
    # Own only source selection, leaving the supported legacy launcher present
    # across checkout of a tag that contains an obsolete privileged deploy.sh.
    call(['git','-C','/srv/birja','sparse-checkout','set','--no-cone','/*','!/deploy/'])
    deploy = Path('/srv/birja/deploy')
    deploy.mkdir(mode=0o755, exist_ok=True)
    exclude = Path('/srv/birja/.git/info/exclude')
    require(exclude.parent.is_dir() and not exclude.is_symlink())
    with exclude.open('a') as out: out.write('\n/deploy/\n')
    legacy = deploy/'deploy.sh'
    require(not legacy.is_symlink())
    legacy.write_text('#!/bin/bash\nexec /usr/local/sbin/birja-deploy "$@"\n')
    legacy.chmod(0o500)
    launcher = Path('/usr/local/sbin/birja-deploy')
    require(not launcher.is_symlink())
    temp = launcher.with_name('birja-deploy.tmp')
    require(not temp.exists() and not temp.is_symlink())
    temp.write_text('#!/bin/bash\nexec /var/lib/birja/ops/current/deploy/deploy-entrypoint.sh "$@"\n')
    temp.chmod(0o500)
    os.replace(temp, launcher)


def selected_stage(source):
    private(source)
    spec = importlib.util.spec_from_file_location('selected_release_stage', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    require(os.geteuid() == 0)
    source = Path(sys.argv[1]).resolve()
    args = sys.argv[2:]
    if args and args[0] == '--install':
        install(source, args)
        return
    if args and args[0] == '--metal-cutover':
        require(len(args) == 5 and args[1:4] ==
                ['--approved-operation', 'metal-0033-cutover', '--tested-source'])
        require(os.environ.get('BIRJA_BACKUP_LOCK_FD') is None)
        selected_stage(source.parent/'metal-release-stage.py').cutover(args[4], stage_ops, activate_ops)
        return
    if args and args[0] == '--stock-cutover':
        require(len(args) == 5 and args[1:4] ==
                ['--approved-operation', 'stock-0034-cutover', '--tested-source'])
        require(os.environ.get('BIRJA_BACKUP_LOCK_FD') is None)
        stage = selected_stage(source.parent/'metal-release-stage.py')
        stage.cutover(args[4], stage_ops, activate_ops, stock=True)
        return
    if args and args[0] == '--bond-cutover':
        require(len(args) == 5 and args[1:4] ==
                ['--approved-operation', 'bond-0031-cutover', '--tested-source'])
        require(os.environ.get('BIRJA_BACKUP_LOCK_FD') is None)
        selected_stage(source.parent/'bond-release-stage.py').cutover(args[4], stage_ops, activate_ops)
        return
    if args and args[0] == '--bond-runtime-update':
        require(len(args) == 5 and args[1:4] ==
                ['--approved-operation', 'bond-0031-runtime-update', '--tested-source'])
        require(os.environ.get('BIRJA_BACKUP_LOCK_FD') is None)
        stage = selected_stage(source.parent/'bond-release-stage.py')
        runner = stage.load_module('bond_runtime_update', source.parent/'bond-runtime-update.py')
        print(json.dumps(runner.update(args[4], stage, stage_ops, activate_ops), sort_keys=True))
        return
    require(args in [[], ['--rollback'], ['--start-selected-datastores'], ['--dividend-status'],
                     ['--bond-status'], ['--metal-status'], ['--help'], ['-h']])
    release = source.parent.parent
    require(release.parent == Path('/var/lib/birja/ops/releases'))
    manifest = verify(release)
    require(Path('/var/lib/birja/ops/current').resolve() == release)
    has_bonds = 'deploy/bond-release-stage.py' in manifest['files']
    has_metals = 'deploy/metal-release-stage.py' in manifest['files']
    if args == ['--metal-status'] or (has_metals and args in [['--bond-status'], ['--dividend-status']]):
        require(has_metals and has_bonds)
        selected_stage(release/'deploy/metal-release-stage.py').status(args[0])
        return
    if args == ['--bond-status'] or (has_bonds and args == ['--dividend-status']):
        require(has_bonds)
        selected_stage(release/'deploy/bond-release-stage.py').status(dividend=args == ['--dividend-status'])
        return
    require(os.environ.get('DEPLOY_REF','main') in {'main','v0.3.1',verify(release)['tested_source']})
    # No caller-controlled bundle/Compose/service routing. Only the supported
    # ref is retained from the environment; deploy.sh applies its allowlist.
    env = {'PATH':'/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root','LANG':'C.UTF-8',
           'BIRJA_RETAINED_DIR':str(release),'BIRJA_OPS_DIR':str(release),'BIRJA_APP_DIR':'/srv/birja',
           'BIRJA_MIGRATOR_CONTEXT':str(release/'backend')}
    if 'DEPLOY_REF' in os.environ: env['DEPLOY_REF'] = os.environ['DEPLOY_REF']
    if args not in [['--help'], ['-h']]:
        recovery = Path('/var/lib/birja/recovery/current').resolve()
        require(recovery.parent == Path('/var/lib/birja/recovery/releases'))
        require(re.fullmatch('[0-9a-f]{64}', recovery.name))
        helper = recovery/'deploy/backup-snapshot.py'
        private(helper)
        spec = importlib.util.spec_from_file_location('backup_lock', helper)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        held = module.acquire_operation_lock(Path('/var/lock/birja-deploy.lock'))
        os.dup2(held.fileno(), 9, inheritable=True)
        env['BIRJA_RETAINED_LOCK'] = '1'
        env['BIRJA_BACKUP_LOCK_FD'] = '9'
    os.execve('/bin/bash', ['bash', str(release/'deploy/deploy.sh'), *args], env)


try:
    main()
except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
    print('retained_deploy_failed=true diagnostics=redacted', file=sys.stderr)
    sys.exit(1)
PY
