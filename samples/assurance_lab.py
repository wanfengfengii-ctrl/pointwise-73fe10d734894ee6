"""Loopback request exercises for the museum hall service."""

import argparse
import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from catalog.validation import ServiceError
from switch.decision import commit_independent_room
from switch.storage import open_database, transaction


ROOMS = ("jia", "yi")
TEXT = {"text_id": "one-hall", "revision": "r1", "body": "两厅中会有一厅继续讲解地球岩层。"}


class Hall:
    def __init__(self, db, *, room=None, dispatch="manual"):
        self.db = db
        self.room = room
        self.dispatch = dispatch
        self.process = None
        self.address = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exception):
        self.stop()

    def start(self):
        if self.process is not None:
            raise RuntimeError("Hall process is already running")
        args = [sys.executable, "-B", "-m", "switch.service", "--db", str(self.db),
                "--port", "0", "--dispatch", self.dispatch]
        if self.room is not None:
            args += ["--room", self.room]
        self.process = subprocess.Popen(args, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        try:
            if not select.select([self.process.stdout], [], [], 8)[0]:
                raise RuntimeError("Hall startup timed out")
            line = self.process.stdout.readline().strip()
            prefix = "Listening at http://127.0.0.1:"
            if not line.startswith(prefix) or not line[len(prefix):].isdigit():
                raise RuntimeError(f"Unexpected hall startup output: {line!r}")
            self.address = line.removeprefix("Listening at ")
        except BaseException:
            self.stop()
            raise

    def stop(self):
        process = self.process
        if process is None:
            return
        try:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        finally:
            process.stdout.close()
            self.process = self.address = None

    def request(self, path, payload=None, *, status=200):
        if self.address is None:
            raise RuntimeError("The requested hall process is stopped")
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {} if data is None else {"Content-Type": "application/json"}
        request = Request(self.address + path, data=data, headers=headers)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            body = json.load(response)
            assert response.status == status, (path, status, response.status, body)
            return body


def prepare_round(desk, change_id):
    desk.request("/register", {"texts": [TEXT]})
    preparations = {}
    for room in ROOMS:
        ready = desk.request("/prepare", {"change_id": change_id, "room": room, "scene_id": "B"})
        preparations[room] = ready["preparation_id"]
    request = dict(change_id=change_id, mode="independent", before=["A", "A"], target=["B", "B"],
                   preparations=preparations)
    desk.request("/change", request, status=202)
    return request


def ordinary_room(desk, change_id):
    with open_database(desk.db) as db, transaction(db, write=True):
        return commit_independent_room(db, change_id, "jia", apply_target=True, confirmed=False)


def baseline(root):
    with Hall(root / "desk.sqlite3") as desk:
        request = prepare_round(desk, "R")
        notice = desk.request("/apply_notice", dict(notice_id="ordinary", change_id="R",
                              text_id=TEXT["text_id"], revision=TEXT["revision"],
                              applies_to=[["A", "B"], ["B", "A"]]), status=202)
        desk.request("/notices/ordinary", status=404)
        ordinary_room(desk, "R")
    with Hall(root / "desk.sqlite3", dispatch="automatic") as desk:
        desk.request("/change", request, status=202)
    with open_database(root / "desk.sqlite3") as db, transaction(db, write=True):
        from switch.decision import confirm_change
        confirm_change(db, "R", "jia")
    with Hall(root / "desk.sqlite3") as desk:
        settled = desk.request("/changes/R")
        assert settled["result"] == ["B", "B"], settled
    print(json.dumps({"notice": notice["status"], "ordinary_result": settled["result"]}, ensure_ascii=False))


def assurance_request(change_id):
    return dict(assurance_id="promise-" + change_id, change_id=change_id,
                text_id=TEXT["text_id"], revision=TEXT["revision"])


def physical_first(root):
    with Hall(root / "old-first.sqlite3") as desk:
        prepare_round(desk, "old-first")
        ordinary_room(desk, "old-first")
        assert not desk.request("/changes/old-first", status=202)["receipts"]
        request = assurance_request("old-first")
        desk.request("/assurances", request, status=409)
        desk.request("/notices/" + request["assurance_id"], status=404)


def fulfill(root, keeper, foreign_receipt=None):
    change_id = "R-" + keeper
    request = assurance_request(change_id)
    assurance_id = request["assurance_id"]
    permit_id = "ticket-" + change_id
    shift = dict(shift_id="close-" + change_id, change_ids=[change_id])
    notice_path = "/notices/" + assurance_id
    query_path = "/assurances/" + assurance_id
    with Hall(root / (change_id + "-desk.sqlite3")) as desk:
        ordinary_request = prepare_round(desk, change_id)
        published = desk.request("/assurances", request)
        notice = desk.request(notice_path)
        assert notice == published["notice"] and notice["body"] == TEXT["body"], notice
        assert desk.request(query_path)["permit_id"] is None
        try:
            ordinary_room(desk, change_id)
        except ServiceError as error:
            assert error.http_status == 409, error
        else:
            raise AssertionError("Ordinary hall execution bypassed a public assurance")
        desk.stop()
        desk.dispatch = "automatic"
        desk.start()
        desk.request("/change", ordinary_request, status=409)
        policy = published["policy"]
        assert policy in ("assigned", "on_site"), published
        first, second = ROOMS
        issue = dict(assurance_id=assurance_id, permit_id=permit_id)
        issue.update({"keeper": keeper} if policy == "assigned" else {"lead": first})
        issued = desk.request("/assurance-permits", issue)
        permits = issued["permits"]
        with Hall(root / (change_id + "-" + first + ".sqlite3"), room=first) as a, Hall(
            root / (change_id + "-" + second + ".sqlite3"), room=second
        ) as b:
            b.request("/assurance-install", {"permit": permits[first]}, status=409)
            a.request("/assurance-install", {"permit": permits[first]})
            b.request("/assurance-install", {"permit": permits[second]})
            desk.stop()
            first_action = dict(request_id="first", permit_id=permit_id, apply_target=first != keeper)
            second_action = dict(request_id="second", permit_id=permit_id, apply_target=second != keeper)
            if policy == "on_site":
                b.request("/assurance-execute", second_action, status=202)
            b.stop()
            first_result = a.request("/assurance-execute", first_action)
            a.stop()
            a.start()
            assert a.request("/assurance-execute", first_action) == first_result
            a.request("/assurance-execute", {**first_action, "apply_target": first == keeper}, status=409)
            a.stop()
            b.start()
            if policy == "on_site":
                second_action["lead_receipt"] = first_result["receipt"]
            wrong_action = {**second_action, "request_id": "wrong-action", "apply_target": second == keeper}
            b.request("/assurance-execute", wrong_action, status=409)
            second_result = b.request("/assurance-execute", second_action)
            b.stop()
            b.start()
            assert b.request("/assurance-execute", second_action) == second_result
        receipts = [second_result["receipt"], first_result["receipt"]]
        by_room = {receipt["room"]: receipt for receipt in receipts}
        for room in ROOMS:
            receipt = by_room[room]
            assert receipt["assurance_id"] == assurance_id and receipt["permit_id"] == permit_id, receipt
            assert receipt["change_id"] == change_id and receipt["before"] == "A" and receipt["target"] == "B", receipt
            assert receipt["applied"] is (room != keeper), receipt
        result = ["A" if room == keeper else "B" for room in ROOMS]
        assert [by_room[room]["after"] for room in ROOMS] == result
        desk.start()
        assert desk.request("/assurances", request) == published
        assert desk.request("/assurance-permits", issue) == issued
        desk.request("/assurance-returns", dict(assurance_id=assurance_id, receipt=receipts[0]))
        if foreign_receipt is not None:
            desk.request("/assurance-returns", dict(assurance_id=assurance_id, receipt=foreign_receipt), status=409)
        desk.request("/changes/" + change_id, status=202)
        assert change_id in desk.request("/close_shift", shift, status=202)["waiting"]
        desk.request("/assurance-returns", dict(assurance_id=assurance_id, receipt=receipts[1]))
        completed = desk.request("/changes/" + change_id)
        assert completed["result"] == result, completed
        assert set(r["receipt_id"] for r in desk.request(query_path)["receipts"]) == {
            r["receipt_id"] for r in receipts}
        frozen = desk.request("/close_shift", shift)
        entry = frozen["rounds"][0]
        assert entry["result"] == result and notice in entry["notices"], entry
        assert {r["room"]: r for r in entry["receipts"]} == by_room, entry
        desk.stop()
        desk.start()
        assert desk.request("/shifts/" + shift["shift_id"]) == frozen
    print(json.dumps({"policy": policy, "notice": notice, "settled": completed, "shift": frozen}, ensure_ascii=False))
    return by_room["jia"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("baseline", "assurance"), nargs="?", default="baseline")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hall-exercise-") as directory:
        root = Path(directory)
        if args.mode == "baseline":
            baseline(root)
        else:
            physical_first(root)
            prior = fulfill(root, "yi")
            fulfill(root, "jia", foreign_receipt=prior)


if __name__ == "__main__":
    main()
