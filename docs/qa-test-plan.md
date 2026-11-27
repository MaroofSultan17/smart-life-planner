# QA test plan

Manual checks a tester can follow without reading code. Run them on local (`http://localhost:8000`)
or on the live site. Each row has an ID, what to do, and what must happen. Write **Pass**, **Fail**
or **Blocked** in the last column and add a note for every Fail.

## Before you start

* Use a fresh account made for testing, for example `qa-yourname@example.com`. Never test with real
  money figures.
* Local and live have **separate databases**. An account or budget made on one does not exist on
  the other.
* Locally, emails are not sent. They print in the app log: `docker compose logs web | grep -A3 reset-password`.
* Load sample trip prices once on a new database: `docker compose run --rm web python web/manage.py seed_catalogue`.
* Test on a desktop browser and on a phone width (about 390px). Use the keyboard for at least one
  full flow.

Tester: ________  Date: ________  Site: local / live  Browser: ________

## 1. Accounts

| ID | Steps | Expected | Result |
|---|---|---|---|
| A1 | Open the site logged out | Redirects to **Log in** | |
| A2 | **Create your account** with a new email and a strong password | Account created, lands on **Dashboard** | |
| A3 | Sign up again with the same email | Clear error, no second account | |
| A4 | Sign up with a short or common password | Field error, password not shown again | |
| A5 | **Log out**, then **Log in** with a wrong password | Safe error, no hint whether the email exists | |
| A6 | Fail login many times in a row | **Too many attempts** page, later login works | |
| A7 | Log in correctly | Lands on **Dashboard**, all earlier data still there | |
| A8 | **Settings** → **Change password**, log out, log in with the new password | Works; old password fails; data unchanged | |
| A9 | **Forgot your password?** with your email | **Check your email** page; email (or log line) has a reset link | |
| A10 | Open the reset link, **Choose a new password**, log in | New password works, data unchanged | |
| A11 | Open the same reset link again | **This link is unavailable** | |
| A12 | Forgot password with an email that has no account | Same **Check your email** page, no email sent | |
| A13 | Log out, then open `/dashboard/` directly | Redirects to login | |

## 2. Guided tour

| ID | Steps | Expected | Result |
|---|---|---|---|
| G1 | Log in with a new account | Tour starts on Dashboard at step 1 of 7 | |
| G2 | Click **Next** through all steps, then **Finish** | Each step points at its menu item; tour closes | |
| G3 | Reload Dashboard | Tour does not start again | |
| G4 | Click **Take the tour** in the menu | Tour starts again; **Back** works; **Esc** closes it | |
| G5 | Repeat G1 at phone width | Menu opens by itself and the tour is readable | |

## 3. Funds

| ID | Steps | Expected | Result |
|---|---|---|---|
| F1 | **Funds** → **Set opening funds** 50000 with a start date | Funds show 50,000.00 | |
| F2 | **Add received money** 20000, source Salary, date today | Available funds become 70,000.00; receipt listed | |
| F3 | Try amounts `abc`, `-5`, `0`, `12.345` | Field error each time, nothing saved | |
| F4 | Try a receipt dated before the opening date or in the future | Field error, nothing saved | |
| F5 | Try an amount above 10,000,000.00 | Field error | |

## 4. Budgets and categories

| ID | Steps | Expected | Result |
|---|---|---|---|
| B1 | **Budgets** → **Create budget** for this month, type General | Month created with the default categories including Other | |
| B1a | Create another month with type **Home & Kitchen** | Starts with Grocery, Electricity, Gas, Water, Internet, Rent, Kitchen supplies, Medical expenses, Transportation, Emergency savings, Other; list shows the type | |
| B1b | Create another month with type **Personal Finance** | Starts with Cosmetics and personal care, Fitness and gym, Health and medical, Shopping, Clothing, Food and restaurants, Transportation, Education, Entertainment, Investments and savings, Other | |
| B2 | Create the same month again | Error, no duplicate month | |
| B3 | **Add category** "Gym" | Category added | |
| B4 | Add "gym" or " Gym " again | Duplicate error | |
| B5 | Rename a category, then edit its planned amount | Name and amount saved; history keeps it | |
| B6 | Try to rename or remove Other | Not allowed | |
| B7 | **Remove** a category that has expenses | Confirmation shown; expenses move to Other; totals unchanged | |
| B8 | Click **Cancel** on any edit | Nothing changes | |
| B9 | Set category plans above available funds | Warning shown; plans do not reduce cash | |

## 5. Expenses and refunds

| ID | Steps | Expected | Result |
|---|---|---|---|
| E1 | **Add expense** 3000 in Food, today | Food actual 3,000.00; funds go down by 3,000.00 | |
| E2 | Edit the expense to 2500 | Totals update to 2,500.00 | |
| E3 | Add an expense dated outside the budget month or before the opening date | Field error | |
| E4 | **Record received refund** 500 on that expense | Net spending 2,000.00; funds go up by 500.00 | |
| E5 | Refund more than what remains refundable | Error, nothing saved | |
| E6 | Try to remove the refunded expense, or lower it below 500 | Not allowed | |
| E7 | Remove an expense without refunds | **Remove this expense?** confirm, then gone from totals | |
| E8 | Spend more than a category plan | Category shows over plan | |
| E9 | Submit the same form twice quickly (double click) | Saved once only | |
| E10 | Month with funds 50,000 and no spending | **Savings this month** 50,000.00 · 100.00% | |
| E11 | Spend 10,000 in that month | Savings 40,000.00 · 80.00%; Dashboard shows the same | |
| E12 | Spend more than the month's funds | Savings negative, **Overspent by** the exact amount, percentage negative | |

## 6. Dashboard

| ID | Steps | Expected | Result |
|---|---|---|---|
| D1 | New account with no money set up | Guidance to **Set opening funds**, no fake zeros | |
| D2 | After sections 3 to 5 | Opening, income, spending, refunds and closing match the budget page exactly | |
| D3 | Switch month with **View period** | Figures change to that month; next month starts from the previous closing amount | |
| D4 | Latest expenses list | Newest ten, each opens its expense | |

## 7. Allocation helper

| ID | Steps | Expected | Result |
|---|---|---|---|
| L1 | Budget → **Plan allocation** → amount 15000, Direct amounts, type each category, **Preview allocation** | Preview shows old → new per category; nothing saved yet | |
| L2 | Choose 50 / 30 / 20, give each category a group, preview | Targets 7,500 / 4,500 / 3,000; unallocated shown | |
| L3 | Put more in a group than its target | Error, nothing saved | |
| L4 | Custom percentages adding to more than 100 | Error | |
| L5 | **Apply allocation** | Category plans replaced; funds, expenses and refunds unchanged | |
| L6 | Preview, then change funds in another tab, then Apply | Asked to reload and preview again | |
| L7 | **Cancel** | Nothing changes | |

## 8. Trips

| ID | Steps | Expected | Result |
|---|---|---|---|
| T1 | **New trip**: Lahore to Murree, 2 travellers, 3 days, budget 200000, **Calculate estimate** | Cost lines, 10% emergency buffer, total, per person, itinerary and chart | |
| T2 | Set the budget exactly to the shown total | **Exactly within budget** | |
| T3 | Budget 1 below the total | **Over budget**, shortage of exactly 1.00, alternatives listed | |
| T4 | Very small budget | No fitting option message, nothing marked as fitting | |
| T5 | Travellers 0, 51 or `abc`; days 0 or 31 | Field errors | |
| T6 | 1 day trip | No room cost | |
| T7 | Travellers more than room capacity | Rooms rounded up, cost uses all rooms | |
| T8 | Use an alternative | Fills a new preview, nothing saved yet | |
| T9 | **Save trip**, then **Edit trip** and Cancel | Saved version unchanged | |
| T10 | Edit, change days, **Save changes** | New totals saved | |

## 9. PDF reports

| ID | Steps | Expected | Result |
|---|---|---|---|
| R1 | Saved trip → **Preview PDF** → **Download PDF** | PDF opens; numbers match the trip page; page numbers on every page | |
| R2 | Download the same trip again | Same report, no duplicate in **Reports** | |
| R3 | Edit the trip and download again | New report; old one still in **Reports** with old numbers | |
| R4 | Budget → **Preview money PDF** → **Generate PDF** | Opening, income, spending, refunds, closing and categories match the screen | |
| R5 | Open the preview, add an expense in another tab, then generate | Asked to preview again, no stale PDF | |
| R6 | Open any trip or money PDF | Footer on every page shows developer name, GitHub username and email | |
| R7 | Money PDF | Title **Monthly Financial Report**, budget type, savings, savings percentage, unallocated and overspent categories match the budget page | |

## 10. Currency

| ID | Steps | Expected | Result |
|---|---|---|---|
| C1 | **Settings** → currency USD → **Save currency preference** | Saved | |
| C2 | Create a new budget month | Uses USD; existing PKR records still show PKR | |
| C3 | Check funds per currency | PKR and USD are separate, never added together | |
| C4 | New trip after choosing USD | Trip still priced in PKR | |

## 11. Privacy and security

Use two test accounts, A and B.

| ID | Steps | Expected | Result |
|---|---|---|---|
| S1 | As A, copy a budget, expense, trip or report URL. Log in as B and open it | **404**, no data shown | |
| S2 | As a normal user, open `/admin/` and `/api/docs/` | No access | |
| S3 | Logged out, open `/api/v1/budgets/` | 403 | |

## 12. Layout and access

| ID | Steps | Expected | Result |
|---|---|---|---|
| U1 | Every page at 390px width | No sideways scrolling; menu opens with the button | |
| U2 | Tab through a form | Visible focus; errors read clearly next to fields | |
| U3 | Browser zoom 200% | Still usable | |

## Reporting a bug

Give the test ID, the URL, the steps, what you expected, what happened, browser and width, and a
screenshot. Never paste passwords, tokens or the full error page with cookies.
