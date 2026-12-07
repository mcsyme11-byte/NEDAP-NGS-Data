# NEDAP Ground Station (NGS) · station/upload/ngs_upload/publish.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Publishing: the data branch replaced by one new commit holding exactly the site copy (docs/RETENTION.md, step 5).

A commit with no parent is built from the site folder plus a copy of main's workflow file, then force-pushed to the
data branch. The main branch is never touched. The local folder is cleaned after each push, so old pictures leave the
station's copy of the repository too.
"""
import os
import shutil
import subprocess

WORKFLOW = os.path.join('.github', 'workflows', 'check.yml')


class PublishError(Exception):
    pass


def _git(args, cfg, env=None, timeout=300):
    e = dict(os.environ)
    e.update({'GIT_TERMINAL_PROMPT': '0', 'GIT_AUTHOR_NAME': cfg.git_name, 'GIT_AUTHOR_EMAIL': cfg.git_email,
              'GIT_COMMITTER_NAME': cfg.git_name, 'GIT_COMMITTER_EMAIL': cfg.git_email})
    if cfg.ssh_key:
        e['GIT_SSH_COMMAND'] = (f'ssh -i "{cfg.ssh_key}" -o IdentitiesOnly=yes -o BatchMode=yes '
                                f'-o StrictHostKeyChecking=accept-new -o ConnectTimeout=20')
    if env:
        e.update(env)
    try:
        r = subprocess.run(['git'] + args, cwd=cfg.gitdir, env=e, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise PublishError(f'git {args[0]} took longer than {timeout} s')
    if r.returncode != 0:
        raise PublishError(f'git {args[0]} failed: {(r.stderr or r.stdout).strip()[-400:]}')
    return r.stdout.strip()


def ensure_repo(cfg):
    if not os.path.isdir(os.path.join(cfg.gitdir, '.git')):
        os.makedirs(cfg.gitdir, exist_ok=True)
        _git(['init', '-q'], cfg)
    remotes = _git(['remote'], cfg).split()
    if 'origin' in remotes:
        _git(['remote', 'set-url', 'origin', cfg.remote], cfg)
    else:
        _git(['remote', 'add', 'origin', cfg.remote], cfg)


def stage_tree(cfg):
    """The tree to publish: the site copy and the workflow file, in the git folder's work tree."""
    for name in os.listdir(cfg.gitdir):
        if name == '.git':
            continue
        p = os.path.join(cfg.gitdir, name)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
    for name in os.listdir(cfg.site):
        s, d = os.path.join(cfg.site, name), os.path.join(cfg.gitdir, name)
        shutil.copytree(s, d) if os.path.isdir(s) else shutil.copy2(s, d)
    wf = os.path.join(cfg.repo_root, WORKFLOW)
    if not os.path.isfile(wf):
        raise PublishError(f'{wf} is missing: the data branch must carry the check workflow (docs/RETENTION.md)')
    os.makedirs(os.path.join(cfg.gitdir, os.path.dirname(WORKFLOW)), exist_ok=True)
    shutil.copy2(wf, os.path.join(cfg.gitdir, WORKFLOW))


def publish(cfg, message):
    """Builds the single commit and force-pushes it; returns the commit id."""
    if not cfg.remote:
        raise PublishError('no remote is set in the settings')
    ensure_repo(cfg)
    stage_tree(cfg)
    index_file = os.path.join(cfg.gitdir, '.git', 'ngs-index')
    if os.path.exists(index_file):
        os.remove(index_file)
    env = {'GIT_INDEX_FILE': index_file}
    _git(['add', '-A', '.'], cfg, env)
    tree = _git(['write-tree'], cfg, env)
    commit = _git(['commit-tree', tree, '-m', message], cfg, env)
    _git(['push', '--force', 'origin', f'{commit}:refs/heads/{cfg.branch}'], cfg, timeout=600)
    # keep the station's copy small: nothing older than this commit is kept
    _git(['update-ref', 'refs/heads/published', commit], cfg)
    _git(['reflog', 'expire', '--expire=now', '--all'], cfg)
    _git(['gc', '--prune=now', '-q'], cfg, timeout=600)
    return commit
