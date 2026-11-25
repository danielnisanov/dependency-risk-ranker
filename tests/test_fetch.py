import gzip
import io
import json
import os
import shutil
import sys
import threading
from datetime import datetime, timedelta
from email.message import Message
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

import pytest

from conftest import package, wheel
from dependency_risk import cli, fetch
from dependency_risk.fetch import Client, CollectionStopped, FetchError, InvalidResponse, RunError

NAMES = ["alpha", "beta", "gamma"]
ROOT = Path(__file__).parent.parent


def http_error(code, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return HTTPError("https://example.test", code, "", headers, io.BytesIO())


def response(name):
    data = package({"1.0": [wheel()]})
    data["info"]["name"] = name
    return json.dumps(data).encode()


def listing(names, **changes):
    rows = [{"project": n, "download_count": 100 - i} for i, n in enumerate(names)]
    return json.dumps({"last_update": "2026-11-01", "rows": rows, **changes}).encode()


class FakeWeb:
    """Answers per URL: the last one repeats. An exception is raised instead of returned."""

    def __init__(self, names=NAMES):
        self.calls = []
        self.answers = {fetch.BASELINE_URL: [listing(names)]}
        for name in names:
            self.set(name, response(name))

    def set(self, name, *answers):
        self.answers[fetch.PACKAGE_URL.format(name=name)] = list(answers)

    def open(self, url):
        self.calls.append(url)
        answers = self.answers[url]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer, url

    def count(self, name):
        return self.calls.count(fetch.PACKAGE_URL.format(name=name))


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(fetch, "BASELINE_SIZE", len(NAMES))
    return FakeWeb()


@pytest.fixture
def client(web):
    return lambda: Client(web.open, sleep=lambda seconds: None)


@pytest.fixture
def requirements(tmp_path):
    path = tmp_path / "requirements.txt"
    path.write_text("Beta>=1.0\ndelta\n")
    return path


@pytest.fixture
def run(tmp_path, web, client, requirements):
    """A started run. `delta` is required but not in the baseline."""
    web.set("delta", response("delta"))
    work = tmp_path / "work"
    fetch.start(work, requirements, client())
    return work


def collect(work, client):
    return fetch.collect(work, client(), report=lambda line: None)


class TestClient:
    def get(self, *answers):
        web, sleeps = FakeWeb([]), []
        web.answers["u"] = list(answers)
        client = Client(web.open, sleep=sleeps.append)
        try:
            return client.get("u", fetch._parse_json)[0], web.calls, sleeps
        except FetchError as error:
            return error, web.calls, sleeps

    @pytest.mark.parametrize(
        "problem",
        [
            http_error(408),
            http_error(429),
            http_error(500),
            http_error(503),
            TimeoutError(),
            ConnectionResetError(),
            fetch.http.client.IncompleteRead(b""),
            EOFError(),
            fetch.zlib.error(),
            InvalidResponse("x"),
            b"{truncated",
        ],
    )
    def test_temporary_problems_are_retried(self, problem):
        result, calls, sleeps = self.get(problem, problem, b"{}")
        assert result == {}
        assert len(calls) == 3
        assert sleeps == [1, 2]

    def test_attempts_are_limited(self):
        error, calls, sleeps = self.get(TimeoutError())
        assert (error.reason, error.attempts) == ("network: TimeoutError", 5)
        assert len(calls) == 5
        assert sleeps == [1, 2, 4, 8]

    @pytest.mark.parametrize(
        "code, not_found",
        [(400, False), (401, False), (403, False), (404, True), (410, True), (451, False)],
    )
    def test_permanent_http_errors_are_not_retried(self, code, not_found):
        error, calls, _ = self.get(http_error(code))
        assert (error.reason, error.attempts, error.not_found) == (f"HTTP {code}", 1, not_found)
        assert len(calls) == 1

    def test_retry_after_pauses_every_worker(self, monkeypatch):
        now = [fetch.utc_now()]
        monkeypatch.setattr(fetch, "utc_now", lambda: now[0])
        web, sleeps = FakeWeb([]), []
        web.answers["u"] = [http_error(429, 30), b"{}"]

        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += timedelta(seconds=seconds)

        client = Client(web.open, sleep)
        client.get("u", fetch._parse_json)
        assert sleeps == [1, 29]
        client._postpone(5)  # as another worker would
        client.get("u", fetch._parse_json)
        assert sleeps == [1, 29, 5]

    def test_the_latest_retry_after_wins(self):
        client = Client()
        before = fetch.utc_now()
        for seconds in (10, 3600, 20):
            client._postpone(seconds)
        assert client.not_before - before >= timedelta(seconds=3600)

    def test_the_latest_retry_after_wins_between_threads(self):
        client, barrier = Client(), threading.Barrier(16)

        def postpone(seconds):
            barrier.wait()
            for _ in range(200):
                client._postpone(seconds)

        threads = [threading.Thread(target=postpone, args=(i * 100,)) for i in range(16)]
        before = fetch.utc_now()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert client.not_before - before >= timedelta(seconds=1500)

    def test_a_long_retry_after_stops_the_collection(self):
        with pytest.raises(CollectionStopped):
            self.get(http_error(429, 3600))

    def test_retry_after_can_be_a_date(self):
        later = format_datetime(fetch.utc_now() + timedelta(hours=2), usegmt=True)
        with pytest.raises(CollectionStopped):
            self.get(http_error(503, later))

    @pytest.mark.parametrize("value", ["soon", "-5", "", "Wed, 21 Oct 2015 07:28:00 GMT"])
    def test_a_useless_retry_after_is_ignored(self, value):
        assert self.get(http_error(503, value), b"{}")[0] == {}

    def test_a_cancelled_client_requests_nothing(self):
        web = FakeWeb()
        client = Client(web.open)
        client.cancel()
        with pytest.raises(CollectionStopped):
            client.get(fetch.BASELINE_URL, fetch._parse_json)
        assert web.calls == []


class TestStart:
    def test_lists_are_merged_and_membership_is_kept(self, run):
        state = fetch.read_run(run)
        assert state["packages"] == ["alpha", "beta", "delta", "gamma"]
        assert [(r["rank"], r["name"]) for r in state["baseline"]] == [
            (1, "alpha"),
            (2, "beta"),
            (3, "gamma"),
        ]
        assert state["targets"] == {"beta": "Beta>=1.0", "delta": "delta"}

    def test_only_the_first_packages_are_used(self, web, client, requirements, tmp_path):
        web.answers[fetch.BASELINE_URL] = [listing(NAMES + ["extra"])]
        fetch.start(tmp_path / "work", requirements, client())
        assert "extra" not in fetch.read_run(tmp_path / "work")["packages"]

    @pytest.mark.parametrize(
        "body",
        [
            listing(["alpha", "beta"]),
            listing(["alpha", "beta", "Alpha"]),
            listing(["alpha", "beta", "not a name"]),
            listing(NAMES, rows=[{"project": n, "download_count": i} for i, n in enumerate(NAMES)]),
            listing(NAMES, rows=[{"project": n} for n in NAMES]),
            b"[]",
        ],
    )
    def test_a_bad_list_is_an_error(self, web, client, requirements, tmp_path, body):
        web.answers[fetch.BASELINE_URL] = [body]
        with pytest.raises(FetchError):
            fetch.start(tmp_path / "work", requirements, client())
        assert not (tmp_path / "work").exists()

    def test_an_existing_run_is_not_replaced(self, run, client, requirements):
        with pytest.raises(RunError):
            fetch.start(run, requirements, client())

    def test_a_trial_is_limited_to_its_packages(self, client, requirements, tmp_path):
        fetch.start(tmp_path / "work", requirements, client(), ["Beta", " gamma"])
        state = fetch.read_run(tmp_path / "work")
        assert state["trial"] is True
        assert state["packages"] == ["beta", "gamma"]
        assert [r["rank"] for r in state["baseline"]] == [2, 3]
        assert list(state["targets"]) == ["beta"]

    def test_trial_names_are_checked(self, client, requirements, tmp_path):
        with pytest.raises(RunError):
            fetch.start(tmp_path / "work", requirements, client(), ["../x"])


class TestCollect:
    def test_each_package_is_requested_once(self, run, web, client):
        assert collect(run, client) == "COMPLETE"
        assert len(web.calls) == 1 + 4
        state = fetch.read_run(run)
        assert state["finished_at"] and state["failures"] == {}
        assert fetch.read_raw(run, "delta")["response"]["info"]["name"] == "delta"

    def test_failures_make_the_run_partial(self, run, web, client):
        web.set("alpha", http_error(404))
        web.set("beta", TimeoutError())
        assert collect(run, client) == "PARTIAL"
        state = fetch.read_run(run)
        assert state["failures"] == {
            "alpha": {"reason": "HTTP 404", "attempts": 1},
            "beta": {"reason": "network: TimeoutError", "attempts": 5},
        }
        assert state["finished_at"]

    @pytest.mark.parametrize("body", [response("other"), b"{}", b"[]", b'{"info": null}'])
    def test_the_answer_must_be_about_the_requested_package(self, run, web, client, body):
        web.set("alpha", body)
        assert collect(run, client) == "PARTIAL"
        assert "invalid response" in fetch.read_run(run)["failures"]["alpha"]["reason"]

    def test_a_different_spelling_of_the_name_is_accepted(self, run, web, client):
        web.set("alpha", response("Alpha"))
        assert collect(run, client) == "COMPLETE"

    def test_resume_requests_only_what_is_missing(self, run, web, client):
        web.set("alpha", http_error(500))
        assert collect(run, client) == "PARTIAL"
        web.set("alpha", response("alpha"))
        web.calls.clear()
        assert collect(run, client) == "COMPLETE"
        assert web.calls == [fetch.PACKAGE_URL.format(name="alpha")]
        assert fetch.read_run(run)["failures"] == {}

    @pytest.mark.parametrize(
        "damage",
        [
            lambda data: b"",
            lambda data: data[:-10],
            lambda data: data[:30] + bytes([data[30] ^ 255]) + data[31:],
            lambda data: gzip.compress(b"not json"),
            lambda data: gzip.compress(b"{}"),
            lambda data: gzip.compress(json.dumps({"fetched_at": "x", "response": {}}).encode()),
        ],
    )
    def test_damaged_files_are_downloaded_again(self, run, web, client, damage):
        collect(run, client)
        path = fetch.raw_path(run, "alpha")
        path.write_bytes(damage(path.read_bytes()))
        web.calls.clear()
        assert collect(run, client) == "COMPLETE"
        assert web.count("alpha") == len(web.calls) == 1

    def test_a_damaged_file_that_cannot_be_replaced_is_a_failure(self, run, web, client):
        collect(run, client)
        fetch.raw_path(run, "alpha").write_bytes(b"")
        web.set("alpha", http_error(500))
        assert collect(run, client) == "PARTIAL"
        assert list(fetch.read_run(run)["failures"]) == ["alpha"]
        assert not fetch.raw_path(run, "alpha").exists()

    def test_a_file_of_another_package_is_not_accepted(self, run, web, client):
        collect(run, client)
        data = fetch.raw_path(run, "beta").read_bytes()
        fetch.raw_path(run, "alpha").write_bytes(data)
        web.calls.clear()
        collect(run, client)
        assert web.count("alpha") == 1

    def test_a_damaged_run_file_is_an_error(self, run, client):
        (run / "run.json").write_text("{")
        with pytest.raises(RunError, match="damaged"):
            collect(run, client)

    def test_nothing_to_do_keeps_the_finish_time(self, run, client):
        collect(run, client)
        before = fetch.read_run(run)["finished_at"]
        assert collect(run, client) == "COMPLETE"
        assert fetch.read_run(run)["finished_at"] == before


class TestStopping:
    NAMES = [f"p{i:02}" for i in range(40)]

    @pytest.fixture
    def many(self, tmp_path, web, client, requirements, monkeypatch):
        monkeypatch.setattr(fetch, "BASELINE_SIZE", 40)
        monkeypatch.setattr(fetch, "WORKERS", 1)
        web.answers[fetch.BASELINE_URL] = [listing(self.NAMES)]
        for name in self.NAMES:
            web.set(name, response(name))
        requirements.write_text("p00")
        fetch.start(tmp_path / "many", requirements, client())
        return tmp_path / "many"

    def test_consecutive_failures_stop_the_collection(self, many, web, client):
        for name in self.NAMES:
            web.set(name, http_error(403))
        assert collect(many, client) == "IN_PROGRESS"
        assert len(fetch.read_run(many)["failures"]) == 20

    def test_a_stop_after_the_last_package_is_not_in_progress(self, many, web, client):
        for name in self.NAMES[20:]:
            web.set(name, http_error(403))
        assert collect(many, client) == "PARTIAL"
        assert len(fetch.read_run(many)["failures"]) == 20

    @pytest.mark.parametrize("answer", [response("p10"), http_error(404)])
    def test_a_success_or_not_found_resets_the_count(self, many, web, client, answer):
        for name in self.NAMES[:25]:
            web.set(name, http_error(403))
        web.set("p10", answer)
        assert collect(many, client) == "PARTIAL"

    def test_concurrent_workers_stop_too(self, many, web, client, monkeypatch):
        monkeypatch.setattr(fetch, "WORKERS", 8)
        for name in self.NAMES:
            web.set(name, http_error(403))
        assert collect(many, client) == "IN_PROGRESS"
        assert 20 <= len(fetch.read_run(many)["failures"]) <= 20 + 8

    def test_a_long_retry_after_is_kept_for_resume(self, many, web, client, requirements):
        web.set("p05", http_error(429, 3600))
        assert collect(many, client) == "IN_PROGRESS"
        assert web.count("p39") == 0
        with pytest.raises(RunError, match="asked to wait"):
            fetch.check_resumable(many, requirements)

    def test_the_latest_wait_of_all_workers_is_kept(self, many, web, client, monkeypatch):
        """Both answers are in flight before either is handled; the longer one arrives last."""
        monkeypatch.setattr(fetch, "WORKERS", 2)
        barrier = threading.Barrier(2)
        stopped = threading.Event()
        answers = {"p00": http_error(429, 600), "p01": http_error(429, 7200)}

        def open_url(url):
            name = url.split("/")[-2]
            barrier.wait(5)
            if name == "p01":
                stopped.wait(0.2)
            raise answers[name]

        before = fetch.utc_now()
        fetch.collect(many, Client(open_url, sleep=lambda seconds: None), report=lambda line: None)
        until = datetime.fromisoformat(fetch.read_run(many)["not_before"])
        assert until - before >= timedelta(seconds=7200)

    def test_a_short_wait_is_kept_too(self, many, web, client, requirements):
        for name in self.NAMES:
            web.set(name, http_error(403))
        web.set("p19", http_error(429, 30))
        waiting = Client(web.open)
        waiting._sleep = lambda seconds: waiting.cancel()
        fetch.collect(many, waiting, report=lambda line: None)
        with pytest.raises(RunError, match="asked to wait"):
            fetch.check_resumable(many, requirements)

    def test_earlier_failures_survive_a_stopped_resume(self, many, web, client):
        for name in self.NAMES[:3]:
            web.set(name, http_error(500))
        assert collect(many, client) == "PARTIAL"
        web.set("p00", http_error(429, 3600))
        assert collect(many, client) == "PARTIAL"
        assert list(fetch.read_run(many)["failures"]) == ["p00", "p01", "p02"]

    def test_interruption_keeps_what_was_collected(self, many, web, client):
        web.set("p05", KeyboardInterrupt())
        assert collect(many, client) == "IN_PROGRESS"
        web.set("p05", response("p05"))
        web.calls.clear()
        assert collect(many, client) == "COMPLETE"
        assert len(web.calls) == 35


class TestResumable:
    def test_a_new_run_is(self, run, requirements):
        fetch.check_resumable(run, requirements)

    def test_not_without_a_run(self, tmp_path, requirements):
        with pytest.raises(RunError):
            fetch.check_resumable(tmp_path / "none", requirements)

    def test_not_while_its_snapshot_is_being_saved(self, run, requirements):
        fetch.write_run(run, {**fetch.read_run(run), "snapshot_id": "x"})
        with pytest.raises(RunError, match="being saved"):
            fetch.check_resumable(run, requirements)

    def test_not_after_24_hours(self, run, requirements, monkeypatch):
        later = fetch.utc_now() + timedelta(hours=25)
        monkeypatch.setattr(fetch, "utc_now", lambda: later)
        with pytest.raises(RunError, match="24 hours"):
            fetch.check_resumable(run, requirements)

    def test_not_with_changed_requirements(self, run, requirements):
        requirements.write_text("beta>=2")
        with pytest.raises(RunError, match="changed"):
            fetch.check_resumable(run, requirements)

    def test_not_with_other_trial_packages(self, run, requirements):
        with pytest.raises(RunError, match="--packages"):
            fetch.check_resumable(run, requirements, ["alpha"])


class TestCommandLine:
    @pytest.fixture
    def command(self, web, requirements, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        web.set("delta", response("delta"))
        monkeypatch.setattr(
            fetch, "Client", lambda: Client(web.open, sleep=lambda seconds: None)
        )
        return lambda *arguments: cli.main(["fetch", *arguments])

    def test_complete(self, command, tmp_path):
        assert command() == 0
        assert len(list((tmp_path / "data" / ".cache" / "staging").iterdir())) == 1
        assert not (tmp_path / "data" / ".cache" / "fetch").exists()
        assert len(list((tmp_path / "data" / ".cache" / "raw").iterdir())) == 1

    def test_partial_needs_an_explicit_choice(self, command, web, tmp_path):
        web.set("alpha", http_error(404))
        assert command() == 1
        assert not (tmp_path / "data" / ".cache" / "staging").exists()
        assert command() == 1  # a run exists
        assert command("--resume") == 1
        assert command("--finalize-partial") == 0
        assert len(list((tmp_path / "data" / ".cache" / "staging").iterdir())) == 1

    @pytest.fixture
    def open_run(self, command, web):
        web.set("alpha", http_error(500))
        assert command() == 1
        web.set("alpha", response("alpha"))

    def answer(self, monkeypatch, text):
        questions = []
        monkeypatch.setattr("builtins.input", lambda question: questions.append(question) or text)
        return questions

    def test_restart_shows_what_would_be_deleted(self, open_run, command, monkeypatch):
        questions = self.answer(monkeypatch, "yes")
        assert command("--restart") == 0
        assert "3 collected packages" in questions[0]

    @pytest.mark.parametrize("text", ["", "no", "y", "yes please"])
    def test_restart_needs_a_yes(self, open_run, command, monkeypatch, tmp_path, text):
        self.answer(monkeypatch, text)
        assert command("--restart") == 1
        assert fetch.count_collected(tmp_path / "data" / ".cache" / "fetch") == 3

    def test_restart_without_a_terminal_deletes_nothing(self, open_run, command, tmp_path):
        with open(os.devnull) as nothing:
            stdin, sys.stdin = sys.stdin, nothing
            try:
                assert command("--restart") == 1
            finally:
                sys.stdin = stdin
        assert fetch.count_collected(tmp_path / "data" / ".cache" / "fetch") == 3

    def test_restart_respects_the_wait(self, open_run, command, monkeypatch, tmp_path):
        work = tmp_path / "data" / ".cache" / "fetch"
        later = (fetch.utc_now() + timedelta(hours=1)).isoformat()
        fetch.write_run(work, {**fetch.read_run(work), "not_before": later})
        self.answer(monkeypatch, "yes")
        assert command("--restart") == 1
        assert work.exists()

    def test_restart_replaces_a_damaged_run(self, open_run, command, monkeypatch, tmp_path):
        (tmp_path / "data" / ".cache" / "fetch" / "run.json").write_text("{")
        assert command("--resume") == 1
        self.answer(monkeypatch, "yes")
        assert command("--restart") == 0

    def test_restart_without_a_run_asks_nothing(self, command, monkeypatch):
        questions = self.answer(monkeypatch, "no")
        assert command("--restart") == 0
        assert questions == []

    def test_a_stopped_run_can_be_finalized_after_24_hours(
        self, open_run, command, monkeypatch, tmp_path
    ):
        later = fetch.utc_now() + timedelta(hours=25)
        monkeypatch.setattr(fetch, "utc_now", lambda: later)
        assert command("--resume") == 1
        assert command("--finalize-partial") == 0
        assert len(list((tmp_path / "data" / ".cache" / "staging").iterdir())) == 1

    def test_the_active_baseline_is_not_changed(self, command, tmp_path):
        active = tmp_path / "data" / "prepared" / "snapshot" / "manifest.json"
        active.parent.mkdir(parents=True)
        active.write_text("active")
        assert command() == 0
        assert [p.name for p in active.parent.iterdir()] == ["manifest.json"]
        assert active.read_text() == "active"

    def test_trials_are_kept_apart(self, command, tmp_path):
        assert command("--packages", "beta,gamma") == 0
        assert not (tmp_path / "data" / ".cache" / "staging").exists()
        assert len(list((tmp_path / "data" / ".cache" / "trials").iterdir())) == 1

    @pytest.mark.parametrize("option", ["--resume", "--finalize-partial"])
    def test_there_must_be_a_run(self, command, option):
        assert command(option) == 1


class TestProcessCommand:
    def test_without_an_active_baseline(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "config").mkdir()
        shutil.copy(ROOT / "config" / "target.json", tmp_path / "config")
        assert cli.main(["process"]) == 1


class TestRealHttp:
    """The default opener against a local server."""

    @pytest.fixture
    def url(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body, headers, code = b'{"a": 1}', {}, 200
                if self.path == "/gzip":
                    body, headers = gzip.compress(body), {"Content-Encoding": "gzip"}
                elif self.path == "/bad-gzip":
                    headers = {"Content-Encoding": "gzip"}
                elif self.path == "/redirect":
                    code, headers = 302, {"Location": "/plain"}
                elif self.path == "/limit":
                    code, headers = 429, {"Retry-After": "7200"}
                elif self.path == "/agent":
                    body = json.dumps(self.headers["User-Agent"]).encode()
                elif self.path == "/slow":
                    stop.wait(5)
                self.send_response(code)
                length = len(body) + 10 if self.path == "/truncated" else len(body)
                for key, value in {**headers, "Content-Length": str(length)}.items():
                    self.send_header(key, value)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        stop = threading.Event()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}"
        stop.set()
        server.shutdown()
        server.server_close()

    def get(self, url):
        return Client(sleep=lambda seconds: None).get(url, fetch._parse_json)

    @pytest.mark.parametrize("path", ["/plain", "/gzip"])
    def test_body(self, url, path):
        assert self.get(url + path) == ({"a": 1}, url + path)

    def test_redirect(self, url):
        assert self.get(url + "/redirect") == ({"a": 1}, url + "/plain")

    @pytest.mark.parametrize("path", ["/truncated", "/bad-gzip"])
    def test_a_damaged_body_is_a_failure(self, url, path):
        with pytest.raises(FetchError, match="network"):
            self.get(url + path)

    def test_timeout(self, url, monkeypatch):
        monkeypatch.setattr(fetch, "TIMEOUT_SECONDS", 0.05)
        with pytest.raises(FetchError, match="network"):
            self.get(url + "/slow")

    def test_retry_after(self, url):
        with pytest.raises(CollectionStopped):
            self.get(url + "/limit")

    def test_the_user_agent_has_no_personal_details(self, url):
        assert self.get(url + "/agent")[0].startswith("Python-urllib/")
