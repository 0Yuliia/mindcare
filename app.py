import os
import re
from datetime import date, datetime, timedelta
from functools import wraps
from urllib.parse import urlparse

import click
from flask import (
    Flask, render_template, request, jsonify,
    redirect, url_for, flash, session, g
)
from markupsafe import Markup, escape
from psycopg.errors import UniqueViolation
from werkzeug.security import check_password_hash

from database import (
    get_all_cities,
    get_all_specializations,
    get_filtered_psychologists,
    get_psychologist_by_id,
    get_psychologist_specializations,
    get_psychologist_reviews,
    register_user,
    get_user_by_email,
    is_appointment_available,
    create_appointment,
    get_user_appointments,
    cancel_appointment,
    toggle_favorite,
    get_user_favorites,
    get_all_articles,
    get_all_categories,
    get_article_by_id,
    increase_article_views,
    toggle_saved_article,
    get_saved_articles,
    add_review,
    add_mood_entry,
    get_user_mood_entries,
    get_most_common_emotions,
    delete_mood_entry,
    get_mood_statistics,
    is_favorite,
    is_article_saved,
    has_user_reviewed,
    get_taken_times,
    get_latest_articles,
    get_next_appointment,
    get_saved_article_ids,
    get_psychologist_by_user,
    link_psychologist_account,
    get_psychologist_appointments,
    get_session_for_psychologist,
    get_session_for_client,
    save_session_outcome,
    get_homework,
    add_homework,
    delete_homework,
    update_homework_progress,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "psychology-app-secret-key-2026")


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Hourly consultation slots a client can pick from.
TIME_SLOTS = [f"{hour:02d}:00" for hour in range(9, 20)]

MOODS = {
    1: {"emoji": "😞", "label": "Дуже погано"},
    2: {"emoji": "🙁", "label": "Погано"},
    3: {"emoji": "😐", "label": "Нейтрально"},
    4: {"emoji": "🙂", "label": "Добре"},
    5: {"emoji": "😄", "label": "Чудово"},
}

EMOTIONS = [
    ("Радість", "☀️"), ("Спокій", "🌿"), ("Натхнення", "✨"), ("Вдячність", "🤍"),
    ("Тривога", "🌀"), ("Сум", "🌧️"), ("Злість", "🔥"), ("Втома", "🪫"),
    ("Самотність", "🌙"),
]

WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]
MONTHS_GEN = [
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
]

# Map psychologist id -> photo file, discovered from static/images/<id>_<name>.jpg
PHOTO_DIR = os.path.join(app.static_folder, "images")
PSYCHOLOGIST_PHOTOS = {}
if os.path.isdir(PHOTO_DIR):
    for filename in os.listdir(PHOTO_DIR):
        match = re.match(r"^(\d+)_.+\.(jpe?g|png|webp)$", filename, re.I)
        if match:
            PSYCHOLOGIST_PHOTOS[int(match.group(1))] = filename


# ---------------------------------------------------------------------------
# Template helpers
# ---------------------------------------------------------------------------

@app.template_filter("plural")
def plural(n, one, few, many):
    """Ukrainian plural: plural(1,'відгук','відгуки','відгуків') -> '1 відгук'."""
    n = int(n or 0)
    if n % 10 == 1 and n % 100 != 11:
        word = one
    elif 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        word = few
    else:
        word = many
    return f"{n} {word}"


@app.template_filter("plural_word")
def plural_word(n, one, few, many):
    """Same as plural, but without the number: 'відгуки'."""
    return plural(n, one, few, many).split(" ", 1)[1]


@app.template_filter("money")
def money(value):
    value = int(round(float(value or 0)))
    return f"{value:,}".replace(",", " ")


@app.template_filter("human_date")
def human_date(value):
    return f"{value.day} {MONTHS_GEN[value.month - 1]}"


@app.template_filter("paragraphs")
def paragraphs(text):
    """Turn hard-wrapped article text into proper <p> paragraphs.

    A line that ends with sentence punctuation closes a paragraph;
    otherwise it is joined with the next line.
    """
    blocks, current = [], []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            if current:
                blocks.append(" ".join(current))
                current = []
            continue
        current.append(line)
        if re.search(r"[.!?…»:]$", line):
            blocks.append(" ".join(current))
            current = []
    if current:
        blocks.append(" ".join(current))
    return Markup("".join(f"<p>{escape(b)}</p>" for b in blocks))


@app.template_filter("excerpt")
def excerpt(text, length=160):
    text = " ".join((text or "").split())
    if len(text) <= length:
        return text
    return text[:length].rsplit(" ", 1)[0].rstrip(",.;:—-") + "…"


@app.template_filter("read_time")
def read_time(text):
    words = len((text or "").split())
    return max(1, round(words / 180))


@app.template_global()
def photo_url(psychologist_id):
    filename = PSYCHOLOGIST_PHOTOS.get(psychologist_id)
    if filename:
        return url_for("static", filename=f"images/{filename}")
    return None


@app.context_processor
def inject_globals():
    return {
        "current_user_name": session.get("user_name"),
        "is_logged_in": bool(session.get("user_id")),
        "is_psychologist": current_psychologist() is not None,
        "own_profile_id": (current_psychologist() or (None,))[0],
        "MOODS": MOODS,
    }


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def safe_next(target):
    """Only allow redirects to local paths."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


def login_required(message="Спочатку увійдіть у свій акаунт."):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                flash(message, "info")
                if request.method == "GET":
                    next_url = request.full_path.rstrip("?")
                else:
                    ref = urlparse(request.referrer or "")
                    same_host = ref.netloc in ("", request.host)
                    next_url = (ref.path + (f"?{ref.query}" if ref.query else "")) if same_host else None
                return redirect(url_for("login", next=safe_next(next_url) or None))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def current_psychologist():
    """(id, name) of the profile owned by the logged-in user, or None.

    Read from the database once per request, so access is lost immediately
    when the account is unlinked from the profile.
    """
    if "psychologist" not in g:
        user_id = session.get("user_id")
        g.psychologist = get_psychologist_by_user(user_id) if user_id else None
    return g.psychologist


def psychologist_required(view):
    @wraps(view)
    @login_required("Увійдіть, щоб відкрити кабінет психолога.")
    def wrapped(*args, **kwargs):
        if current_psychologist() is None:
            return render_template("404.html"), 404
        return view(*args, **kwargs)
    return wrapped


def client_only(view):
    """Booking, reviews, favorites and the diary belong to clients."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_psychologist() is not None:
            flash("Ця функція доступна лише клієнтам.", "info")
            return redirect(url_for("cabinet"))
        return view(*args, **kwargs)
    return wrapped


def back_to(default_endpoint, **values):
    return redirect(safe_next(request.form.get("next")) or url_for(default_endpoint, **values))


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    if current_psychologist() is not None:
        return redirect(url_for("cabinet"))

    next_appointment = None
    if session.get("user_id"):
        next_appointment = get_next_appointment(session["user_id"])

    return render_template(
        "index.html",
        top_psychologists=get_filtered_psychologists(sort_by="rating", limit=3),
        latest_articles=get_latest_articles(3),
        next_appointment=next_appointment,
    )


@app.route("/psychologists")
def psychologists():
    city = request.args.get("city") or None
    max_price = request.args.get("max_price", type=float)
    specialization_id = request.args.get("specialization_id", type=int)
    sort_by = request.args.get("sort_by") or None

    results = get_filtered_psychologists(
        city=city,
        max_price=max_price,
        specialization_id=specialization_id,
        sort_by=sort_by,
    )

    has_filters = any(v is not None for v in (city, max_price, specialization_id))

    return render_template(
        "psychologists.html",
        psychologists=results,
        cities=get_all_cities(),
        specializations=get_all_specializations(),
        selected_city=city,
        selected_price=max_price,
        selected_specialization=specialization_id,
        selected_sort=sort_by,
        has_filters=has_filters,
    )


@app.route("/psychologists/<int:psychologist_id>")
def psychologist_profile(psychologist_id):
    psychologist = get_psychologist_by_id(psychologist_id)

    if psychologist is None:
        return render_template("404.html", message="Психолога не знайдено."), 404

    reviews = get_psychologist_reviews(psychologist_id)
    average_rating = (
        round(sum(review[1] for review in reviews) / len(reviews), 1)
        if reviews else None
    )

    user_id = session.get("user_id")

    return render_template(
        "psychologist_profile.html",
        psychologist=psychologist,
        specializations=get_psychologist_specializations(psychologist_id),
        reviews=reviews,
        average_rating=average_rating,
        in_favorites=bool(user_id) and is_favorite(user_id, psychologist_id),
        already_reviewed=bool(user_id) and has_user_reviewed(user_id, psychologist_id),
    )


@app.route("/add-review/<int:psychologist_id>", methods=["POST"])
@login_required("Увійдіть, щоб залишити відгук.")
@client_only
def add_psychologist_review(psychologist_id):
    psychologist = get_psychologist_by_id(psychologist_id)

    if psychologist is None:
        flash("Психолога не знайдено.", "error")
        return redirect(url_for("psychologists"))

    profile_url = url_for("psychologist_profile", psychologist_id=psychologist_id) + "#reviews"

    if has_user_reviewed(session["user_id"], psychologist_id):
        flash("Ви вже залишили відгук про цього спеціаліста.", "info")
        return redirect(profile_url)

    rating = request.form.get("rating", type=int)
    comment = request.form.get("comment", "").strip()

    if rating is None or rating < 1 or rating > 5:
        flash("Оберіть оцінку від 1 до 5.", "error")
        return redirect(profile_url)

    add_review(session["user_id"], psychologist_id, rating, comment)

    flash("Дякуємо! Ваш відгук додано.", "success")
    return redirect(profile_url)


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("home"))

    next_url = safe_next(request.values.get("next"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("Заповніть усі поля.", "error")
            return render_template("register.html", name=name, email=email, next=next_url)

        if len(password) < 8:
            flash("Пароль повинен містити щонайменше 8 символів.", "error")
            return render_template("register.html", name=name, email=email, next=next_url)

        try:
            user_id = register_user(name, email, password)
        except UniqueViolation:
            flash("Користувач із такою електронною поштою вже існує.", "error")
            return render_template("register.html", name=name, email=email, next=next_url)

        session["user_id"] = user_id
        session["user_name"] = name
        flash(f"Вітаємо в MindCare, {name}!", "success")
        return redirect(next_url or url_for("home"))

    return render_template("register.html", next=next_url)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("home"))

    next_url = safe_next(request.values.get("next"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = get_user_by_email(email)

        if user is None or not check_password_hash(user[3], password):
            flash("Неправильний email або пароль.", "error")
            return render_template("login.html", email=email, next=next_url)

        session["user_id"] = user[0]
        session["user_name"] = user[1]

        flash(f"З поверненням, {user[1]}!", "success")
        return redirect(next_url or url_for("home"))

    return render_template("login.html", next=next_url)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Ви вийшли з акаунта.", "info")
    return redirect(url_for("home"))


@app.route("/book/<int:psychologist_id>", methods=["GET", "POST"])
@login_required()
@client_only
def book_appointment(psychologist_id):
    psychologist = get_psychologist_by_id(psychologist_id)

    if psychologist is None:
        return render_template("404.html", message="Психолога не знайдено."), 404

    def back():
        return redirect(url_for("book_appointment", psychologist_id=psychologist_id))

    if request.method == "POST":
        appointment_date = request.form.get("date")
        appointment_time = request.form.get("time")

        if not appointment_date or not appointment_time:
            flash("Оберіть дату та час консультації.", "error")
            return back()

        if appointment_time not in TIME_SLOTS:
            flash("Оберіть один із доступних часових слотів.", "error")
            return back()

        try:
            appointment_datetime = datetime.strptime(
                f"{appointment_date} {appointment_time}", "%Y-%m-%d %H:%M"
            )
        except ValueError:
            flash("Некоректна дата або час.", "error")
            return back()

        if appointment_datetime <= datetime.now():
            flash("Не можна записатися на минулий час.", "error")
            return back()

        if not is_appointment_available(psychologist_id, appointment_date, appointment_time):
            flash("Цей час уже зайнятий. Оберіть інший.", "error")
            return back()

        try:
            create_appointment(
                session["user_id"], psychologist_id, appointment_date, appointment_time
            )
        except UniqueViolation:
            flash("Цей час щойно забронювали. Оберіть інший.", "error")
            return back()

        flash(
            f"Готово! Консультацію заплановано: {psychologist[1]}, "
            f"{human_date(appointment_datetime)} о {appointment_time}.",
            "success",
        )
        return redirect(url_for("my_appointments"))

    return render_template(
        "book_appointment.html",
        psychologist=psychologist,
        today=date.today().isoformat(),
        max_date=(date.today() + timedelta(days=60)).isoformat(),
        time_slots=TIME_SLOTS,
    )


@app.route("/api/taken-slots/<int:psychologist_id>")
def taken_slots(psychologist_id):
    """Booked + already-passed slots for a date, used by the booking form."""
    try:
        day = datetime.strptime(request.args.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"taken": []})

    taken = set(get_taken_times(psychologist_id, day))
    if day == date.today():
        now = datetime.now().strftime("%H:%M")
        taken.update(slot for slot in TIME_SLOTS if slot <= now)
    return jsonify({"taken": sorted(taken)})


@app.route("/my-appointments")
@login_required()
@client_only
def my_appointments():
    now = datetime.now()
    upcoming, past, cancelled = [], [], []

    for appt in get_user_appointments(session["user_id"]):
        starts_at = datetime.combine(appt[3], appt[4])
        if appt[5] == "Скасовано":
            cancelled.append(appt)
        elif starts_at > now:
            upcoming.append(appt)
        else:
            past.append(appt)

    upcoming.sort(key=lambda a: (a[3], a[4]))

    return render_template(
        "my_appointments.html",
        upcoming=upcoming,
        past=past,
        cancelled=cancelled,
    )


@app.route("/cancel-appointment/<int:appointment_id>", methods=["POST"])
@login_required()
@client_only
def cancel_user_appointment(appointment_id):
    if cancel_appointment(appointment_id, session["user_id"]):
        flash("Запис скасовано.", "success")
    else:
        flash("Не вдалося скасувати запис.", "error")
    return redirect(url_for("my_appointments"))


@app.route("/favorites")
@login_required()
@client_only
def favorites():
    return render_template(
        "favorites.html",
        psychologists=get_user_favorites(session["user_id"]),
    )


@app.route("/favorite/<int:psychologist_id>", methods=["POST"])
@login_required()
@client_only
def favorite_psychologist(psychologist_id):
    psychologist = get_psychologist_by_id(psychologist_id)

    if psychologist is None:
        return render_template("404.html", message="Психолога не знайдено."), 404

    if toggle_favorite(session["user_id"], psychologist_id):
        flash(f"{psychologist[1]} — в обраному.", "success")
    else:
        flash(f"{psychologist[1]} — видалено з обраного.", "info")

    return back_to("psychologist_profile", psychologist_id=psychologist_id)


@app.route("/articles")
def articles():
    category_id = request.args.get("category_id", type=int)
    user_id = session.get("user_id")

    return render_template(
        "articles.html",
        articles=get_all_articles(category_id),
        categories=get_all_categories(),
        selected_category=category_id,
        saved_ids=get_saved_article_ids(user_id) if user_id else set(),
    )


@app.route("/articles/<int:article_id>")
def article_detail(article_id):
    if get_article_by_id(article_id) is None:
        return render_template("404.html", message="Статтю не знайдено."), 404

    increase_article_views(article_id)
    article = get_article_by_id(article_id)
    user_id = session.get("user_id")

    related = [a for a in get_all_articles() if a[3] == article[3] and a[0] != article_id][:3]

    return render_template(
        "article_detail.html",
        article=article,
        is_saved=bool(user_id) and is_article_saved(user_id, article_id),
        related=related,
    )


@app.route("/saved-articles")
@login_required()
def saved_articles():
    return render_template(
        "saved_articles.html",
        articles=get_saved_articles(session["user_id"]),
    )


@app.route("/save-article/<int:article_id>", methods=["POST"])
@login_required()
def save_article(article_id):
    if get_article_by_id(article_id) is None:
        return render_template("404.html", message="Статтю не знайдено."), 404

    if toggle_saved_article(session["user_id"], article_id):
        flash("Статтю збережено.", "success")
    else:
        flash("Статтю видалено зі збережених.", "info")

    return back_to("article_detail", article_id=article_id)


@app.route("/delete-mood-entry/<int:entry_id>", methods=["POST"])
@login_required("Увійдіть у свій акаунт.")
@client_only
def delete_mood_entry_route(entry_id):
    if delete_mood_entry(entry_id, session["user_id"]):
        flash("Запис видалено.", "success")
    else:
        flash("Не вдалося знайти цей запис.", "error")
    return redirect(url_for("mood_diary") + "#history")


@app.route("/mood-diary", methods=["GET", "POST"])
@login_required("Увійдіть, щоб користуватися щоденником емоцій.")
@client_only
def mood_diary():
    if request.method == "POST":
        mood_level = request.form.get("mood_level", type=int)
        emotions = [e for e in request.form.getlist("emotions") if e in dict(EMOTIONS)]
        note = request.form.get("note", "").strip()

        if mood_level is None or not 1 <= mood_level <= 5:
            flash("Оберіть оцінку настрою від 1 до 5.", "error")
            return redirect(url_for("mood_diary"))

        if not emotions:
            flash("Оберіть хоча б одну емоцію.", "error")
            return redirect(url_for("mood_diary"))

        add_mood_entry(session["user_id"], mood_level, ", ".join(emotions), note)

        flash("Запис збережено. Дякуємо, що приділили час собі 💚", "success")
        return redirect(url_for("mood_diary"))

    summary, daily_stats = get_mood_statistics(session["user_id"])
    by_day = {day: float(avg) for day, avg in daily_stats}

    today = date.today()
    week = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        week.append({
            "label": "Сьогодні" if offset == 0 else WEEKDAYS_SHORT[day.weekday()],
            "date": day.strftime("%d.%m"),
            "value": by_day.get(day),
        })

    return render_template(
        "mood_diary.html",
        entries=get_user_mood_entries(session["user_id"]),
        summary=summary,
        week=week,
        common_emotions=get_most_common_emotions(session["user_id"]),
        emotions=EMOTIONS,
        emotion_icons=dict(EMOTIONS),
    )


# ---------------------------------------------------------------------------
# Session outcomes: client side
# ---------------------------------------------------------------------------

@app.route("/my-appointments/<int:appointment_id>")
@login_required()
@client_only
def session_outcome(appointment_id):
    consultation = get_session_for_client(appointment_id, session["user_id"])

    if consultation is None:
        return render_template("404.html", message="Підсумок консультації не знайдено."), 404

    return render_template(
        "session_outcome.html",
        consultation=consultation,
        homework=get_homework(appointment_id),
        today=date.today(),
    )


@app.route("/homework/<int:homework_id>", methods=["POST"])
@login_required()
@client_only
def homework_progress(homework_id):
    is_done = request.form.get("is_done") == "1"
    comment = request.form.get("comment", "").strip()[:1000]

    appointment_id = update_homework_progress(
        homework_id, session["user_id"], is_done, comment
    )
    if appointment_id is None:
        return render_template("404.html", message="Завдання не знайдено."), 404

    flash("Завдання виконано. Гарна робота!" if is_done else "Зміни збережено.", "success")
    return redirect(url_for("session_outcome", appointment_id=appointment_id) + "#homework")


# ---------------------------------------------------------------------------
# Psychologist cabinet
# ---------------------------------------------------------------------------

@app.route("/cabinet")
@psychologist_required
def cabinet():
    now = datetime.now()
    upcoming, waiting, finished = [], [], []

    for appt in get_psychologist_appointments(current_psychologist()[0]):
        if datetime.combine(appt[2], appt[3]) > now:
            upcoming.append(appt)
        elif appt[5]:
            finished.append(appt)
        else:
            waiting.append(appt)

    upcoming.sort(key=lambda a: (a[2], a[3]))

    return render_template(
        "cabinet.html",
        psychologist=current_psychologist(),
        upcoming=upcoming,
        waiting=waiting,
        finished=finished,
    )


@app.route("/cabinet/sessions/<int:appointment_id>", methods=["GET", "POST"])
@psychologist_required
def cabinet_session(appointment_id):
    psychologist_id = current_psychologist()[0]
    consultation = get_session_for_psychologist(appointment_id, psychologist_id)

    if consultation is None:
        return render_template("404.html", message="Консультацію не знайдено."), 404

    if datetime.combine(consultation[4], consultation[5]) > datetime.now():
        flash("Підсумок можна додати після початку консультації.", "info")
        return redirect(url_for("cabinet"))

    summary, recommendations = consultation[7] or "", consultation[8] or ""

    if request.method == "POST":
        summary = request.form.get("summary", "").strip()[:4000]
        recommendations = request.form.get("recommendations", "").strip()[:4000]

        if not summary:
            flash("Напишіть короткий підсумок консультації.", "error")
        elif save_session_outcome(appointment_id, psychologist_id, summary, recommendations):
            flash("Підсумок збережено. Клієнт уже бачить його у своїх записах.", "success")
            return redirect(url_for("cabinet_session", appointment_id=appointment_id) + "#homework")
        else:
            flash("Не вдалося зберегти підсумок.", "error")

    return render_template(
        "cabinet_session.html",
        consultation=consultation,
        summary=summary,
        recommendations=recommendations,
        homework=get_homework(appointment_id),
        today=date.today(),
    )


@app.route("/cabinet/sessions/<int:appointment_id>/homework", methods=["POST"])
@psychologist_required
def cabinet_add_homework(appointment_id):
    page = redirect(url_for("cabinet_session", appointment_id=appointment_id) + "#homework")
    task = request.form.get("task", "").strip()[:500]
    raw_date = request.form.get("due_date", "")
    due_date = None

    if not task:
        flash("Опишіть завдання.", "error")
        return page

    if raw_date:
        try:
            due_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
        except ValueError:
            flash("Некоректна дата.", "error")
            return page
        if due_date < date.today():
            flash("Термін виконання не може бути в минулому.", "error")
            return page

    if add_homework(appointment_id, current_psychologist()[0], task, due_date):
        flash("Завдання додано.", "success")
    else:
        flash("Спочатку збережіть підсумок консультації.", "error")
    return page


@app.route("/cabinet/homework/<int:homework_id>/delete", methods=["POST"])
@psychologist_required
def cabinet_delete_homework(homework_id):
    appointment_id = delete_homework(homework_id, current_psychologist()[0])

    if appointment_id is None:
        flash("Це завдання не можна видалити.", "error")
        return redirect(url_for("cabinet"))

    flash("Завдання видалено.", "success")
    return redirect(url_for("cabinet_session", appointment_id=appointment_id) + "#homework")


@app.cli.command("link-psychologist")
@click.argument("psychologist_id", type=int)
@click.argument("email")
def link_psychologist(psychologist_id, email):
    """Give a registered user access to a psychologist's cabinet."""
    try:
        row = link_psychologist_account(psychologist_id, email.strip().lower())
    except UniqueViolation:
        raise click.ClickException("Цей акаунт уже прив'язано до іншого психолога.")
    if row is None:
        raise click.ClickException("Психолога або користувача з таким email не знайдено.")
    click.echo(f"Доступ до кабінету надано: {row[0]}")


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=True)
