#!/usr/bin/env python3
"""lab/evolve/test-alive.py - chainctl.py's alive() and the monitor's words, checked (Iteration 766; 762's item: chain C's
monitor said "the chain has ended: status running" at a hand-over between two loadtest steps, and the chain ran on - ps
missed the chain's session once). In a temporary runs directory, with real processes and a real flock:
  1. a session with a process: alive at the first ask;
  2. ps missing the session for 1, 2 and 3 asks (members() stubbed), then seeing it: alive - the tries cover it;
     missing it for every ask with nothing else: ended, after ALIVE_TRIES asks;
  3. no process in the session, the run lock held by another process: alive while the status says running, stopping
     or pausing; ended when it says done or paused (a lock then is the next start's, not this chain's);
  4. no process, the lock free: ended, the `alive` command exit 1; and alive() at its real spacing ends in about
     (ALIVE_TRIES - 1) * ALIVE_WAIT s;
  5. the monitor and status on an ended chain of experiments (resumable): "resumes it", never "archives it as
     interrupted"; on a seed run's chain (not resumable): the pack-or-interrupted words as before.
A few seconds; run by tools/run-tests.sh. Exit 0: PASS."""
import contextlib, io, os, subprocess, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chainctl as C

fails, n = [], 0
def check(ok, what):
    global n; n += 1
    if not ok: fails.append(what); print('FAIL - ' + what)

T = tempfile.mkdtemp(prefix='test-alive-'); RUNS = os.path.join(T, 'runs'); os.makedirs(RUNS)
ch = os.path.join(RUNS, 'chain-20261127-213530'); os.makedirs(ch)
lockf = os.path.join(RUNS, '.lock'); open(lockf, 'w').close()
def chain(status='running', line='experiment tick.py 1 then experiment tick.py 1 then experiment tick.py 1', steps='ok lab/evolve/tick.py 1', sid=None):
    C.write(ch, 'status', status); C.write(ch, 'line', line); C.write(ch, 'steps', steps)
    if sid is not None: C.write(ch, 'sid', str(sid))
procs = []
def session():                                   # a process leading its own session: its pid is the sid
    p = subprocess.Popen(['sleep', '60'], start_new_session=True); procs.append(p); return p.pid
def dead_sid():                                  # a session that has ended
    p = subprocess.Popen(['true'], start_new_session=True); p.wait(); return p.pid
try:
    C.ALIVE_WAIT = 0.05
    real = C.members
    # 1.
    chain(sid=session()); t0 = time.monotonic()
    check(C.alive(ch) and time.monotonic() - t0 < 0.5, '1: a live session at the first ask')
    # 2.
    for miss in (1, 2, 3):
        k = [0]
        def stub(c, miss=miss):
            k[0] += 1; return [] if k[0] <= miss else real(c)
        C.members = stub
        check(C.alive(ch) and k[0] == miss + 1, '2: ps missing the session %d time(s), then seeing it - alive (%d asks)' % (miss, k[0]))
    k = [0]
    def never(c): k[0] += 1; return []
    C.members = never
    check(not C.alive(ch) and k[0] == C.ALIVE_TRIES, '2: ps missing it every time, no lock - ended after %d asks (%d)' % (C.ALIVE_TRIES, k[0]))
    C.members = real
    # 3.
    chain(sid=dead_sid())
    holder = subprocess.Popen([sys.executable, '-c', 'import fcntl, sys, time\nf = open(sys.argv[1], "w"); fcntl.flock(f, fcntl.LOCK_EX)\n'
                               'print("held", flush=True); time.sleep(60)', lockf], stdout=subprocess.PIPE, text=True)
    procs.append(holder); holder.stdout.readline()
    check(C.lock_held(ch), '3: lock_held() sees another process\'s flock')
    for st in ('running', 'stopping', 'pausing'):
        chain(status=st); check(C.alive(ch), '3: no process, the lock held, status %s - alive' % st)
    for st in ('done', 'paused'):
        chain(status=st); check(not C.alive(ch), '3: no process, the lock held, status %s - ended' % st)
    holder.kill(); holder.wait()
    check(not C.lock_held(ch), '3: the holder gone - the lock free')
    # 4.
    chain(status='running')
    C.ALIVE_WAIT = 0.75
    t0 = time.monotonic(); a = C.alive(ch); dt = time.monotonic() - t0
    check(not a and (C.ALIVE_TRIES - 1) * 0.75 - 0.1 < dt < (C.ALIVE_TRIES - 1) * 0.75 + 1.5,
          '4: no process, the lock free - ended in %.2f s' % dt)
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'chainctl.py'), 'alive', RUNS])
    check(r.returncode == 1, '4: the alive command exit 1 (%d)' % r.returncode)
    lk = os.path.join(RUNS, '.lock'); os.remove(lk)
    check(not C.lock_held(ch), '4: no lock file - not held')
    open(lk, 'w').close()
    C.ALIVE_WAIT = 0.05
    # 5.
    def words(cmd):
        b = io.StringIO()
        with contextlib.redirect_stdout(b): cmd(RUNS)
        return b.getvalue()
    chain(status='running')
    for name, cmd in (('monitor', C.cmd_monitor), ('status', C.cmd_status)):
        w = words(cmd)
        check('resumes it' in w and 'archives it as interrupted' not in w, '5: %s on an ended chain of experiments says it resumes' % name)
    chain(status='running', line='seed 92 14h widths then experiment tick.py 1', steps='')
    w = words(C.cmd_monitor)
    check('archives it as interrupted' in w and 'resumes it' not in w, '5: monitor on an ended seed run\'s chain - the pack or interrupted words')
finally:
    for p in procs:
        with contextlib.suppress(Exception): p.kill(); p.wait()
    subprocess.run(['rm', '-rf', T])
if fails: print('test-alive: FAIL - %d of %d' % (len(fails), n)); sys.exit(1)
print('test-alive: PASS - %d of %d: a session seen, ps missing it 1-3 times, the lock while running, ended in %.1f s, the monitor\'s words'
      % (n, n, (C.ALIVE_TRIES - 1) * 0.75))
