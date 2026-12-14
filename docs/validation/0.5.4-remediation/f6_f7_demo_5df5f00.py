"""F6/F7 on 5df5f00, demonstrated with its own launcher (studio.execution.launch) - the interface 0.5.4
replaced, so this runs against 5df5f00's source only:

    PYTHONPATH=<worktree of 5df5f00>/src python f6_f7_demo_5df5f00.py

1. The time limit lives in a thread of the Studio process. A "Studio" that exits right after starting a
   preview with a 2 s limit leaves the runner running past it - nobody stops it.
2. With Studio still running, the limit's outcome says "stopped after 2 s" - about the local process only,
   while the runner had already submitted a run to Gleitzeit (here: noted in a file, as 0.5.4's runner
   notes it); nothing accounts for that run."""
import os
import subprocess
import sys
import tempfile
import time

from planspiel.studio import execution

work = tempfile.mkdtemp()
marker = os.path.join(work, "alive")
runner = [sys.executable, "-c",
          f"import time, pathlib\npathlib.Path({os.path.join(work, 'submitted')!r}).write_text('wf-1')\n"
          f"for i in range(40):\n    pathlib.Path({marker!r}).write_text(str(time.time()))\n    time.sleep(0.25)"]

# 1. Studio exits right after the start
studio = subprocess.run([sys.executable, "-c",
                         "import sys; from planspiel.studio import execution as e; "
                         f"e.launch({runner!r}, dict(__import__('os').environ), {os.path.join(work, 'r1.log')!r}, 2.0, "
                         "lambda o: None)"], timeout=60)
time.sleep(4)                                       # twice the limit
age = time.time() - float(open(marker).read())
print(f"1. Studio exited; 4 s later (limit 2 s) the runner wrote its marker {age:.2f} s ago -> "
      f"{'STILL RUNNING past its limit' if age < 1 else 'stopped'}")

# 2. Studio stays: the outcome of the limit
outcome = []
os.remove(os.path.join(work, "submitted"))
execution.launch(runner, dict(os.environ), os.path.join(work, "r2.log"), 2.0, outcome.append)
deadline = time.time() + 30
while not outcome and time.time() < deadline:
    time.sleep(0.1)
print(f"2. the limit's outcome: {outcome[0]['status']!r} - while the runner had submitted "
      f"{open(os.path.join(work, 'submitted')).read()!r} to Gleitzeit: not cancelled, not confirmed, not mentioned")
time.sleep(8)                                       # let the orphan of 1. finish
