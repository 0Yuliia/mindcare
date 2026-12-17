"""Demo accounts (a client and a psychologist) with sample data for screenshots and the defence demo.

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

# Demo psychologist: owns the profile of psychologist no. 1 and opens /cabinet.
PSY_NAME = "Анна Коваль"
PSY_EMAIL = "psychologist@mindcare.test"
PSY_PROFILE_ID = 1


def cleanup():
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE email = ANY(%s)", ([DEMO_EMAIL, PSY_EMAIL],))
        rows = cur.fetchall()
        if not rows:
            return
        for (uid,) in rows:
            # Outcomes and homework are removed together with appointments (ON DELETE CASCADE),
            # the psychologist profile stays and only loses its owner (ON DELETE SET NULL).
            for table in ("notifications", "reviews", "favorites", "saved_articles",
                          "mood_entries", "appointments"):
                cur.execute(f"DELETE FROM {table} WHERE user_id = %s", (uid,))
            cur.execute("DELETE FROM users WHERE id = %s", (uid,))
    print("Демо-акаунти видалено.")


def seed():
    cleanup()
    uid = register_user(DEMO_NAME, DEMO_EMAIL, DEMO_PASSWORD)
    psy_uid = register_user(PSY_NAME, PSY_EMAIL, DEMO_PASSWORD)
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
            (1, today - timedelta(days=12), time(14, 0), "Завершено"),
            (1, today - timedelta(days=5), time(14, 0), "Заплановано"),
            (5, today + timedelta(days=4), time(10, 0), "Скасовано"),
        ]
        for pid, d, t, status in appointments:
            cur.execute(
                "INSERT INTO appointments (user_id, psychologist_id, date, time, status) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (uid, pid, d, t, status),
            )
            if status == "Завершено":
                finished_id = cur.fetchone()[0]

        cur.execute(
            "UPDATE psychologists SET user_id = %s WHERE id = %s AND user_id IS NULL",
            (psy_uid, PSY_PROFILE_ID),
        )
        cur.execute(
            "INSERT INTO session_outcomes (appointment_id, summary, recommendations) VALUES (%s, %s, %s)",
            (
                finished_id,
                "Говорили про втому під час сесії та звичку відкладати відпочинок. "
                "Помітили, що тривога найсильніша ввечері, коли немає плану на завтра.",
                "Лягати спати до 23:30 хоча б п’ять днів на тиждень.\n"
                "Робити перерву на 10 хвилин після кожної години навчання.",
            ),
        )
        homework = [
            ("Щовечора записувати три емоції дня у щоденник", today - timedelta(days=5), True,
             "Виходило майже щодня, найважче було у вихідні."),
            ("Скласти список справ, які допомагають відпочити", today + timedelta(days=3), False, ""),
        ]
        for task, due, done, comment in homework:
            cur.execute(
                "INSERT INTO homework (appointment_id, task, due_date, is_done, client_comment) "
                "VALUES (%s, %s, %s, %s, %s)",
                (finished_id, task, due, done, comment),
            )

        for pid in (2, 8):
            cur.execute("INSERT INTO favorites (user_id, psychologist_id) VALUES (%s, %s)", (uid, pid))
        for aid in (15, 1):
            cur.execute("INSERT INTO saved_articles (user_id, article_id) VALUES (%s, %s)", (uid, aid))

    print(f"Демо-акаунти створено: {DEMO_EMAIL} (клієнт), {PSY_EMAIL} (психолог)")


if __name__ == "__main__":
    cleanup() if "--cleanup" in sys.argv else seed()
