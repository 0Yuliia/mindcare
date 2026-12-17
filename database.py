import psycopg
from werkzeug.security import generate_password_hash

def get_connection():
    return psycopg.connect(
        dbname="psychology_app",
        user="postgres",
        host="localhost",
        port=5432
    )


def get_all_cities():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT city
                FROM psychologists
                ORDER BY city
            """)

            return cur.fetchall()


def get_all_specializations():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name
                FROM specializations
                ORDER BY name
            """)

            return cur.fetchall()


# Psychologist row: (id, name, description, experience, price, city, avg_rating, review_count)
PSYCHOLOGIST_WITH_RATING_SQL = """
    SELECT
        p.id,
        p.name,
        p.description,
        p.experience,
        p.price,
        p.city,
        rs.avg_rating,
        COALESCE(rs.review_count, 0)
    FROM psychologists p
    LEFT JOIN (
        SELECT psychologist_id,
               ROUND(AVG(rating), 1) AS avg_rating,
               COUNT(*) AS review_count
        FROM reviews
        GROUP BY psychologist_id
    ) rs ON rs.psychologist_id = p.id
"""


def get_filtered_psychologists(city=None, max_price=None, specialization_id=None, sort_by=None, limit=None):
    query = PSYCHOLOGIST_WITH_RATING_SQL + " WHERE 1=1"

    params = []

    if city:
        query += " AND p.city = %s"
        params.append(city)

    if max_price is not None:
        query += " AND p.price <= %s"
        params.append(max_price)

    if specialization_id is not None:
        query += """
            AND EXISTS (
                SELECT 1
                FROM psychologist_specializations ps
                WHERE ps.psychologist_id = p.id
                  AND ps.specialization_id = %s
            )
        """
        params.append(specialization_id)

    if sort_by == "rating":
        query += " ORDER BY rs.avg_rating DESC NULLS LAST, rs.review_count DESC NULLS LAST"
    elif sort_by == "price":
        query += " ORDER BY p.price ASC"
    elif sort_by == "experience":
        query += " ORDER BY p.experience DESC"
    else:
        query += " ORDER BY p.id"

    if limit:
        query += " LIMIT %s"
        params.append(limit)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchall()

def get_psychologist_by_id(psychologist_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name, description, experience, price, city
                FROM psychologists
                WHERE id = %s
            """, (psychologist_id,))

            return cur.fetchone()


def get_psychologist_specializations(psychologist_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.name
                FROM psychologist_specializations ps
                JOIN specializations s
                    ON ps.specialization_id = s.id
                WHERE ps.psychologist_id = %s
                ORDER BY s.name
            """, (psychologist_id,))

            return cur.fetchall()


def get_psychologist_reviews(psychologist_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT u.name, r.rating, r.comment
                FROM reviews r
                JOIN users u
                    ON r.user_id = u.id
                WHERE r.psychologist_id = %s
                ORDER BY r.id DESC
            """, (psychologist_id,))

            return cur.fetchall()

def register_user(name, email, password):
    password_hash = generate_password_hash(password)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO users (name, email, password)
                VALUES (%s, %s, %s)
                RETURNING id
            """, (name, email, password_hash))

            user_id = cur.fetchone()[0]

    return user_id


def get_user_by_email(email):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name, email, password
                FROM users
                WHERE email = %s
            """, (email,))

            return cur.fetchone()

def is_appointment_available(psychologist_id, appointment_date, appointment_time):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT EXISTS (
                    SELECT 1
                    FROM appointments
                    WHERE psychologist_id = %s
                      AND date = %s
                      AND time = %s
                      AND status != 'Скасовано'
                )
            """, (psychologist_id, appointment_date, appointment_time))

            is_taken = cur.fetchone()[0]

    return not is_taken


def create_appointment(user_id, psychologist_id, appointment_date, appointment_time):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO appointments (
                    user_id,
                    psychologist_id,
                    date,
                    time,
                    status
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """, (
                user_id,
                psychologist_id,
                appointment_date,
                appointment_time,
                "Заплановано"
            ))

            appointment_id = cur.fetchone()[0]

    return appointment_id

def get_user_appointments(user_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    a.id,
                    p.name,
                    p.city,
                    a.date,
                    a.time,
                    a.status,
                    p.price,
                    p.id,
                    EXISTS (SELECT 1 FROM session_outcomes o
                            WHERE o.appointment_id = a.id) AS has_outcome,
                    (SELECT COUNT(*) FROM homework h
                     WHERE h.appointment_id = a.id) AS homework_total,
                    (SELECT COUNT(*) FROM homework h
                     WHERE h.appointment_id = a.id AND h.is_done) AS homework_done
                FROM appointments a
                JOIN psychologists p
                    ON a.psychologist_id = p.id
                WHERE a.user_id = %s
                ORDER BY a.date DESC, a.time DESC
            """, (user_id,))

            return cur.fetchall()

def cancel_appointment(appointment_id, user_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE appointments
                SET status = 'Скасовано'
                WHERE id = %s
                  AND user_id = %s
                  AND status NOT IN ('Скасовано', 'Завершено')
                RETURNING id
            """, (appointment_id, user_id))

            return cur.fetchone() is not None

def toggle_favorite(user_id, psychologist_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 1
                FROM favorites
                WHERE user_id = %s
                  AND psychologist_id = %s
            """, (user_id, psychologist_id))

            favorite_exists = cur.fetchone() is not None

            if favorite_exists:
                cur.execute("""
                    DELETE FROM favorites
                    WHERE user_id = %s
                      AND psychologist_id = %s
                """, (user_id, psychologist_id))

                return False

            cur.execute("""
                INSERT INTO favorites (user_id, psychologist_id)
                VALUES (%s, %s)
            """, (user_id, psychologist_id))

            return True

def get_user_favorites(user_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                PSYCHOLOGIST_WITH_RATING_SQL + """
                JOIN favorites f ON f.psychologist_id = p.id
                WHERE f.user_id = %s
                ORDER BY p.name
            """, (user_id,))

            return cur.fetchall()

def get_all_articles(category_id=None):
    with get_connection() as conn:
        with conn.cursor() as cur:
            query = """
                SELECT
                    a.id,
                    a.title,
                    a.content,
                    c.name,
                    a.views
                FROM articles a
                JOIN categories c
                    ON a.category_id = c.id
            """

            params = []

            if category_id is not None:
                query += " WHERE a.category_id = %s"
                params.append(category_id)

            query += " ORDER BY a.id DESC"

            cur.execute(query, params)
            return cur.fetchall()


def get_all_categories():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name
                FROM categories
                ORDER BY name
            """)

            return cur.fetchall()


def get_article_by_id(article_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    a.id,
                    a.title,
                    a.content,
                    c.name,
                    a.views
                FROM articles a
                JOIN categories c
                    ON a.category_id = c.id
                WHERE a.id = %s
            """, (article_id,))

            return cur.fetchone()


def increase_article_views(article_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE articles
                SET views = views + 1
                WHERE id = %s
            """, (article_id,))

def toggle_saved_article(user_id, article_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 1
                FROM saved_articles
                WHERE user_id = %s
                  AND article_id = %s
            """, (user_id, article_id))

            article_exists = cur.fetchone() is not None

            if article_exists:
                cur.execute("""
                    DELETE FROM saved_articles
                    WHERE user_id = %s
                      AND article_id = %s
                """, (user_id, article_id))

                return False

            cur.execute("""
                INSERT INTO saved_articles (user_id, article_id)
                VALUES (%s, %s)
            """, (user_id, article_id))

            return True


def get_saved_articles(user_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    a.id,
                    a.title,
                    a.content,
                    c.name,
                    a.views
                FROM saved_articles sa
                JOIN articles a
                    ON sa.article_id = a.id
                JOIN categories c
                    ON a.category_id = c.id
                WHERE sa.user_id = %s
                ORDER BY a.title
            """, (user_id,))

            return cur.fetchall()

def add_review(user_id, psychologist_id, rating, comment):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO reviews (
                    user_id, psychologist_id, rating, comment
                )
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, psychologist_id, rating, comment)
            )

def add_mood_entry(user_id, mood_level, emotions, note):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO mood_entries (user_id, mood_level, emotions, note)
        VALUES (%s, %s, %s, %s)
        RETURNING id
    """, (user_id, mood_level, emotions, note))

    entry_id = cur.fetchone()[0]

    conn.commit()
    cur.close()
    conn.close()

    return entry_id


def get_user_mood_entries(user_id):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT id, mood_level, emotions, note, created_at
        FROM mood_entries
        WHERE user_id = %s
        ORDER BY created_at DESC
    """, (user_id,))

    entries = cur.fetchall()

    cur.close()
    conn.close()

    return entries

def delete_mood_entry(entry_id, user_id):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        DELETE FROM mood_entries
        WHERE id = %s AND user_id = %s
    """, (entry_id, user_id))

    deleted = cur.rowcount > 0

    conn.commit()
    cur.close()
    conn.close()

    return deleted

def get_mood_statistics(user_id):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            COUNT(*),
            ROUND(AVG(mood_level), 1)
        FROM mood_entries
        WHERE user_id = %s
          AND created_at >= CURRENT_DATE - INTERVAL '6 days'
    """, (user_id,))

    summary = cur.fetchone()

    cur.execute("""
        SELECT
            DATE(created_at),
            ROUND(AVG(mood_level), 1)
        FROM mood_entries
        WHERE user_id = %s
          AND created_at >= CURRENT_DATE - INTERVAL '6 days'
        GROUP BY DATE(created_at)
        ORDER BY DATE(created_at)
    """, (user_id,))

    daily_stats = cur.fetchall()

    cur.close()
    conn.close()

    return summary, daily_stats

def get_most_common_emotions(user_id):
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            TRIM(emotion) AS emotion,
            COUNT(*) AS total
        FROM mood_entries
        CROSS JOIN LATERAL
            unnest(string_to_array(emotions, ',')) AS emotion
        WHERE user_id = %s
          AND created_at >= NOW() - INTERVAL '7 days'
        GROUP BY TRIM(emotion)
        ORDER BY total DESC, emotion
    """, (user_id,))

    emotions = cursor.fetchall()

    cursor.close()
    connection.close()

    return emotions


# ---------- helpers for UI state ----------

def is_favorite(user_id, psychologist_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM favorites
                    WHERE user_id = %s AND psychologist_id = %s
                )
            """, (user_id, psychologist_id))
            return cur.fetchone()[0]


def is_article_saved(user_id, article_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM saved_articles
                    WHERE user_id = %s AND article_id = %s
                )
            """, (user_id, article_id))
            return cur.fetchone()[0]


def has_user_reviewed(user_id, psychologist_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM reviews
                    WHERE user_id = %s AND psychologist_id = %s
                )
            """, (user_id, psychologist_id))
            return cur.fetchone()[0]


def get_taken_times(psychologist_id, appointment_date):
    """Times (as 'HH:MM' strings) already booked for this psychologist on a date."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT time
                FROM appointments
                WHERE psychologist_id = %s
                  AND date = %s
                  AND status != 'Скасовано'
            """, (psychologist_id, appointment_date))
            return [row[0].strftime("%H:%M") for row in cur.fetchall()]


def get_latest_articles(limit=3):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT a.id, a.title, a.content, c.name, a.views
                FROM articles a
                JOIN categories c ON a.category_id = c.id
                ORDER BY a.views DESC, a.id DESC
                LIMIT %s
            """, (limit,))
            return cur.fetchall()


def get_next_appointment(user_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT a.id, p.name, p.city, a.date, a.time, a.status, p.price, p.id
                FROM appointments a
                JOIN psychologists p ON a.psychologist_id = p.id
                WHERE a.user_id = %s
                  AND a.status != 'Скасовано'
                  AND (a.date + a.time) > NOW()
                ORDER BY a.date, a.time
                LIMIT 1
            """, (user_id,))
            return cur.fetchone()


def get_saved_article_ids(user_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT article_id FROM saved_articles WHERE user_id = %s",
                (user_id,),
            )
            return {row[0] for row in cur.fetchall()}


# ---------- psychologist cabinet, session outcomes and homework ----------

def get_psychologist_by_user(user_id):
    """(id, name) of the psychologist profile owned by this account, or None."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name FROM psychologists WHERE user_id = %s",
                (user_id,),
            )
            return cur.fetchone()


def link_psychologist_account(psychologist_id, email):
    """Give a registered user access to the cabinet of this psychologist."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE psychologists p
                SET user_id = u.id
                FROM users u
                WHERE p.id = %s
                  AND u.email = %s
                RETURNING p.name
            """, (psychologist_id, email))

            return cur.fetchone()


def get_psychologist_appointments(psychologist_id):
    """(id, client, date, time, status, has_outcome, homework_total, homework_done)"""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    a.id,
                    u.name,
                    a.date,
                    a.time,
                    a.status,
                    o.id IS NOT NULL,
                    COUNT(h.id),
                    COUNT(h.id) FILTER (WHERE h.is_done)
                FROM appointments a
                JOIN users u
                    ON a.user_id = u.id
                LEFT JOIN session_outcomes o
                    ON o.appointment_id = a.id
                LEFT JOIN homework h
                    ON h.appointment_id = a.id
                WHERE a.psychologist_id = %s
                  AND a.status != 'Скасовано'
                GROUP BY a.id, u.name, o.id
                ORDER BY a.date DESC, a.time DESC
            """, (psychologist_id,))

            return cur.fetchall()


# Session row: (id, client, psychologist, psychologist_id, date, time, status,
#               summary, recommendations)
SESSION_SQL = """
    SELECT a.id, u.name, p.name, p.id, a.date, a.time, a.status,
           o.summary, o.recommendations
    FROM appointments a
    JOIN users u ON a.user_id = u.id
    JOIN psychologists p ON a.psychologist_id = p.id
    LEFT JOIN session_outcomes o ON o.appointment_id = a.id
    WHERE a.id = %s
"""


def get_session_for_psychologist(appointment_id, psychologist_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                SESSION_SQL + " AND a.psychologist_id = %s AND a.status != 'Скасовано'",
                (appointment_id, psychologist_id),
            )
            return cur.fetchone()


def get_session_for_client(appointment_id, user_id):
    """Only sessions that already have an outcome are visible to the client."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                SESSION_SQL + " AND a.user_id = %s AND o.id IS NOT NULL",
                (appointment_id, user_id),
            )
            return cur.fetchone()


def save_session_outcome(appointment_id, psychologist_id, summary, recommendations):
    """Mark the appointment as finished and create or update its outcome.

    Both changes run in one transaction. Returns False if the appointment
    belongs to another psychologist, is cancelled or has not started yet.
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE appointments
                SET status = 'Завершено'
                WHERE id = %s
                  AND psychologist_id = %s
                  AND status != 'Скасовано'
                  AND (date + time) <= LOCALTIMESTAMP
                RETURNING id
            """, (appointment_id, psychologist_id))

            if cur.fetchone() is None:
                return False

            cur.execute("""
                INSERT INTO session_outcomes (appointment_id, summary, recommendations)
                VALUES (%s, %s, %s)
                ON CONFLICT (appointment_id) DO UPDATE
                SET summary = EXCLUDED.summary,
                    recommendations = EXCLUDED.recommendations,
                    updated_at = CURRENT_TIMESTAMP
            """, (appointment_id, summary, recommendations))

            return True


def get_homework(appointment_id):
    """(id, task, due_date, is_done, client_comment)"""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, task, due_date, is_done, client_comment
                FROM homework
                WHERE appointment_id = %s
                ORDER BY due_date NULLS LAST, id
            """, (appointment_id,))

            return cur.fetchall()


def add_homework(appointment_id, psychologist_id, task, due_date):
    """Homework can be added only to the psychologist's own finished session."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO homework (appointment_id, task, due_date)
                SELECT a.id, %s, %s::date
                FROM appointments a
                JOIN session_outcomes o ON o.appointment_id = a.id
                WHERE a.id = %s
                  AND a.psychologist_id = %s
                RETURNING id
            """, (task, due_date, appointment_id, psychologist_id))

            return cur.fetchone() is not None


def delete_homework(homework_id, psychologist_id):
    """Returns the appointment id, or None if the task is done or not found."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM homework h
                USING appointments a
                WHERE h.appointment_id = a.id
                  AND h.id = %s
                  AND a.psychologist_id = %s
                  AND NOT h.is_done
                RETURNING a.id
            """, (homework_id, psychologist_id))

            row = cur.fetchone()
            return row[0] if row else None


def update_homework_progress(homework_id, user_id, is_done, comment):
    """Client's answer. Returns the appointment id, or None if it is not theirs."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE homework h
                SET is_done = %s,
                    client_comment = %s
                FROM appointments a
                WHERE h.appointment_id = a.id
                  AND h.id = %s
                  AND a.user_id = %s
                RETURNING a.id
            """, (is_done, comment, homework_id, user_id))

            row = cur.fetchone()
            return row[0] if row else None
