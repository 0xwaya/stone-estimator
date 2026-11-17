"""Guards: no customer branding or internal references in the codebase."""

import re

import yaml

from tests.conftest import DATA_DIR, REPO_ROOT

FORBIDDEN = re.compile(r"urban\s*stone|urbanstone|\bUSC\b|amazon granite|ceo-agent-system", re.I)


def test_no_tenant_branding_in_source_tests_or_data() -> None:
    hits = []
    for folder in ("src", "data", "migrations", "tests"):
        for path in (REPO_ROOT / folder).rglob("*"):
            if path.suffix not in {".py", ".yaml", ".yml", ".json", ".ini", ".mako"}:
                continue
            if path.name == "test_brand_free_core.py":
                continue
            if FORBIDDEN.search(path.read_text(encoding="utf-8")):
                hits.append(str(path.relative_to(REPO_ROOT)))
    assert hits == []


def test_branding_kit_placeholder_is_unfilled_and_separate() -> None:
    kit = yaml.safe_load((DATA_DIR / "branding" / "kit-placeholder.yaml").read_text())
    assert kit["kit_status"] == "not_located"
    assert set(kit) >= {"logo", "colors", "typography", "chevron_mark"}
    assert kit["chevron_mark"]["placement"] is None
    # real tenants keep branding outside the repo
    assert not (DATA_DIR / "tenants" / "t001" / "branding.yaml").exists()
