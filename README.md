# MindCare

Вебзастосунок психологічної підтримки: каталог психологів із фільтрами, онлайн-запис на консультацію, відгуки, статті та щоденник емоцій зі статистикою за тиждень.

Курсова робота з дисципліни «Бази даних», ЛНУ імені Івана Франка, 2026.

![Головна сторінка](docs/coursework/img/01_home.png)

## Технології

- Python 3.13, Flask 3.1, Jinja2
- PostgreSQL 18, psycopg 3
- HTML, CSS, JavaScript без фреймворків

## Запуск

1. Встановіть Python 3.11+ і PostgreSQL 15+.
2. Створіть базу та завантажте схему з даними:

   ```bash
   createdb -U postgres psychology_app
   psql -U postgres -d psychology_app -f psychology_app_schema.sql
   ```

3. Створіть віртуальне середовище й встановіть залежності:

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

4. Запустіть сервер:

   ```bash
   flask --app app run --debug --port 5050
   ```

5. Відкрийте http://localhost:5050.

Параметри підключення до бази задано у функції `get_connection()` у файлі `database.py`. Секретний ключ сесій можна передати через змінну середовища `SECRET_KEY`.

## Демо-дані

Скрипт створює акаунт «Марта» з записами в щоденнику, консультаціями, обраними психологами та збереженими статтями:

```bash
python tests/demo_seed.py            # створити
python tests/demo_seed.py --cleanup  # видалити
```

Логін і пароль демо-акаунта вказано на початку файлу `tests/demo_seed.py`.

## Тести

```bash
python tests/smoke_test.py
```

45 перевірок: публічні сторінки, реєстрація та вхід, захист від відкритого перенаправлення, щоденник, обране, відгуки, запис і скасування консультацій. Скрипт створює тестового користувача й видаляє його після завершення.

## Структура

```
app.py                     маршрути, перевірка доступу, фільтри шаблонів
database.py                функції роботи з PostgreSQL
psychology_app_schema.sql  схема бази та початкові дані
templates/                 шаблони Jinja2 (base.html, macros.html, сторінки)
static/style.css           стилі інтерфейсу
static/images/             фото психологів
tests/                     smoke-тести та демо-дані
docs/coursework/           діаграми та скріншоти
```

## Скріншоти

| Запис на консультацію | Щоденник емоцій |
|---|---|
| ![](docs/coursework/img/09_booking.png) | ![](docs/coursework/img/11_mood.png) |

| Мої записи | Мобільна версія |
|---|---|
| ![](docs/coursework/img/10_appointments.png) | ![](docs/coursework/img/15_mobile_home.png) |

ER-діаграма бази даних: [docs/coursework/img/d_er.png](docs/coursework/img/d_er.png)
