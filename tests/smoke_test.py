"""End-to-end smoke test for MindCare (uses the real local DB, cleans up after itself).

Run from the project root:  venv/bin/python tests/smoke_test.py
"""
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, ".")
from app import app  # noqa: E402
from database import get_connection  # noqa: E402

# Test-only account, created and deleted by this script.
EMAIL = "qa.tester@mindcare.test"
PASSWORD = "qa-test-pass-123"

failures = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        failures.append(label)


def cleanup():
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE email=%s", (EMAIL,))
        row = cur.fetchone()
        if row:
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

print("Plurals")
from app import plural  # noqa: E402
check([plural(n, "відгук", "відгуки", "відгуків") for n in (1, 2, 5, 11, 21, 22, 112)] ==
      ["1 відгук", "2 відгуки", "5 відгуків", "11 відгуків", "21 відгук", "22 відгуки", "112 відгуків"],
      "Ukrainian plural rules")

cleanup()
print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
sys.exit(1 if failures else 0)
