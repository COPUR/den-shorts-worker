"""Unit + BDD contract guard: DEN-165 visibility-based free CI runner selection."""
import json
import re
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
FEATURE_PATH = REPO_ROOT / "tests" / "features" / "ci_runner_by_repository_visibility.feature"

PUBLIC_RUNNER = "ubuntu-latest"
PRIVATE_RUNNER = ["self-hosted", "linux", "copur-free"]


def _extract_runs_on_entries(workflow_text: str) -> list[tuple[int, str]]:
    """Extract every non-comment runs-on entry from a GitHub Actions workflow."""
    entries: list[tuple[int, str]] = []
    lines = workflow_text.splitlines()
    idx = 0
    while idx < len(lines):
        raw_line = lines[idx]
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        match = re.match(r"^(\s*)runs-on\s*:\s*(.*)$", raw_line)
        if match:
            indent = len(match.group(1))
            value = match.group(2).strip()
            if not value:
                items: list[str] = []
                idx += 1
                while idx < len(lines):
                    child = lines[idx]
                    child_stripped = child.strip()
                    if not child_stripped or child_stripped.startswith("#"):
                        idx += 1
                        continue
                    child_indent = len(child) - len(child.lstrip(" "))
                    if child_indent <= indent or not child_stripped.startswith("- "):
                        break
                    items.append(child_stripped[2:].strip().strip("'\""))
                    idx += 1
                entries.append((idx, json.dumps(items)))
                continue
            entries.append((idx + 1, value))
        idx += 1
    return entries


def _parse_yaml_scalar_or_list(raw_value: str) -> Any:
    text = raw_value.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return [part.strip().strip("'\"") for part in inner.split(",")]
    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith("'") and text.endswith("'")
    ):
        return text[1:-1]
    return text


def _eval_gha_atom(atom: str, ctx: dict[str, Any]) -> Any:
    token = atom.strip()
    if token == "github.event.repository.private":
        return ctx.get("repository_private")
    if token == "true":
        return True
    if token == "false":
        return False
    if token == "null":
        return None
    if token.startswith("vars."):
        return (ctx.get("vars") or {}).get(token[len("vars."):])
    if len(token) >= 2 and token.startswith("'") and token.endswith("'"):
        return token[1:-1].replace("''", "'")
    if token.startswith("fromJSON(") and token.endswith(")"):
        inner = token[len("fromJSON("):-1].strip()
        if len(inner) >= 2 and inner.startswith("'") and inner.endswith("'"):
            return json.loads(inner[1:-1].replace("''", "'"))
    raise AssertionError(f"Unsupported GitHub Actions expression atom: {token!r}")


def _is_gha_truthy(value: Any) -> bool:
    return value not in (None, False, 0, "")


def evaluate_runs_on(raw_value: str, ctx: dict[str, Any]) -> Any:
    """Evaluate a GitHub Actions runs-on YAML value under the given visibility context."""
    parsed = _parse_yaml_scalar_or_list(raw_value)
    if not isinstance(parsed, str):
        return parsed
    stripped = parsed.strip()
    if not (stripped.startswith("${{") and stripped.endswith("}}")):
        return parsed
    expr = stripped[3:-2].strip()
    last_val: Any = None
    for or_branch in expr.split("||"):
        branch_val: Any = True
        for and_term in or_branch.split("&&"):
            branch_val = _eval_gha_atom(and_term, ctx)
            if not _is_gha_truthy(branch_val):
                break
        last_val = branch_val
        if _is_gha_truthy(branch_val):
            return branch_val
    return last_val


def is_paid_or_disallowed_runner(resolved: Any, visibility: str) -> bool:
    labels = (
        [str(item).lower() for item in resolved]
        if isinstance(resolved, list)
        else [str(resolved or "").lower()]
    )
    if not labels or any(not label for label in labels):
        return True
    for label in labels:
        if (
            label.startswith("macos")
            or label.startswith("windows")
            or re.match(r"^ubuntu-[0-9.]+-arm", label)
            or "-cores" in label
            or any(tier in label for tier in ("large", "xlarge", "2xlarge", "gpu"))
        ):
            return True
    if visibility == "public":
        return labels != [PUBLIC_RUNNER]
    return PUBLIC_RUNNER in labels or "copur-free" not in labels


class CiRunnerByRepositoryVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.workflow_text = CI_WORKFLOW_PATH.read_text(encoding="utf-8")
        self.runs_on_entries = _extract_runs_on_entries(self.workflow_text)

    def test_gherkin_feature_exists_and_specifies_all_three_scenarios(self):
        self.assertTrue(FEATURE_PATH.is_file(), f"Missing Gherkin feature: {FEATURE_PATH}")
        feature_text = FEATURE_PATH.read_text(encoding="utf-8")
        for marker in (
            "@DEN-165",
            "Scenario: Public repository routes the CI job to free ubuntu-latest",
            "Scenario: Private repository restores the free self-hosted runner without changing variables or registrations",
            "Scenario: Existing quality gates are preserved and no hard-coded self-hosted runner remains",
        ):
            self.assertIn(marker, feature_text)

    def test_public_repository_routes_ci_job_to_free_ubuntu_latest(self):
        self.assertEqual(len(self.runs_on_entries), 1, "Expected exactly 1 CI job in ci.yml")
        for line_no, raw_value in self.runs_on_entries:
            resolved_public = evaluate_runs_on(raw_value, {"repository_private": False})
            self.assertEqual(
                resolved_public,
                PUBLIC_RUNNER,
                f"ci.yml:{line_no} public repository must resolve runs-on to {PUBLIC_RUNNER!r}",
            )
            self.assertFalse(
                is_paid_or_disallowed_runner(resolved_public, "public"),
                f"ci.yml:{line_no} must never target self-hosted or paid runner when public",
            )
            # Fail-safe isolation: missing repository metadata must not expose self-hosted runners
            resolved_missing = evaluate_runs_on(raw_value, {})
            self.assertEqual(resolved_missing, PUBLIC_RUNNER)

    def test_private_repository_restores_free_self_hosted_runner_without_vars(self):
        self.assertEqual(len(self.runs_on_entries), 1, "Expected exactly 1 CI job in ci.yml")
        for line_no, raw_value in self.runs_on_entries:
            resolved_private = evaluate_runs_on(raw_value, {"repository_private": True})
            self.assertEqual(
                resolved_private,
                PRIVATE_RUNNER,
                f"ci.yml:{line_no} private repository must resolve runs-on to {PRIVATE_RUNNER!r}",
            )
            self.assertFalse(
                is_paid_or_disallowed_runner(resolved_private, "private"),
                f"ci.yml:{line_no} private repository must use free self-hosted copur-free",
            )
        self.assertNotIn("vars.CI_RUNNER", self.workflow_text)

    def test_no_hardcoded_self_hosted_runner_remains_and_gates_are_intact(self):
        self.assertEqual(len(self.runs_on_entries), 1)
        for line_no, raw_value in self.runs_on_entries:
            stripped = raw_value.strip()
            self.assertTrue(
                stripped.startswith("${{") and stripped.endswith("}}"),
                f"ci.yml:{line_no} uses hard-coded runs-on literal: {raw_value}",
            )
            self.assertIn(
                "github.event.repository.private",
                stripped,
                f"ci.yml:{line_no} runs-on expression must gate on github.event.repository.private",
            )

        # Preserve every existing gate, check name, pinned checkout SHA, and read-only permission
        for required_snippet in (
            "name: Unit + functional + integration (coverage gate)",
            "contents: read",
            "actions/checkout@11d5960a326750d5838078e36cf38b85af677262",
            "coverage run --branch --source=media_pipeline -m unittest discover -s tests -v",
            'coverage report -m --fail-under="${COVERAGE_MIN:-75}"',
            "tests/MIN_TEST_COUNT",
        ):
            self.assertIn(required_snippet, self.workflow_text)


if __name__ == "__main__":
    unittest.main()
