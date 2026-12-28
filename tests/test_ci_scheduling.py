"""Main-CI scheduling guards (issue #284).  Stdlib only, no network.

Covers the selector (tools/dispatch_main_ci.py) with a fake API, including the
identification of each dispatched run by the ID GitHub returns for the POST
(issue #616), and the workflow inventory (triggers, concurrency, permissions,
preserved heavy jobs) as plain-text checks, with negative fixtures showing each
guard rejects its defect.  The live scheduled run and the seven-day measurement
are NOT covered here; see docs/CI-SCHEDULING.md.
"""

import re
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import dispatch_main_ci as d  # noqa: E402

WF = ROOT / ".github" / "workflows"
REPO = "2AMLogic/gf180-torchsynth"
RUNS = f"https://github.com/{REPO}/actions/runs"
SHA = "a" * 40
OTHER = "b" * 40
UNSET = object()
RUN_BY_ID = r"/repos/[^/]+/[^/]+/actions/runs/\d+"


class FakeApi:
    def __init__(self, tip=SHA, runs=None, jobs=None, fail=None, advance=None, post_response=UNSET):
        self.tip, self.runs, self.jobs = tip, runs or {}, jobs or {}
        self.fail, self.advance = fail, advance  # advance: list of tips by call
        self.posts, self.tip_calls, self.calls = [], 0, []
        self.launched = {}  # workflow -> run record the next POST creates
        self.hidden = {}  # workflow -> GET-by-ID 404s before that record is visible
        self.post_response = post_response  # verbatim POST response when set

    def get(self, path):
        self.calls.append(path)
        if self.fail and self.fail in path:
            raise d.SelectorError("boom")
        if "/commits/" in path:
            self.tip_calls += 1
            if self.advance:
                return {"sha": self.advance[min(self.tip_calls - 1, len(self.advance) - 1)]}
            return {"sha": self.tip}
        m = re.fullmatch(RUN_BY_ID, path)
        if m:
            return self.by_id(int(path.rsplit("/", 1)[1]))
        page = int(re.search(r"[?&]page=(\d+)", path).group(1)) if "&page=" in path else 1
        m = re.search(r"workflows/([\w.-]+)/runs", path)
        if m:
            items = self.runs.get(m.group(1), [])
            key = "workflow_runs"
        else:
            rid = int(re.search(r"runs/(\d+)/jobs", path).group(1))
            items, key = self.jobs.get(rid, []), "jobs"
        return {key: items[(page - 1) * d.PER_PAGE: page * d.PER_PAGE]}

    def by_id(self, rid):
        """GET /actions/runs/<id>: that run's record, or 404 while it is hidden."""
        for wf, rec in self.launched.items():
            if rec["id"] == rid:
                if self.hidden.get(wf, 0):
                    self.hidden[wf] -= 1
                    raise d.SelectorError(f"GET runs/{rid}: HTTP 404", status=404)
                return rec
        raise d.SelectorError(f"GET runs/{rid}: HTTP 404", status=404)

    def post(self, path, body):
        self.calls.append(path)
        self.posts.append((path, body))
        if self.post_response is not UNSET:
            return self.post_response
        rec = self.launched[re.search(r"workflows/([\w.-]+)/dispatches", path).group(1)]
        return {"workflow_run_id": rec["id"], "run_url": f"https://example/api/runs/{rec['id']}",
                "html_url": rec["html_url"]}


def run(wf="ci.yml", rid=1, number=1, sha=SHA, status="completed", conclusion="success",
        event="push", branch="main", repo=REPO, attempt=1):
    return {"id": rid, "run_number": number, "run_attempt": attempt, "head_sha": sha,
            "status": status, "conclusion": conclusion, "event": event,
            "head_branch": branch, "path": f".github/workflows/{wf}@refs/heads/main",
            "repository": {"full_name": repo}, "head_repository": {"full_name": repo},
            "html_url": f"{RUNS}/{rid}"}


def good_jobs(wf):
    return [{"name": n, "conclusion": "success"} for n in d.SUITES[wf]["required_jobs"]]


def decide(runs, jobs=None, wf="ci.yml", sha=SHA):
    api = FakeApi(runs={wf: runs}, jobs=jobs or {r["id"]: good_jobs(wf) for r in runs})
    return d.select_suite(api, REPO, "main", sha, wf)


class SelectorTests(unittest.TestCase):
    def test_no_history_dispatches(self):
        self.assertEqual(decide([])["action"], "dispatch")

    def test_exact_sha_full_success_reuses_with_evidence(self):
        r = decide([run()])
        self.assertEqual(r["action"], "reuse")
        self.assertEqual(r["evidence_sha"], SHA)
        self.assertEqual(r["run_url"], f"{RUNS}/1")

    def test_tb_sim_reuse_needs_producers_and_aggregate(self):
        self.assertEqual(decide([run("tb-sim.yml")], wf="tb-sim.yml")["action"], "reuse")
        for missing in ("oneshot-tail-chain", "oneshot-whole-voice", "rtl-module-qualification",
                        "sim-selftest (3.13)"):
            jobs = [j for j in good_jobs("tb-sim.yml") if j["name"] != missing]
            r = decide([run("tb-sim.yml")], {1: jobs}, "tb-sim.yml")
            self.assertEqual(r["action"], "dispatch", missing)

    def test_mismatched_evidence_is_not_evidence(self):
        for bad in (run(sha=OTHER), run(wf="tb-sim.yml"), run(branch="feature"),
                    run(event="pull_request"), run(repo="fork/x")):
            self.assertEqual(decide([bad])["action"], "dispatch", bad)

    def test_dispatcher_run_is_not_evidence(self):
        r = run(wf="ci-main-schedule.yml")
        self.assertEqual(decide([r])["action"], "dispatch")

    def test_every_non_success_conclusion_dispatches(self):
        for c in ("failure", "cancelled", "skipped", "timed_out", "neutral",
                  "action_required", "stale", "startup_failure", None):
            self.assertEqual(decide([run(conclusion=c)])["action"], "dispatch", c)

    def test_skipped_required_job_is_not_a_pass(self):
        jobs = good_jobs("ci.yml")
        jobs[1]["conclusion"] = "skipped"
        self.assertEqual(decide([run()], {1: jobs})["action"], "dispatch")

    def test_unrequired_failed_job_blocks_reuse(self):
        jobs = good_jobs("ci.yml") + [{"name": "extra", "conclusion": "failure"}]
        self.assertEqual(decide([run()], {1: jobs})["action"], "dispatch")

    def test_active_run_suppresses_dispatch(self):
        for status in ("queued", "in_progress", "waiting"):
            r = decide([run(status=status, conclusion=None)])
            self.assertEqual(r["action"], "active", status)

    def test_missing_or_unknown_status_is_an_error_not_active(self):
        for status in (None, "", "not-a-github-status"):
            bad = run(status=status, conclusion=None)
            if status is None:
                del bad["status"]
            with self.assertRaises(d.SelectorError, msg=repr(status)):
                decide([bad])

    def test_run_once_fails_visibly_on_unknown_run_status(self):
        bad = run(status="not-a-github-status", conclusion=None)
        api = FakeApi(runs={"ci.yml": [bad], "tb-sim.yml": []}, jobs={})
        with self.assertRaises(d.SelectorError):
            d.run_once(api, REPO, "main", False, sleep=lambda s: None)
        self.assertEqual(api.posts, [])

    def test_later_failed_attempt_not_hidden_by_older_green(self):
        runs = [run(rid=1, number=1), run(rid=2, number=2, conclusion="failure")]
        self.assertEqual(decide(runs, {1: good_jobs("ci.yml")})["action"], "dispatch")
        runs = [run(rid=1, number=1), run(rid=2, number=2, conclusion="cancelled")]
        self.assertEqual(decide(runs, {1: good_jobs("ci.yml")})["action"], "dispatch")

    def test_later_green_supersedes_older_failure(self):
        runs = [run(rid=1, number=1, conclusion="failure"), run(rid=2, number=2)]
        r = decide(runs, {2: good_jobs("ci.yml")})
        self.assertEqual((r["action"], r["run_url"]), ("reuse", f"{RUNS}/2"))

    def test_pagination_finds_old_page_runs(self):
        noise = [run(rid=100 + i, number=100 + i, sha=OTHER) for i in range(d.PER_PAGE)]
        api = FakeApi(runs={"ci.yml": noise + [run(rid=1, number=1)]}, jobs={1: good_jobs("ci.yml")})
        self.assertEqual(d.select_suite(api, REPO, "main", SHA, "ci.yml")["action"], "reuse")

    def test_api_failure_is_an_error_not_a_hit(self):
        for fail in ("/runs?", "/jobs"):
            api = FakeApi(runs={"ci.yml": [run()]}, jobs={1: good_jobs("ci.yml")}, fail=fail)
            with self.assertRaises(d.SelectorError):
                d.select_suite(api, REPO, "main", SHA, "ci.yml")

    def test_malformed_response_is_an_error(self):
        class Bad(FakeApi):
            def get(self, path):
                return {"unexpected": 1}
        with self.assertRaises(d.SelectorError):
            d.select_suite(Bad(), REPO, "main", SHA, "ci.yml")

    def test_missing_token_is_an_error(self):
        with self.assertRaises(d.SelectorError):
            d.GitHubApi("")

    def test_main_advancing_is_reselected_then_gives_up(self):
        api = FakeApi(advance=[SHA, OTHER, OTHER, OTHER], runs={})
        sha, decisions = d.select_all(api, REPO, "main", ["ci.yml"])
        self.assertEqual(sha, OTHER)
        api = FakeApi(advance=[chr(97 + i) * 40 for i in range(10)])
        with self.assertRaises(d.SelectorError):
            d.select_all(api, REPO, "main", ["ci.yml"])

    # Dispatch identification (issue #616): the run GitHub returns for the POST.
    def dispatched(self, runs, jobs, tip=SHA):
        """A FakeApi with both suites needing dispatch; each POST creates a queued run."""
        api = FakeApi(tip=tip, runs=runs, jobs=jobs)
        for wf, rid in (("ci.yml", 9), ("tb-sim.yml", 10)):
            api.launched[wf] = run(wf, rid=rid, number=rid, status="queued", conclusion=None,
                                   event="workflow_dispatch")
        return api

    def lookups(self, api):
        return [p for p in api.calls if re.fullmatch(RUN_BY_ID, p)]

    def test_run_once_dispatches_missing_and_reports_authoritative_sha(self):
        api = FakeApi(runs={"ci.yml": [run()], "tb-sim.yml": []}, jobs={1: good_jobs("ci.yml")})
        api.launched["tb-sim.yml"] = run("tb-sim.yml", rid=9, number=9, sha=OTHER, status="queued",
                                         conclusion=None, event="workflow_dispatch")
        _, lines = d.run_once(api, REPO, "main", False, sleep=lambda s: None)
        self.assertEqual(api.posts, [(f"/repos/{REPO}/actions/workflows/tb-sim.yml/dispatches",
                                      {"ref": "main", "return_run_details": True})])
        text = "\n".join(lines)
        self.assertIn("ci.yml: reuse", text)
        self.assertIn(f"dispatched run {RUNS}/9", text)
        self.assertIn(f"executed sha {OTHER}", text)
        self.assertIn("differs from selected", text)

    def test_concurrent_manual_run_is_not_mistaken_for_ours(self):
        # Our POST creates run 10 at SHA A.  A manual dispatch (run 11 at SHA B)
        # lands at the same moment and would sort first in a shared run list.
        # The report names run 10 and SHA A, and no run list is consulted.
        manual = run("ci.yml", rid=11, number=11, sha=OTHER, status="queued", conclusion=None,
                     event="workflow_dispatch")
        api = FakeApi(runs={"ci.yml": [manual], "tb-sim.yml": [run("tb-sim.yml", rid=5)]},
                      jobs={5: good_jobs("tb-sim.yml")})
        api.launched["ci.yml"] = run("ci.yml", rid=10, number=10, status="queued", conclusion=None,
                                     event="workflow_dispatch")
        _, lines = d.run_once(api, REPO, "main", False, sleep=lambda s: None)
        text = "\n".join(lines)
        self.assertIn(f"dispatched run {RUNS}/10", text)
        self.assertIn(f"executed sha {SHA}", text)
        self.assertNotIn("runs/11", text)
        self.assertNotIn(OTHER, text)
        self.assertEqual([p for p in api.calls if "event=workflow_dispatch" in p], [])
        self.assertEqual(self.lookups(api), [f"/repos/{REPO}/actions/runs/10"])

    def test_delayed_visibility_retries_by_id_without_another_post(self):
        api = self.dispatched({"ci.yml": [], "tb-sim.yml": []}, {})
        api.hidden["ci.yml"] = 3
        _, lines = d.run_once(api, REPO, "main", False, sleep=lambda s: None)
        text = "\n".join(lines)
        self.assertEqual(len(api.posts), 2)
        self.assertIn(f"dispatched run {RUNS}/9", text)
        self.assertIn(f"executed sha {SHA}", text)
        self.assertNotIn("unknown", text)
        self.assertEqual(self.lookups(api).count(f"/repos/{REPO}/actions/runs/9"), 4)

    def test_run_staying_hidden_leaves_sha_unknown_with_known_url(self):
        api = self.dispatched({"ci.yml": [], "tb-sim.yml": []}, {})
        api.hidden["ci.yml"] = 10 ** 6
        sleeps = []
        _, lines = d.run_once(api, REPO, "main", False, sleep=sleeps.append)
        text = "\n".join(lines)
        self.assertEqual(len(api.posts), 2)
        self.assertIn("ci.yml: dispatch", text)
        self.assertIn(f"dispatched run {RUNS}/9 executed sha unknown", text)
        self.assertEqual(self.lookups(api).count(f"/repos/{REPO}/actions/runs/9"), 6)
        self.assertEqual(sleeps, [5] * 5)

    def test_dry_run_never_dispatches(self):
        api = FakeApi(runs={"ci.yml": [], "tb-sim.yml": []})
        d.run_once(api, REPO, "main", True, sleep=lambda s: None)
        self.assertEqual(api.posts, [])
        self.assertEqual(self.lookups(api), [])

    # Judge finding 1: the tip is re-read before each suite / dispatch.
    def test_main_advancing_during_first_lookup_reselects_second_suite(self):
        # CI needs dispatch at A; TB sim has full green evidence at A only.
        # Main advances to B while CI's dispatched run is being looked up.  The
        # stale decision ("tb-sim reuse A") must not be acted on: TB sim is
        # re-selected at B, where it has no evidence, and is dispatched.
        tb_a = run("tb-sim.yml", rid=5, number=5, sha=SHA)
        api = FakeApi(runs={"ci.yml": [], "tb-sim.yml": [tb_a]},
                      jobs={5: good_jobs("tb-sim.yml")})
        api.launched["ci.yml"] = run("ci.yml", rid=7, number=7, sha=SHA, status="queued",
                                     conclusion=None, event="workflow_dispatch")
        api.launched["tb-sim.yml"] = run("tb-sim.yml", rid=8, number=8, sha=OTHER, status="queued",
                                         conclusion=None, event="workflow_dispatch")
        orig = api.by_id

        def by_id(rid):
            if rid == 7:
                api.tip = OTHER  # main advances while CI's dispatched run is looked up
            return orig(rid)
        api.by_id = by_id
        sha, lines = d.run_once(api, REPO, "main", False, sleep=lambda s: None)
        self.assertEqual(sha, OTHER)
        self.assertEqual([p for p, _ in api.posts], [
            f"/repos/{REPO}/actions/workflows/ci.yml/dispatches",
            f"/repos/{REPO}/actions/workflows/tb-sim.yml/dispatches",
        ])
        text = "\n".join(lines)
        self.assertNotIn("tb-sim.yml: reuse", text)  # the stale decision is the defect
        self.assertIn(f"tb-sim.yml: dispatch @ {OTHER}", text)
        self.assertIn(f"advanced {SHA} -> {OTHER}", text)

    def test_main_advancing_before_first_post_reselects_first_suite(self):
        # Selection at A says dispatch CI; main reaches B (which already has
        # green CI and TB sim evidence) before the POST.  No dispatch happens.
        tips = [SHA, SHA, OTHER]  # select_all reads A twice; pre-POST re-read sees B
        api = FakeApi(advance=tips,
                      runs={"ci.yml": [run(rid=1, sha=OTHER)],
                            "tb-sim.yml": [run("tb-sim.yml", rid=2, sha=OTHER)]},
                      jobs={1: good_jobs("ci.yml"), 2: good_jobs("tb-sim.yml")})
        sha, lines = d.run_once(api, REPO, "main", False, sleep=lambda s: None)
        self.assertEqual((sha, api.posts), (OTHER, []))
        text = "\n".join(lines)
        self.assertIn(f"ci.yml: reuse @ {OTHER}", text)
        self.assertIn(f"tb-sim.yml: reuse @ {OTHER}", text)

    def test_tip_is_rechecked_immediately_before_each_post(self):
        # Nothing network-bound sits between the main-tip re-check and a POST,
        # and every dispatch decision issues exactly one POST.
        api = self.dispatched({"ci.yml": [], "tb-sim.yml": []}, {})
        d.run_once(api, REPO, "main", False, sleep=lambda s: None)
        posts = [i for i, p in enumerate(api.calls) if p.endswith("/dispatches")]
        self.assertEqual(len(posts), 2)
        for i in posts:
            self.assertTrue(api.calls[i - 1].endswith("/commits/main"), api.calls[i - 1])

    def test_main_advancing_forever_during_run_is_bounded_error(self):
        tips = [chr(97 + i) * 40 for i in range(12)]
        seq = [tips[0], tips[0]] + [t for t in tips[1:] for _ in range(3)]
        api = FakeApi(advance=seq, runs={"ci.yml": [], "tb-sim.yml": []})
        with self.assertRaises(d.SelectorError):
            d.run_once(api, REPO, "main", True, sleep=lambda s: None)
        self.assertLessEqual(api.tip_calls, 3 * (d.MAX_SELECTION_ROUNDS + 1) + 1)

    def test_run_sha_retries_only_a_404(self):
        api = FakeApi()
        executed_sha = "0123456789aBcDeF" * 2 + "01234567"
        api.launched["ci.yml"] = run("ci.yml", rid=9, sha=executed_sha)
        api.hidden["ci.yml"] = 2
        sleeps = []
        self.assertEqual(d.run_sha(api, REPO, 9, sleep=sleeps.append), executed_sha)
        self.assertEqual((sleeps, len(self.lookups(api))), ([5, 5], 3))
        for status in (None, 403, 500):
            api = FakeApi()

            def get(path, status=status):
                raise d.SelectorError("boom", status=status)
            api.get = get
            sleeps = []
            with self.assertRaises(d.SelectorError, msg=repr(status)):
                d.run_sha(api, REPO, 9, sleep=sleeps.append)
            self.assertEqual(sleeps, [])

    def test_github_api_exposes_http_status_on_error(self):
        def urlopen(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        with mock.patch("urllib.request.urlopen", urlopen):
            with self.assertRaises(d.SelectorError) as cm:
                d.GitHubApi("t").get(f"/repos/{REPO}/actions/runs/1")
        self.assertEqual(cm.exception.status, 404)

    def test_run_once_fails_visibly_on_malformed_dispatch_response(self):
        receipt = {"workflow_run_id": 9, "run_url": "https://example/api/runs/9",
                   "html_url": f"{RUNS}/9"}
        bad_urls = (
            None, 9, "", " \t ", f"{RUNS}/11", f"{RUNS}/90", f"{RUNS}/9/", f"{RUNS}/9 ",
            f"{RUNS}/9?x=1", f"{RUNS}/9#x", "https://github.com/other/repo/actions/runs/9",
            f"https://example/{REPO}/actions/runs/9", f"http://github.com/{REPO}/actions/runs/9",
            f"https://github.com/{REPO}/ACTIONS/RUNS/9",
            f"https://github.com/{REPO}/Actions/runs/9", f"https://github.com/{REPO}/actions/Runs/9",
        )
        malformed = [
            [], None, "x", {}, {"html_url": receipt["html_url"]}, {"workflow_run_id": 9},
            *({**receipt, "workflow_run_id": rid} for rid in ("9", True, 9.0, 0, -1)),
            *({**receipt, "html_url": url} for url in bad_urls),
        ]
        for response in malformed:
            with self.subTest(response=response):
                api = FakeApi(post_response=response)
                with self.assertRaises(d.SelectorError):
                    d.run_once(api, REPO, "main", False, sleep=lambda s: None)
                self.assertEqual(len(api.posts), 1)
                self.assertEqual(self.lookups(api), [])

    def test_dispatch_link_repo_match_ignores_case(self):
        url = "https://github.com/2amlogic/GF180-TORCHSYNTH/actions/runs/9"
        api = FakeApi(post_response={"workflow_run_id": 9, "html_url": url})
        self.assertEqual(d.dispatch(api, REPO, "main", "ci.yml"), {"id": 9, "html_url": url})

    def test_run_once_fails_visibly_on_malformed_run_record(self):
        # Use run 1 so that bool True and float 1.0 compare equal to its ID.
        receipt = {"workflow_run_id": 1, "run_url": "https://example/api/runs/1",
                   "html_url": f"{RUNS}/1"}
        malformed = [
            [], None, "x", {}, {"head_sha": SHA}, {"id": 1},
            *({"id": rid, "head_sha": OTHER} for rid in (2, "1", True, 1.0)),
            *({"id": 1, "head_sha": sha} for sha in (1, "short", "z" * 40)),
        ]
        for record in malformed:
            with self.subTest(record=record):
                api = FakeApi(post_response=receipt)
                with mock.patch.object(api, "by_id", return_value=record):
                    with self.assertRaises(d.SelectorError):
                        d.run_once(api, REPO, "main", False, sleep=lambda s: None)
                self.assertEqual(len(api.posts), 1)
                self.assertEqual(self.lookups(api), [f"/repos/{REPO}/actions/runs/1"])


def read(name):
    return (WF / name).read_text()


STANZA = (
    "concurrency:\n"
    "  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.ref }}\n"
    "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
)


def top_level_has_stanza(text):
    return re.search(r"^" + re.escape(STANZA), text, re.M) is not None


def triggers(text):
    block = re.search(r"^on:\n((?:[ \t#].*\n|\n)+)", text, re.M).group(1)
    return set(re.findall(r"^  ([a-z_]+):", block, re.M))


def pushes_to_main(text):
    return bool(re.search(r"^  push:\n(?:    .*\n)*?    branches: \[main\]", text, re.M))


def structural_problems(files):
    """files: {name: text}.  Returns defects in the scheduling policy."""
    out = []
    for name, text in files.items():
        if name == "rtl-lint-baseline.yml":
            continue
        if (pushes_to_main(text) or name in ("ci.yml", "tb-sim.yml", "ci-main-schedule.yml")) \
                and not top_level_has_stanza(text):
            out.append(f"{name}: missing top-level concurrency stanza")
        if re.search(r"cancel-in-progress:\s*true", text):
            out.append(f"{name}: unconditional cancel-in-progress")
    for name in ("ci.yml", "tb-sim.yml"):
        t = files[name]
        if pushes_to_main(t):
            out.append(f"{name}: still runs on push to main")
        if "workflow_dispatch" not in triggers(t) or "pull_request" not in triggers(t):
            out.append(f"{name}: lost PR or manual trigger")
    s = files["ci-main-schedule.yml"]
    if "cron: \"17 */3 * * *\"" not in s:
        out.append("schedule: wrong cron")
    if not re.search(r"permissions:\n  contents: read\n  actions: write\n", s):
        out.append("schedule: permissions are not exactly contents:read, actions:write")
    if "pull_request" in triggers(s) or "push" in triggers(s):
        out.append("schedule: must not trigger on push/PR")
    for name, text in files.items():
        if name != "ci-main-schedule.yml" and re.search(r"actions:\s*write", text):
            out.append(f"{name}: unexpected actions: write")
    if re.search(r"secrets\.(?!GITHUB_TOKEN)", s):
        out.append("schedule: stored token")
    return out


class WorkflowInventoryTests(unittest.TestCase):
    def files(self):
        return {p.name: p.read_text() for p in WF.glob("*.yml")}

    def test_policy_holds(self):
        self.assertEqual(structural_problems(self.files()), [])

    def test_smaller_suites_keep_push_and_pr(self):
        for name, text in self.files().items():
            if name in ("ci.yml", "tb-sim.yml", "ci-main-schedule.yml", "rtl-lint-baseline.yml"):
                continue
            self.assertTrue(pushes_to_main(text) and "pull_request" in triggers(text), name)

    def test_capabilities_refresh_keeps_guard_and_has_no_job_concurrency(self):
        t = read("capabilities.yml")
        job = t[t.index("\n  refresh:"):]
        self.assertNotIn("concurrency:", job)
        self.assertIn("github.ref == 'refs/heads/main'", job)
        self.assertIn("github.repository == '2AMLogic/gf180-torchsynth'", job)
        self.assertIn("contents: write", job)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", t)

    def test_heavy_job_inventory_matches_selector(self):
        for wf, spec in d.SUITES.items():
            text = read(wf)
            for name in spec["required_jobs"]:
                base = name.split(" (")[0]
                self.assertRegex(text, rf"(?m)^  {re.escape(base)}:\n", name)
        self.assertIn('python: ["3.11", "3.12", "3.13"]', read("ci.yml"))
        tb = read("tb-sim.yml")
        self.assertIn('python: ["3.11", "3.12", "3.13"]', tb)
        self.assertIn("needs: [oneshot-tail-chain, oneshot-whole-voice]", tb)

    def test_dispatcher_cannot_replace_simulation(self):
        s = read("ci-main-schedule.yml")
        self.assertNotIn("run_tb.py", s)
        self.assertNotIn("upload-artifact", s)

    # Negative fixtures: each guard rejects the defect it names.
    def mutated(self, name, fn):
        files = self.files()
        files[name] = fn(files[name])
        return structural_problems(files)

    def test_negative_fixtures(self):
        cases = {
            "missing stanza": ("mutations.yml", lambda t: t.replace(STANZA, "")),
            "unconditional cancel": ("mutations.yml",
                lambda t: t.replace("cancel-in-progress: ${{ github.event_name == 'pull_request' }}",
                                    "cancel-in-progress: true")),
            "push restored": ("ci.yml", lambda t: t.replace("  workflow_dispatch:\n",
                              "  push:\n    branches: [main]\n  workflow_dispatch:\n")),
            "manual removed": ("tb-sim.yml", lambda t: t.replace("  workflow_dispatch:\n", "")),
            "wrong cron": ("ci-main-schedule.yml", lambda t: t.replace("*/3", "*/1")),
            "write perms": ("ci-main-schedule.yml", lambda t: t.replace("contents: read", "contents: write")),
            "pr write": ("ci.yml", lambda t: t.replace("contents: read", "contents: read\n  actions: write")),
            "stored token": ("ci-main-schedule.yml", lambda t: t.replace("secrets.GITHUB_TOKEN", "secrets.PAT")),
            "dispatcher on push": ("ci-main-schedule.yml", lambda t: t.replace(
                "  workflow_dispatch:\n", "  workflow_dispatch:\n  pull_request:\n", 1)),
        }
        for label, (name, fn) in cases.items():
            self.assertTrue(self.mutated(name, fn), label)


if __name__ == "__main__":
    unittest.main()
