"""Exam-morning load test: students checking their seat, timetable and notifications.

Run (against a server with a seeded database; the student logins are the seeded USNs):

    locust -f loadtest/locustfile.py --host http://localhost:8000 --headless -u 500 -r 50 -t 5m --csv results/exam-morning

Mix (per student, per iteration): seat 40%, timetable 25%, notifications 20%, hall ticket 5%, courses 10%.
Each simulated student logs in once, then uses its token. A wait of 3-10 s models a student reading the screen.
Students are picked from the seeded roster; every request must succeed (non-2xx is reported as a failure).
"""

from __future__ import annotations

import itertools
import os
import threading

from locust import HttpUser, between, task

PASSWORD = os.environ.get("LOADTEST_PASSWORD", "Passw0rd!")
YEAR = os.environ.get("LOADTEST_YEAR", "2025-26")
# seeded students: 1KE23CS001..1KE23CS040 (CSE) and the other departments; the list is cycled by the spawner
_USNS = [f"1KE23{d}{n:03d}" for d in ("CS", "EC", "CV") for n in range(1, 111)]
_counter = itertools.count()
_lock = threading.Lock()


def _next_usn() -> str:
    with _lock:
        i = next(_counter)
    return _USNS[i % len(_USNS)]


class Student(HttpUser):
    """One student: logs in when it has no token (and again after a 401), then uses the student screens."""

    wait_time = between(3, 10)
    headers: dict[str, str]
    usn: str

    def on_start(self) -> None:
        self.usn = _next_usn()
        self.headers = {}

    def _login(self) -> None:
        with self.client.post(
            "/api/v1/auth/login",
            json={"email": self.usn, "password": PASSWORD, "portal": "student"},
            name="POST /auth/login",
            catch_response=True,
        ) as r:
            if r.status_code == 200:
                self.headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
                r.success()
            else:
                self.headers = {}
                r.failure(f"login -> {r.status_code}")

    def _get(self, path: str, name: str) -> None:
        if not self.headers:
            self._login()
            if not self.headers:
                return  # the student could not sign in; they try again on their next screen
        with self.client.get(path, headers=self.headers, name=name, catch_response=True) as r:
            if r.status_code == 401:
                self.headers = {}  # token expired or invalid: sign in again next time
                r.failure("401 after login")
            elif r.status_code == 200:
                r.success()
            else:
                r.failure(f"{r.status_code}")

    @task(40)
    def my_seat(self) -> None:
        self._get("/api/v1/me/seat", "GET /me/seat")

    @task(25)
    def my_timetable(self) -> None:
        self._get(f"/api/v1/me/timetable?academic_year={YEAR}", "GET /me/timetable")

    @task(20)
    def my_notifications(self) -> None:
        self._get("/api/v1/me/notifications?limit=10", "GET /me/notifications")

    @task(10)
    def my_courses(self) -> None:
        self._get(f"/api/v1/me/courses?academic_year={YEAR}", "GET /me/courses")

    @task(5)
    def my_hall_ticket(self) -> None:
        self._get(f"/api/v1/me/hall-ticket.pdf?academic_year={YEAR}", "GET /me/hall-ticket.pdf")
