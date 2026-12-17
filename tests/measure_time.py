"""Average response time of the main pages (uses the real local DB and the demo accounts).

Run from the project root:  venv/bin/python tests/measure_time.py
Each page is requested REPEATS times through the Flask test client and timed
with time.perf_counter, so the result has no network delay.
"""
import sys
from datetime import date, timedelta
from time import perf_counter

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from app import app  # noqa: E402
from database import get_connection  # noqa: E402
from demo_seed import DEMO_EMAIL, DEMO_PASSWORD, PSY_EMAIL  # noqa: E402

REPEATS = 30


def logged_in(email):
    client = app.test_client()
    client.post("/login", data={"email": email, "password": DEMO_PASSWORD})
    return client


def measure(client, url):
    """Returns (status code, average time in ms); the first request is a warm-up."""
    client.get(url)
    total = 0.0
    for _ in range(REPEATS):
        start = perf_counter()
        response = client.get(url)
        total += perf_counter() - start
    return response.status_code, total / REPEATS * 1000


with get_connection() as conn:
    row = conn.execute("""
        SELECT a.id
        FROM session_outcomes o
        JOIN appointments a ON o.appointment_id = a.id
        JOIN users u ON a.user_id = u.id
        WHERE u.email = %s
    """, (DEMO_EMAIL,)).fetchone()
if row is None:
    sys.exit("Спочатку створіть демо-акаунти: python tests/demo_seed.py")

user, psychologist = logged_in(DEMO_EMAIL), logged_in(PSY_EMAIL)
tomorrow = (date.today() + timedelta(days=1)).isoformat()

pages = [
    ("Головна", user, "/"),
    ("Каталог без фільтрів", user, "/psychologists"),
    ("Каталог: Львів, за рейтингом", user, "/psychologists?city=Львів&sort_by=rating"),
    ("Профіль психолога", user, "/psychologists/2"),
    ("Список статей", user, "/articles"),
    ("Сторінка статті", user, "/articles/15"),
    ("Мої записи", user, "/my-appointments"),
    ("Рекомендації психолога", user, f"/my-appointments/{row[0]}"),
    ("Щоденник емоцій", user, "/mood-diary"),
    ("API зайнятих слотів", user, f"/api/taken-slots/2?date={tomorrow}"),
    ("Кабінет психолога", psychologist, "/cabinet"),
    ("Підсумок консультації", psychologist, f"/cabinet/sessions/{row[0]}"),
]

print(f"{'Сторінка':<32}{'Код':>5}{'Час, мс':>10}")
for name, client, url in pages:
    code, ms = measure(client, url)
    print(f"{name:<32}{code:>5}{ms:>10.1f}")
