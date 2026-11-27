"""Render a trip report snapshot to PDF bytes with ReportLab.

Only the stored snapshot is read, so an old report always renders the same figures.
Fonts are ReportLab's built-in Helvetica (Latin-1); see Reports note for the limitation.
"""

import json
import logging
import re
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from currency import format_money, format_percent
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

GREEN = colors.HexColor("#1f5a47")  # $primary in assets/scss/_tokens.scss
MUTED = colors.HexColor("#59665f")
LINE = colors.HexColor("#d9dfd8")
SOFT = colors.HexColor("#f6f5f0")
logger = logging.getLogger(__name__)
FOOTER = "Smart Life Planner · Estimated plan, not a booking, payment or supplier quote"
VERDICTS = {"within": "Within budget", "exact": "Exactly within budget", "over": "Over budget"}


GITHUB_USERNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


def developer_footer(path=None):
    """Footer line from config/developer.json, or None when it is missing or invalid."""
    path = path or settings.BASE_DIR / "config" / "developer.json"
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        name, github, email = (
            data["developer_name"].strip(),
            data["github_username"].strip(),
            data["email"].strip(),
        )
        validate_email(email)
        if not name or not GITHUB_USERNAME.match(github):
            raise ValueError("developer name or GitHub username is invalid")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ValidationError) as exc:
        logger.warning("Developer footer skipped: %s", type(exc).__name__)
        return None
    return f"Developed by {name} · github.com/{github} · {email}"


class NumberedCanvas(pdf_canvas.Canvas):
    """Two-pass canvas so every page can say "Page X of Y" above the developer footer."""

    def __init__(self, *args, **kwargs):
        self.footer = kwargs.pop("footer", FOOTER)
        super().__init__(*args, **kwargs)
        self._pages = []
        self.developer = developer_footer()

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self.setFont("Helvetica", 8)
            self.setFillColor(MUTED)
            self.drawString(18 * mm, 12 * mm, self.footer)
            self.drawRightString(A4[0] - 18 * mm, 12 * mm, f"Page {self._pageNumber} of {total}")
            if self.developer:
                self.drawString(18 * mm, 8 * mm, self.developer)
            super().showPage()
        super().save()


def _styles():
    base = getSampleStyleSheet()
    return {
        "eyebrow": ParagraphStyle(
            "eyebrow",
            parent=base["Normal"],
            textColor=GREEN,
            fontName="Helvetica-Bold",
            fontSize=9,
            spaceAfter=2,
        ),
        "title": ParagraphStyle(
            "title", parent=base["Title"], alignment=0, fontSize=22, leading=26, spaceAfter=4
        ),
        "body": ParagraphStyle("body", parent=base["Normal"], fontSize=10, leading=14),
        "muted": ParagraphStyle(
            "muted", parent=base["Normal"], fontSize=9, leading=12, textColor=MUTED
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=base["Heading2"],
            fontSize=13,
            leading=16,
            textColor=GREEN,
            spaceBefore=10,
            spaceAfter=6,
        ),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontSize=9.5, leading=12),
        "money": ParagraphStyle(
            "money", parent=base["Normal"], fontSize=9.5, leading=12, alignment=TA_RIGHT
        ),
        "total": ParagraphStyle(
            "total",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=GREEN,
        ),
    }


def _text(value):
    # Destination and city names come from admin input: always text, never markup.
    return escape(str(value))


def render_trip_report(snapshot):
    trip = snapshot["trip"]
    currency = trip["currency"]
    money = lambda amount: format_money(amount, currency)  # noqa: E731
    s = _styles()
    nights = trip["nights"]
    story = [
        Paragraph("ESTIMATED TRIP PLAN", s["eyebrow"]),
        Paragraph(
            _text(f"{trip['destination']['name']} from {trip['departure_city']}"), s["title"]
        ),
        Paragraph(
            _text(
                f"Report {snapshot['report_id']} · generated {snapshot['generated_at']} · "
                f"trip revision {snapshot['trip_revision']} saved {snapshot['saved_at']}"
            ),
            s["muted"],
        ),
        Spacer(1, 6 * mm),
    ]
    summary = Table(
        [
            [
                Paragraph("Estimated total", s["muted"]),
                Paragraph("Trip budget", s["muted"]),
                Paragraph("Budget check", s["muted"]),
            ],
            [
                Paragraph(_text(money(trip["total_minor"])), s["total"]),
                Paragraph(_text(money(trip["budget_minor"])), s["body"]),
                Paragraph(_text(VERDICTS[snapshot["verdict"]]), s["body"]),
            ],
            [
                Paragraph(
                    _text(f"{money(trip['per_person_minor'])} per person, rounded up"), s["muted"]
                ),
                Paragraph("", s["muted"]),
                Paragraph(
                    _text(
                        f"Shortage {money(snapshot['shortage_minor'])}"
                        if snapshot["shortage_minor"]
                        else f"Remaining {money(snapshot['remaining_minor'])}"
                    ),
                    s["muted"],
                ),
            ],
        ],
        colWidths=[70 * mm, 50 * mm, 54 * mm],
    )
    summary.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SOFT),
                ("LINEABOVE", (0, 0), (-1, 0), 2, GREEN),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story += [summary, Spacer(1, 4 * mm)]

    details = [
        ("Travellers", trip["travellers"]),
        ("Days / nights", f"{trip['days']} / {nights}"),
        ("Cost tier", trip["tier"].capitalize()),
        ("Transport", trip["transport"].capitalize()),
        ("Stay", trip["stay"].capitalize() if nights else "No overnight stay"),
        ("Rooms", trip["rooms"]),
        ("Catalogue prices reviewed", trip["as_of"]),
    ]
    story += [Paragraph("Trip details", s["h2"]), _grid(details, s)]

    rows = [
        [
            Paragraph("<b>Item</b>", s["cell"]),
            Paragraph("<b>Quantity</b>", s["cell"]),
            Paragraph("<b>Unit estimate</b>", s["money"]),
            Paragraph("<b>Amount</b>", s["money"]),
        ]
    ]
    for line in trip["lines"]:
        unit = (
            "Not required"
            if line["unit_amount_minor"] is None
            else money(line["unit_amount_minor"])
        )
        rows.append(
            [
                Paragraph(
                    f"{_text(line['label'])}<br/>"
                    f"<font size=8 color='#59665f'>{_text(line['unit'])}</font>",
                    s["cell"],
                ),
                Paragraph(_text(line["quantity"]), s["cell"]),
                Paragraph(_text(unit), s["money"]),
                Paragraph(_text(money(line["amount_minor"])), s["money"]),
            ]
        )
    for label, amount, bold in (
        ("Subtotal", trip["subtotal_minor"], False),
        ("Emergency buffer · 10%", trip["emergency_minor"], False),
        ("Estimated total", trip["total_minor"], True),
    ):
        text = f"<b>{_text(money(amount))}</b>" if bold else _text(money(amount))
        rows.append(
            [
                Paragraph(f"<b>{label}</b>" if bold else label, s["cell"]),
                "",
                "",
                Paragraph(text, s["money"]),
            ]
        )
    costs = Table(rows, colWidths=[74 * mm, 24 * mm, 38 * mm, 38 * mm], repeatRows=1)
    first_total = len(trip["lines"]) + 1
    costs.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, 0), 1, GREEN),
                ("LINEBELOW", (0, 1), (-1, -2), 0.5, LINE),
                ("LINEABOVE", (0, first_total), (-1, first_total), 1, MUTED),
                ("BACKGROUND", (0, -1), (-1, -1), SOFT),
                ("SPAN", (0, first_total), (2, first_total)),
                ("SPAN", (0, first_total + 1), (2, first_total + 1)),
                ("SPAN", (0, -1), (2, -1)),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story += [Paragraph("Cost breakdown", s["h2"]), costs]

    story.append(Paragraph("Itinerary", s["h2"]))
    for day in trip["itinerary"]:
        note = (
            "Overnight stay at the destination."
            if day["overnight"]
            else "Return to your departure city."
        )
        story.append(
            KeepTogether(
                [
                    Paragraph(f"<b>Day {day['day']}</b> · {_text(day['title'])}", s["body"]),
                    Paragraph(note, s["muted"]),
                    Spacer(1, 2.5 * mm),
                ]
            )
        )
    story += [
        Spacer(1, 4 * mm),
        Paragraph(
            "All amounts are estimates from the catalogue on the review date shown. They are not "
            "bookings, payments or supplier quotes, and nothing was deducted from your funds. "
            "The emergency buffer is a planning allowance, not spending.",
            s["muted"],
        ),
    ]

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=f"Estimated Trip Plan · {trip['destination']['name']}",
        author="Smart Life Planner",
        pageCompression=0,  # Small files; keeps text inspectable in tests.
    )
    document.build(story, canvasmaker=NumberedCanvas)

    return buffer.getvalue()


def _grid(pairs, s):
    cells = [
        [Paragraph(label, s["muted"]), Paragraph(_text(value), s["body"])] for label, value in pairs
    ]
    table = Table(cells, colWidths=[52 * mm, 122 * mm])
    table.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def render_money_report(snapshot):
    currency = snapshot["currency"]
    styles = _styles()
    story = [
        Paragraph("SMART LIFE PLANNER", styles["eyebrow"]),
        Paragraph("Monthly Financial Report", styles["title"]),
        Paragraph(
            _text(
                " · ".join(filter(None, [snapshot["month"], snapshot.get("budget_type"), currency]))
            ),
            styles["muted"],
        ),
        Paragraph(
            _text(f"Report {snapshot['report_id']} · generated {snapshot['generated_at']}"),
            styles["muted"],
        ),
        Paragraph(_text(f"Recorded history starts {snapshot['history_start']}"), styles["muted"]),
    ]
    pairs = [
        (label, format_money(snapshot[key], currency))
        for key, label in (
            ("opening_minor", "Opening / carry-forward"),
            ("income_minor", "Income received"),
            ("spending_minor", "Gross actual expenses"),
            ("refunds_minor", "Refunds received"),
            ("net_spending_minor", "Net actual spending"),
            ("available_minor", "Recorded closing balance"),
            ("planned_minor", "Category plans"),
            ("unplanned_minor", "Unallocated (not in any plan)"),
            ("savings_minor", "Savings this month"),
        )
        if key in snapshot  # Reports saved before savings existed keep their original layout.
    ]
    if "savings_basis_points" in snapshot:
        pairs.append(("Savings percentage", format_percent(snapshot["savings_basis_points"])))
        overspent = snapshot["overspent_categories"]
        pairs.append(("Overspent categories", ", ".join(overspent) if overspent else "None"))
        if snapshot["overspent_minor"]:
            pairs.append(
                ("Overall overspending", format_money(snapshot["overspent_minor"], currency))
            )
    story += [
        _grid(pairs, styles),
        Paragraph(
            (
                "Plans do not deduct cash. Planned savings are not transfers; closing funds are "
                "unspent recorded money."
            ),
            styles["body"],
        ),
        Paragraph("Category plans and actuals", styles["h2"]),
    ]
    rows = [["Category", "Planned", "Net actual", "Plan remaining"]]
    rows += [
        [
            row["name"],
            *[
                format_money(row[key], currency)
                for key in ("planned_minor", "net_minor", "remaining_minor")
            ],
        ]
        for row in snapshot["categories"]
    ]
    if snapshot["prior_category_refunds"]:
        rows += [["Earlier-month refunds", "Planned", "Net actual", "Plan remaining"]]
        rows += [
            [
                f"{row['name']} · {row['source_month']}",
                format_money(0, currency),
                format_money(row["net_minor"], currency),
                "Not this month's plan",
            ]
            for row in snapshot["prior_category_refunds"]
        ]
    cells = [
        [
            Paragraph(_text(value), styles["cell"] if column == 0 else styles["money"])
            for column, value in enumerate(row)
        ]
        for row in rows
    ]
    table = Table(cells, colWidths=[60 * mm, 38 * mm, 38 * mm, 38 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SOFT),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(table)
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=f"Recorded Money Report · {snapshot['month']}",
        author="Smart Life Planner",
        pageCompression=0,
    )
    from functools import partial

    document.build(
        story,
        canvasmaker=partial(
            NumberedCanvas, footer="Smart Life Planner · Recorded money, plans are not transfers"
        ),
    )
    return buffer.getvalue()
