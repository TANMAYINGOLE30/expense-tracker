# Expense Tracking & Budget Management System

A FastAPI-powered personal finance app with JWT authentication. Users can sign up,
log in, record expenses, categorize them, set monthly budgets per category, and
view spending trends through a dashboard and reports page with charts.

Built with: FastAPI, Jinja2 (HTML templates), SQLAlchemy + SQLite, JWT (PyJWT),
bcrypt for password hashing, and Matplotlib for generating chart images.
No JavaScript is used anywhere — every chart is generated as a PNG on the
server and embedded straight into the HTML.

## Folder structure

```
expense_tracker/
├── app.py              <- all backend routes & logic
├── requirements.txt
├── Frontend/            <- Jinja2 HTML templates
│   ├── base.html         (shared navbar layout)
│   ├── signup.html
│   ├── login.html
│   ├── dashboard.html
│   ├── expenses.html
│   ├── add_expense.html
│   ├── edit_expense.html
│   ├── budget.html
│   └── reports.html
└── static/
    └── style.css         (all CSS, no JS)
```

## How to run it

1. Open a terminal in this folder.
2. Install the dependencies:
   ```
   pip install -r requirements.txt
   ```
3. Start the server:
   ```
   uvicorn app:app --reload
   ```
4. Open your browser at: http://127.0.0.1:8000

The first time you run it, a file called `expense_tracker.db` will be created
automatically (SQLite) — that's where all users, expenses, and budgets are stored.

## Features

- **Signup / Login / Logout** — JWT stored in an httpOnly cookie, passwords
  hashed with bcrypt (same pattern used in class).
- **Add / Edit / Delete expenses** — each expense has an amount, category,
  description, and date.
- **Set monthly budgets** — one limit per category, per month.
- **Dashboard** — total spent vs total budget, a progress bar per category
  (turns red if you go over budget), a pie chart of this month's spending,
  and your 5 most recent expenses.
- **Expenses page** — filter your full expense history by category and/or month.
- **Reports page** — pick any month you have data for and see a category
  bar chart, a 6-month spending trend line chart, and the full transaction list.

## Notes for presenting / viva

- `SECRET_KEY` in `app.py` is hardcoded for development — in a real production
  app this would come from an environment variable.
- Charts are built with Matplotlib on the server and sent to the browser as a
  base64-encoded image inside an `<img>` tag — that's how we show graphs
  without writing any JavaScript.
- Categories are a fixed Python list (`CATEGORIES` in `app.py`) rather than a
  separate database table, to keep the data model simple.
