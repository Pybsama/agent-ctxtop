"""Cross-platform local coding-agent process discovery (zero third-party deps)."""
from __future__ import annotations
import os, platform, subprocess
from pathlib import Path
from typing import Callable
from ctxtop.models import AgentProcess

AGENT_SIGNATURES = (
    ("claude", ("claude", "@anthropic-ai/claude-code")),
    ("codex", ("codex", "@openai/codex")),
    ("gemini", ("gemini", "@google/gemini-cli")),
    ("cursor", ("cursor-agent", "cursor")),
)
RunCmdFn = Callable[..., subprocess.CompletedProcess[str]]

def classify_command(cmdline: str) -> str | None:
    low = cmdline.lower()
    if "ctxtop" in low or not low.strip():
        return None
    basenames = {t.rsplit("/", 1)[-1] for t in low.replace("\\", "/").split()[:4]}
    for name, markers in AGENT_SIGNATURES:
        for m in markers:
            if m in basenames or m in low:
                if m == "cursor" and "cursor-agent" not in low and "cursor.app" not in low:
                    continue
                return name
    return None

def _linux_cwd(pid: int) -> str:
    try:
        return os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return ""

def _discover_linux_proc() -> list[AgentProcess]:
    out: list[AgentProcess] = []
    page_kb = os.sysconf("SC_PAGE_SIZE") / 1024.0 if hasattr(os, "sysconf") else 4.0
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        pid = int(entry.name)
        try:
            raw = (entry / "cmdline").read_bytes()
            if not raw:
                continue
            cmd = " ".join(p.decode("utf-8", "replace") for p in raw.split(b"\x00") if p)
            agent = classify_command(cmd)
            if not agent:
                continue
            rss_mb = 0.0
            try:
                statm = (entry / "statm").read_text(encoding="ascii").split()
                if len(statm) >= 2:
                    rss_mb = (int(statm[1]) * page_kb) / 1024.0
            except OSError:
                pass
            out.append(AgentProcess(pid, agent, cmd[:180], round(rss_mb, 1), 0.0, _linux_cwd(pid)))
        except OSError:
            continue
    return out

def _discover_posix_ps(run_cmd: RunCmdFn = subprocess.run) -> list[AgentProcess]:
    try:
        proc = run_cmd(["ps", "-eo", "pid=,rss=,%cpu=,args="], capture_output=True, text=True, check=False, timeout=3)
    except Exception:
        return []
    if proc.returncode != 0:
        return []
    out: list[AgentProcess] = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid, rss_kb, cpu = int(parts[0]), float(parts[1]), float(parts[2])
        except ValueError:
            continue
        agent = None if pid == os.getpid() else classify_command(parts[3])
        if agent:
            cwd = _linux_cwd(pid) if platform.system() == "Linux" else ""
            out.append(AgentProcess(pid, agent, parts[3][:180], round(rss_kb / 1024.0, 1), round(cpu, 1), cwd))
    return out

def discover_agent_processes(run_cmd: RunCmdFn = subprocess.run) -> list[AgentProcess]:
    sys_name = platform.system()
    if sys_name == "Linux" and Path("/proc").is_dir():
        procs = _discover_linux_proc()
        if procs:
            return procs
    return _discover_posix_ps(run_cmd=run_cmd) if sys_name in ("Linux", "Darwin") else []
