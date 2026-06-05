from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from .state import ExecutionResult


class SandboxExecutor:
    def __init__(self, use_docker: bool = False, image: str = "code-data-agent-sandbox", timeout: int = 20) -> None:
        self.use_docker = use_docker
        self.image = image
        self.timeout = timeout

    def run(self, code: str, data_path: Path | None = None) -> ExecutionResult:
        if self.use_docker and shutil.which("docker"):
            return self._run_docker(code, data_path)
        return self._run_subprocess(code, data_path)

    def _run_subprocess(self, code: str, data_path: Path | None) -> ExecutionResult:
        started = time.monotonic()
        with TemporaryDirectory(prefix="code-data-agent-") as tmp:
            tmpdir = Path(tmp)
            script = tmpdir / "agent_code.py"
            artifact_dir = tmpdir / "artifacts"
            artifact_dir.mkdir()
            script.write_text(code, encoding="utf-8")
            env = self._env(tmpdir, artifact_dir, data_path)
            if data_path is not None:
                local_data = tmpdir / data_path.name
                shutil.copy2(data_path, local_data)
                env["INPUT_DATA"] = str(local_data)
            proc = subprocess.run(
                [sys.executable, str(script)],
                cwd=tmpdir,
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            artifacts = self._persist_artifacts(artifact_dir)
            return ExecutionResult(proc.returncode, proc.stdout, proc.stderr, artifacts, time.monotonic() - started)

    def _run_docker(self, code: str, data_path: Path | None) -> ExecutionResult:
        started = time.monotonic()
        with TemporaryDirectory(prefix="code-data-agent-docker-") as tmp:
            tmpdir = Path(tmp)
            script = tmpdir / "agent_code.py"
            artifact_dir = tmpdir / "artifacts"
            artifact_dir.mkdir()
            script.write_text(code, encoding="utf-8")
            input_name = ""
            if data_path is not None:
                local_data = tmpdir / data_path.name
                shutil.copy2(data_path, local_data)
                input_name = data_path.name
            cmd = [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "-v",
                f"{tmpdir.resolve()}:/workspace",
                "-w",
                "/workspace",
                "-e",
                f"INPUT_DATA=/workspace/{input_name}" if input_name else "INPUT_DATA=",
                "-e",
                "AGENT_OUTPUT_DIR=/workspace/artifacts",
                self.image,
                "python",
                "agent_code.py",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout)
            artifacts = self._persist_artifacts(artifact_dir)
            return ExecutionResult(proc.returncode, proc.stdout, proc.stderr, artifacts, time.monotonic() - started)

    def _env(self, tmpdir: Path, artifact_dir: Path, data_path: Path | None) -> dict[str, str]:
        env = os.environ.copy()
        env.update({"AGENT_OUTPUT_DIR": str(artifact_dir), "INPUT_DATA": str(data_path or "")})
        return env

    def _persist_artifacts(self, artifact_dir: Path) -> dict[str, str]:
        persisted: dict[str, str] = {}
        target = Path.cwd() / "artifacts"
        target.mkdir(exist_ok=True)
        for source in artifact_dir.glob("*"):
            destination = target / f"{int(time.time() * 1000)}_{source.name}"
            shutil.copy2(source, destination)
            persisted[source.name] = str(destination)
        return persisted
