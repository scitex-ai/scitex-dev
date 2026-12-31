"""Exercise actual artifact/claim gates with whole disposable distributions."""
import base64
import csv
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml

from ._release_command import run_release_command

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/ci/release-identity.py"
spec = importlib.util.spec_from_file_location("dev_release_identity", SCRIPT)
identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(identity)


def wheel(version="0.62.3", *, alter_record=False, extra=None):
    prefix = f"scitex_dev-{version}.dist-info/"
    files = {"scitex_dev/__init__.py": b"# disposable public package\n",
             prefix + "METADATA": f"Metadata-Version: 2.1\nName: scitex-dev\nVersion: {version}\n".encode()}
    if extra:
        files.update(extra)
    output = io.StringIO()
    writer = csv.writer(output)
    for name, body in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=").decode()
        writer.writerow([name, "sha256=" + ("a" * 43 if alter_record else digest), str(len(body))])
    writer.writerow([prefix + "RECORD", "", ""])
    files[prefix + "RECORD"] = output.getvalue().encode()
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return data.getvalue()


def sdist(version="0.62.3", *, escaping=False):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        body = f"Metadata-Version: 2.1\nName: scitex-dev\nVersion: {version}\n".encode()
        member = tarfile.TarInfo(f"scitex_dev-{version}/PKG-INFO")
        member.size = len(body)
        archive.addfile(member, io.BytesIO(body))
        if escaping:
            member = tarfile.TarInfo("../../outside")
            member.size = 1
            archive.addfile(member, io.BytesIO(b"x"))
    return data.getvalue()


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "public-release"
    root.mkdir()
    environment = {"PATH": "/usr/local/bin:/usr/bin:/bin", "GIT_CONFIG_GLOBAL": "/dev/null",
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Owned release fixture",
                   "GIT_COMMITTER_NAME": "Owned release fixture",
                   "GIT_AUTHOR_EMAIL": "release-fixture@example.invalid",
                   "GIT_COMMITTER_EMAIL": "release-fixture@example.invalid",
                   "GIT_TRACE2_EVENT": str(tmp_path / "git-trace.jsonl")}
    for command in (["git", "init", "-q"], ["git", "commit", "--allow-empty", "-qm", "Owned fixture"]):
        run_release_command(command, root, environment, check=True)
    commit = run_release_command(["git", "rev-parse", "HEAD"], root, environment,
                                 text=True, check=True).stdout.strip()
    dist = root / "dist"
    dist.mkdir()
    (dist / "scitex_dev-0.62.3-py3-none-any.whl").write_bytes(wheel())
    (dist / "scitex_dev-0.62.3.tar.gz").write_bytes(sdist())
    return root, environment, commit


def execute(case, operation="write", commit=None, tag="v0.62.3"):
    root, environment, head = case
    # The actual validator is stdlib-only; unrelated site hooks are not inputs.
    return run_release_command([sys.executable, "-I", "-S", "-B", str(SCRIPT), operation,
                           "--tag", tag, "--commit", commit or head],
                          root, environment, text=True, check=False)


def test_real_disposable_git_wheel_sdist_manifest_roundtrip(repository):
    # Arrange
    case = repository
    # Act
    written = execute(case)
    verified = execute(case, "verify")
    # Assert
    assert (written.returncode, verified.returncode,
            len(json.loads(verified.stdout)["files"])) == (0, 0, 2)


def test_manifest_is_exclusive_and_cannot_be_overwritten(repository):
    # Arrange
    first = execute(repository)
    original = (repository[0] / "release-manifest.json").read_bytes()
    # Act
    second = execute(repository)
    # Assert
    assert (first.returncode == 0 and second.returncode != 0
            and (repository[0] / "release-manifest.json").read_bytes() == original)


def test_wrong_checkout_commit_refuses(repository):
    # Arrange
    # Act
    result = execute(repository, commit="a" * 40)
    # Assert
    assert result.returncode != 0 and "checkout-commit-mismatch" in result.stderr


def test_wrong_distribution_version_refuses(repository):
    # Arrange
    (repository[0] / "dist/scitex_dev-0.62.3-py3-none-any.whl").write_bytes(wheel("0.62.2"))
    # Act
    result = execute(repository)
    # Assert
    assert result.returncode != 0 and not (repository[0] / "release-manifest.json").exists()


def test_whole_record_byte_mismatch_refuses(repository):
    # Arrange
    (repository[0] / "dist/scitex_dev-0.62.3-py3-none-any.whl").write_bytes(wheel(alter_record=True))
    # Act
    result = execute(repository)
    # Assert
    assert result.returncode != 0 and "wheel-record-byte-mismatch" in result.stderr


def test_sdist_path_escape_refuses_without_extraction(repository):
    # Arrange
    (repository[0] / "dist/scitex_dev-0.62.3.tar.gz").write_bytes(sdist(escaping=True))
    # Act
    result = execute(repository)
    # Assert
    assert result.returncode != 0 and "archive-path-refused" in result.stderr


def test_additional_artifact_refuses(repository):
    # Arrange
    (repository[0] / "dist/old.whl").write_bytes(b"owned extra artifact")
    # Act
    result = execute(repository)
    # Assert
    assert result.returncode != 0 and "distribution-membership-mismatch" in result.stderr


def test_artifact_symlink_refuses(repository):
    # Arrange
    root = repository[0]
    path = root / "dist/scitex_dev-0.62.3.tar.gz"
    path.rename(root / "owned-original.tar.gz")
    path.symlink_to(root / "owned-original.tar.gz")
    # Act
    result = execute(repository)
    # Assert
    assert result.returncode != 0 and not (root / "release-manifest.json").exists()


def test_valid_rebuilt_artifact_cannot_replace_recorded_bytes(repository):
    # Arrange
    first = execute(repository)
    (repository[0] / "dist/scitex_dev-0.62.3-py3-none-any.whl").write_bytes(
        wheel(extra={"scitex_dev/new_public_data.txt": b"owned changed source bytes"}))
    # Act
    result = execute(repository, "verify")
    # Assert
    assert (first.returncode == 0 and result.returncode != 0
            and "release-manifest-mismatch" in result.stderr)


def claims():
    workflow = "scitex-ai/scitex-dev/.github/workflows/pypi-publish-and-github-release-on-tag.yml@refs/heads/main"
    return {"iss": "https://token.actions.githubusercontent.com", "aud": "pypi",
            "repository": "scitex-ai/scitex-dev", "repository_owner": "scitex-ai",
            "sub": "repo:scitex-ai/scitex-dev:environment:pypi", "environment": "pypi",
            "ref": "refs/heads/main", "sha": "a" * 40, "event_name": "workflow_dispatch",
            "workflow_ref": workflow,
            "runner_environment": "self-hosted"}


def synthetic_token(fields):
    payload = base64.urlsafe_b64encode(json.dumps(fields).encode()).rstrip(b"=").decode()
    return "e30." + payload + ".b3duZWQtZml4dHVyZQ"


def test_inline_publisher_claims_without_reusable_job_claim_accept_without_signature_claim():
    # Arrange
    token = synthetic_token(claims())
    # Act
    result = identity.verify_oidc(token, "a" * 40)
    # Assert
    assert result is None


def test_present_exact_original_job_workflow_ref_remains_accepted():
    # Arrange
    fields = claims()
    fields["job_workflow_ref"] = fields["workflow_ref"]
    # Act
    result = identity.verify_oidc(synthetic_token(fields), "a" * 40)
    # Assert
    assert result is None


@pytest.mark.parametrize("value", [None, ""])
def test_present_malformed_job_workflow_ref_refuses(value):
    # Arrange
    fields = claims()
    fields["job_workflow_ref"] = value
    # Act
    # Assert
    with pytest.raises(ValueError, match="^oidc-publisher-claims-mismatch$"):
        identity.verify_oidc(synthetic_token(fields), "a" * 40)


@pytest.mark.parametrize("field,value", [("runner_environment", "github-hosted"),
                                         ("job_workflow_ref", "scitex-ai/.github/.github/workflows/ci-sif-matrix.yml@refs/heads/main"),
                                         ("ref", "refs/tags/v0.62.3"),
                                         ("sha", "b" * 40), ("repository", "outside/project"),
                                         ("environment", "other"), ("event_name", "pull_request")])
def test_incorrect_publisher_claims_refuse(field, value):
    # Arrange
    fields = claims()
    fields[field] = value
    token = synthetic_token(fields)
    # Act
    # Assert
    with pytest.raises(ValueError, match="^oidc-publisher-claims-mismatch$"):
        identity.verify_oidc(token, "a" * 40)


def release_workflow():
    return yaml.safe_load(
        (ROOT / ".github/workflows/pypi-publish-and-github-release-on-tag.yml").read_text()
    )


def test_publish_and_release_require_the_full_inspection_chain():
    # Arrange
    jobs = release_workflow()["jobs"]
    # Act
    publish, release = jobs["publish"], jobs["github-release"]
    # Assert
    assert (
        set(publish["needs"]) == {"prove", "build", "inspect", "install"}
        and set(release["needs"]) == {"prove", "build", "inspect", "publish"}
        and publish["environment"]["name"] == "pypi"
        and publish["permissions"]["id-token"] == "write"
        and publish["steps"][-1]["uses"].startswith("pypa/gh-action-pypi-publish@")
        and publish["steps"][-1]["with"]["packages-dir"] == "dist/"
    )


def test_project_version_matches_installed_version():
    # Arrange
    from importlib.metadata import version

    import scitex_dev

    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    # Act
    versions = (version("scitex-dev"), scitex_dev.__version__)
    # Assert
    assert versions == (project["version"], project["version"])


def test_uv_build_keeps_genuine_entrypoint_import_gate_and_no_pip_fallback():
    # Arrange
    build = (ROOT / ".github/ci/build-in-sif.sh").read_text()
    publish = (ROOT / ".github/ci/publish-in-sif.sh").read_text()
    # Act
    fallback = [body for body in (build, publish) if '"$PY" -m pip install' in body]
    # Assert
    assert (fallback == [] and "-m build --installer uv --outdir dist" in build
            and "audit_wheel_entry_point_imports(sys.argv[1], \"scitex-dev\")" in build
            and "--non-interactive --disable-progress-bar dist/*" in publish)


def test_release_uses_only_fixed_github_hosted_machines():
    # Arrange
    jobs = release_workflow()["jobs"]
    # Act
    destinations = {name: job.get("runs-on") for name, job in jobs.items()}
    # Assert
    assert (
        {"known-publisher", "prove", "publish", "github-release"} <= destinations.keys()
        and set(destinations.values()) == {"ubuntu-24.04"}
    )


APPROVED_FILE = b"owned artifact fixture"


def run_release_guard(tmp_path, job, files, **changed):
    """Run the workflow's own guard on an approved release with some values changed."""
    step = next(
        step for step in release_workflow()["jobs"][job]["steps"]
        if "sha256sum" in step.get("run", "") and "refs/tags/" in step["run"]
    )
    dist = tmp_path / "dist"
    dist.mkdir()
    for name, payload in files.items():
        (dist / name).write_bytes(payload)
    environment = {
        "PATH": "/usr/bin:/bin",
        "SUMS": f"{hashlib.sha256(APPROVED_FILE).hexdigest()}  owned.whl",
        "COMMIT": "a" * 40,
        "TAG_SHA": "a" * 40,
        "TAG": "v0.62.3",
        "GITHUB_REPOSITORY": "scitex-ai/scitex-dev",
        **changed,
    }
    # Replace GitHub network calls and release creation with owned fixtures.
    fixture = r"""gh() {
        case "$1 $2" in
          'api repos/scitex-ai/scitex-dev/commits/refs/tags/v0.62.3')
            printf '%s\n' "$TAG_SHA" ;;
          'release create')
            : ;;
          *) return 2 ;;
        esac
    }
    """
    return subprocess.run(
        ["bash", "-c", fixture + step["run"]], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=10,
    )


@pytest.mark.parametrize("job", ["publish", "github-release"])
def test_actual_release_guard_accepts_the_inspected_files(tmp_path, job):
    # Arrange
    files = {"owned.whl": APPROVED_FILE}
    # Act
    result = run_release_guard(tmp_path, job, files)
    # Assert
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("job", ["publish", "github-release"])
@pytest.mark.parametrize(
    "files,changed",
    [
        pytest.param({"owned.whl": APPROVED_FILE}, {"SUMS": ""}, id="no-sums"),
        pytest.param({"owned.whl": APPROVED_FILE}, {"COMMIT": ""}, id="no-commit"),
        pytest.param({"owned.whl": APPROVED_FILE}, {"TAG_SHA": "b" * 40}, id="moved-tag"),
        pytest.param({"owned.whl": b"replacement"}, {}, id="changed-file"),
        pytest.param({"owned.whl": APPROVED_FILE, "extra.whl": APPROVED_FILE}, {}, id="extra-file"),
    ],
)
def test_actual_release_guard_refuses_any_other_release(tmp_path, job, files, changed):
    # Arrange
    # Act
    result = run_release_guard(tmp_path, job, files, **changed)
    # Assert
    assert result.returncode != 0, result.stdout


@pytest.mark.parametrize(
    "case",
    ["approved", "external-head", "external-base", "different-merge", "retargeted", "no-cla"],
)
def test_proof_rejects_untrusted_pull_requests_and_checks(tmp_path, case):
    # Arrange
    prove = release_workflow()["jobs"]["prove"]
    command = next(
        step["run"] for step in prove["steps"] if "merge-tree" in step.get("run", "")
    )
    source = command.split("<<'P'\n", 1)[1].rsplit("\nP", 1)[0]
    repo = "scitex-ai/scitex-dev"
    commit, head, base, tree = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
    pull = {
        "number": 17,
        "merged_at": "2026-01-02T00:00:00Z",
        "merge_commit_sha": base if case == "different-merge" else commit,
        "base": {"ref": "main", "repo": {"full_name": "other/project" if case == "external-base" else repo}},
        "head": {"sha": head, "ref": "release", "repo": {"full_name": "other/project" if case == "external-head" else repo}},
    }
    cla_path = ".github/workflows/cla-required.yml"
    runs = [
        {"path": path, "head_repository": {"full_name": repo}, "head_branch": "release",
         "event": event, "conclusion": "success", "id": number}
        for path, event, number in [
            (cla_path, "pull_request_target", 1), (".github/workflows/tests.yml", "pull_request", 2),
        ]
    ]
    needed = [
        "pytest-matrix-on-ubuntu-py3.11", "pytest-matrix-on-ubuntu-py3.12",
        "pytest-matrix-on-ubuntu-py3.13", "import-smoke-on-ubuntu-py3-12", "audit", "sphinx",
    ]
    responses = {
        f"commits/{commit}/pulls?per_page=100": [pull],
        "pulls?state=all&per_page=100": [pull],
        "issues/17/events?per_page=100": [{"event": "base_ref_changed"}] if case == "retargeted" else [],
        f"actions/runs?head_sha={head}&per_page=100": {"workflow_runs": runs},
        "actions/runs/1/jobs?filter=latest&per_page=100": {
            "jobs": [{"name": "CLAssistant", "conclusion": "skipped" if case == "no-cla" else "success"}],
        },
        "actions/runs/2/jobs?filter=latest&per_page=100": {
            "jobs": [{"name": name, "conclusion": "success"} for name in needed],
        },
    }

    answers = {
        json.dumps(["gh", "api", "--paginate", "--slurp", f"repos/{repo}/{path}"]): json.dumps([body])
        for path, body in responses.items()
    }
    answers.update({
        json.dumps(["git", "rev-parse", f"{commit}^{{tree}}"]): tree,
        json.dumps(["git", "rev-list", "--first-parent", f"{commit}^1"]): base,
        json.dumps(["git", "merge-tree", "--write-tree", base, head]): tree,
    })
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    # Recorded gh and git answers, served by real executables on PATH. An
    # unrecorded question is an error, so the proof cannot ask anything else.
    for tool in ("gh", "git"):
        executable = tmp_path / tool
        executable.write_text(
            f"#!{sys.executable}\n"
            "import json, pathlib, sys\n"
            "here = pathlib.Path(__file__)\n"
            "answers = json.loads((here.parent / 'answers.json').read_text())\n"
            "print(answers[json.dumps([here.name, *sys.argv[1:]])])\n"
        )
        executable.chmod(0o755)
    environment = {
        "PATH": f"{tmp_path}:/usr/bin:/bin", "GITHUB_REPOSITORY": repo, "COMMIT": commit,
    }
    # Act
    result = subprocess.run(
        [sys.executable, "-c", source], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    # Assert
    refused = result.returncode == 1 and "Traceback" not in result.stderr
    assert (result.returncode == 0, refused) == (
        case == "approved", case != "approved"
    ), result.stderr
