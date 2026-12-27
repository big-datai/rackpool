"""Runs the real probe and job scripts through a fake `ssh` that gives each host its own HOME."""
import json, os, pathlib, shlex, shutil, signal, subprocess, sys, tempfile, time, unittest

RACK = str(pathlib.Path(__file__).with_name("rack").resolve())
SHIM = '''#!/bin/sh
while [ "$1" = -o ]; do shift 2; done
host=$1; shift
[ -d "$FARM/$host" ] || { echo "ssh: connect to host $host: refused" >&2; exit 255; }
export HOME="$FARM/$host" SHELL=/bin/sh; cd "$HOME"
exec sh -c "$*"
'''
MAC = {"uname": "echo Darwin",
       "sysctl": 'case $2 in hw.ncpu) echo 12;; hw.memsize) echo 34359738368;; vm.pagesize) echo 4096;; esac',
       # used = (anonymous - purgeable + wired + compressor) * 4 KB; default 16 GB of 32
       "vm_stat": 'echo "Anonymous pages: ${ANON:-2194304}."; echo "Pages purgeable: 100000."; echo "Pages wired down: 1000000."; echo "Pages occupied by compressor: 1100000."',
       "pmset": '''echo "Now drawing from '${POWER:-AC Power}'"''',
       "top": '''echo "CPU usage: 9.0% user, 90.0% sys, 1.0% idle"
echo "CPU usage: 10.0% user, 10.0% sys, 80.0% idle"
echo "CPU usage: 20.0% user, 10.50% sys, ${IDLE:-69.50}% idle"'''}


class Rack(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup)
        self.d = pathlib.Path(self.t.name); (self.d / "bin").mkdir(); self.farm = self.d / "farm"
        self.exe(self.d / "bin/ssh", SHIM)
        self.env = {**os.environ, "PATH": f"{self.d}/bin:{os.environ['PATH']}", "FARM": str(self.farm),
                    "RACK_HOSTS": str(self.d / "hosts"), "GIT_CONFIG_GLOBAL": "/dev/null", "HOME": str(self.d / "home")}; (self.d / "home").mkdir()
        self.repo = self.d / "repo"; self.repo.mkdir()
        (self.repo / "f").write_text("one")
        self.sh("git init -q && git add . && git -c user.name=t -c user.email=t@t commit -qm x")

    def exe(self, p, s): p.write_text(s); p.chmod(0o755)
    def sh(self, c): subprocess.run(c, shell=True, check=True, cwd=self.repo, env=self.env)
    def hosts(self, *up, down=()):
        for h in up: (self.farm / h).mkdir(parents=True)
        (self.d / "hosts").write_text("\n".join([*up, *down]) + "\n# comment\n")
    def rack(self, *a, **e):
        return subprocess.run([sys.executable, RACK, "--min-idle", "0", "--mem", "0.1", "--disk", "0", *a],
                              cwd=self.repo, env={**self.env, **e}, capture_output=True, text=True, timeout=240)

    def mac(self, *args, **e):
        """Run the macOS branch of the probe against fake macOS commands."""
        self.hosts("mac"); b = self.d / "macbin"; b.mkdir()
        for k, v in MAC.items(): self.exe(b / k, "#!/bin/sh\n" + v)
        # the probe puts system dirs first, so swap that line for the fakes
        src = pathlib.Path(RACK).read_text().replace("PATH=/usr/bin:/bin:/usr/sbin:/sbin:$PATH", f"PATH={b}:$PATH")
        self.exe(self.d / "rack-mac", src)
        return subprocess.run([sys.executable, self.d / "rack-mac", "--disk", "0", *args],
                              cwd=self.repo, env={**self.env, **e}, capture_output=True, text=True)

    def test_mac_probe(self):
        out = self.mac("status").stdout
        for want in ("12", "30%", "50%", "ready"): self.assertIn(want, out)
    def test_mac_battery_rejected(self):
        self.assertEqual(self.mac("pick", POWER="Battery Power").returncode, 75)
    def test_mac_busy_cpu_rejected(self): self.assertEqual(self.mac("pick", IDLE="10.0").returncode, 75)
    def test_mac_low_memory_rejected(self): self.assertEqual(self.mac("pick", ANON="6000000").returncode, 75)

    def test_down_host_is_reported_and_skipped(self):
        self.hosts("a", down=["dead"])
        self.assertIn("DOWN", self.rack("status").stdout)
        self.assertEqual(self.rack("pick").stdout.strip(), "a")
    def test_all_down(self):
        self.hosts(down=["dead"]); self.assertEqual(self.rack("run", "--", "true").returncode, 75)
    def test_runs_commit_not_working_tree(self):
        self.hosts("a"); (self.repo / "f").write_text("dirty")
        r = self.rack("run", "--", "cat f")
        self.assertEqual((r.returncode, r.stdout), (0, "one"), r.stderr); self.assertIn("WARNING", r.stderr)
    def test_exit_code_quoting_and_cleanup(self):
        self.hosts("a")
        self.assertEqual(self.rack("run", "--", "exit 7").returncode, 7)
        self.assertEqual(self.rack("run", "--", "echo", "a b", "$HOME;'x").stdout, "a b $HOME;'x\n")
        self.assertEqual(list((self.farm / "a/.rack/work").iterdir()), [])
    def bg(self, cmd):
        return subprocess.Popen([sys.executable, RACK, "--min-idle", "0", "--mem", "0.1", "--disk", "0", "run", "--", cmd],
                                cwd=self.repo, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    def wait_for(self, p):
        for _ in range(900):
            if p.exists(): return
            time.sleep(.1)
        self.fail(f"{p} never appeared")
    def gone(self, pid):
        """The job whose process id is in this file stops, long before its sleep would end."""
        for _ in range(600):
            try: os.kill(int(pid.read_text()), 0)
            except ProcessLookupError: return
            time.sleep(.1)
        self.fail("the job is still running")
    def test_full_worker_refuses(self):
        self.hosts("a"); n = max(1, os.cpu_count() // 4); flags = [self.d / f"s{i}" for i in range(n)]
        jobs = []
        for f in flags: jobs.append(self.bg(f"touch {f}; sleep 600")); self.wait_for(f)
        r = self.rack("run", "--", "true")
        for j in jobs: j.send_signal(signal.SIGINT)
        for j in jobs: j.communicate(timeout=90)
        self.assertEqual(r.returncode, 75); self.assertIn("no free slot", r.stderr)
        self.assertEqual(self.rack("run", "--", "true").returncode, 0)  # slot came back
    def test_killed_caller_stops_remote_job(self):
        self.hosts("a"); pid = self.d / "pid"
        j = self.bg(f"echo $$ > {pid}; sleep 600"); self.wait_for(pid); time.sleep(.2)
        j.kill(); j.communicate(timeout=90)   # SIGKILL: no chance to clean up locally
        for _ in range(600):
            if not list((self.farm / "a/.rack/work").iterdir()): break
            time.sleep(.1)
        self.assertEqual(list((self.farm / "a/.rack/work").iterdir()), [])
        self.gone(pid)

    # --- auto: --busy 101 = never busy, --busy 0 = always busy -------------------------
    def auto(self, cmd, *opts, cwd=None, **e):
        """Local Mac looks busy, workers look idle."""
        src = pathlib.Path(RACK).read_text().replace("if cpu >= a.busy", "if local: return 'test: busy'\n    if cpu >= a.busy")
        self.exe(self.d / "rack-busy", src)
        return subprocess.run([sys.executable, self.d / "rack-busy", "--disk", "0", "auto", "--busy", "101", "--wait", "0", *opts, "--", cmd],
                              cwd=cwd or self.repo, env={**self.env, **e}, capture_output=True, text=True, timeout=240)
    def test_auto_stays_local_when_idle(self):
        self.hosts("a"); r = self.rack("auto", "--busy", "101", "--near", "101", "--", "pwd; exit 4")
        self.assertEqual((r.returncode, r.stdout.strip()), (4, str(self.repo.resolve())), r.stderr)
    def test_auto_all_busy_falls_back_here(self):
        self.hosts("a"); r = self.rack("auto", "--busy", "0", "--wait", "0", "--", "echo hi")
        self.assertEqual((r.returncode, r.stdout), (0, "hi\n")); self.assertIn("running here anyway", r.stderr)
    def test_auto_remote_round_trip(self):
        self.hosts("a"); (self.repo / ".gitignore").write_text("dist\nsecret\n"); (self.repo / "sub").mkdir()
        (self.repo / "f").write_text("edited"); (self.repo / "sub/new").write_text("untracked"); (self.repo / "secret").write_text("s")
        before = subprocess.run("git status --porcelain; git rev-parse HEAD", shell=True, cwd=self.repo, capture_output=True).stdout
        r = self.auto("cat ../f new; ls ../secret 2>/dev/null; pwd; echo gen > made; echo fixed > ../f; mkdir ../dist; echo js > ../dist/b.js; exit 5", cwd=self.repo / "sub")
        self.assertEqual(r.returncode, 5, r.stderr); self.assertIn("running on a", r.stderr)
        self.assertEqual(r.stdout, f"editeduntracked{self.repo.resolve()}/sub\n")  # worker path shown as ours, secret not sent
        self.assertEqual([(self.repo / p).read_text() for p in ("f", "sub/made", "dist/b.js")], ["fixed\n", "gen\n", "js\n"])
        self.assertEqual(before, subprocess.run("rm -r sub/made dist; git status --porcelain; git rev-parse HEAD", shell=True, cwd=self.repo, capture_output=True).stdout)
        self.assertEqual(list((self.farm / "a/.rack/out").iterdir()), [])
        self.assertEqual(subprocess.run("git for-each-ref refs/rack", shell=True, cwd=self.repo, capture_output=True).stdout, b"")
    def test_auto_never_overwrites_concurrent_edit(self):
        self.hosts("a"); r = self.auto(f"echo mine > {self.repo}/f; echo theirs > f")
        self.assertEqual(r.returncode, 74); self.assertEqual((self.repo / "f").read_text(), "mine\n")
        self.assertEqual(len(list((self.repo / ".git/rack").glob("*.patch"))), 1)
    def test_auto_deletes_and_no_stale_files(self):
        self.hosts("a"); self.assertEqual(self.auto("echo x > stale; rm f").returncode, 0)
        self.assertFalse((self.repo / "f").exists()); (self.repo / "stale").unlink()
        self.assertEqual(self.auto("ls").stdout, "")
    def test_auto_installs_deps_once(self):
        self.hosts("a"); (self.repo / ".gitignore").write_text("node_modules\n"); (self.repo / "package-lock.json").write_text("{}")
        self.sh("git add . && git -c user.name=t -c user.email=t@t commit -qm l"); (self.repo / "node_modules").mkdir()
        self.exe(self.d / "bin/npm", f"#!/bin/sh\necho x >> {self.d}/installs; mkdir -p node_modules; exit ${{NPMRC:-0}}\n"); self.exe(self.d / "bin/node", "#!/bin/sh\necho v1\n")
        prof = (self.farm / "a/.profile"); prof.write_text(f"PATH={self.d}/bin:$PATH\n")
        for _ in range(2): self.assertEqual(self.auto("test -d node_modules").returncode, 0)
        self.assertEqual((self.d / "installs").read_text(), "x\n")
        (self.repo / "package-lock.json").write_text("{ }")
        r = self.auto("echo ran", NPMRC="1"); self.assertEqual((r.returncode, r.stdout), (0, "ran\n"))  # setup broke -> runs here
        self.assertIn("could not take the job", r.stderr)
    def test_auto_worktrees_share_worker_copy(self):
        self.hosts("a"); self.sh("git worktree add -q ../wt"); self.auto("true"); self.assertEqual(self.auto("cat f", cwd=self.d / "wt").stdout, "one")
        self.assertEqual(len(list((self.farm / "a/.rack/repos").iterdir())), 1)
    def test_auto_kill_stops_remote(self):
        self.hosts("a"); self.auto("true"); pid = self.d / "pid"
        j = subprocess.Popen([sys.executable, self.d / "rack-busy", "--disk", "0", "auto", "--busy", "101", "--", f"echo $$ > {pid}; sleep 600"], cwd=self.repo, env=self.env, stderr=subprocess.DEVNULL)
        self.wait_for(pid); time.sleep(.3); j.kill(); j.wait()
        self.gone(pid)

    def where(self): return [l.split("\t")[1] for l in self.rack("log").stdout.strip().splitlines()]
    def test_over_limit_goes_round_robin(self):
        self.hosts("a", "b", "c")
        for _ in range(5): self.assertEqual(self.rack("auto", "--busy", "101", "--near", "-1", "--", "TOKEN=abc true").returncode, 0)
        self.assertEqual(self.where(), ["a", "b", "c", "a", "b"]); self.assertNotIn("abc", self.rack("log").stdout)
    def test_round_robin_skips_dead_and_falls_back_here(self):
        self.hosts("a", "c", down=["b"])
        for _ in range(3): self.rack("auto", "--busy", "101", "--near", "-1", "--", "true")
        self.assertEqual(self.where(), ["a", "c", "a"]); (self.d / "hosts").write_text("b\n")
        self.assertEqual(self.rack("auto", "--busy", "101", "--near", "-1", "--", "true").returncode, 0); self.assertEqual(self.where()[-1], "here")
    def test_on_pins_the_machine(self):
        self.hosts("a", "b"); (self.repo / ".gitignore").write_text("cfg\n"); (self.repo / "cfg").write_text("k")
        for h in ("a", "b"):
            r = self.rack("auto", "--busy", "101", "--on", h, "--send", "cfg", "--", 'cat cfg; basename "$HOME"')
            self.assertEqual((r.returncode, r.stdout), (0, f"k{h}\n"), r.stderr)
        self.assertEqual((self.repo / "cfg").read_text(), "k")
    def test_only_out_limits_what_comes_back(self):
        self.hosts("a"); (self.repo / ".gitignore").write_text("build\n")
        cmd = "echo changed > f; mkdir -p build/tmp build/apk; echo big > build/tmp/x; echo app > build/apk/a.apk"
        self.assertEqual(self.rack("auto", "--busy", "101", "--on", "a", "--only-out", "--out", "build/apk", "--", cmd).returncode, 0)
        self.assertTrue((self.repo / "build/apk/a.apk").exists()); self.assertFalse((self.repo / "build/tmp").exists()); self.assertEqual((self.repo / "f").read_text(), "one")
    def test_on_never_runs_elsewhere(self):
        self.hosts("a", down=["dead"]); flag = self.d / "ran"
        for extra in (["--on", "dead"], ["--on", "a", "--busy", "0"], ["--on", "nosuch"]):
            r = self.rack("auto", "--busy", "101", "--wait", "0", *extra, "--", f"touch {flag}")
            self.assertEqual(r.returncode, 75, r.stderr); self.assertFalse(flag.exists())
    # --- job manager ----------------------------------------------------------------
    def routes(self, **jobs):
        for r in jobs.values(): r.setdefault("disk", 0); r.setdefault("busy", 101)
        (self.repo / "rack.json").write_text(json.dumps({"jobs": jobs}))
    def job(self, *a): return self.rack("submit", *a)
    def test_job_runs_on_its_machine_and_reports(self):
        self.hosts("a", "b"); self.routes(t={"on": ["b"], "run": 'echo "hi $WHO from $(basename "$HOME")"; exit 6', "params": ["WHO"]})
        r = self.job("t", "WHO=x'y", "--by", "thread-1"); self.assertEqual(r.returncode, 0, r.stderr); i = r.stdout.strip()
        w = self.rack("wait", i, "--timeout", "200"); self.assertEqual(w.returncode, 6, w.stdout); self.assertIn("hi x'y from b", w.stdout)
        l = self.rack("jobs").stdout; self.assertIn("failed", l); self.assertIn("thread-1", l)
    def test_job_uses_code_as_submitted(self):
        self.hosts("a"); go = self.d / "go"; self.routes(slow={"on": ["a"], "run": f"cat f; while [ ! -e {go} ]; do sleep .1; done"})
        i = self.job("slow").stdout.strip(); (self.repo / "f").write_text("later"); go.touch()
        self.assertIn("one", self.rack("wait", i, "--timeout", "200").stdout)
    def test_job_same_code_is_not_run_twice(self):
        self.hosts("a"); go = self.d / "go"; self.routes(s={"on": ["a"], "run": f"while [ ! -e {go} ]; do sleep .1; done"})
        a, b = self.job("s"), self.job("s"); self.assertEqual(a.stdout, b.stdout); self.assertIn("already under way", b.stderr); go.touch()
        self.assertEqual(self.rack("wait", a.stdout.strip(), "--timeout", "200").returncode, 0)
    def test_job_wait_timeout_and_cancel(self):
        self.hosts("a"); pid = self.d / "pid"; self.routes(s={"on": ["a"], "run": f"echo $$ > {pid}; sleep 600"})
        i = self.job("s").stdout.strip(); self.wait_for(pid); time.sleep(.3)
        self.assertEqual(self.rack("wait", i, "--timeout", "0").returncode, 99)
        self.rack("cancel", i); self.assertIn("cancelled", self.rack("jobs").stdout)
        self.gone(pid)
    def test_jobs_wait_in_order_for_a_machine(self):
        self.hosts("a"); out, go = self.d / "order", self.d / "go"   # mem: so much per job that any machine has one slot
        self.routes(**{k: {"on": ["a"], "mem": 1e6, "run": f"echo {k} >> {out}; while [ ! -e {go} ]; do sleep .1; done"} for k in ("j1", "j2", "j3")})
        ids = [self.job(k).stdout.strip() for k in ("j1", "j2", "j3")]; go.touch()
        for i in ids: self.assertEqual(self.rack("wait", i, "--timeout", "200").returncode, 0)
        self.assertEqual(out.read_text().split(), ["j1", "j2", "j3"])
    def test_where_answers_before_submitting(self):
        self.hosts("a", down=["dead"]); self.routes(s={"on": ["a", "dead"], "run": "sleep 600"}, d={"on": ["dead"], "run": "true"})
        r = self.rack("where", "s"); self.assertEqual(r.returncode, 0, r.stderr); self.assertRegex(r.stdout, r"(?m)^a +free .*queued: 0"); self.assertRegex(r.stdout, r"(?m)^dead +offline")
        self.assertEqual(self.rack("where", "d").returncode, 1)
        i = self.job("s").stdout.strip()
        for _ in range(600):
            if " running " in self.rack("jobs").stdout: break
            time.sleep(.1)
        r = self.rack("where", "s"); self.assertIn("running: s", r.stdout); self.rack("cancel", i)
    def lib(self):
        import importlib.machinery, importlib.util
        l = importlib.machinery.SourceFileLoader("rackmod", RACK); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("rackmod", l)); sys.dont_write_bytecode = True; l.exec_module(m)
        m.JOBS = self.d / "jobs"; return m
    def test_high_priority_goes_first(self):
        self.hosts("a"); out = self.d / "order"
        go = self.d / "go"
        self.routes(**{k: {"on": ["a"], "mem": 1e6, "run": f"echo {k} >> {out}; while [ ! -e {go} ]; do sleep .1; done"} for k in ("j1", "j2", "j3", "j4")})
        ids = [self.job("j1").stdout.strip()]; self.wait_for(out)
        ids += [self.job("j2", "--priority", "low").stdout.strip(), self.job("j3").stdout.strip(), self.job("j4").stdout.strip()]
        self.assertIn("high", self.rack("priority", ids[3], "high").stdout); go.touch()
        for i in ids: self.assertEqual(self.rack("wait", i, "--timeout", "200").returncode, 0)
        self.assertEqual(out.read_text().split(), ["j1", "j4", "j3", "j2"])
    def test_why_shows_job_apps_and_totals(self):
        self.hosts("a"); self.routes(s={"on": ["a"], "run": "sleep 600", "priority": "high"}); i = self.job("s", "--by", "me").stdout.strip()
        for _ in range(600):
            if " running " in self.rack("jobs").stdout: break
            time.sleep(.1)
        r = self.rack("why"); self.assertRegex(r.stdout, r"a: .* cores \(\d+ threads\), memory [\d.]+ of \d+ GB, disk \d+ GB free of \d+"); self.assertIn("job   s, high priority", r.stdout); self.assertIn("Nothing looks stuck", r.stdout)
        d = json.loads(self.rack("why", "--json").stdout); self.assertEqual(d["attention"], []); self.assertIn("apps", d["machines"][1]); self.rack("cancel", i)
    def test_suspicious_jobs(self):
        m = self.lib(); now = 1_000_000.0
        def j(i, **k): (m.JOBS / i).mkdir(parents=True); (m.JOBS / i / "log").write_text(""); os.utime(m.JOBS / i / "log", (now - k.pop("quiet_for", 0),) * 2); return {"id": i, "name": "n", "state": "running", "host": "a", "on": ["a"], "by": "t", "submitted": now - 9000, "started": now - 9000, **k}
        kinds = lambda *js: [x["kind"] for x in m.suspects([], list(js), [], now)]
        done = j("0", state="passed", started=now - 20000, ended=now - 19700)
        self.assertEqual(kinds(j("1", started=now - 700), done), [])            # a bit slower than its usual 5 min
        self.assertEqual(kinds(j("2", started=now - 1000), done), ["slow"])
        self.assertEqual(kinds(j("3", started=now - 1000, name="new")), [])       # no history yet
        self.assertEqual(kinds(j("4", quiet_for=1000, started=now - 1100)), ["stuck"])
        self.assertEqual(kinds(j("5", quiet_for=1000, started=now - 1100, quiet=30)), [])
        self.assertEqual(kinds(j("6", name="lowjob", prio="low", started=now - 60), j("7", state="queued", host=None, prio="high", submitted=now - 60)), ["priority"])
        self.assertEqual(kinds(j("8", state="queued", host=None, submitted=now - 60)), [])
    def test_suspicious_programs(self):
        m = self.lib(); now = 1_000_000.0; key = "7 App"
        def look(mb, cpu=5, app="App", age=100, end=None):
            hist = [{"t": now - 3600 + 300 * i, "m": {"a": {f"7 {app}": [v, cpu]}}} for i, v in enumerate(mb)]
            return [x["kind"] for x in m.suspects([{"host": "a", "procs": [{"pid": 7, "app": app, "mb": end or mb[-1], "cpu": cpu, "age": age}]}], [], hist, now)]
        self.assertEqual(look([1000 + 200 * i for i in range(12)]), ["leak"])
        self.assertEqual(look([3000] * 12), [])
        self.assertEqual(look([1000, 3000, 900, 2800] * 3), [])                  # up and down is normal use
        self.assertEqual(look([500] * 12, cpu=99), ["hot"])
        self.assertEqual(look([2000], app="node", age=90000), ["old"]); self.assertEqual(look([2000], app="node", age=600), [])
    def test_app_helpers_count_as_one_app(self):
        m = self.lib(); n = m.parse("cores=8\nphys=4\nmem_total=100\nmem_free=50\nac=1\nidle=9\ndisk_free=1\ndisk_total=9\nproc 1 01-02:03:04 1.0 2097152 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\nproc 2 05:00 30.0 1048576 /Applications/Google Chrome.app/Contents/Frameworks/X/Google Chrome Helper (Renderer).app/Contents/MacOS/Google Chrome Helper\nproc 3 00:09 2 1024 sh")
        self.assertEqual(n["procs"][0]["age"], 93784); self.assertEqual((n["phys"], n["disk_total"]), (4, 9))
        self.assertEqual([(x["app"], x["mb"]) for x in m.apps(n)], [("Google Chrome", 3072), ("sh", 1)])
    def hand(self, *args):
        """rack that reads each machine's process list from its ~/ps instead of ps, as on a Mac."""
        src = pathlib.Path(RACK).read_text()
        for x, y in (('[ "$(uname)" = Darwin ] || return 0', ":"), ("ps -A -o pid=,ppid=,pgid=,etime=,comm=", 'cat "$HOME/ps" 2>/dev/null'), ('ps -o args= -p "$p"', 'cat "$HOME/args"'), ("p.set_defaults(busy=80)", "p.set_defaults(busy=101)")):
            self.assertEqual(src.count(x), 1, x); src = src.replace(x, y)
        if not (self.d / "rack-hand").exists(): self.exe(self.d / "rack-hand", src)   # once: a running job reads this file too
        return subprocess.run([sys.executable, self.d / "rack-hand", "--min-idle", "0", "--mem", "0.1", "--disk", "0", *args], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=240)
    def test_hand_run_xcodebuild_makes_a_mac_busy(self):
        self.hosts("a", "b"); ps, args = self.farm / "a/ps", self.farm / "a/args"
        args.write_text("/Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild test -scheme X\n")
        mine = os.getpid(); by_hand = " 10 1 10 9:00 /bin/zsh\n 11 10 10 02:05 /Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild\n"
        ps.write_text(by_hand); self.routes(s={"on": ["a"], "run": "echo ran"})
        r = self.hand("status").stdout; self.assertRegex(r, r"(?m)^a .*xcodebuild not started by rack.*2 min.*process 11"); self.assertRegex(r, r"(?m)^b .*ready")
        r = self.hand("where", "s"); self.assertEqual(r.returncode, 1); self.assertRegex(r.stdout, r"(?m)^a +busy .*not started by rack")
        self.assertFalse(json.loads(self.hand("where", "s", "--json").stdout)[0]["free"]); self.assertIn("hand  xcodebuild", self.hand("why").stdout)
        self.assertEqual(self.hand("pick").stdout.strip(), "b")
        self.assertIn("running on b", self.hand("auto", "--busy", "101", "--near", "-1", "--", "true").stderr)
        r = self.hand("auto", "--on", "a", "--busy", "101", "--wait", "0", "--", "touch ran"); self.assertEqual(r.returncode, 75); self.assertIn("not started by rack", r.stderr)
        i = self.hand("submit", "s").stdout.strip(); w = self.hand("wait", i, "--timeout", "6"); self.assertEqual(w.returncode, 99, w.stdout); self.assertIn("queued", self.hand("jobs").stdout)
        args.write_text("xcodebuild -version\n"); self.assertEqual(self.hand("where", "s").returncode, 0)          # a question, not a build
        self.assertEqual(self.hand("wait", i, "--timeout", "200").returncode, 0)                                  # the queued job starts by itself
        args.write_text("xcodebuild build\n"); (self.farm / "a/.rack/run").mkdir(parents=True, exist_ok=True); mark = self.farm / f"a/.rack/run/{mine}"; mark.touch()
        ps.write_text(f" {mine} 1 {mine} 9:00 /bin/sh\n 20 {mine} {mine} 9:00 /bin/bash\n 21 20 20 01:00 /x/xcodebuild\n"); self.assertEqual(self.hand("where", "s").returncode, 0)   # rack's own
        ps.write_text(f" {mine} 1 {mine} 9:00 /bin/sh\n 21 {mine} 21 01:00 /x/xcodebuild\n" + by_hand); self.assertEqual(self.hand("where", "s").returncode, 1)  # rack's own and one by hand
        mark.unlink(); (self.farm / "a/.rack/run/999999").touch(); ps.write_text(" 21 999999 999999 01:00 /x/xcodebuild\n")
        self.assertEqual(self.hand("where", "s").returncode, 1); self.assertFalse((self.farm / "a/.rack/run/999999").exists())   # a leftover mark hides nothing
    def test_running_jobs_leave_a_mark(self):
        self.hosts("a"); r = self.auto('ls "$HOME/.rack/run"'); self.assertRegex(r.stdout, r"^\d+\n$"); self.assertEqual(list((self.farm / "a/.rack/run").iterdir()), [])
        r = self.rack("run", "--", 'ls "$HOME/.rack/run"'); self.assertRegex(r.stdout, r"^\d+\n$"); self.assertEqual(list((self.farm / "a/.rack/run").iterdir()), [])
        r = self.rack("auto", "--busy", "101", "--near", "101", "--", 'ls "$HOME/.rack/run"'); self.assertRegex(r.stdout, r"^\d+\n$"); self.assertEqual(list((self.d / "home/.rack/run").iterdir()), [])
    def test_json_everywhere_and_reuse(self):
        self.hosts("a"); self.routes(s={"on": ["a"], "run": "echo hi"}, b={"on": ["a"], "run": "echo x > built", "out": ["built"]})
        J = lambda *x: json.loads(self.rack(*x, "--json").stdout)
        self.assertIn("s", J("routes")); self.assertTrue(J("where", "s")[0]["free"]); j = J("submit", "s"); self.assertNotIn("argv", j)
        w = J("wait", j["id"], "--timeout", "200"); self.assertEqual((w["state"], w["rc"]), ("passed", 0)); self.assertIn("hi", w["log"])
        self.assertIn("hi", J("logs", j["id"])["text"]); self.assertEqual(J("jobs")[0]["id"], j["id"]); self.assertEqual(J("status")["machines"][1]["host"], "a")
        r = self.job("s"); self.assertEqual(r.stdout.strip(), j["id"]); self.assertIn("already passed", r.stderr)
        self.assertNotEqual(self.job("s", "--again").stdout.strip(), j["id"]); (self.repo / "f").write_text("new"); self.assertNotEqual(self.job("s").stdout.strip(), j["id"])
        i = self.job("b").stdout.strip(); self.rack("wait", i, "--timeout", "200"); self.rack("wait", "last", "--timeout", "200")
        self.assertNotEqual(self.job("b").stdout.strip(), i)   # built files must come back again
    def test_screen_opens_only_known_machines(self):
        import http.client, socket
        self.hosts("a", "b")
        try: v = socket.create_server(("127.0.0.1", 5900))
        except OSError: self.skipTest("port 5900 is in use")
        self.addCleanup(v.close)
        self.exe(self.d / "bin/ssh", '#!/bin/sh\n[ "$1" = -G ] || exit 255\n[ "$2" = a ] && echo "hostname 127.0.0.1" || echo "hostname 127.0.0.2"\necho "user joe"\n')
        self.exe(self.d / "bin/open", f'#!/bin/sh\necho "$@" >> {self.d}/opened\n'); seen = self.d / "opened"
        self.assertEqual(self.rack("screen", "a").returncode, 0); self.assertEqual(seen.read_text(), "vnc://joe@127.0.0.1\n")
        for bad in ("b", "evil"): self.assertEqual(self.rack("screen", bad).returncode, 1)
        p = subprocess.Popen([sys.executable, RACK, "ui", "--port", "18791"], env=self.env, stdout=subprocess.PIPE); self.addCleanup(p.stdout.close); self.addCleanup(p.wait); self.addCleanup(p.kill); p.stdout.readline()
        def post(origin):
            c = http.client.HTTPConnection("127.0.0.1", 18791); c.request("POST", "/api/screen", "a", {"Origin": origin}); return c.getresponse().status
        self.assertEqual(post("http://evil.example"), 403); self.assertEqual(seen.read_text().count("\n"), 1)
        self.assertEqual(post("http://localhost:18791"), 200); self.assertEqual(seen.read_text().count("\n"), 2)
    def test_ui_shows_jobs_and_logs_locally_only(self):
        import http.client
        self.hosts("a"); self.routes(s={"on": ["a"], "run": "echo '<b>hi</b>'"}); i = self.job("s").stdout.strip(); self.rack("wait", i, "--timeout", "200")
        p = subprocess.Popen([sys.executable, RACK, "ui", "--port", "18790"], env=self.env, stdout=subprocess.PIPE); self.addCleanup(p.wait); self.addCleanup(p.kill); p.stdout.readline()
        def get(path, host="localhost:18790"):
            c = http.client.HTTPConnection("127.0.0.1", 18790); c.request("GET", path, headers={"Host": host}); r = c.getresponse(); return r.status, r.read()
        self.assertEqual(json.loads(get("/api/jobs")[1])[0]["state"], "passed"); self.assertIn("<b>hi</b>", json.loads(get("/api/log?id=" + i)[1])["text"])
        self.assertEqual([m["host"] for m in json.loads(get("/api/machines")[1])["machines"]], ["this machine", "a"])
        t0 = time.time(); get("/api/machines"); self.assertLess(time.time() - t0, 1)
        self.assertEqual(get("/api/log?id=../../x")[0], 404); self.assertEqual(get("/api/jobs", "evil.example")[0], 403); p.stdout.close()
    def test_failed_job_says_why(self):
        self.hosts("a"); self.routes(s={"on": ["a"], "run": "echo first; echo 3 tests failed; exit 1"}); i = self.job("s").stdout.strip(); self.rack("wait", i, "--timeout", "200")
        self.assertRegex(self.rack("jobs").stdout, r"failed[^\n]*\n +3 tests failed"); self.assertEqual(json.loads(self.rack("jobs", "--json").stdout)[0]["why"], "3 tests failed")
    def test_same_commit_sent_at_the_same_moment(self):
        self.hosts("a"); m = self.lib(); os.environ.update({k: self.env[k] for k in ("PATH", "FARM", "GIT_CONFIG_GLOBAL")}); old = os.getcwd(); self.addCleanup(os.chdir, old); os.chdir(self.repo)
        (self.repo / "big").write_bytes(os.urandom(3_000_000)); self.sh("git add big && git -c user.name=t -c user.email=t@t commit -qm big"); sha = m.git("rev-parse", "HEAD")
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex: self.assertEqual(list(ex.map(lambda _: m.ship("a", "r.git", sha), range(8))), [True] * 8)
        self.assertFalse(m.ship("nosuch", "r.git", sha)); self.assertFalse(m.ship("a", "r.git", "0" * 39 + "1"))
    def test_first_jobs_create_the_worker_copy_together(self):
        self.hosts("a"); m = self.lib(); os.environ.update({k: self.env[k] for k in ("PATH", "FARM", "GIT_CONFIG_GLOBAL")}); old = os.getcwd(); self.addCleanup(os.chdir, old); os.chdir(self.repo); sha = m.git("rev-parse", "HEAD")
        from concurrent.futures import ThreadPoolExecutor
        for r in range(8):
            with ThreadPoolExecutor(8) as ex: self.assertEqual(list(ex.map(lambda _: m.ship("a", f"r{r}.git", sha), range(8))), [True] * 8)
        self.assertEqual(sorted(p.name for p in (self.farm / "a/.rack/repos").iterdir()), [f"r{r}.git" for r in range(8)])   # nothing left over
        self.assertEqual(list((self.farm / "a/.rack/repos").glob("*/new.*")), [])
    def test_example_job_file_is_valid(self):
        self.hosts("linux", "air"); shutil.copy(pathlib.Path(RACK).with_name("examples") / "rack.json", self.repo)
        r = self.rack("routes"); self.assertEqual(r.returncode, 0, r.stderr)
        for name in json.loads((self.repo / "rack.json").read_text())["jobs"]: self.assertIn(name, r.stdout)
    def test_job_with_broken_setup_fails_instead_of_looping(self):
        self.hosts("a"); self.routes(s={"on": ["a"], "deps": ["nosuch"], "run": "true"}, n={"on": ["a"], "deps": [], "run": "echo fine"})
        w = self.rack("wait", self.job("s").stdout.strip(), "--timeout", "200"); self.assertEqual(w.returncode, 1); self.assertIn("giving up", w.stdout)
        self.assertEqual(self.rack("wait", self.job("n").stdout.strip(), "--timeout", "200").returncode, 0)
    def test_job_refusals(self):
        self.hosts("a"); self.routes(s={"on": ["a"], "run": "true", "send": ["nokey"]}, h={"here": True, "run": "pwd"})
        self.assertIn("Known: s, h", self.job("zzz").stderr); self.assertIn("missing here", self.job("s").stderr); self.assertIn("takes no", self.job("h", "A=1").stderr)
        w = self.rack("wait", self.job("h").stdout.strip(), "--timeout", "200"); self.assertEqual(w.returncode, 0); self.assertIn(str(self.repo.resolve()), w.stdout)
        self.assertIn("this machine", self.rack("routes").stdout)
    def hook(self, cmd):
        r = subprocess.run([sys.executable, RACK, "hook"], input=json.dumps({"tool_input": {"command": cmd, "description": "d"}}), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0); return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout else None
    def test_hook_rewrites_heavy(self):
        for c in ("npm test", "npm run test:unit 2>&1 | tail -20", "npm --prefix functions run test:unit", "npx tsc --noEmit", "node --test test/a.test.js", "uv run pytest -q", "CI=1 npm run build && npm run lint"):
            h = self.hook(c); self.assertTrue(h, c); u = h["updatedInput"]
            self.assertEqual(shlex.split(u["command"])[-1], c); self.assertEqual(u["description"], "d"); self.assertNotIn("permissionDecision", h)
        self.assertTrue(self.hook("cd /Volumes/x/wt && npm test")["updatedInput"]["command"].startswith("cd /Volumes/x/wt && "))
    def test_hook_leaves_the_rest(self):
        for c in ("ls", "git status", "npm run dev", "npm run test:live", "npm run test:emulator", "npm run test:e2e", "npm test && git push", "npm run build && firebase deploy", "RACK=off npm test", "npm test > /tmp/o", "npm ci", "echo npm test", "npm run build:prod-deploy", "npm test &"):
            self.assertIsNone(self.hook(c), c)
        self.assertEqual(subprocess.run([sys.executable, RACK, "hook"], input="junk", text=True).returncode, 0)
    def test_install_is_reversible(self):
        c = self.d / "claude"; c.mkdir(); orig = {"model": "x", "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "y"}]}]}}
        (c / "settings.json").write_text(json.dumps(orig)); (c / "CLAUDE.md").write_text("mine\n")
        for _ in range(2): self.rack("install", CLAUDE_CONFIG_DIR=str(c))
        self.assertEqual(len(json.loads((c / "settings.json").read_text())["hooks"]["PreToolUse"]), 2)
        self.assertEqual((c / "CLAUDE.md").read_text().count("rack:start"), 1)
        self.rack("uninstall", CLAUDE_CONFIG_DIR=str(c))
        self.assertEqual(json.loads((c / "settings.json").read_text()), orig); self.assertEqual((c / "CLAUDE.md").read_text().strip(), "mine")


if __name__ == "__main__":
    unittest.main()
