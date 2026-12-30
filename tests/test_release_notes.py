'''The script that turns CHANGELOG.md into the notes of a GitHub release.'''
import re
import subprocess
import sys
from pathlib import Path

import mistune
import pytest

ROOT: Path = Path(__file__).resolve().parent.parent
SCRIPT: Path = ROOT / '.github/scripts/release_notes.py'

CHANGELOG: str = '''# Changelog

## Unreleased

- Not out yet

## 1.10.0

### Added

- A long item that wraps
  onto a second line
  - with a nested item

A paragraph
in two lines.

```yaml
## 1.0.0
key:
  value: 1
```

| a | b |
| - | - |
| 1 | 2 |

## 1.1.0

- Older
'''


def run(tag: str, changelog: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), tag, str(changelog)], capture_output=True, text=True,
    )


@pytest.fixture
def changelog(tmp_path: Path) -> Path:
    path: Path = tmp_path / 'CHANGELOG.md'
    path.write_text(CHANGELOG)
    return path


def test_notes_are_the_section_of_the_tag_without_wrapping(changelog: Path) -> None:
    result: subprocess.CompletedProcess[str] = run('v1.10.0', changelog)
    assert (result.returncode, result.stderr) == (0, '')
    assert result.stdout == '''### Added

- A long item that wraps onto a second line
  - with a nested item

A paragraph in two lines.

```yaml
## 1.0.0
key:
  value: 1
```

| a | b |
| - | - |
| 1 | 2 |
'''


def test_a_version_without_a_section_uses_unreleased_and_warns(changelog: Path) -> None:
    result: subprocess.CompletedProcess[str] = run('v1.11.0', changelog)
    assert (result.returncode, result.stdout) == (0, '- Not out yet\n')
    assert '::warning' in result.stderr


def test_no_notes_stops_the_release(changelog: Path) -> None:
    changelog.write_text('# Changelog\n\n## Unreleased\n\n## 1.0.0\n\n- First\n')
    result: subprocess.CompletedProcess[str] = run('v2.0.0', changelog)
    assert (result.returncode, result.stdout) == (1, '')
    assert '::error' in result.stderr


def test_unwrapping_does_not_change_how_the_real_changelog_renders() -> None:
    path: Path = ROOT / 'CHANGELOG.md'
    render: mistune.Markdown = mistune.create_markdown(plugins=['table'])
    parts: list[str] = re.split(r'^## (.+)$', path.read_text(), flags=re.MULTILINE)
    assert len(parts) > 3
    for name, section in zip(parts[1::2], parts[2::2], strict=True):
        if not section.strip():
            continue
        notes: str = run(name, path).stdout
        assert str(render(notes)).split() == str(render(section)).split()
