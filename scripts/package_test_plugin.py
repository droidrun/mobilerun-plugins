"""Export Test Plugin's runtime package with the local stdio bridge and no credentials."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.packaging.branding import brand_test_manifest
from scripts.packaging.skill_assets import include_test_skill_file
from scripts.sync_skills import regular_file, safe_path, skill_contents, skill_drift, skill_files

DISTRIBUTION_FILES = (
    'plugin.json', 'mcp.json', 'README.md', 'LICENSE',
    'scripts/local-mcp.mjs', 'scripts/setup-local-auth.mjs',
)


def package_plugin(package: Path, destination: Path) -> int:
    package = Path(package).absolute()
    destination = Path(destination).absolute()
    skills = skill_contents(ROOT, skill_files(ROOT))
    updates, extras = skill_drift(package, skills)
    if updates or extras:
        raise ValueError('Shared skills are out of sync; run python3 scripts/sync_skills.py: '
                         + ', '.join(str(path.relative_to(package)) for path in (*updates, *extras)))
    contents = {}
    # Validate and read every allowlisted file before touching an existing ZIP.
    for name in DISTRIBUTION_FILES:
        data = regular_file(package, name).read_bytes()
        if not data:
            raise ValueError(f'Empty distribution file: {name}')
        contents[name] = data
    contents.update((name, data) for name, data in skills.items() if include_test_skill_file(name))
    manifest = json.loads(contents['plugin.json'])
    logo = brand_test_manifest(manifest)
    manifest['description'] = 'Local MCP via stdio bridge (test)'
    manifest['extensions']['com.openai']['interface']['shortDescription'] = manifest['description']
    config = json.loads(contents['mcp.json'])
    server, = config['mcpServers'].values()
    config['mcpServers'] = {manifest['name']: server}
    contents['plugin.json'] = (json.dumps(manifest, indent=2) + '\n').encode()
    contents['mcp.json'] = (json.dumps(config, indent=2) + '\n').encode()
    contents[logo] = regular_file(ROOT / 'plugins/openai', logo).read_bytes()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.test-plugin-', suffix='.zip', delete=False) as file:
        temporary = Path(file.name)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in contents.items():
                entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, data)
        with zipfile.ZipFile(temporary) as archive:
            if archive.testzip() is not None:
                raise ValueError('ZIP integrity check failed')
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return len(contents)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, default=ROOT / 'plugins/test-plugin')
    parser.add_argument('--output', type=Path, default=ROOT / 'zip/test-plugin.zip')
    args = parser.parse_args(argv)
    try:
        if '..' in args.package.parts:
            raise ValueError(f'Unsafe package path: {args.package}')
        package = args.package.absolute()
        if not package.is_relative_to(ROOT):
            # Resolve only the prefix above the repo (e.g. macOS /var), never
            # the repo-relative suffix. Check that suffix for symlinks below.
            for parent in reversed(package.parents):
                if parent.resolve() == ROOT:
                    if parent.is_symlink():
                        raise ValueError(f'Refusing symlink to repository root: {parent}')
                    package = ROOT / package.relative_to(parent)
                    break
            else:
                raise ValueError(f'Package path is outside repository: {args.package}')
        package = safe_path(ROOT, package.relative_to(ROOT))
        count = package_plugin(package, args.output)
    except (OSError, ValueError) as error:
        print(f'Cannot build Test Plugin: {error}', file=sys.stderr)
        return 1
    print(f'Built {args.output.name}: {count} runtime files, {args.output.stat().st_size:,} bytes')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
