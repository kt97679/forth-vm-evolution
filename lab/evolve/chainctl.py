#!/usr/bin/env python3
"""lab/evolve/chainctl.py - a chain of runs as one thing (Iteration 313; results/drafts/
runner-protocol.md). next-run.sh starts a chain - every step of a NEXT-RUN line, "A then B"
- as one session (setsid), with one directory:

    RUNS/chain-YYYYmmdd-HHMMSS/
        line        the chain's line, as next-run.sh read it
        head        the commit it runs
        sid         the session: every process of the chain is in it
        status      running | stopping | pausing | paused | done | failed | stopped | interrupted
        steps       a line a step: ok, FAILED or skipped, and its pack
        chain.log   everything the chain printed - the one log
        packs/      each step's pack, and the logs of a step that failed
        archive     the path of the one archive, once made

and the owner's commands read it (next-run.sh passes them here):

    sh lab/evolve/next-run.sh status    where the chain is: its step, its progress, alive or
                                        not; when it has finished, the archive to send
    sh lab/evolve/next-run.sh monitor   the one log, followed until the chain ends - read
                                        only: Ctrl-C stops the watching, not the chain
    sh lab/evolve/next-run.sh stop      the chain's whole session ended (TERM, then KILL
                                        after 60 s) - and the archive made all the same
    sh lab/evolve/next-run.sh pause     (Iteration 750) the laptop's part ended, the remote
                                        lines left running and nothing packed: the next
                                        start of the same bundle and line goes on in the same
                                        chain - the steps done kept, the one cut short run
                                        again - and the one archive comes at its end. stop
                                        on a paused chain packs it (the remotes' finished
                                        sessions gathered, the rest ended)

next-run.sh itself uses:

    chainctl.py pack CHAIN STATUS       the one archive: RUNS/forth-vm-evolution-chain-HEAD-
                                        HOST-TIME[-STATUS].tar.gz, written as .partial and
                                        renamed when whole
    chainctl.py ticker PID [UNTIL]      a progress line every 5 minutes while PID lives:
                                        the generation, designs measured, the front
    chainctl.py recover RUNS REPO       before a start: a chain that ended without finishing
                                        (a crash, the power) archived as interrupted - or, an
                                        experiments' chain (750), kept as paused, to resume;
                                        stale .partial files removed; root-owned files in REPO
                                        listed (exit 3), for next-run.sh to give back
    chainctl.py resume RUNS HEAD LINE   (750) the newest chain paused at HEAD with LINE: made
                                        running again, its directory and the steps not done
                                        printed (two lines), exit 0; paused at another commit
                                        or line: packed as stopped, exit 1; none paused: exit 1
    chainctl.py paused RUNS             (751) exit 0 when the newest chain is paused - next-run.sh
                                        then resumes it at its own commit, pulling nothing
    chainctl.py finish CHAIN            (750) a resumed chain with every step done: packed
                                        (done, or done-some-failed), the remotes waited for
"""
import fnmatch, glob, os, shutil, signal, socket, subprocess, sys, tarfile, time

STEP_PREFIX = 'next-run: '


def chains(runs):
    """The chain directories, oldest first (their names are UTC times)."""
    try: names = sorted(n for n in os.listdir(runs) if n.startswith('chain-'))
    except OSError: return []
    return [os.path.join(runs, n) for n in names if os.path.isdir(os.path.join(runs, n))]


def read(chain, name, default=''):
    try:
        with open(os.path.join(chain, name)) as f: return f.read().strip()
    except OSError: return default


def write(chain, name, text):
    tmp = os.path.join(chain, name + '.new')
    with open(tmp, 'w') as f: f.write(text.rstrip('\n') + '\n')
    os.replace(tmp, os.path.join(chain, name))


def state(chain):
    return (read(chain, 'status', 'running').split('\n') or ['running'])[0].strip()


def members(chain):
    """The chain's processes: [(pid, args)] in its session - none, if it has ended."""
    sid = read(chain, 'sid')
    if not sid.isdigit(): return []
    try: out = subprocess.run(['ps', '-e', '-o', 'sid=,pid=,stat=,args='], capture_output=True, text=True).stdout
    except OSError: return []
    me = os.getpid(); procs = []
    for line in out.splitlines():                       # 750: a zombie is no process of the chain's (killed, not yet reaped)
        f = line.split(None, 3)
        if len(f) >= 3 and f[0] == sid and int(f[1]) != me and not f[2].startswith('Z'): procs.append((int(f[1]), f[3] if len(f) > 3 else ''))
    return procs


def lock_held(chain):
    """Iteration 766 (762's item): the runs directory's lock ($RUNS/.lock: next-run.sh's flock from its step's start to the
    hand-over) held by some process - this one's own test of it released at once."""
    p = os.path.join(os.path.dirname(chain), '.lock')
    try: fd = os.open(p, os.O_RDONLY)
    except OSError: return False
    try:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(fd, fcntl.LOCK_UN); return False
    except BlockingIOError: return True
    except OSError: return False
    finally: os.close(fd)


ALIVE_TRIES, ALIVE_WAIT = 4, 0.75


def alive(chain):
    """The chain runs: a process in its session, or - while its status says it runs - the run lock held. 766 (762's
    false "ended": chain C's monitor saw no process of the session once, at a hand-over between two loadtest steps, and
    the chain ran on): asked ALIVE_TRIES times ALIVE_WAIT s apart before it is called ended - an ended chain costs the
    asker about 2 s, a running one nothing. The lock is released at each hand-over (next-run.sh's exec 9>&-), so the
    tries, not the lock, cover that moment; the lock covers a ps that misses the session for longer."""
    running = state(chain) in ('running', 'stopping', 'pausing')
    for k in range(ALIVE_TRIES):
        if members(chain) or (running and lock_held(chain)): return True
        if k < ALIVE_TRIES - 1: time.sleep(ALIVE_WAIT)
    return False


# ---- Iteration 750: pause and resume (the owner: "I may need to interrupt the laptop run - ensure there is logic to resume")

def line_steps(chain):
    """The chain's line, step by step ("A then B then C")."""
    return [x.strip() for x in read(chain, 'line').split(' then ') if x.strip()]


def experiments_only(chain):
    """Only a chain of experiments resumes so - a seed run resumes from its database (next-run.sh's MODE=resume)."""
    st = line_steps(chain)
    return bool(st) and all(x.split()[0] in ('experiment', 'compare') for x in st)


def steps_done(chain):
    """The line's steps finished, ok or FAILED, as the steps file records them (one line a step: "ok lab/evolve/TOOL ..."
    or "FAILED lab/evolve/TOOL ..."); a step cut short by a pause or a crash has none, and runs again."""
    return sum(1 for l in read(chain, 'steps').splitlines() if l.startswith(('ok lab/evolve/', 'FAILED lab/evolve/')))


def remaining(chain):
    return line_steps(chain)[steps_done(chain):]


def resumable(chain):
    return experiments_only(chain) and not read(chain, 'archive')


def note_step(chain, text):
    with open(os.path.join(chain, 'steps'), 'a') as f: f.write(text.rstrip('\n') + '\n')


def last_lines(path, n):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2); size = f.tell(); f.seek(max(0, size - 65536))
            return f.read().decode(errors='replace').splitlines()[-n:]
    except OSError: return []


def current_step(chain):
    """The newest '== HH:MM:SS step' line of the chain log, and the newest progress line."""
    lines = last_lines(os.path.join(chain, 'chain.log'), 400)
    step = next((l for l in reversed(lines) if l.startswith('== ')), '')
    prog = next((l for l in reversed(lines) if l.startswith(STEP_PREFIX + 'progress')), '')
    return step, prog


# ---- the owner's commands

def unfinished(chain):
    """597: a chain whose session is gone, its status still running or stopping - it ended without its archive. 766: a
    chain of experiments (750) is kept as paused by the next start and resumed - said so, not "archived"."""
    if resumable(chain):
        return ('it ended without finishing (status %s) - %d of %d steps done; the next start of the same bundle keeps it '
                'as paused and resumes it; sh lab/evolve/next-run.sh stop packs it instead'
                % (state(chain), steps_done(chain), len(line_steps(chain))))
    return ('it ended without packing (status %s): python3 lab/evolve/chainctl.py pack %s done packs it, after the remote '
            'lines\' deadline (their results waited for); the next start archives it as interrupted, the remote lines '
            'cut short' % (state(chain), chain))


def cmd_status(runs):
    cs = chains(runs)
    if not cs: print('no chain has run here (%s)' % runs); return 0
    c = cs[-1]; st = state(c); live = alive(c)
    print('chain %s: %s' % (os.path.basename(c), read(c, 'line') or '?'))
    print('  at commit %s; status %s%s' % (read(c, 'head') or '?', st, ' - running now' if live else ''))
    steps = read(c, 'steps')
    for l in steps.splitlines(): print('  step: %s' % l)
    if live:
        step, prog = current_step(c)
        if step: print('  now: %s' % step[3:])
        if prog: print('  %s' % prog[len(STEP_PREFIX):])
        others = [a for p, a in members(c) if 'perf-hold' in a or 'xcheck' in a]
        for a in others: print('  alongside: %s' % a[:100])
        print('  follow it: sh lab/evolve/next-run.sh monitor   end it: sh lab/evolve/next-run.sh stop')
    else:
        a = read(c, 'archive')
        if st == 'paused':
            print('  paused - %d of %d steps done; resume: sh lab/evolve/next-run.sh (the same bundle); end it and pack it: '
                  'sh lab/evolve/next-run.sh stop' % (steps_done(c), len(line_steps(c))))
        elif st in ('running', 'stopping', 'pausing') and resumable(c):
            print('  it ended without finishing (status %s) - the next start resumes it, or: sh lab/evolve/next-run.sh stop' % st)
        elif st in ('running', 'stopping'):
            print('  ' + unfinished(c))
        elif a: print('  send: %s' % a)
    return 0


def cmd_monitor(runs):
    cs = chains(runs)
    if not cs: print('no chain has run here (%s)' % runs); return 1
    c = cs[-1]; log = os.path.join(c, 'chain.log')
    for l in last_lines(log, 40): print(l)
    if not alive(c):
        print('-- the chain is not running (status %s)%s' % (state(c), ('; send ' + read(c, 'archive')) if read(c, 'archive') else ''))
        if state(c) in ('running', 'stopping'): print('-- ' + unfinished(c))
        return 0
    print('-- following %s (Ctrl-C stops the watching, not the chain)' % log)
    try:
        with open(log, 'rb') as f:
            f.seek(0, 2); quiet = 0
            while True:
                b = f.read()
                if b: sys.stdout.write(b.decode(errors='replace')); sys.stdout.flush()
                else:
                    time.sleep(2); quiet += 1
                    if quiet % 5 == 0 and not alive(c):
                        b = f.read()
                        if b: sys.stdout.write(b.decode(errors='replace'))
                        break
        print('-- the chain has ended: status %s%s' % (state(c), ('; send ' + read(c, 'archive')) if read(c, 'archive') else ''))
        if state(c) in ('running', 'stopping'): print('-- ' + unfinished(c))
    except KeyboardInterrupt:
        print('\n-- stopped watching; the chain goes on')
    return 0


def cmd_stop(runs):
    cs = chains(runs)
    if cs and state(cs[-1]) == 'paused':                      # 750: a paused chain ended and packed
        c = cs[-1]; print('stopping the paused chain %s: %s' % (os.path.basename(c), read(c, 'line')))
        remote('stop', c); pack(c, 'stopped'); print('  stopped; send %s' % read(c, 'archive')); return 0
    if not cs or not alive(cs[-1]):
        print('no chain is running here'); return 0
    c = cs[-1]
    write(c, 'status', 'stopping\n' + '\n'.join(read(c, 'status').splitlines()[1:]))
    print('stopping chain %s: %s' % (os.path.basename(c), read(c, 'line')))
    for sig, wait in ((signal.SIGTERM, 60), (signal.SIGKILL, 10)):
        procs = members(c)
        if not procs: break
        for pid, a in procs:
            try: os.kill(pid, sig)
            except OSError: pass
        t = time.time()
        while time.time() - t < wait and members(c): time.sleep(1)
    left = members(c)
    if left: print('  still alive after KILL: %s' % ', '.join(str(p) for p, a in left))
    remote('stop', c)
    if not read(c, 'archive') or state(c) == 'stopping':
        pack(c, 'stopped')
    print('  stopped; send %s' % read(c, 'archive'))
    return 0


def cmd_pause(runs):
    cs = chains(runs)
    if cs and state(cs[-1]) == 'paused':
        print('chain %s is paused already - resume: sh lab/evolve/next-run.sh; end it: sh lab/evolve/next-run.sh stop' % os.path.basename(cs[-1]))
        return 0
    if not cs or not alive(cs[-1]):
        print('no chain is running here'); return 0
    c = cs[-1]
    if not experiments_only(c):
        print('chain %s runs a seed - pause is for a chain of experiments; stop it instead (a seed run resumes from its '
              'database at the next start of the same seed)' % os.path.basename(c)); return 1
    write(c, 'status', 'pausing\n' + '\n'.join(read(c, 'status').splitlines()[1:]))
    print('pausing chain %s: %s' % (os.path.basename(c), read(c, 'line')))
    lp = read(c, 'remote/launch.pid'); t = time.time()       # the remote lines being copied and started: let them start
    while lp.isdigit() and os.path.exists('/proc/' + lp) and time.time() - t < int(os.environ.get('PAUSE_WAIT', '600')):
        time.sleep(2)
    for sig, wait in ((signal.SIGTERM, 60), (signal.SIGKILL, 10)):
        procs = members(c)
        if not procs: break
        for pid, a in procs:
            try: os.kill(pid, sig)
            except OSError: pass
        t = time.time()
        while time.time() - t < wait and members(c): time.sleep(1)
    left = members(c)
    if left: print('  still alive after KILL: %s' % ', '.join(str(p) for p, a in left))
    write(c, 'paused-at', '%d' % time.time())
    write(c, 'status', 'paused\n' + '\n'.join(read(c, 'status').splitlines()[1:]))
    done, n = steps_done(c), len(line_steps(c))
    note_step(c, 'paused: %s UTC - %d of %d steps done%s' % (time.strftime('%Y-%m-%d %H:%M', time.gmtime()), done, n,
              ', the step cut short runs again' if done < n else ''))
    lines = [os.path.basename(os.path.dirname(u)) for u in sorted(glob.glob(os.path.join(c, 'remote', '*', 'until')))]
    print('  paused - %d of %d steps done; %s' % (done, n, ('the remote lines left running: %s' % ', '.join(lines)) if lines
          else 'no remote line had started (they start at the resume)'))
    print('  resume: sh lab/evolve/next-run.sh   (the same bundle; the chain goes on where it stopped)')
    print('  or end it and pack it: sh lab/evolve/next-run.sh stop')
    return 0


def cmd_resume(runs, head, line):
    cs = chains(runs)
    if not cs or state(cs[-1]) != 'paused': return 1
    c = cs[-1]
    if read(c, 'head') != head or read(c, 'line') != line.strip():
        sys.stderr.write('next-run: chain %s was paused at %s with "%s" - this start is %s with "%s": not a resume. '
                         'The paused chain packed as stopped, its remote lines ended:\n' % (os.path.basename(c), read(c, 'head'),
                         read(c, 'line'), head, line.strip()))
        remote('stop', c); a = pack(c, 'stopped')
        sys.stderr.write('next-run:     %s - send it with the next one\n' % a)
        return 1
    rest = remaining(c); now = time.time()
    try: p = float(read(c, 'paused-at') or now)
    except ValueError: p = now
    tot = int(float(read(c, 'paused-seconds') or 0)) + max(0, int(now - p))
    write(c, 'paused-seconds', '%d' % tot)                     # repeat-fits.sh: the laptop's window moved by the pauses
    try: os.remove(os.path.join(c, 'paused-at'))
    except OSError: pass
    note_step(c, 'resumed: %s UTC after %d min paused (%d in all) - %d of %d steps done, %s' % (
        time.strftime('%Y-%m-%d %H:%M', time.gmtime()), (now - p) / 60, tot / 60, steps_done(c), len(line_steps(c)),
        ('%d to go' % len(rest)) if rest else 'only the pack to make'))
    write(c, 'sid', ''); write(c, 'status', 'running')
    print(c); print(' then '.join(rest))
    return 0


def cmd_finish(chain):
    st = 'done-some-failed' if any(l.startswith('FAILED') for l in read(chain, 'steps').splitlines()) else 'done'
    print('next-run: every step of the chain done before the pause - packed now (%s), the remote lines waited for' % st)
    a = pack(chain, st); print('next-run: send %s' % a)
    return 0


# ---- next-run.sh's

REMOTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'remote-checks.sh')


def remote(cmd, chain, nowait=False):
    """Iteration 315: the remote checks' end - gathered before the one archive, stopped with the chain."""
    if os.path.isdir(os.path.join(chain, 'remote')) and os.path.exists(REMOTE):
        subprocess.run(['sh', REMOTE, cmd, chain] + (['nowait'] if nowait else []))


# What the archive leaves out (Iteration 541): the copies sent to the remotes - the repository bundle and the prebuilt
# binaries - nine or ten MB of a 23 MB archive, none of it a record: the repository is the repository, a build remakes
# the binaries. tools/clean-runs.sh removes them from a finished chain's directory.
NOT_PACKED = ('remote/repo.bundle', 'remote/*/bins.tar.gz')


def packed(info):
    """tarfile's filter for the archive: None for a copy sent to the remotes, the entry otherwise."""
    rel = info.name.split('/', 1)[1] if '/' in info.name else ''
    return None if any(fnmatch.fnmatch(rel, p) for p in NOT_PACKED) else info


def pack(chain, status):
    """The one archive: everything in the chain directory, whatever happened - but the copies sent to the remotes."""
    runs = os.path.dirname(chain)
    remote('gather', chain, nowait=status in ('stopped', 'interrupted'))
    head = read(chain, 'head') or 'unknown'
    rest = read(chain, 'status').splitlines()[1:]
    write(chain, 'status', '\n'.join([status] + rest))
    name = 'forth-vm-evolution-chain-%s-%s-%s%s.tar.gz' % (head, socket.gethostname().split('.')[0],
                                                          time.strftime('%Y%m%d-%H%M%S', time.gmtime()),
                                                          '' if status == 'done' else '-' + status)
    final = os.path.join(runs, name); part = final + '.partial'
    # Iteration 718 (the owner: every setting restored when the run exits): the perf hold's log and the setting now, after
    # the chain's last measurement - the processing checks the value is the one the chain started with
    try:
        lg = os.path.join(runs, 'perf-hold.log')
        if os.path.exists(lg): shutil.copy(lg, os.path.join(chain, 'perf-hold.log'))
        write(chain, 'perf.txt', 'kernel.perf_event_paranoid at the pack: %s\n' % open('/proc/sys/kernel/perf_event_paranoid').read().strip())
    except OSError: pass
    with tarfile.open(part, 'w:gz') as t:
        for n in sorted(os.listdir(chain)):
            if n.endswith('.new'): continue
            t.add(os.path.join(chain, n), arcname=os.path.join(os.path.basename(chain), n), filter=packed)
    os.replace(part, final)
    write(chain, 'archive', final)
    return final


def cmd_pack(chain, status):
    print(STEP_PREFIX + 'the chain packed (%s) - send %s' % (status, pack(chain, status)))
    return 0


def evolution_progress(repo):
    # next-run.sh appends the evolution's output to evolve.log at the clone's top (Iteration 313's
    # ticker read build/evolve/'s, and said "no generation yet" through a whole run)
    lines = last_lines(os.path.join(repo, 'evolve.log'), 200) or last_lines(os.path.join(repo, 'build/evolve/evolve.log'), 200)
    gen = next((l.strip() for l in reversed(lines) if l.strip().startswith('generation ')), '')
    try:
        with open(os.path.join(repo, 'build/evolve/db.jsonl'), 'rb') as f: n = sum(1 for _ in f)
    except OSError: n = 0
    return gen, n


def machine():
    """Iteration 701: what the machine was doing, beside each progress line - seed 94's stall (93 minutes at generation
    44: runs timed out, compiles past cc's 60 s CPU limit, the 300 s ticks 25-70 s late) left no trace of why. The load,
    the memory free and the swap used, the cores' mean clock, the hottest zone, AC or battery - each where Linux has it."""
    import glob
    def rd(p):
        try:
            with open(p) as f: return f.read()
        except OSError: return None
    out = []
    l = rd('/proc/loadavg')
    if l: out.append('load %s' % l.split()[0])
    try:
        m = {k: int(v.split()[0]) for k, v in (x.split(':', 1) for x in (rd('/proc/meminfo') or '').splitlines() if ':' in x)}
        out.append('%.1f GB free, swap %.1f GB' % (m['MemAvailable'] / 1048576, (m['SwapTotal'] - m['SwapFree']) / 1048576))
    except (KeyError, ValueError): pass
    f = [int(x) for x in map(rd, glob.glob('/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq')) if x and x.strip().isdigit()]
    if f: out.append('%.2f GHz' % (sum(f) / len(f) / 1e6))
    t = [int(x) for x in map(rd, glob.glob('/sys/class/thermal/thermal_zone*/temp')) if x and x.strip().lstrip('-').isdigit()]
    if t: out.append('%d C' % (max(t) // 1000))
    for d in sorted(glob.glob('/sys/class/power_supply/*')):
        if (rd(d + '/type') or '').strip() == 'Mains' and rd(d + '/online') is not None:
            out.append('AC' if rd(d + '/online').strip() == '1' else 'battery'); break
    return ', '.join(out)


def cmd_ticker(pid, until, every=300):
    every = int(os.environ.get('TICK_EVERY', every))      # a test's shorter interval
    repo = os.getcwd()
    while True:
        t0 = time.monotonic()
        for _ in range(every):
            time.sleep(1)
            if not os.path.exists('/proc/%d' % pid): return 0
        late = time.monotonic() - t0 - every       # 701: a tick late by a tenth or more - the machine stalled
        label = os.environ.get('TICK_LABEL')      # 707: an experiment step's - no evolution to report
        gen, n = (None, 0) if label else evolution_progress(repo)
        left = ''
        if until > 0:
            m = max(0, int((until - time.time()) / 60))
            left = ', the evolution stops in %d h %02d min' % (m // 60, m % 60)
        mc = machine()
        what = '%s running' % label if label else '%s, %d designs in the database' % (gen or 'no generation yet', n)
        print('%sprogress %s - %s%s%s%s' % (STEP_PREFIX, time.strftime('%H:%M:%S', time.gmtime()), what, left,
              '; the machine: ' + mc if mc else '', '; the tick %d s late' % late if late > every / 10 else ''), flush=True)


def cmd_recover(runs, repo):
    code = 0
    for c in chains(runs):
        if state(c) in ('running', 'pausing') and not alive(c) and resumable(c):   # 750: kept, to resume
            try: t = os.path.getmtime(os.path.join(c, 'chain.log'))
            except OSError: t = time.time()
            write(c, 'paused-at', '%d' % t)
            write(c, 'status', 'paused\n' + '\n'.join(read(c, 'status').splitlines()[1:]))
            note_step(c, 'paused: %s UTC - it ended without finishing (a crash or the power?), %d of %d steps done' % (
                time.strftime('%Y-%m-%d %H:%M', time.gmtime(t)), steps_done(c), len(line_steps(c))))
            print('next-run: chain %s (%s) ended without finishing - a crash or the power? Kept as paused: the same bundle\'s '
                  'start goes on with it (%d of %d steps done); sh lab/evolve/next-run.sh stop packs it instead' % (
                  os.path.basename(c), read(c, 'line'), steps_done(c), len(line_steps(c))))
            continue
        if state(c) in ('running', 'stopping', 'pausing') and not alive(c):
            a = pack(c, 'interrupted')
            print('next-run: chain %s (%s) ended without finishing - a crash or the power? Its logs and packs, '
                  'archived: %s' % (os.path.basename(c), read(c, 'line'), a))
    try: names = os.listdir(runs)
    except OSError: names = []
    for n in names:
        if n.endswith('.partial'):
            os.remove(os.path.join(runs, n)); print('next-run: removed %s - an archive never finished' % n)
    try:
        out = subprocess.run(['find', repo, '-xdev', '-uid', '0'], capture_output=True, text=True).stdout.split()
    except OSError: out = []
    if out:
        print('next-run: %d files in %s belong to root - an earlier root helper left them:' % (len(out), repo))
        for p in out[:10]: print('    %s' % p)
        code = 3
    return code


def main(a):
    if len(a) >= 2 and a[0] == 'status': return cmd_status(a[1])
    if len(a) >= 2 and a[0] == 'monitor': return cmd_monitor(a[1])
    if len(a) >= 2 and a[0] == 'stop': return cmd_stop(a[1])
    if len(a) >= 2 and a[0] == 'pause': return cmd_pause(a[1])
    if len(a) >= 2 and a[0] == 'paused':                    # 751: next-run.sh pulls nothing while a chain is paused
        cs = chains(a[1]); return 0 if cs and state(cs[-1]) == 'paused' else 1
    if len(a) >= 4 and a[0] == 'resume': return cmd_resume(a[1], a[2], a[3])
    if len(a) >= 2 and a[0] == 'finish': return cmd_finish(a[1])
    if len(a) >= 3 and a[0] == 'pack': return cmd_pack(a[1], a[2])
    if len(a) >= 2 and a[0] == 'ticker': return cmd_ticker(int(a[1]), int(a[2]) if len(a) > 2 else 0)
    if len(a) >= 3 and a[0] == 'recover': return cmd_recover(a[1], a[2])
    if len(a) >= 2 and a[0] == 'alive':
        cs = chains(a[1]); return 0 if cs and alive(cs[-1]) else 1
    print(__doc__); return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
