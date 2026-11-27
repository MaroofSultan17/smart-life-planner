# Architecture

One Django monolith. Pages, the JSON API and the admin all call the same Python services, so
a total shown on screen, returned by the API and printed in a PDF comes from one calculation.

```mermaid
flowchart LR
    Browser["Browser<br/>Django templates, Bootstrap, Chart.js"] --> Django
    Clients["API clients<br/>session + CSRF"] --> Django
    Staff["Staff<br/>Unfold admin"] --> Django

    subgraph Django["Django monolith"]
        direction TB
        Views["Views and DRF API views"] --> Services
        Services["Services<br/>trips, money, allocation, reports"] --> Calc["Pure calculations<br/>trip cost, optimizer, currency"]
        Services --> PDF["ReportLab PDF renderer"]
        Services --> ORM["Django ORM<br/>owner scoped queries"]
    end

    ORM --> DB[("PostgreSQL<br/>Neon in production, Docker locally")]
    Django --> Mail["SMTP<br/>password reset email"]
```

## Apps

```mermaid
flowchart TB
    accounts["accounts<br/>email login, settings, currency preference, rate limits"]
    trips["trips<br/>catalogue, estimates, alternatives, saved trips"]
    money["money<br/>funds, budgets, categories, expenses, refunds, allocation, dashboard"]
    reports["reports<br/>trip and money PDFs, report history"]
    currency["currency.py<br/>exact parsing and display"]

    trips --> accounts
    money --> accounts
    reports --> trips
    reports --> money
    trips --> currency
    money --> currency
    reports --> currency
```

## Request path

```mermaid
sequenceDiagram
    actor User
    participant View as View or API view
    participant Service
    participant DB as PostgreSQL

    User->>View: POST form or JSON with revision and save token
    View->>View: Check login, CSRF and field types
    View->>Service: Call with owner and cleaned values
    Service->>DB: Lock owned parent row
    Service->>Service: Validate amounts, dates, revision and replay token
    alt Valid
        Service->>DB: Write all changes in one transaction
        Service-->>View: Canonical result
        View-->>User: Redirect or 200 with exact totals
    else Invalid, stale or foreign
        Service-->>View: Field error, 409 conflict or 404
        View-->>User: Error with safe values kept, nothing saved
    end
```

Related: [database](database.md) · [user flows](flows.md)
