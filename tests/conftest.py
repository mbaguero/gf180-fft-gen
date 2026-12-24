import shutil
import subprocess


def pytest_configure(config):
    """Let Yosys fill its cache before the parallel workers start.

    On its first run, yowasp-yosys compiles itself into a file that later runs
    map into memory. Several first runs at once overwrite that file under each
    other, and some of them crash.
    """
    is_worker = hasattr(config, "workerinput")
    if not is_worker and shutil.which("yowasp-yosys"):
        subprocess.run(["yowasp-yosys", "-V"], check=True, capture_output=True)
