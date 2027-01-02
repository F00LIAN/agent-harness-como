"""``como remote``: launch headless runs on the Cloud Run job from your terminal."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import click

from como.config.settings import settings
from como.gui.backends import cloud_run_project
from como.remote import cloud_run

DEPLOY_SCRIPT = Path("scripts") / "cloud-run-deploy.sh"
REPO_ROOT = Path(__file__).resolve().parents[3]
# Only a URL is reachable from the cloud; a path on this machine is not.
REPO_URL_PREFIXES = ("https://", "http://", "ssh://", "git@")


def _project() -> str:
    project = cloud_run_project()
    if not project:
        raise click.ClickException(
            "no Google Cloud project; set CLOUD_RUN_PROJECT or run `gcloud config set project`."
        )
    return project


def _overrides(
    task: str, repo: str | None, model: str | None, max_requests: int | None
) -> str:
    if not task.strip():
        raise click.UsageError("TASK is empty.")
    if repo and not repo.startswith(REPO_URL_PREFIXES):
        raise click.UsageError(
            "--repo must be a git URL; Cloud Run cannot read local paths."
        )
    try:
        return cloud_run.env_overrides(
            task, repo=repo, model=model, max_requests=max_requests
        )
    except ValueError as error:
        raise click.UsageError(str(error)) from error


def _start(overrides: str, project: str) -> str:
    try:
        execution = cloud_run.start_execution(overrides, project=project)
    except RuntimeError as error:
        raise click.ClickException(str(error)) from error
    click.echo(f"como: started {execution}", err=True)
    return execution


def _report(execution: str, project: str) -> bool:
    """Wait for one execution, print its answer, and return whether it succeeded."""
    try:
        succeeded = cloud_run.wait_for_execution(execution, project=project)
    except RuntimeError as error:
        raise click.ClickException(str(error)) from error
    logs = cloud_run.read_logs(execution, project=project)
    click.echo(cloud_run.extract_answer(logs))
    for line in logs.splitlines():
        if "[handback]" in line:
            click.echo(line, err=True)
    click.echo(f"como: {execution} {'completed' if succeeded else 'failed'}", err=True)
    return succeeded


def _run_options(command: Callable[..., None]) -> Callable[..., None]:
    """The options ``run`` and ``attempts`` share."""
    for option in (
        click.option(
            "--detach", is_flag=True, help="Start and return without waiting."
        ),
        click.option(
            "--max-requests",
            type=click.IntRange(min=1),
            metavar="N",
            help="Stop the run after N model requests.",
        ),
        click.option("--model", metavar="ID", help="Override the Gemini model id."),
    ):
        command = option(command)
    return command


@click.group()
def remote() -> None:
    """Run como headlessly on Google Cloud Run: deploy once, then run or read logs."""


@remote.command("deploy")
def deploy() -> None:
    """Build the image and create or update the Cloud Run job and Phoenix service.

    Export GEMINI_API_KEY first. Export SANDBOX_GIT_TOKEN too if runs should push branches.
    """
    if not (REPO_ROOT / DEPLOY_SCRIPT).is_file():
        raise click.ClickException("deploy from a clone of the como repository.")
    env = dict(os.environ)
    env.setdefault("REGION", settings.cloud_run_region)
    env.setdefault("JOB_NAME", settings.cloud_run_job)
    env.setdefault("PHOENIX_SERVICE", settings.cloud_run_phoenix_service)
    if settings.cloud_run_project:
        env.setdefault("PROJECT_ID", settings.cloud_run_project)
    result = subprocess.run(
        ["bash", str(DEPLOY_SCRIPT)], cwd=REPO_ROOT, env=env, check=False
    )
    if result.returncode != 0:
        raise SystemExit(result.returncode)


@remote.command("run")
@click.argument("task")
@click.option("--repo", metavar="URL", help="Git repository to work on.")
@_run_options
def run(
    task: str,
    repo: str | None,
    model: str | None,
    max_requests: int | None,
    detach: bool,
) -> None:
    """Run ONE task on Cloud Run and print its answer."""
    overrides = _overrides(task, repo, model, max_requests)
    project = _project()
    execution = _start(overrides, project)
    if detach:
        click.echo(execution)
        return
    if not _report(execution, project):
        raise SystemExit(1)


@remote.command("attempts")
@click.argument("task")
@click.option("--repo", metavar="URL", required=True, help="Git repository to work on.")
@click.option("--attempts", type=click.IntRange(min=1), default=3, show_default=True)
@_run_options
def attempts_command(
    task: str,
    repo: str,
    attempts: int,
    model: str | None,
    max_requests: int | None,
    detach: bool,
) -> None:
    """Run the same task several times in parallel, one execution each.

    Each attempt pushes its own como/<session-id> branch if the job has SANDBOX_GIT_TOKEN.
    """
    overrides = _overrides(task, repo, model, max_requests)
    project = _project()
    executions = [_start(overrides, project) for _ in range(attempts)]
    if detach:
        click.echo("\n".join(executions))
        return
    results = [_report(execution, project) for execution in executions]
    click.echo(f"como: {sum(results)}/{len(results)} attempts completed", err=True)
    if not all(results):
        raise SystemExit(1)


@remote.command("logs")
@click.argument("execution", required=False)
def logs(execution: str | None) -> None:
    """Print the logs of EXECUTION, or of the latest one."""
    project = _project()
    if execution is None:
        listed = cloud_run.run_command(
            cloud_run.latest_execution_argv(project=project), timeout=20.0
        )
        execution = (listed.stdout or "").strip()
        if not execution:
            raise click.ClickException("no executions found.")
    text = cloud_run.read_logs(execution, project=project, attempts=1)
    if not text:
        raise click.ClickException(f"no logs found for {execution}.")
    click.echo(text.rstrip())
