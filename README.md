# Smart Life Planner

A trip planner with personal money management planned for a later phase.
Accounts and unsaved trip estimates are available. Calculate a PKR breakdown and itinerary from configured catalogue prices.

## Run

Install Docker Desktop. Run these commands from this folder:

```sh
docker compose build
docker compose up -d db
docker compose run --rm web python web/manage.py migrate
docker compose up -d web
```

Open http://localhost:8000. Docker serves the app only on this Mac.
After editing source or theme files, rebuild and recreate the web container.

```sh
docker compose up -d --build web
docker compose run --rm web python tools/check.py
```

Stop with docker compose stop. The named database volume keeps local data.
Do not remove the volume unless you intend to erase that data.

## How it works

Django serves templates and feature APIs through DRF.
PostgreSQL stores records. The same reviewed migrations apply to each environment.
Bootstrap styles are compiled from assets/scss/_tokens.scss and local font files.
Chart.js plots the server breakdown; Motion mini handles result feedback. Both are bundled locally.
No Python or Node packages are installed on the Mac.

## Assumptions

* The local database and credentials in Compose are for local development.
* Neon will supply the deployed database. Use its pooled URL for requests and direct URL for migrations.
* Emails are trimmed and lowercase, with a maximum of 254 characters.
* Financial calculations use exact minor units and the vault's shared money contract.

## API

Base URL: http://localhost:8000

| Method | Endpoint | Payload | Response |
|---|---|---|---|
| GET | /health/ | None | Application liveness JSON |
| GET | /api/schema/ | Staff session | OpenAPI schema |
| GET | /api/docs/ | Staff session | Swagger UI with local assets |
| GET | /api/v1/destinations/ | Active session | Paginated destinations and route coverage |
| POST | /api/v1/trip-estimates/ | Session, CSRF, TripEstimateRequestDto | Unsaved TripEstimateResponseDto |

Create a local superuser interactively to configure the catalogue:
`docker compose run --rm web python web/manage.py createsuperuser`
In Admin, add Destination rates with a departure city, preferences, PKR amounts and review date.
Destination names are seeded; prices are deliberately empty. Monetary admin inputs use ordinary PKR amounts.
The API uses integer minor units: 5000000 means PKR 50,000.00. Swagger describes bounds and errors.

## Security

Production requires a private secret, explicit hosts, HTTPS and a PostgreSQL URL.
.env.example documents names only; it is not loaded automatically.
Swagger/schema require a staff session. Cookies are secure when debug is off.
New passwords use Django validators and an 8 to 128 character limit.
Login allows five failed attempts per account or IP in 15 minutes. Signup allows five
submissions per IP per hour. Counters are shared through PostgreSQL; 429 includes Retry-After.
Only the direct peer IP is trusted. Review proxy identity before deployment; shared IPs share limits.
Staff need explicit model permissions to manage ordinary users. Only superusers can change
privileges or other users' passwords. Account deletion and private financial admin are unavailable.
No live credentials, cloud resources or deployment are configured.

## Project layout

* web/config: settings, routing and shared API errors.
* web/accounts: account forms, sessions and staff controls.
* web/trips and web/currency.py: shared calculator, catalogue, DTOs, pages and exact money formatting.
* web/templates: base page and shared markup.
* assets and tools: frontend sources and Docker build/check commands.
* tests: calculations, trip/API behavior, accounts and access checks.

## Limitations

Estimates require configured route prices. No live fare lookup, saved trips, alternatives or PDFs yet.
Nights are days minus one; estimates do not reserve money. Password reset and currency settings arrive later.
The estimate API has an approximate 30 requests/minute user throttle, not a paid quota.
The health route checks liveness, not database readiness.
The runserver command is for local development. Production deployment remains a later reviewed step.
