from fastapi import FastAPI, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, String, Float, select, delete, update, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session
import jwt
import bcrypt
from datetime import datetime, timedelta, timezone, date
from typing import Optional
import io
import base64
import matplotlib
matplotlib.use("Agg")  # so matplotlib does not try to open a window
import matplotlib.pyplot as plt

# ==========================================
# 1. SECURITY & JWT CONFIGURATION
# (same pattern we were taught in class)
# ==========================================
SECRET_KEY = "my_super_secret_key_for_development"  # In production, keep this safe!
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60


def verify_password(plain_password, hashed_password):
    return bcrypt.checkpw(plain_password.encode('utf-8')[:72], hashed_password.encode('utf-8'))


def get_password_hash(password):
    return bcrypt.hashpw(password.encode('utf-8')[:72], bcrypt.gensalt()).decode('utf-8')


def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


# ==========================================
# 2. DATABASE SETUP
# ==========================================
engine = create_engine("sqlite:///expense_tracker.db", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30))
    email: Mapped[str] = mapped_column(String(50), unique=True)
    hashed_password: Mapped[str] = mapped_column(String(100))


class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column()
    amount: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(String(200))
    date: Mapped[str] = mapped_column(String(10))  # stored as "YYYY-MM-DD"


class Budget(Base):
    __tablename__ = "budgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column()
    category: Mapped[str] = mapped_column(String(30))
    month: Mapped[str] = mapped_column(String(7))  # stored as "YYYY-MM"
    limit_amount: Mapped[float] = mapped_column(Float)


Base.metadata.create_all(bind=engine)

# The fixed list of categories a user can pick from (keeps things simple - no JS needed)
CATEGORIES = ["Food", "Transport", "Bills & Utilities", "Shopping",
              "Entertainment", "Health", "Education", "Other"]

# ==========================================
# 3. FASTAPI SETUP & DEPENDENCIES
# ==========================================
app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="Frontend")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# The Guard: checks the user's cookies for a valid JWT
def get_current_user(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get("access_token")
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            return None
    except jwt.InvalidTokenError:
        return None

    user = db.scalars(select(User).where(User.email == email)).first()
    return user


# ==========================================
# 4. SMALL HELPER FUNCTIONS
# ==========================================
def current_month_str():
    return date.today().strftime("%Y-%m")


def get_user_expenses(db, user_id):
    return db.scalars(
        select(Expense).where(Expense.user_id == user_id).order_by(Expense.date.desc())
    ).all()


def get_user_budgets(db, user_id, month):
    return db.scalars(
        select(Budget).where(Budget.user_id == user_id, Budget.month == month)
    ).all()


def fig_to_base64(fig):
    """Turns a matplotlib figure into a base64 string we can drop straight into an <img> tag."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("utf-8")


def make_category_pie_chart(category_totals):
    """category_totals: dict like {"Food": 1200, "Transport": 400}"""
    if not category_totals:
        return None
    labels = list(category_totals.keys())
    values = list(category_totals.values())
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.pie(values, labels=labels, autopct="%1.0f%%", startangle=90)
    ax.set_title("Spending by Category")
    return fig_to_base64(fig)


def make_monthly_trend_chart(month_totals):
    """month_totals: dict like {"2026-01": 3000, "2026-02": 4200} ordered oldest -> newest"""
    if not month_totals:
        return None
    months = list(month_totals.keys())
    values = list(month_totals.values())
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(months, values, marker="o", color="#2f9e6e")
    ax.set_title("Monthly Spending Trend")
    ax.set_ylabel("Amount Spent")
    ax.grid(True, alpha=0.3)
    fig.autofmt_xdate(rotation=30)
    return fig_to_base64(fig)


def make_category_bar_chart(category_totals, title="Spending by Category"):
    if not category_totals:
        return None
    labels = list(category_totals.keys())
    values = list(category_totals.values())
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(labels, values, color="#2f9e6e")
    ax.set_title(title)
    ax.set_ylabel("Amount Spent")
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    return fig_to_base64(fig)


# ==========================================
# 5. AUTHENTICATION ROUTES (Login/Signup)
# ==========================================

@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    return templates.TemplateResponse(request=request, name="signup.html")


@app.post("/signup")
def signup_post(request: Request, name: str = Form(...), email: str = Form(...),
                 password: str = Form(...), db: Session = Depends(get_db)):
    existing_user = db.scalars(select(User).where(User.email == email)).first()
    if existing_user:
        return templates.TemplateResponse(request=request, name="signup.html",
                                           context={"error": "Email already registered."})

    new_user = User(name=name, email=email, hashed_password=get_password_hash(password))
    db.add(new_user)
    db.commit()

    access_token = create_access_token(data={"sub": new_user.email})
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="access_token", value=access_token, httponly=True)
    return response


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html")


@app.post("/login")
def login_post(request: Request, email: str = Form(...), password: str = Form(...),
                db: Session = Depends(get_db)):
    user = db.scalars(select(User).where(User.email == email)).first()
    if not user or not verify_password(password, user.hashed_password):
        return templates.TemplateResponse(request=request, name="login.html",
                                           context={"error": "Invalid email or password."})

    access_token = create_access_token(data={"sub": user.email})
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="access_token", value=access_token, httponly=True)
    return response


@app.get("/logout")
def logout():
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie("access_token")
    return response


# ==========================================
# 6. DASHBOARD
# ==========================================

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, current_user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    month = current_month_str()
    all_expenses = get_user_expenses(db, current_user.id)
    month_expenses = [e for e in all_expenses if e.date.startswith(month)]

    total_spent = sum(e.amount for e in month_expenses)

    category_totals = {}
    for e in month_expenses:
        category_totals[e.category] = category_totals.get(e.category, 0) + e.amount

    budgets = get_user_budgets(db, current_user.id, month)
    budget_map = {b.category: b.limit_amount for b in budgets}

    # Compute total budget for the selected month using a DB-side SUM to avoid
    # accidentally aggregating across months or duplicate rows.
    total_budget_val = db.scalar(select(func.sum(Budget.limit_amount)).where(
        Budget.user_id == current_user.id, Budget.month == month
    ))
    total_budget = float(total_budget_val or 0.0)

    # Build a comparison row per category that actually has a budget or spending
    comparison_rows = []
    all_categories_seen = set(list(budget_map.keys()) + list(category_totals.keys()))
    for cat in CATEGORIES:
        if cat not in all_categories_seen:
            continue
        spent = category_totals.get(cat, 0)
        limit = budget_map.get(cat, 0)
        if limit > 0:
            percent = min(int((spent / limit) * 100), 100)
            over_budget = spent > limit
        else:
            percent = 0
            over_budget = False
        comparison_rows.append({
            "category": cat,
            "spent": spent,
            "limit": limit,
            "percent": percent,
            "over_budget": over_budget,
        })

    pie_chart = make_category_pie_chart(category_totals)
    recent_expenses = all_expenses[:5]

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "current_user": current_user,
            "month": month,
            "total_spent": total_spent,
            "total_budget": total_budget,
            "remaining": total_budget - total_spent,
            "comparison_rows": comparison_rows,
            "pie_chart": pie_chart,
            "recent_expenses": recent_expenses,
        }
    )


# ==========================================
# 7. EXPENSE ROUTES (CRUD)
# ==========================================

@app.get("/expenses", response_class=HTMLResponse)
def list_expenses(request: Request, category: Optional[str] = None, month: Optional[str] = None,
                   current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    expenses = get_user_expenses(db, current_user.id)

    if category:
        expenses = [e for e in expenses if e.category == category]
    if month:
        expenses = [e for e in expenses if e.date.startswith(month)]

    return templates.TemplateResponse(
        request=request,
        name="expenses.html",
        context={
            "current_user": current_user,
            "expenses": expenses,
            "categories": CATEGORIES,
            "selected_category": category or "",
            "selected_month": month or "",
        }
    )


@app.get("/expenses/add", response_class=HTMLResponse)
def add_expense_page(request: Request, current_user: User = Depends(get_current_user)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse(
        request=request, name="add_expense.html",
        context={"categories": CATEGORIES, "today": date.today().strftime("%Y-%m-%d")}
    )


@app.post("/expenses/add")
def add_expense(amount: float = Form(...), category: str = Form(...),
                 description: str = Form(...), expense_date: str = Form(...),
                 current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    new_expense = Expense(user_id=current_user.id, amount=amount, category=category,
                           description=description, date=expense_date)
    db.add(new_expense)
    db.commit()
    return RedirectResponse(url="/expenses", status_code=303)


@app.get("/expenses/edit/{expense_id}", response_class=HTMLResponse)
def edit_expense_page(request: Request, expense_id: int,
                       current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    expense = db.get(Expense, expense_id)
    return templates.TemplateResponse(
        request=request, name="edit_expense.html",
        context={"expense": expense, "categories": CATEGORIES}
    )


@app.post("/expenses/edit/{expense_id}")
def edit_expense(expense_id: int, amount: float = Form(...), category: str = Form(...),
                  description: str = Form(...), expense_date: str = Form(...),
                  current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    expense = db.get(Expense, expense_id)
    if expense and expense.user_id == current_user.id:
        expense.amount = amount
        expense.category = category
        expense.description = description
        expense.date = expense_date
        db.commit()
    return RedirectResponse(url="/expenses", status_code=303)


@app.get("/expenses/delete/{expense_id}")
def delete_expense(expense_id: int, current_user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    expense = db.get(Expense, expense_id)
    if expense and expense.user_id == current_user.id:
        db.delete(expense)
        db.commit()
    return RedirectResponse(url="/expenses", status_code=303)


# ==========================================
# 8. BUDGET ROUTES
# ==========================================

@app.get("/budget", response_class=HTMLResponse)
def budget_page(request: Request, month: Optional[str] = None, current_user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)
    month = month or current_month_str()
    budgets = get_user_budgets(db, current_user.id, month)
    budget_map = {b.category: b.limit_amount for b in budgets}

    return templates.TemplateResponse(
        request=request, name="budget.html",
        context={"current_user": current_user, "categories": CATEGORIES,
                  "budget_map": budget_map, "month": month}
    )


@app.post("/budget")
async def set_budget(request: Request, current_user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    form_data = await request.form()
    month = form_data.get('month') or current_month_str()

    for cat in CATEGORIES:
        field_name = f"budget_{cat}"
        raw_value = form_data.get(field_name, "")
        try:
            limit_amount = float(raw_value) if raw_value else 0.0
        except ValueError:
            limit_amount = 0.0

        existing = db.scalars(
            select(Budget).where(Budget.user_id == current_user.id,
                                  Budget.category == cat, Budget.month == month)
        ).first()

        if existing:
            existing.limit_amount = limit_amount
        elif limit_amount > 0:
            db.add(Budget(user_id=current_user.id, category=cat, month=month,
                           limit_amount=limit_amount))

    db.commit()
    return RedirectResponse(url=f"/budget?month={month}", status_code=303)


# ==========================================
# Reset user data (expenses -> delete, budgets -> set to 0)
# ==========================================
@app.post("/reset")
def reset_user_data(request: Request, current_user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not current_user:
        return JSONResponse({"error": "unauthenticated"}, status_code=401)

    # delete all expenses for this user
    db.execute(delete(Expense).where(Expense.user_id == current_user.id))

    # set all budgets for this user to zero
    db.execute(update(Budget).where(Budget.user_id == current_user.id).values(limit_amount=0.0))

    db.commit()
    return JSONResponse({"success": True})


# ==========================================
# 9. REPORTS
# ==========================================

@app.get("/reports", response_class=HTMLResponse)
def reports_page(request: Request, month: Optional[str] = None,
                  current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user:
        return RedirectResponse(url="/login", status_code=303)

    all_expenses = get_user_expenses(db, current_user.id)

    # Build the list of months the user actually has data for (for the dropdown)
    available_months = sorted({e.date[:7] for e in all_expenses}, reverse=True)
    selected_month = month or (available_months[0] if available_months else current_month_str())

    month_expenses = [e for e in all_expenses if e.date.startswith(selected_month)]
    total_spent = sum(e.amount for e in month_expenses)

    category_totals = {}
    for e in month_expenses:
        category_totals[e.category] = category_totals.get(e.category, 0) + e.amount

    # Trend over the last 6 months that have data
    month_totals = {}
    for e in all_expenses:
        key = e.date[:7]
        month_totals[key] = month_totals.get(key, 0) + e.amount
    sorted_months = sorted(month_totals.keys())[-6:]
    trend_data = {m: month_totals[m] for m in sorted_months}

    bar_chart = make_category_bar_chart(category_totals, title=f"Spending by Category ({selected_month})")
    trend_chart = make_monthly_trend_chart(trend_data)

    return templates.TemplateResponse(
        request=request, name="reports.html",
        context={
            "current_user": current_user,
            "available_months": available_months,
            "selected_month": selected_month,
            "month_expenses": month_expenses,
            "total_spent": total_spent,
            "category_totals": category_totals,
            "bar_chart": bar_chart,
            "trend_chart": trend_chart,
        }
    )
