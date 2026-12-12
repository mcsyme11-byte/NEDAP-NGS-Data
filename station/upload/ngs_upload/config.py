# NEDAP Ground Station (NGS) · station/upload/ngs_upload/config.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Settings, read from a TOML file kept on the station only (station/config.local.toml, never committed)."""
import os
import tomllib
from dataclasses import dataclass, field

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))


@dataclass
class Config:
    inbox: str                       # where the receiving chains drop finished products (see README, "The inbox")
    state: str                       # the upload's own working folder: the site copy, the registry, the git folder
    products: str = ''               # the sky camera's, sky brightness's and radar's files (README, "The products")
    remote: str = ''                 # the repository to publish to, e.g. git@github.com:<owner>/NEDAP-NGS-Data.git
    ssh_key: str = ''                # the deploy key's path on the station (the key itself is never in a file here)
    branch: str = 'data'
    repo_root: str = REPO_ROOT       # this clone of main: holds dev/check_data.py and the workflow file
    goes_max_px: int = 1808
    meteor_max_px: int = 2600
    sstv_max_px: int = 1024
    jpeg_quality: int = 85
    max_file_bytes: int = 5 * 1024 * 1024
    max_total_bytes: int = 290 * 1024 * 1024   # a margin under the 300 MB limit of dev/check_data.py
    goes_satellite: str = 'GOES-18'
    retry_max_minutes: int = 60
    git_name: str = 'NEDAP Ground Station (NGS)'
    git_email: str = 'mcsyme11@gmail.com'
    extra: dict = field(default_factory=dict)

    @property
    def site(self):
        return os.path.join(self.state, 'site')

    @property
    def registry(self):
        return os.path.join(self.state, 'registry.json')

    @property
    def catalog(self):
        return os.path.join(self.state, 'catalog.json')

    @property
    def outbox(self):
        return os.path.join(self.state, 'outbox.json')

    @property
    def gitdir(self):
        return os.path.join(self.state, 'publish')


def load(path):
    with open(path, 'rb') as f:
        raw = tomllib.load(f)
    known = {k: v for k, v in raw.items() if k in Config.__dataclass_fields__ and k != 'extra'}
    extra = {k: v for k, v in raw.items() if k not in Config.__dataclass_fields__}
    extra.pop('station', None)       # the station's position: the upload never needs it, so never holds it
    for need in ('inbox', 'state'):
        if need not in known:
            raise SystemExit(f'{path}: "{need}" is required')
    cfg = Config(**known, extra=extra)
    cfg.inbox = os.path.expanduser(cfg.inbox)
    cfg.state = os.path.expanduser(cfg.state)
    cfg.ssh_key = os.path.expanduser(cfg.ssh_key)
    cfg.products = os.path.expanduser(cfg.products)
    return cfg
