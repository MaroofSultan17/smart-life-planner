# User flows

## Whole app

```mermaid
flowchart TB
    open(["Open app"]) --> session{"Logged in?"}
    session -->|No| login["Sign up, log in or reset password by email"]
    login --> dashboard
    session -->|Yes| dashboard["Dashboard<br/>selected month summary"]
    dashboard --> choice{"Choose"}
    choice -->|Trips| trips[["Trip planning"]]
    choice -->|Funds and budgets| money[["Money management"]]
    choice -->|Reports| reports[["PDF reports"]]
    choice -->|Settings| settings["Password and preferred currency"]
    choice -->|Admin, staff only| admin["Catalogue prices, category defaults, users"]
    choice -->|Log out| out(["Session ended"])
```

## Trip planning

```mermaid
flowchart TB
    start(["New trip or edit a saved trip"]) --> form["Enter budget, travellers, departure city,<br/>destination or type, days, nights, tier,<br/>transport and stay"]
    form --> validate{"Inputs valid?<br/>nights at most days"}
    validate -->|No| errors["Field errors, values kept"] --> form
    validate -->|Yes| rates{"Matching catalogue price?"}
    rates -->|No| coverage["Explain missing coverage"] --> form
    rates -->|Yes| estimate["Calculate transport, rooms, stay, food,<br/>activities, other and 10% emergency"]
    estimate --> verdict{"Total vs budget"}
    verdict -->|Below| within["Within budget"]
    verdict -->|Equal| exact["Exactly within budget"]
    verdict -->|Above| over["Over budget with exact shortage"]
    over --> alternatives["Recalculate alternatives:<br/>more budget, fewer travellers, shorter trip,<br/>other destination, cheaper options"]
    alternatives --> ranked["Only fitting plans, ranked"]
    within --> next{"Next"}
    exact --> next
    ranked --> next
    next -->|Change inputs or pick an alternative| form
    next -->|Cancel| keep["Saved version unchanged"]
    next -->|Save trip| save["Recheck prices and revision,<br/>save atomically"]
    save --> pdf[["Preview and download Trip PDF"]]
```

## Money management

```mermaid
flowchart TB
    start(["Funds"]) --> opening["Set opening amount and start date"]
    opening --> income["Record actual income<br/>Salary, Freelance or Other"]
    income --> month["Create a budget month<br/>categories copied from defaults"]
    month --> plan{"Plan categories"}
    plan -->|By hand| manual["Type each category amount"]
    plan -->|Optional helper| allocation["Choose a base and needs/wants/savings %<br/>preview group targets, then apply"]
    manual --> spend
    allocation --> spend
    spend["Record expenses"] --> refund{"Money came back?"}
    refund -->|Yes| addrefund["Add partial or full refund<br/>never above the expense"]
    refund -->|No| summary
    addrefund --> summary["Dashboard and budget detail:<br/>opening, income, spending, refunds, closing,<br/>planned vs actual per category"]
    summary --> report[["Preview and download money PDF"]]
    summary --> nextmonth["Next month starts from the calculated<br/>closing funds, not a fake income entry"]
```

## Saving any money change

```mermaid
flowchart TB
    submit(["Submit form or API call"]) --> owner{"Owned record?"}
    owner -->|No| notfound["404, nothing revealed"]
    owner -->|Yes| fields{"Amounts, dates and choices valid?"}
    fields -->|No| fielderr["Field errors, values kept"]
    fields -->|Yes| replay{"Same save token as before?"}
    replay -->|Same values| prior["Return the earlier result, no duplicate"]
    replay -->|New token| current{"Revision still current?"}
    current -->|No| conflict["409, reload and review"]
    current -->|Yes| write["One transaction with row locks"]
    write -->|Fails| rollback["Roll back everything"]
    write -->|Succeeds| done["Advance revision, show new totals"]
```

## PDF reports

```mermaid
flowchart TB
    source(["Saved trip or budget month"]) --> preview["Preview: canonical totals and a source token"]
    preview --> generate["Generate"]
    generate --> fresh{"Source unchanged since preview?"}
    fresh -->|No| stale["Ask to preview again"]
    fresh -->|Yes| existing{"Report for this exact source exists?"}
    existing -->|Yes| reuse["Return the same report"]
    existing -->|No| render["Render with ReportLab<br/>page numbers and footer on every page"]
    render -->|Fails| nothing["Nothing saved, safe error"]
    render -->|Succeeds| store["Save report and snapshot"]
    store --> download(["Download, listed under Reports"])
    reuse --> download
```

Related: [architecture](architecture.md) · [database](database.md)
