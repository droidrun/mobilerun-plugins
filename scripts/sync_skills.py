"""Synchronize canonical Mobilerun skills into installable provider bundles."""
import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = 'vendor/mobilerun-skills'
PROVIDERS = ('claude', 'cursor', 'openai', 'openclaw', 'test-plugin')
REFERENCE_FILES = tuple(f'skills/mobile-tasks/references/{name}.md' for name in
                        ('tasks', 'device-controls', 'features'))
SKILL_FILES = ('skills/onboarding/SKILL.md', 'skills/onboarding/LICENSE',
               'skills/mobile-tasks/SKILL.md', 'skills/mobile-tasks/LICENSE', *REFERENCE_FILES)
INIT = ('submodule', 'update', '--init', '--', CANONICAL)
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', re.IGNORECASE)


def _safe_path(root: Path, relative: str) -> Path:
    path = root
    if path.is_symlink():
        raise ValueError(f'Refusing symlink root: {path}')
    for part in Path(relative).parts:
        if path.exists() and not path.is_dir():
            raise ValueError(f'Expected directory: {path}')
        path = path / part
        if path.is_symlink():
            raise ValueError(f'Refusing symlink path: {path}')
    return path


def _regular_file(root: Path, relative: str) -> Path:
    path = _safe_path(root, relative)
    if not path.is_file():
        raise ValueError(f'Expected regular file inside package: {path}')
    return path


def _unexpected_entries(root: Path, files: set[Path]) -> list[Path]:
    """Report extra files or directories without entering an unexpected subtree."""
    if not root.exists():
        return []
    directories = {parent for file in files for parent in file.parents}
    pending = [root]
    extras = []
    while pending:
        for path in pending.pop().iterdir():
            if path.is_symlink():
                raise ValueError(f'Refusing symlink path: {path}')
            relative = path.relative_to(root)
            if relative in directories:
                pending.append(path)
            elif relative not in files:
                extras.append(path)
    return sorted(extras)


def synchronize(root: Path = ROOT, check: bool = False, providers=PROVIDERS) -> list[str]:
    """Compare or copy skills from the filesystem. Never invoke Git."""
    root = Path(root).absolute()
    canonical = _safe_path(root, CANONICAL)
    contents = {}
    for name in SKILL_FILES:
        source = _regular_file(canonical, name.removeprefix('skills/'))
        contents[name] = source.read_bytes()
        if not contents[name]:
            raise ValueError(f'Empty canonical skill asset: {source}')
    references = _safe_path(canonical, 'mobile-tasks/references')
    if extras := _unexpected_entries(references, {Path(Path(name).name) for name in REFERENCE_FILES}):
        raise ValueError(f'Unlisted canonical reference: {extras[0]}')

    pending = []
    updates = {}
    expected = {Path(name).relative_to('skills') for name in contents}
    for provider in providers:
        if isinstance(provider, Path):
            package = provider.absolute()
            # A caller can use a filesystem alias above the repo (e.g. macOS /var).
            # Keep the repository-relative suffix lexical so symlinks in it are rejected.
            if package.is_relative_to(root):
                package = _safe_path(root, package.relative_to(root).as_posix())
            else:
                for parent in package.parents:
                    if parent.resolve() == root.resolve():
                        package = _safe_path(root, package.relative_to(parent).as_posix())
                        break
        else:
            package = _safe_path(root, f'plugins/{provider}')
        for name, content in contents.items():
            target = _safe_path(package, name)
            if target.exists() and not target.is_file():
                raise ValueError(f'Expected regular destination file: {target}')
            if not target.is_file() or target.read_bytes() != content:
                updates[target] = content
        extras = _unexpected_entries(_safe_path(package, 'skills'), expected)
        if extras and not check:
            raise ValueError(f'Stale provider skill entry requires removal: {extras[0]}')
        pending.extend(extras)
    if not check:
        for path, content in updates.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    return [path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
            for path in (*updates, *pending)]


def check(root: Path = ROOT, providers=PROVIDERS) -> list[str]:
    """Return drift for provider names or explicit package paths, without Git or writes."""
    return synchronize(root, check=True, providers=providers)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(['git', '--no-optional-locks', *args], cwd=root,
                            capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f'Git {args[0]} failed in {root}: {result.stderr.strip()}')
    return result.stdout.strip()


def _gitlink(root: Path) -> str:
    record = _git(root, 'ls-files', '--stage', '--', CANONICAL)
    fields = record.split()
    if (len(fields) != 4 or fields[0] != '160000' or not OID.fullmatch(fields[1])
            or fields[2:] != ['0', CANONICAL]):
        raise ValueError(f'No resolved index gitlink for {CANONICAL}; use a checkout with the submodule registered.')
    return fields[1]


def _verify_checkout(checkout: Path, expected: str) -> None:
    actual_root = Path(_git(checkout, 'rev-parse', '--show-toplevel')).resolve()
    if actual_root != checkout.resolve():
        raise ValueError(f'Wrong Git root for {checkout}: {actual_root}')
    head = _git(checkout, 'rev-parse', '--verify', 'HEAD^{commit}')
    if head != expected:
        raise ValueError(f'{checkout}: HEAD {head} does not match expected gitlink/commit {expected}. '
                         'Review the checkout and index; refusing to reset it.')
    if _git(checkout, 'status', '--porcelain', '--untracked-files=all', '--ignore-submodules=none'):
        raise ValueError(f'{checkout}: dirty checkout; preserve or remove local changes before sync.')


def _verify_pinned_assets(checkout: Path, pin: str) -> None:
    paths = [name.removeprefix('skills/') for name in SKILL_FILES]
    entries = {}
    for line in _git(checkout, 'ls-tree', '--full-tree', pin, '--', *paths).splitlines():
        metadata, path = line.split('\t', 1)
        mode, kind, oid = metadata.split()
        if kind == 'blob' and mode in ('100644', '100755'):
            entries[path] = oid
    for path in paths:
        if path not in entries:
            raise ValueError(f'{checkout}: {path} is not a regular file in pinned commit {pin}.')
        _regular_file(checkout, path)
    # Hash raw bytes without applying Git's clean filters. These are the bytes parity reads.
    hashes = _git(checkout, 'hash-object', '--no-filters', '--', *paths).splitlines()
    for path, oid in zip(paths, hashes, strict=True):
        if oid != entries[path]:
            raise ValueError(f'{checkout}: {path} differs from pinned commit {pin}.')


def _prepare_checkout(root: Path, ref: str | None, *, check_only: bool) -> None:
    checkout = _safe_path(root, CANONICAL)
    pin = _gitlink(root)
    if not _safe_path(checkout, '.git').exists():
        if check_only:
            raise ValueError(f'Missing checkout at {checkout}; run git {" ".join(INIT)}.')
        if checkout.exists() and (not checkout.is_dir() or any(checkout.iterdir())):
            raise ValueError(f'{checkout}: existing path is not a submodule checkout.')
        _git(root, *INIT)
    _verify_checkout(_safe_path(root, CANONICAL), pin)
    if check_only:
        _verify_pinned_assets(checkout, pin)
    if ref is not None:
        if not OID.fullmatch(ref):
            ref = f'refs/heads/{ref}'
            _git(checkout, 'check-ref-format', ref)
        _git(checkout, 'fetch', '--no-tags', '--no-recurse-submodules', '--', 'origin', ref)
        commit = _git(checkout, 'rev-parse', '--verify', 'FETCH_HEAD^{commit}')
        if not OID.fullmatch(commit):
            raise ValueError(f'Invalid commit resolved from {ref}: {commit}')
        _git(checkout, 'checkout', '--detach', '--no-overwrite-ignore', '--no-recurse-submodules', commit)
        _verify_checkout(checkout, commit)
        print(f'Resolved {commit}; ' + (f'pending gitlink for {CANONICAL} (not staged).'
                                       if commit != pin else 'gitlink unchanged.'))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='fail if any provider copy is out of sync')
    mode.add_argument('--ref', metavar='SHA_OR_BRANCH', help='fetch an explicit full SHA or branch from origin')
    args = parser.parse_args(argv)
    try:
        _prepare_checkout(ROOT, args.ref, check_only=args.check)
        pending = check(ROOT) if args.check else synchronize(ROOT)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if pending:
        print(('Out of sync: ' if args.check else 'Updated: ') + ', '.join(pending),
              file=sys.stderr if args.check else sys.stdout)
        return int(args.check)
    print('Mobilerun skills are synchronized.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
