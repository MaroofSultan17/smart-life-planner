# Database

Tables as built, generated from the Django models. All money is stored as whole minor units
(`100` = `1.00`) in the record's own currency. Nothing is stored as a float.

```mermaid
erDiagram
    DESTINATION ||--o{ DESTINATION_RATE : destination
    USER ||--o{ TRIP : owner
    DESTINATION_RATE ||--o{ TRIP : destination_rate
    USER ||--o{ REPORT : owner
    TRIP |o--o{ REPORT : trip
    BUDGET |o--o{ REPORT : budget
    USER ||--o{ OPENING_BALANCE : owner
    OPENING_BALANCE ||--o{ INCOME : funds
    USER ||--o{ BUDGET : owner
    BUDGET ||--o{ CATEGORY : budget
    BUDGET ||--o{ EXPENSE : budget
    CATEGORY ||--o{ EXPENSE : category
    EXPENSE ||--o{ REFUND : expense
    USER {
        bigint id PK
        boolean is_staff
        boolean is_active
        string email UK
        string preferred_currency
    }
    AUTH_ATTEMPT_WINDOW {
        string key PK
        int attempts
        datetime expires_at
    }
    DESTINATION {
        bigint id PK
        string name
        string region
        string destination_type
        boolean active
    }
    DESTINATION_RATE {
        bigint id PK
        bigint destination_id FK
        string departure_city
        string tier
        string transport
        string stay
        string currency
        bigint transport_minor
        bigint room_minor
        int room_capacity
        bigint food_minor
        bigint activities_minor
        bigint other_minor
        date as_of
        datetime revision
        boolean active
    }
    TRIP {
        bigint id PK
        bigint owner_id FK
        bigint destination_rate_id FK
        string currency
        string departure_city
        int travellers
        int days
        int nights
        bigint budget_minor
        int revision
        datetime accepted_rate_revision
        json estimate_snapshot
        uuid create_token
        uuid last_save_token
        datetime created_at
        datetime saved_at
    }
    REPORT {
        uuid id PK
        bigint owner_id FK
        string kind
        bigint trip_id FK
        bigint budget_id FK
        string source_token
        int source_revision
        string currency
        datetime generated_at
        json snapshot
    }
    OPENING_BALANCE {
        bigint id PK
        bigint owner_id FK
        string currency
        date start_date
        bigint amount_minor
        int revision
        uuid create_token
        uuid last_save_token
    }
    INCOME {
        bigint id PK
        bigint funds_id FK
        bigint amount_minor
        date received_date
        string source
        uuid create_token
    }
    CATEGORY_TEMPLATE {
        bigint id PK
        string budget_type
        string name
        string normalized_name
        boolean active
        int sort_order
    }
    BUDGET {
        bigint id PK
        bigint owner_id FK
        string currency
        string budget_type
        date month
        bigint planned_limit_minor
        int revision
        json allocation_plan
        uuid create_token
        uuid last_save_token
    }
    CATEGORY {
        bigint id PK
        bigint budget_id FK
        string name
        string normalized_name
        bigint planned_minor
        uuid create_token
        uuid last_save_token
    }
    EXPENSE {
        bigint id PK
        bigint budget_id FK
        bigint category_id FK
        bigint amount_minor
        date spent_on
        string description
        int revision
        uuid create_token
        uuid last_save_token
        datetime deleted_at
    }
    REFUND {
        bigint id PK
        bigint expense_id FK
        bigint amount_minor
        date received_date
        uuid create_token
    }
```

## Notes

* **Ownership.** Every private table reaches a `USER` through `owner_id`, directly or through its
  parent. Every query filters by owner, so another user's record returns 404.
* **Catalogue.** `DESTINATION` and `DESTINATION_RATE` are shared, staff managed estimates. A saved
  `TRIP` keeps the accepted prices in `estimate_snapshot`, so later price edits do not change it.
* **Funds.** `OPENING_BALANCE` is the start of one currency history. `INCOME` rows are actual
  receipts. Carry forward between months is calculated, never stored as income.
* **Budgets.** One `BUDGET` per owner, month and currency. `CATEGORY` rows are copied from
  `CATEGORY_TEMPLATE` rows of the chosen `budget_type` (General, Home & Kitchen or Personal
  Finance) when the month is created. `allocation_plan` keeps the optional helper inputs.
* **Spending.** `EXPENSE` is actual money spent. Removal sets `deleted_at` so an old form cannot
  restore it. `REFUND` rows are append only and can never exceed the expense amount in total.
* **Reports.** A `REPORT` points to exactly one source, a trip or a budget, and keeps an immutable
  `snapshot`. `source_token` stops a stale preview from printing old totals.
* **Safe writes.** `revision` rejects stale edits. `create_token` and `last_save_token` make a
  repeated submit return the earlier result instead of saving twice.
* `AUTH_ATTEMPT_WINDOW` holds login and reset rate limits.
