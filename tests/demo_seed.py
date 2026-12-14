"""Demo account with sample data for screenshots and the defence demo.

Create:  venv/bin/python tests/demo_seed.py
Remove:  venv/bin/python tests/demo_seed.py --cleanup
"""
import sys
from datetime import date, datetime, time, timedelta

sys.path.insert(0, ".")
from database import get_connection, register_user  # noqa: E402

# Demo-only account (local database).
DEMO_NAME = "Марта"
DEMO_EMAIL = "demo@mindcare.test"
DEMO_PASSWORD = "demo-mindcare-2026"


def cleanup():
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE email = %s", (DEMO_EMAIL,))
        row = cur.fetchone()
        if not row:
            return
        uid = row[0]
        cur.execute("DELETE FROM notifications WHERE user_id = %s", (uid,))
        for table in ("reviews", "favorites", "saved_articles", "mood_entries", "appointments"):
            cur.execute(f"DELETE FROM {table} WHERE user_id = %s", (uid,))
        cur.execute("DELETE FROM users WHERE id = %s", (uid,))
    print("Демо-акаунт видалено.")


def seed():
    cleanup()
    uid = register_user(DEMO_NAME, DEMO_EMAIL, DEMO_PASSWORD)
    today = date.today()

    mood_rows = [
        (6, 3, "Втома, Тривога", "Багато навчання, мало сну."),
        (5, 2, "Сум, Самотність", ""),
        (4, 3, "Спокій", "Прогулянка в парку трохи допомогла."),
        (3, 4, "Радість, Спокій", ""),
        (2, 4, "Натхнення", "Закінчила частину проєкту."),
        (1, 5, "Радість, Вдячність", "Зустріч із друзями."),
        (0, 4, "Спокій, Натхнення", ""),
    ]

    with get_connection() as conn, conn.cursor() as cur:
        for days_ago, level, emotions, note in mood_rows:
            created = datetime.combine(today - timedelta(days=days_ago), time(20, 15))
            cur.execute(
                "INSERT INTO mood_entries (user_id, mood_level, emotions, note, created_at) "
                "VALUES (%s, %s, %s, %s, %s)",
                (uid, level, emotions, note, created),
            )

        appointments = [
            (2, today + timedelta(days=2), time(16, 0), "Заплановано"),
            (8, today + timedelta(days=6), time(11, 0), "Заплановано"),
            (1, today - timedelta(days=5), time(14, 0), "Заплановано"),
            (5, today + timedelta(days=4), time(10, 0), "Скасовано"),
        ]
        for pid, d, t, status in appointments:
            cur.execute(
                "INSERT INTO appointments (user_id, psychologist_id, date, time, status) "
                "VALUES (%s, %s, %s, %s, %s)",
                (uid, pid, d, t, status),
            )

        for pid in (2, 8):
            cur.execute("INSERT INTO favorites (user_id, psychologist_id) VALUES (%s, %s)", (uid, pid))
        for aid in (15, 1):
            cur.execute("INSERT INTO saved_articles (user_id, article_id) VALUES (%s, %s)", (uid, aid))

    print(f"Демо-акаунт створено: {DEMO_EMAIL}")


if __name__ == "__main__":
    cleanup() if "--cleanup" in sys.argv else seed()
