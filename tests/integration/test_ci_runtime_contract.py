from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_pytest_matrix_runs_only_in_verified_sif():
    # Arrange
    directory = ROOT / ".github/workflows"
    caller = yaml.safe_load(
        (directory / "pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml").read_text()
    )
    callee = yaml.safe_load((directory / "hosted-dev-sif-matrix.yml").read_text())
    job = callee["jobs"]["test-dev"]
    step = next(s for s in job["steps"] if "exec-in-sif.sh" in s.get("run", ""))

    # Act
    conditions = (
        caller["jobs"]["immutable-matrix"]["uses"]
        == "./.github/workflows/hosted-dev-sif-matrix.yml",
        step["env"]["SCITEX_CI_SIF_SHA256"] == "${{ steps.inputs.outputs.sha256 }}",
        step["run"] == 'bash .github/ci/exec-in-sif.sh run-in-sif.sh "$PYTHON_VERSION"',
        all("actions/setup-python" not in s.get("uses", "") for s in job["steps"]),
        all("pip install -e" not in s.get("run", "") for s in job["steps"]),
    )

    # Assert
    assert all(conditions)


def test_inner_runner_requires_postgres_and_full_extras():
    # Arrange
    runner = (ROOT / ".github/ci/run-in-sif.sh").read_text()

    # Act
    conditions = (
        '"$(dirname "${BASH_SOURCE[0]}")/verify-postgres-capability.py"' in runner,
        'target="$TMPDIR/site" -e ".[all,dev]"' in runner,
        'SCITEX_STORE_DSN="postgresql://postgres@${PGHOST_ENC}/postgres"' in runner,
        "readiness query" in runner,
        ' -e ".[dev]"' not in runner,
    )

    # Assert
    assert all(conditions)


def test_outer_runner_refuses_an_unverified_image():
    # Arrange
    wrapper = (ROOT / ".github/ci/exec-in-sif.sh").read_text()

    # Act
    conditions = (
        "SCITEX_CI_SIF_SHA256:?" in wrapper,
        "ACTUAL_SIF_SHA256" in wrapper,
        "CI SIF digest mismatch" in wrapper,
    )

    # Assert
    assert all(conditions)
