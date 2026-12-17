"""End-to-end smoke test for MindCare (uses the real local DB, cleans up after itself).

Run from the project root:  venv/bin/python tests/smoke_test.py
"""
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, ".")
from app import app  # noqa: E402
from database import get_connection  # noqa: E402

# Test-only accounts, created and deleted by this script.
EMAIL = "qa.tester@mindcare.test"
PSY_EMAIL = "qa.psychologist@mindcare.test"
OTHER_EMAIL = "qa.other@mindcare.test"
PASSWORD = "qa-test-pass-123"

failures = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        failures.append(label)


def cleanup():
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE email = ANY(%s)", ([EMAIL, PSY_EMAIL, OTHER_EMAIL],))
        for row in cur.fetchall():
            for t in ("reviews", "favorites", "saved_articles", "mood_entries", "appointments"):
                cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (row[0],))
            cur.execute("DELETE FROM users WHERE id=%s", (row[0],))


cleanup()
anon = app.test_client()

print("Public pages")
for url in ["/", "/psychologists", "/psychologists?city=Львів&sort_by=rating",
            "/psychologists?max_price=1", "/psychologists/2", "/articles",
            "/articles?category_id=1", "/articles/15", "/login", "/register"]:
    r = anon.get(url)
    check(r.status_code == 200, f"GET {url} -> {r.status_code}")

check(anon.get("/psychologists/999").status_code == 404, "unknown psychologist -> 404 page")
check("404" in anon.get("/nope").text, "unknown URL -> styled 404")

r = anon.get("/psychologists?max_price=1")
check("Нікого не знайдено" in r.text, "empty filter result shows empty state")

r = anon.get("/articles/15")
check(r.text.count("<p>") >= 3, "article text split into paragraphs")

print("Auth & redirects")
r = anon.get("/book/2")
check("/login?next=/book/2" in r.headers.get("Location", ""), "anon booking -> login with next")

c = app.test_client()
r = c.post("/register", data={"name": "QA", "email": EMAIL, "password": "short"})
check("щонайменше 8" in r.text and 'value="QA"' in r.text, "short password: error + form keeps values")
r = c.post("/register", data={"name": "QA", "email": EMAIL, "password": PASSWORD, "next": "/mood-diary"})
check(r.headers.get("Location") == "/mood-diary", "register returns to next page")
check(c.get("/login").status_code == 302, "logged-in user is redirected away from /login")

c2 = app.test_client()
r = c2.post("/login", data={"email": EMAIL, "password": "wrong-pass"})
check("Неправильний" in r.text and EMAIL in r.text, "wrong password: error + email kept")
r = c2.post("/login", data={"email": EMAIL, "password": PASSWORD, "next": "//evil.com"})
check(r.headers.get("Location") == "/", "open redirect blocked")

print("Logged-in pages")
for url in ["/", "/my-appointments", "/favorites", "/saved-articles", "/mood-diary"]:
    r = c.get(url)
    check(r.status_code == 200, f"GET {url} -> {r.status_code}")
r = c.get("/psychologists")
check("/mood-diary" in r.text and "/logout" in r.text, "nav has diary + logout on every page")

print("Mood diary")
r = c.post("/mood-diary", data={"mood_level": 4, "emotions": ["Спокій", "Радість"], "note": "тест"}, follow_redirects=True)
check("Запис збережено" in r.text, "mood save shows confirmation on the same page")
r = c.post("/mood-diary", data={"mood_level": 4}, follow_redirects=True)
check("хоча б одну емоцію" in r.text, "mood without emotions -> error shown")
check("1 запис" in r.text, "plural: '1 запис'")
entry_id = re.search(r"/delete-mood-entry/(\d+)", r.text).group(1)
r = c.post(f"/delete-mood-entry/{entry_id}", follow_redirects=True)
check("Запис видалено" in r.text, "mood entry delete works")

print("Favorites & saved articles")
r = c.post("/favorite/2", follow_redirects=True)
check("В обраному" in r.text, "profile button reflects 'in favorites' state")
r = c.post("/favorite/2", data={"next": "/favorites"}, follow_redirects=True)
check("Поки що тут порожньо" in r.text, "remove from favorites page stays on favorites")
r = c.post("/save-article/15", follow_redirects=True)
check("Статтю збережено" in r.text and "Збережено" in r.text, "article save: flash + saved state")
r = c.get("/articles")
check("saved-mark" in r.text, "articles list marks saved article")
c.post("/save-article/15")

print("Reviews")
c.post("/add-review/3", data={"rating": 5, "comment": "ok"})
r = c.post("/add-review/3", data={"rating": 1, "comment": "dup"}, follow_redirects=True)
check("вже залишили відгук" in r.text, "second review blocked")
check(r.text.count(">dup<") == 0, "duplicate review not stored")

print("Booking")
day = (date.today() + timedelta(days=3)).isoformat()
r = c.post("/book/2", data={"date": day, "time": "03:17"}, follow_redirects=True)
check("доступних часових слотів" in r.text, "off-grid time rejected")
r = c.post("/book/2", data={"date": day, "time": "10:00"})
check(r.headers.get("Location") == "/my-appointments", "booking redirects to my appointments")
r = c.get("/my-appointments")
check("Консультацію заплановано" in r.text, "booking confirmation shown")
r = c.get(f"/api/taken-slots/2?date={day}")
check("10:00" in r.get_json()["taken"], "taken slot reported by API")
r = c.post("/book/2", data={"date": day, "time": "10:00"}, follow_redirects=True)
check("уже зайнятий" in r.text, "double booking blocked")
r = c.get("/my-appointments")
check("Майбутні" in r.text and "Заплановано" in r.text, "upcoming section shown")
r = c.get("/")
check("Найближча консультація" in r.text, "home shows next appointment")
appt_id = re.search(r"/cancel-appointment/(\d+)", c.get("/my-appointments").text).group(1)
r = c.post(f"/cancel-appointment/{appt_id}", follow_redirects=True)
check("Запис скасовано" in r.text and "Скасовані" in r.text, "cancel moves to cancelled section")

print("Psychologist cabinet, outcomes and homework")
psy, other = app.test_client(), app.test_client()
psy.post("/register", data={"name": "QA Psy", "email": PSY_EMAIL, "password": PASSWORD})
other.post("/register", data={"name": "QA Other", "email": OTHER_EMAIL, "password": PASSWORD})
check("/login" in anon.get("/cabinet").headers.get("Location", ""), "anon cabinet -> login")
check(c.get("/cabinet").status_code == 404, "ordinary client has no cabinet")
check("/cabinet" not in c.get("/").text, "client does not see the cabinet link")

with get_connection() as conn, conn.cursor() as cur:
    cur.execute("SELECT id FROM psychologists WHERE user_id IS NULL ORDER BY id DESC LIMIT 2")
    own_id, foreign_id = (row[0] for row in cur.fetchall())
    ids = []
    for pid, day_shift, status in ((own_id, -2, "Заплановано"), (own_id, 2, "Заплановано"),
                                   (own_id, -3, "Скасовано"), (foreign_id, -2, "Заплановано")):
        cur.execute("INSERT INTO appointments (user_id, psychologist_id, date, time, status) "
                    "SELECT id, %s, %s, '08:00', %s FROM users WHERE email=%s RETURNING id",
                    (pid, date.today() + timedelta(days=day_shift), status, EMAIL))
        ids.append(cur.fetchone()[0])
past_id, future_id, cancelled_id, foreign_appt = ids

r = app.test_cli_runner().invoke(args=["link-psychologist", str(own_id), PSY_EMAIL])
check("Доступ до кабінету надано" in r.output, "CLI links account to profile")
r = psy.get("/cabinet")
check(r.status_code == 200 and "Чекають на підсумок" in r.text, "psychologist opens the cabinet")
check(not any(x in r.text for x in ("/mood-diary", "/my-appointments", "/favorites")), "psychologist menu has no client items")
check(psy.get("/").headers.get("Location") == "/cabinet", "psychologist home page is the cabinet")
blocked = [psy.get(u) for u in (f"/book/{foreign_id}", "/mood-diary", "/my-appointments", "/favorites")]
blocked += [psy.post(u, data={"rating": 5}) for u in (f"/book/{foreign_id}", f"/favorite/{foreign_id}", f"/add-review/{foreign_id}")]
check(all(x.headers.get("Location") == "/cabinet" for x in blocked), "client actions are closed for psychologists")
r = psy.get(f"/psychologists/{own_id}")
check("Так вашу анкету бачать клієнти" in r.text and f"/book/{own_id}" not in r.text and "review-form" not in r.text,
      "own profile has no booking or review form")

outcome = {"summary": "Підсумок <b>QA</b>", "recommendations": "Більше спати"}
check(c.get(f"/my-appointments/{past_id}").status_code == 404, "no outcome yet -> 404 for client")
psy.post(f"/cabinet/sessions/{past_id}/homework", data={"task": "зарано"})
r = psy.post(f"/cabinet/sessions/{past_id}", data={"summary": "  "})
check("Напишіть короткий підсумок" in r.text, "empty summary rejected")
r = psy.post(f"/cabinet/sessions/{past_id}", data=outcome, follow_redirects=True)
check("Підсумок збережено" in r.text, "outcome saved")
check("зарано" not in r.text, "homework before the outcome is not stored")
psy.post(f"/cabinet/sessions/{future_id}", data=outcome)
psy.post(f"/cabinet/sessions/{cancelled_id}", data=outcome)
r = psy.post(f"/cabinet/sessions/{foreign_appt}", data=outcome)
check(r.status_code == 404, "another psychologist's session -> 404")
with get_connection() as conn:
    rows = conn.execute("SELECT appointment_id FROM session_outcomes WHERE appointment_id = ANY(%s)", (ids,)).fetchall()
    status = conn.execute("SELECT status FROM appointments WHERE id=%s", (past_id,)).fetchone()[0]
check(rows == [(past_id,)], "no outcome for future, cancelled or foreign sessions")
check(status == "Завершено", "outcome marks the appointment as finished")

hw_url = f"/cabinet/sessions/{past_id}/homework"
r = psy.post(hw_url, data={"task": "Завдання А", "due_date": (date.today() + timedelta(days=5)).isoformat()}, follow_redirects=True)
check("Завдання А" in r.text, "homework added")
r = psy.post(hw_url, data={"task": "Старе", "due_date": "2020-01-01"}, follow_redirects=True)
check("не може бути в минулому" in r.text, "past due date rejected")
r = psy.post(hw_url, data={"task": "Завдання Б"}, follow_redirects=True)
hw_ids = [int(x) for x in re.findall(r"/cabinet/homework/(\d+)/delete", r.text)]
check(len(hw_ids) == 2, "two tasks listed")

r = c.get(f"/my-appointments/{past_id}")
check("Більше спати" in r.text and "Завдання А" in r.text, "client sees recommendations and homework")
check("&lt;b&gt;QA" in r.text, "outcome text is escaped")
check(other.get(f"/my-appointments/{past_id}").status_code == 404, "another client cannot open the outcome")
check(other.post(f"/homework/{hw_ids[0]}", data={"is_done": "1"}).status_code == 404, "another client cannot change homework")
r = c.post(f"/homework/{hw_ids[0]}", data={"is_done": "1", "comment": "Зроблено QA"}, follow_redirects=True)
check("Завдання виконано" in r.text and "1 з 2" in r.text, "client marks homework as done")
check("Завдання: 1 з 2" in c.get("/my-appointments").text, "progress shown in my appointments")
check("Зроблено QA" in psy.get(f"/cabinet/sessions/{past_id}").text, "psychologist sees the client's comment")
psy.post(f"/cabinet/homework/{hw_ids[0]}/delete")
psy.post(f"/cabinet/homework/{hw_ids[1]}/delete")
r = psy.get(f"/cabinet/sessions/{past_id}")
check("Завдання А" in r.text and "Завдання Б" not in r.text, "only unfinished homework can be deleted")
c.post(f"/cancel-appointment/{past_id}")
check(c.get(f"/my-appointments/{past_id}").status_code == 200 and "Рекомендації" in c.get("/my-appointments").text,
      "finished appointment cannot be cancelled")

print("Plurals")
from app import plural  # noqa: E402
check([plural(n, "відгук", "відгуки", "відгуків") for n in (1, 2, 5, 11, 21, 22, 112)] ==
      ["1 відгук", "2 відгуки", "5 відгуків", "11 відгуків", "21 відгук", "22 відгуки", "112 відгуків"],
      "Ukrainian plural rules")

cleanup()
print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
sys.exit(1 if failures else 0)
