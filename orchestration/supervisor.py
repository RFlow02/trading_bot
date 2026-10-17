"""At-most-once launch of one finite child runner, write-ahead before the spawn.

Order: (caller) outer preflight -> start intent create-exclusive + fsync -> LAUNCHED event ->
spawn (argv list, shell=False, qualified runtime, -E -s -B) -> wait with a finite bound ->
terminal result file. A second launch with the same key is refused by the intent file itself.
A child that does not end within the bound is killed and reported RUNNER_UNRESPONSIVE: the
domain is then quarantined, never relaunched. No cancel, flatten or owner call from here.
"""
from pathlib import Path
import subprocess
import sys
import time

from orchestration.contracts import sha256_bytes

REPO = Path(__file__).resolve().parents[1]


def child_argv(module, arguments, *, python=None):
    return [python or sys.executable, "-E", "-s", "-B", "-m", module, *map(str, arguments)]


def launch_once(domain, *, launch_key, campaign_id, intent, argv, timeout_s, native_session_before):
    domain.write_intent(launch_key, dict(intent, argv=argv, launch_key=launch_key))  # refuses a second start
    domain.transition("LAUNCH_INTENT_WRITTEN", "LAUNCHED", campaign_id=campaign_id, launch_key=launch_key,
                      refs=[dict(role="start_intent", path=str(domain.intent_path(launch_key)))])
    log = domain.root / "evidence" / f"{launch_key}.child.log"
    started = time.monotonic()
    with log.open("xb") as stream:
        process = subprocess.Popen(argv, shell=False, cwd=REPO, stdout=stream, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL)
        try:
            exit_code = process.wait(timeout=timeout_s)
            status = "CHILD_EXITED"
        except subprocess.TimeoutExpired:
            process.kill()
            exit_code = process.wait()
            status = "RUNNER_UNRESPONSIVE"
    data = log.read_bytes()
    result = dict(launch_key=launch_key, status=status, exit_code=exit_code, elapsed_s=time.monotonic() - started,
                  child_log=dict(path=str(log), sha256=sha256_bytes(data)), last_line=_last_json_line(data),
                  native_sessions_before=native_session_before)
    domain.write_result(launch_key, result)
    return result


def _last_json_line(data):
    import json
    for line in reversed(data.decode("utf-8", "replace").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                return None
    return None
