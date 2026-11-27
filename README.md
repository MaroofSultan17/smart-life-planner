# Smart Life Planner

A web app with two modules. The **Pakistan Trip Planner** prices a whole trip in PKR from a route,
travellers, days and a budget, tells you whether it fits, works out real alternatives when it does
not, saves the plan and gives you a PDF. The **Monthly Budget Manager** records your actual funds,
income, category plans, expenses and refunds, shows planned against actual per category, and gives
you a monthly PDF.

Diagrams: [architecture](docs/architecture.md) · [database](docs/database.md) · [user flows](docs/flows.md) · [QA test plan](docs/qa-test-plan.md)

## Problem

People plan a trip from a total they have in mind, then find out late that rooms, food and
transport for everyone cost more. A rough guess hides the reason. This app shows each cost line,
the exact shortage, and which change (fewer people, fewer days, another place, a cheaper choice)
brings the trip inside the budget.

Household money has the same problem. Plans live in one place and spending in another, so
overspending shows up at the end of the month. The budget manager keeps plans, actual spending
and refunds together and shows the exact remaining balance at any time.

## Features and workflow

1. **Sign up or log in.** Each person sees only their own trips and reports.
2. **New trip.** Pick departure city, destination, tier, transport, stay, travellers, days and
   budget. Nights are days minus one.
3. **Estimate.** The server prices transport, rooms, food, activities and a whole-trip allowance,
   adds a 10% emergency buffer and shows the total, cost per person, itinerary and a chart.
4. **Verdict.** Within, exactly on, or over budget. Over budget shows the shortage and how much
   of it is the emergency buffer.
5. **Alternatives.** Up to three changed plans that fit, each priced by the same calculator.
6. **Save trip.** Saving keeps the exact prices you saw. Later catalogue changes do not rewrite
   it. Edit makes a new revision; Cancel keeps the saved one.
7. **PDF.** Preview, then Download PDF. Each saved revision gets its own report, kept in Reports.

Funds now records opening money and actual Salary/Freelance/Other receipts. Budgets plans calendar
months and category amounts without deducting cash. Each month has a budget type: **General**,
**Home & Kitchen** or **Personal Finance**. The type picks the starting categories from the
assignment lists; you can still add, rename or remove them. Each month shows **savings** (money
left after net spending), the **savings percentage** of that month's funds, money not in any
category plan, overall overspending and the categories that went over plan. Staff manage catalogue prices and category
defaults with model permissions. Actual expenses and linked partial/full refunds now update
funds and monthly/category totals. Dashboard is the default login destination: select a month,
compare plans with net actuals, inspect exact totals and open recent expenses. Trips remains
available without setting up money. An optional allocation helper on each budget suggests
needs/wants/savings targets from a base you choose; you still type every category amount and
nothing is split equally. Each budget month can be previewed and downloaded as a money PDF.
Settings holds a preferred currency (PKR, USD, EUR, GBP, AED, SAR) for new funds and budgets.
Existing records keep their currency, histories stay separate and nothing is converted. Trips stay PKR.
A short guided tour of the menu starts on the Dashboard the first time you log in in a browser.
**Take the tour** in the menu starts it again.

Money history starts on your chosen opening date. Receipts must be between that date and the
current date in Asia/Karachi. Calendar months inherit earlier recorded funds; carry is never a
new income entry. Each amount is at most PKR 10,000,000.00. Other cannot be removed or renamed.
Financial writes use revisions and UUID replay tokens; stale forms ask you to reload and review.

## How recommendations work

`web/trips/optimizer.py` starts from the quote you asked for. If it is over budget it tries one
fewer traveller at a time, then one fewer day at a time, and keeps the first count that fits.
Rooms come in steps (two people per room, for example), so every count is priced, not guessed.
It then prices every other destination with the same choices, and cheaper tiers, transport or
stays for the same destination. Only plans whose full total, buffer included, fits the budget
count. They are ranked: same kind of place first, then most travellers, most days, lowest total.
If nothing fits it offers the cheapest one-person day trip from that city. Nothing is hardcoded;
every option comes from the live catalogue.

## Cost assumptions

* Transport is per traveller for the return trip. Stay is per room per night; rooms are
  travellers divided by room capacity, rounded up. Food is per traveller per day. Activities are
  per traveller for the whole trip. Other is one allowance per trip.
* Emergency buffer is 10% of the subtotal, rounded up to the next paisa.
* A day trip (one day, zero nights) needs no room price.
* Limits: 1 to 50 travellers, 1 to 30 days, budget up to PKR 10,000,000.
* All money is stored and calculated as whole paisa (integers). No floats.
* Prices are estimates entered by staff with a review date. They are not live fares or bookings.
  `seed_catalogue` loads sample prices for trying the app.

## Folder structure

```text
web/config      settings, routing, admin dashboard, shared API errors
web/accounts    signup, login, settings, rate limits, staff controls
web/trips       models, calculator, optimizer, services, pages, API, seed command
web/reports     report model, PDF rendering, pages, API
web/money       opening funds, receipts, monthly/category plans, shared mutations, pages and API
web/currency.py exact amount parsing and currency display
web/templates   Django templates
assets          SCSS, JavaScript and fonts, built by Docker
tests           pytest suite
docs            diagrams (Mermaid) and the manual QA test plan
tools           check script and asset build
```

The assignment's suggested CLI layout (`main.py`, JSON files, `developer.json`) was replaced by
this web app with PostgreSQL, with the instructor's agreement. The same responsibilities are
here: calculation (`calculations.py`), feasibility and optimisation (`optimizer.py`), storage
(Django models), validation (forms, serializers, calculator checks) and PDF (`reports/pdf.py`).

## Python concepts, classes and collections

* **Classes.** Trips: `TripRates` (frozen dataclass of prices), `Destination`, `DestinationRate`
  and `Trip`. Money: `OpeningBalance`, `Income`, `Budget`, `Category`, `CategoryTemplate`,
  `Expense` and `Refund`. Reports: `Report` and `NumberedCanvas` (ReportLab canvas that writes
  "Page X of Y"). `User` extends Django's `AbstractUser` with email login and a currency
  preference. Small exception classes such as `TripInputError`, `CostDataMissing`,
  `MoneyInputError` and `MoneyConflict` separate user errors from conflicts.
* **Pure functions** for rules: `calculate_trip_estimate`, `verdict`, `find_alternatives`,
  `calculate_allocation`, `parse_amount`, `format_money`. Pages, API, chart and PDF all call
  these; none recalculate.
* **collections module.** `defaultdict(int)` sums signed money movements per day when the funds
  history is checked (`money/services.py`). `defaultdict(list)` groups price profiles by
  destination for the catalogue API (`trips/api_views.py`). `Counter` counts price profiles per
  destination and departure city for the admin coverage grid (`config/admin_dashboard.py`).
* **Built in types.** Lists keep cost lines and itinerary days in order. A dict keyed by
  `(rate, travellers, days)` tuples removes duplicate alternatives. `sorted` with a tuple key
  gives a stable ranking. Comprehensions build table rows and API payloads.
* **Exceptions** separate bad user input (shown on the form) from missing catalogue data
  (shown as "cost data missing", never as zero).
* **Transactions and revisions** stop two saves from overwriting each other.

## Install and run

Only Docker Desktop is needed. Nothing is installed on the host.

```sh
docker compose build
docker compose up -d db
docker compose run --rm web python web/manage.py migrate
docker compose run --rm web python web/manage.py seed_catalogue
docker compose run --rm web python web/manage.py createsuperuser
docker compose up -d web
```

Open http://localhost:8000. After editing code or styles: `docker compose up -d --build web`.
Stop with `docker compose stop`. The named volume keeps local data.

## Tests

```sh
docker compose run --rm web python tools/check.py      # lint, format, Django checks, schema, pytest
docker compose run --rm web python -m pytest -q          # tests only
```

Result on 2026-11-27: **219 passed**.

| File | What it checks |
|---|---|
| test_trip_calculations.py | Every cost line, rooms, emergency rounding, per person, zero-night trips, 50 travellers, invalid inputs, PKR 1 above/below/exact budget, recalculation after changing travellers/days/destination/budget, exact money parsing |
| test_trip_estimates.py | API and page give the same numbers, bad inputs, unknown destination or city, empty or failing catalogue |
| test_trip_saves_and_alternatives.py | Verdict, shortage, ranked alternatives, nothing-fits case, save, replay, edit, cancel, stale prices, privacy |
| test_trip_reports.py | PDF reuse per revision, old reports kept, multi-page numbering, failed render saves nothing, privacy |
| test_accounts.py, test_account_feedback.py | Signup, login, logout, rate limits, password change, access rules |
| test_admin_and_meter.py, test_seed_catalogue.py, test_foundation.py | Admin, sample catalogue, settings safety, health |

Tests use pytest fixtures and `parametrize`, run against a throwaway test database and never
touch real data. `test_funds_and_budgets.py` checks money plans, receipts, carry, ownership,
replay/concurrency, category lifecycle, rollback, errors and bounded category queries.
`test_expenses_and_refunds.py` covers actual spending, partial/full refunds, historical corrections,
category moves, zero/negative balances, replay, ownership, CSRF and concurrent refund protection.
`test_money_dashboard.py` checks selected-period totals, empty/error states, stable recent rows,
owner isolation, bounded queries and chart/picker limits.
`test_allocation.py` checks exact group targets, user-entered plans, stale/foreign rejection,
replay and rollback. `test_money_delivery.py` covers currency preference, money PDF history,
stale sources, multi page output and report API ownership/CSRF. `test_assignment_features.py`
covers budget types, savings and savings percentage rounding, overspending, the developer
config (missing, corrupted, bad email, bad GitHub name) and the footer on every PDF page.

## PDF reports

Open a saved trip, choose **Preview PDF** to check it, then **Download PDF**. The PDF holds the
trip details, every cost line, total, per person, budget, verdict and itinerary, with a footer and
page number on every page. Downloading the same revision again returns the same file.
Saved reports are listed under Reports. Money PDFs work the same way from a budget month: the
preview carries a source token, and any later change to funds, carry or refunds asks you to
preview again instead of printing stale totals. The money PDF is titled **Monthly Financial
Report** and shows the budget type, opening, income, spending, refunds, closing balance, savings,
savings percentage, unallocated money, overspent categories and every category's planned, actual
and remaining amounts.

### Developer configuration

`config/developer.json` holds the developer name, GitHub username and a public email:

```json
{"developer_name": "Your Name", "github_username": "your-github-username", "email": "you@example.com"}
```

Every page of every PDF prints them in the footer. If the file is missing, broken or has an
invalid email or GitHub name, PDFs still work and the developer line is left out (a warning is
logged). Never put passwords or keys in this file.

Screenshots and sample output are not included yet.

## API

Session login and CSRF are required. Swagger with full request/response details is at
`/api/docs/` for staff.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health/ | Liveness |
| GET | /api/v1/destinations/ | Destinations and route coverage |
| POST | /api/v1/trip-estimates/ | Unsaved estimate |
| POST | /api/v1/trip-alternatives/ | Verdict and alternatives |
| GET, POST | /api/v1/trips/ | List or save trips |
| GET, PUT, PATCH | /api/v1/trips/{id}/ | Read or update a saved trip |
| GET, POST | /api/v1/reports/ | List reports or create one for a trip |
| GET | /api/v1/reports/{id}/download/ | Download a PDF |
| GET | /api/v1/funds/ | Exact recorded funds, optional as_of date |
| GET | /api/v1/dashboard/ | Selected monthly summary, chart and latest ten expenses; optional budget and refund_page |
| PUT | /api/v1/funds/opening-balance/ | Set or correct opening amount |
| GET, POST | /api/v1/income/ | Actual receipts |
| GET, POST | /api/v1/budgets/ | Owned monthly plans |
| GET, PUT | /api/v1/budgets/{id}/ | Funds breakdown, categories or planning limit update |
| GET, POST | /api/v1/budgets/{id}/categories/ | List or add categories |
| GET, PUT, PATCH, DELETE | /api/v1/budgets/{id}/categories/{category_id}/ | Owned category lifecycle |
| POST | /api/v1/budgets/{id}/allocation/preview/ | Preview category plan replacements; no write |
| POST | /api/v1/budgets/{id}/allocation/apply/ | Apply reviewed category plans atomically |
| GET | /api/v1/reports/budgets/{id}/ | Money report preview and source token |
| GET, POST | /api/v1/expenses/ | Own expenses, optional budget_id filter |
| GET, PUT, PATCH, DELETE | /api/v1/expenses/{id}/ | Purchase and safe correction/removal |
| GET, POST | /api/v1/expenses/{id}/refunds/ | Actual received partial/full refunds |

Amounts in the API are whole paisa: 5000000 means PKR 50,000.00.

## Production database (Neon)

Production settings live in `.env.prod`, which git ignores. `.env.example` lists the names.
Use Neon's pooled URL (host contains `-pooler`) for the app. For migrations use the direct URL
(same URL without `-pooler`):

```sh
docker compose build web
docker run --rm --env-file .env.prod -e DATABASE_URL="<direct Neon URL>" \
  smart-life-planner-web python web/manage.py migrate
```

Production needs `DJANGO_DEBUG=0`, a private `DJANGO_SECRET_KEY`, the real host in
`DJANGO_ALLOWED_HOSTS`, and HTTPS (HTTP redirects to HTTPS).

## Deploy on Vercel

Vercel finds `web/manage.py`, installs the dependencies listed in `pyproject.toml`, runs
`vercel.json`'s build command (`npm ci && npm run build` for CSS/JS) and collects static files.
In Project Settings → Environment Variables add `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY`,
`DJANGO_ALLOWED_HOSTS=.vercel.app` (plus any custom domain) and the pooled Neon `DATABASE_URL`.
On Vercel (`VERCEL=1`) Django trusts Vercel's `X-Forwarded-Proto` for HTTPS and `X-Real-IP` for
login limits. Run migrations yourself against the direct Neon URL before the first deploy.
When a runtime dependency changes, update both `pyproject.toml` and `requirements.in`.

### Password reset email

Set `PASSWORD_RESET_ORIGIN` to the canonical HTTPS site origin, with no path.
Set `DEFAULT_FROM_EMAIL` to a sender verified with your email provider, plus `SMTP_HOST`,
`SMTP_PORT` (587 by default), `SMTP_USERNAME` and `SMTP_PASSWORD`. Use SMTP STARTTLS.
Keep credentials in your deployment environment, never in Git or chat. `.env.example` lists the keys.
Reset requests return unavailable until the production sender, host and origin are configured.
Local Docker development prints reset emails to its console; no real email is sent locally.

## CI

`.github/workflows/ci.yml` runs on pushes to `main`/`dev` and on pull requests. It builds the
Docker image and runs `tools/check.py` against a throwaway Postgres, exactly like the local check.

## Security

Login allows five failed attempts per account or IP in 15 minutes; signup five per IP per hour.
Password reset allows five requests per email or IP per hour, including resend requests.
Links expire after 15 minutes and stop working after a successful reset. Existing login sessions
are revoked by the password change; users must log in again. Responses do not reveal account status.
Delivery errors log a generic message without addresses or tokens; the same check-email page
offers retry and administrator contact. Monitor delivery errors when configuring the sender.
Locally only the direct peer IP is trusted; on Vercel the client IP comes from `X-Real-IP`.
Swagger needs a staff session.
Staff need model permissions to manage users; only superusers change privileges.

## Limitations

* Real password recovery email needs a configured provider and verified sender; inbox delivery is unverified.
* Email is sent during the request, so response timing can differ for existing accounts.
* No account deletion or live fares.
* The Docker container runs Django's `runserver` and is for local use; production is Vercel.
* HSTS is off until the final HTTPS host is confirmed.
* Health checks liveness only, not the database.
* Dashboard trends remain later scope. No currency conversion between records.
* Income correction/removal is not exposed. Opening amount can be corrected; its history date stays fixed.
* Refunds cannot be edited/removed. Purchases with refunds cannot be removed or reduced below their refunded total.
* Unrefunded removal excludes spending/history; a replay record remains so old submissions cannot restore it.
