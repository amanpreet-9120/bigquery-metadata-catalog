"""The sample warehouse, defined once.

Both `01_sample_tables.sql` and `catalog_export.json` are generated from this by
`scripts/gen_sample.py`, and a test fails if the committed files no longer match.
They used to be written by hand and had already drifted: the export was missing
`status`, `venue_city` and `package`, three columns the SQL had created, which
meant the evaluation was scoring against a warehouse that did not exist.

This is an invented events company in Dubai. The tables are chosen to create the
problems a catalog exists to solve, not to make a number look good:

  * `bookings_old` is superseded and says so in its description. A word matcher
    sees "bookings" and lunges at it; a reader sees "not maintained" and does
    not. That contrast is the whole argument of the evaluation.
  * `venues` and `v_campaign_performance` are plausible answers to questions
    they cannot actually answer.
  * Several tables have no owner, no description or undocumented columns, so
    the gaps view has something real to report.
  * `sales_staging` is deliberately scruffy and is excluded by config, so it
    never reaches an agent at all.
"""
from __future__ import annotations

# Columns: (name, type, description or None, tagged?)
# A tagged column goes behind the contact_details policy tag.
T = True

TABLES: list[dict] = [
    # ---------------------------------------------------------------- sales
    {
        "dataset": "sales_final",
        "name": "bookings",
        "description": "One row per confirmed booking. Source of truth for sales and event counts.",
        "labels": {"layer": "final"},
        "columns": [
            ("booking_id", "STRING", "Unique booking reference."),
            ("customer_id", "STRING", "Customer who made the booking. Joins to customers.customer_id."),
            ("package", "STRING", "Package sold, for example full planning or day-of coordination."),
            ("venue_city", "STRING", "City of the event venue."),
            ("event_date", "DATE", "Date of the event. Use for questions about upcoming or past events."),
            ("booked_at", "TIMESTAMP", "When the booking was confirmed. Use for sales questions."),
            ("contract_value", "NUMERIC", "Signed contract value in AED, before discounts."),
            ("status", "STRING", "confirmed, cancelled or completed."),
        ],
        "aspect": {
            "owner": "group:data-team@example.com",
            "domain": "bookings",
            "grain": "one booking per event",
            "refresh_cadence": "daily",
            "certified": True,
            "llm_notes": "Filter on event_date for event questions and booked_at for sales questions.",
            "preferred_date_column": "event_date",
            "join_hints": "Joins to customers on customer_id, to vendor_payments on booking_id, to packages on package.",
        },
        "golden_queries": [
            {
                "question": "What did we sign last quarter?",
                "sql": "SELECT SUM(contract_value) AS signed\nFROM sales_final.bookings\nWHERE booked_at >= TIMESTAMP_TRUNC(TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 QUARTER), QUARTER)",
            },
            {
                "question": "How many events do we have booked per month?",
                "sql": "SELECT DATE_TRUNC(event_date, MONTH) AS month, COUNT(*) AS events\nFROM sales_final.bookings\nGROUP BY month\nORDER BY month",
            },
        ],
        "rows": [
            ("'BK-1001'", "'C-001'", "'full planning'", "'Dubai'", "'2026-11-14'", "TIMESTAMP '2026-03-02 09:10:00'", "182000", "'completed'"),
            ("'BK-1002'", "'C-002'", "'day-of coordination'", "'Abu Dhabi'", "'2026-11-21'", "TIMESTAMP '2026-04-11 14:05:00'", "64000", "'completed'"),
            ("'BK-1003'", "'C-003'", "'full planning'", "'Dubai'", "'2027-02-07'", "TIMESTAMP '2026-11-03 11:00:00'", "240000", "'confirmed'"),
            ("'BK-1004'", "'C-001'", "'styling only'", "'Sharjah'", "'2027-01-19'", "TIMESTAMP '2026-11-18 16:40:00'", "38000", "'cancelled'"),
            ("'BK-1005'", "'C-004'", "'full planning'", "'Dubai'", "'2027-03-28'", "TIMESTAMP '2026-12-01 10:15:00'", "305000", "'confirmed'"),
        ],
    },
    {
        "dataset": "sales_final",
        "name": "customers",
        "description": "One row per customer with contact details and first booking date.",
        "labels": {"owner": "sales-analytics", "layer": "final"},
        "aspect": {
            "owner": "group:crm-team@example.com",
            "domain": "customers",
            "grain": "one row per customer",
            "refresh_cadence": "daily",
            "certified": True,
            "preferred_date_column": "first_booking_date",
            "join_hints": "Joins to bookings on customer_id.",
            "not_for": "Counting bookings. One row per customer, not per booking.",
        },
        "columns": [
            ("customer_id", "STRING", "Unique customer id."),
            ("full_name", "STRING", "Customer name as on the contract."),
            ("email", "STRING", "Contact email. Restricted by the contact_details policy tag.", T),
            ("phone", "STRING", "Contact phone. Restricted by the contact_details policy tag.", T),
            ("country", "STRING", "Country of residence."),
            ("first_booking_date", "DATE", "Date of the first confirmed booking."),
        ],
        "golden_queries": [
            {
                "question": "How many customers are in each country?",
                "sql": "SELECT country, COUNT(*) AS customers\nFROM sales_final.customers\nGROUP BY country\nORDER BY customers DESC",
            },
            {
                "question": "Give me the contact details for customers in a country.",
                "sql": "SELECT customer_id, email, phone\nFROM sales_final.customers\nWHERE country = @country",
            },
        ],
        "rows": [
            ("'C-001'", "'Noor Haddad'", "'noor@example.com'", "'+971500000001'", "'United Arab Emirates'", "'2026-03-02'"),
            ("'C-002'", "'Omar Rashid'", "'omar@example.com'", "'+971500000002'", "'United Arab Emirates'", "'2026-04-11'"),
            ("'C-003'", "'Priya Nair'", "'priya@example.com'", "'+919800000003'", "'India'", "'2026-11-03'"),
            ("'C-004'", "'James Hill'", "'james@example.com'", "'+447700000004'", "'United Kingdom'", "'2026-12-01'"),
        ],
    },
    {
        "dataset": "sales_final",
        "name": "quotes",
        "description": "One row per quote issued to a prospect, before any booking exists.",
        "labels": {"layer": "final"},
        "columns": [
            ("quote_id", "STRING", "Unique quote reference."),
            ("customer_id", "STRING", "Prospect the quote went to. Joins to customers.customer_id."),
            ("package", "STRING", "Package quoted."),
            ("quoted_value", "NUMERIC", "Value quoted in AED. Not revenue: most quotes never convert."),
            ("issued_at", "TIMESTAMP", "When the quote was sent."),
            ("outcome", "STRING", "won, lost or open."),
        ],
        "aspect": {
            "owner": "group:data-team@example.com",
            "domain": "bookings",
            "grain": "one quote",
            "refresh_cadence": "daily",
            "certified": True,
            "llm_notes": "A quote is not a sale. Use bookings for anything about revenue or events.",
        },
        "rows": [
            ("'Q-5001'", "'C-003'", "'full planning'", "260000", "TIMESTAMP '2026-10-20 10:00:00'", "'won'"),
            ("'Q-5002'", "'C-005'", "'styling only'", "41000", "TIMESTAMP '2026-11-08 12:30:00'", "'lost'"),
            ("'Q-5003'", "'C-004'", "'full planning'", "305000", "TIMESTAMP '2026-11-22 09:45:00'", "'won'"),
        ],
    },
    {
        "dataset": "sales_final",
        "name": "packages",
        "description": "Reference list of the packages we sell. One row per package.",
        "labels": {"layer": "final"},
        "columns": [
            ("package_code", "STRING", "Short code used in bookings.package."),
            ("package_name", "STRING", "Name shown to the customer."),
            ("tier", "STRING", "premium or standard."),
            ("base_price", "NUMERIC", "List price in AED before any discount."),
        ],
        "aspect": {
            "owner": "group:sales@example.com",
            "domain": "sales",
            "grain": "one row per package we sell",
            "refresh_cadence": "ad_hoc",
            "certified": True,
            "join_hints": "Joins to bookings on package = package_code.",
            "not_for": "What was actually sold. These are list prices, not booked values.",
        },
        "rows": [
            ("'FULL'", "'Full planning'", "'premium'", "150000"),
            ("'DAYOF'", "'Day-of coordination'", "'standard'", "45000"),
            ("'STYLE'", "'Styling only'", "'standard'", "30000"),
        ],
    },
    {
        "dataset": "sales_final",
        "name": "bookings_old",
        "description": (
            "Superseded by sales_final.bookings. Frozen after the 2025 migration and not "
            "maintained. Do not use for any current question."
        ),
        "labels": {"layer": "final"},
        "columns": [
            ("booking_ref", "STRING", "Old booking reference. Does not match booking_id in bookings."),
            ("cust_ref", "STRING", None),
            ("event_dt", "DATE", None),
            ("value_aed", "NUMERIC", None),
        ],
        "aspect": {
            "owner": "group:data-team@example.com",
            "domain": "bookings",
            "grain": "one booking per event, as recorded before the 2025 migration",
            "certified": False,
            "superseded_by": "sales_final.bookings",
            "not_for": "Any current question. Frozen in 2025 and no longer loaded.",
        },
        "rows": [
            ("'OLD-22'", "'CU-22'", "'2025-02-11'", "91000"),
            ("'OLD-23'", "'CU-23'", "'2025-06-30'", "120000"),
        ],
    },
    # ------------------------------------------------------------------ ops
    {
        "dataset": "ops_final",
        "name": "vendor_payments",
        "description": "Payments to vendors per booking.",
        "labels": {"layer": "final"},
        "aspect": {
            "owner": "group:finance@example.com",
            "domain": "operations",
            "grain": "one row per payment to one vendor for one booking",
            "refresh_cadence": "daily",
            "certified": True,
            "preferred_date_column": "paid_on",
            "join_hints": "Joins to bookings on booking_id, to vendors on vendor_name.",
            "not_for": "What was owed. This records money that left the account.",
        },
        "columns": [
            ("payment_id", "STRING", "Unique payment id."),
            ("booking_id", "STRING", "Booking the payment is for."),
            ("vendor_name", "STRING", "Vendor paid, for example a florist or caterer."),
            ("amount", "NUMERIC", "Amount paid to the vendor in AED."),
            ("paid_on", "DATE", "Date the payment left the account."),
        ],
        "golden_queries": [
            {
                "question": "What have we paid out to vendors in total?",
                "sql": "SELECT SUM(amount) AS paid\nFROM ops_final.vendor_payments",
            }
        ],
        "rows": [
            ("'P-9001'", "'BK-1001'", "'Desert Bloom Florists'", "28000", "'2026-11-01'"),
            ("'P-9002'", "'BK-1001'", "'Al Noor Catering'", "61000", "'2026-11-05'"),
            ("'P-9003'", "'BK-1003'", "'Desert Bloom Florists'", "34000", "'2026-12-02'"),
        ],
    },
    {
        "dataset": "ops_final",
        "name": "vendors",
        "description": "One row per vendor we work with. Reference data, not spend.",
        "labels": {"layer": "final"},
        "columns": [
            ("vendor_id", "STRING", "Unique vendor id."),
            ("vendor_name", "STRING", "Trading name, as it appears in vendor_payments.vendor_name."),
            ("category", "STRING", "florist, catering, venue, photography or music."),
            ("contact_email", "STRING", "Vendor contact. Restricted by the contact_details policy tag.", T),
            ("city", "STRING", "City the vendor operates from."),
        ],
        "aspect": {
            "owner": "group:ops-team@example.com",
            "domain": "suppliers",
            "grain": "one vendor",
            "refresh_cadence": "weekly",
            "certified": True,
            "llm_notes": "Reference data only. For anything about money paid, use vendor_payments.",
        },
        "rows": [
            ("'V-01'", "'Desert Bloom Florists'", "'florist'", "'hello@desertbloom.example'", "'Dubai'"),
            ("'V-02'", "'Al Noor Catering'", "'catering'", "'events@alnoor.example'", "'Dubai'"),
            ("'V-03'", "'Marina Lights'", "'music'", "'book@marinalights.example'", "'Abu Dhabi'"),
        ],
    },
    {
        "dataset": "ops_final",
        "name": "venues",
        "description": "One row per venue we have used. Reference data: has no event counts.",
        "labels": {"layer": "final"},
        "aspect": {
            "owner": "group:ops-team@example.com",
            "domain": "operations",
            "grain": "one row per venue",
            "refresh_cadence": "ad_hoc",
            "certified": True,
            "not_for": "How many events happened anywhere. This is a list of places, "
                       "with no bookings in it. Count events in sales_final.bookings.",
        },
        "columns": [
            ("venue_id", "STRING", "Unique venue id."),
            ("venue_name", "STRING", "Venue name."),
            ("city", "STRING", "City the venue is in."),
            ("capacity", "INT64", "Maximum seated guests."),
        ],
        "rows": [
            ("'VE-1'", "'Palm Ballroom'", "'Dubai'", "400"),
            ("'VE-2'", "'Corniche Pavilion'", "'Abu Dhabi'", "250"),
            ("'VE-3'", "'Al Majaz Hall'", "'Sharjah'", "180"),
        ],
    },
    {
        "dataset": "ops_final",
        "name": "staff_shifts",
        "description": "One row per staff member per event shift.",
        "labels": {"layer": "final"},
        "columns": [
            ("shift_id", "STRING", "Unique shift id."),
            ("booking_id", "STRING", "Event the shift was worked on."),
            ("staff_id", "STRING", "Staff member."),
            ("hours", "NUMERIC", "Hours worked on the shift."),
            ("hourly_rate", "NUMERIC", "Pay rate in AED. Restricted by the contact_details policy tag.", T),
        ],
        "aspect": {
            "owner": "group:ops-team@example.com",
            "domain": "operations",
            "grain": "one staff member per shift",
            "refresh_cadence": "daily",
            "certified": False,
            "llm_notes": None,
        },
        "rows": [
            ("'S-01'", "'BK-1001'", "'ST-7'", "9", "85"),
            ("'S-02'", "'BK-1001'", "'ST-9'", "7.5", "70"),
            ("'S-03'", "'BK-1002'", "'ST-7'", "6", "85"),
        ],
    },
    {
        "dataset": "ops_final",
        "name": "v_monthly_margin",
        "view": "SELECT DATE_TRUNC(b.event_date, MONTH) AS event_month, SUM(b.contract_value) AS revenue, SUM(IFNULL(p.amount, 0)) AS vendor_cost FROM `${project}.sales_final.bookings` b LEFT JOIN `${project}.ops_final.vendor_payments` p USING (booking_id) WHERE b.status != 'cancelled' GROUP BY event_month",
        "description": "Revenue less vendor cost by event month, cancellations excluded.",
        "columns": [
            ("event_month", "DATE", "Month of the event."),
            ("revenue", "NUMERIC", "Signed contract value of non-cancelled bookings that month."),
            ("vendor_cost", "NUMERIC", "Vendor payments against those bookings."),
        ],
        "aspect": {
            "owner": "group:finance@example.com",
            "domain": "finance",
            "grain": "one row per event month",
            "refresh_cadence": "daily",
            "certified": True,
            "preferred_date_column": "event_month",
            "not_for": "Anything per booking, per customer or per vendor. Already summed "
                       "by month. Cancelled bookings are excluded, so it cannot answer "
                       "questions about cancellations either.",
        },
        "golden_queries": [
            {
                "question": "How has our margin moved month by month?",
                "sql": "SELECT event_month, revenue - vendor_cost AS margin\nFROM ops_final.v_monthly_margin\nORDER BY event_month",
            }
        ],
    },
    {
        "dataset": "ops_final",
        "name": "v_vendor_spend_by_month",
        "view": "SELECT DATE_TRUNC(paid_on, MONTH) AS paid_month, vendor_name, SUM(amount) AS spend FROM `${project}.ops_final.vendor_payments` GROUP BY paid_month, vendor_name",
        "description": "Vendor spend summed by month. Already aggregated: one row per vendor per month.",
        "columns": [
            ("paid_month", "DATE", "Month the payments were made in."),
            ("vendor_name", "STRING", "Vendor paid."),
            ("spend", "NUMERIC", "Total paid to that vendor that month."),
        ],
        "aspect": {
            "owner": "group:ops-team@example.com",
            "domain": "operations",
            "grain": "one row per vendor per month",
            "refresh_cadence": "daily",
            "certified": True,
            "not_for": "Per-payment or per-booking questions. Already summed by month, so "
                       "individual payments are gone.",
        },
    },
    # ------------------------------------------------------------ marketing
    {
        "dataset": "marketing_final",
        "name": "campaigns",
        "description": "One row per marketing campaign.",
        "labels": {"layer": "final"},
        "columns": [
            ("campaign_id", "STRING", "Unique campaign id."),
            ("campaign_name", "STRING", "Campaign name as used by the marketing team."),
            ("channel", "STRING", "search, social, email or print."),
            ("started_on", "DATE", "First day the campaign ran."),
            ("budget", "NUMERIC", "Approved budget in AED. Not what was actually spent."),
        ],
        "aspect": {
            "owner": "group:marketing@example.com",
            "domain": "marketing",
            "grain": "one campaign",
            "refresh_cadence": "weekly",
            "certified": True,
            "llm_notes": "Budget is approved, not spent. Use ad_spend for what actually went out.",
        },
        "rows": [
            ("'CMP-1'", "'Winter weddings 2027'", "'search'", "'2026-10-01'", "120000"),
            ("'CMP-2'", "'Referral push'", "'email'", "'2026-11-15'", "20000"),
        ],
    },
    {
        "dataset": "marketing_final",
        "name": "ad_spend",
        "description": "One row per campaign per channel per day.",
        "labels": {"layer": "final"},
        "aspect": {
            "owner": "group:marketing@example.com",
            "domain": "marketing",
            "grain": "one row per campaign per channel per day",
            "refresh_cadence": "daily",
            "certified": True,
            "preferred_date_column": "spend_date",
            "join_hints": "Joins to campaigns on campaign_id.",
            "not_for": "Revenue or what we earned. This is money spent on advertising.",
        },
        "columns": [
            ("spend_date", "DATE", "Day the spend was recorded."),
            ("campaign_id", "STRING", "Campaign. Joins to campaigns.campaign_id."),
            ("channel", "STRING", "Channel the spend went to."),
            ("spend", "NUMERIC", "Amount spent in AED."),
            ("impressions", "INT64", "Impressions served."),
            ("clicks", "INT64", "Clicks recorded."),
        ],
        "rows": [
            ("'2026-11-01'", "'CMP-1'", "'search'", "3100", "82000", "1400"),
            ("'2026-11-02'", "'CMP-1'", "'search'", "2950", "79000", "1310"),
            ("'2026-11-16'", "'CMP-2'", "'email'", "400", "12000", "900"),
        ],
    },
    {
        "dataset": "marketing_final",
        "name": "web_sessions",
        "description": "One row per website session.",
        "labels": {"layer": "final"},
        "aspect": {
            "owner": "group:marketing@example.com",
            "domain": "marketing",
            "grain": "one row per website session",
            "refresh_cadence": "hourly",
            "certified": True,
            "preferred_date_column": "started_at",
            "join_hints": "Joins to campaigns on campaign_id, where the session had one.",
            "not_for": "Bookings or revenue. A session is a visit, not a sale.",
        },
        "columns": [
            ("session_id", "STRING", "Unique session id."),
            ("started_at", "TIMESTAMP", "When the session began."),
            ("source", "STRING", "Where the visitor came from."),
            ("campaign_id", "STRING", "Campaign that brought them, where known."),
            ("landing_page", "STRING", "First page of the session."),
        ],
        "rows": [
            ("'SE-1'", "TIMESTAMP '2026-11-01 08:22:00'", "'google'", "'CMP-1'", "'/weddings'"),
            ("'SE-2'", "TIMESTAMP '2026-11-01 19:04:00'", "'direct'", "NULL", "'/'"),
        ],
    },
    {
        "dataset": "marketing_final",
        "name": "v_campaign_performance",
        "view": "SELECT c.campaign_id, DATE_TRUNC(s.spend_date, MONTH) AS month, SUM(s.spend) AS spend, SUM(s.clicks) AS clicks FROM `${project}.marketing_final.campaigns` c JOIN `${project}.marketing_final.ad_spend` s USING (campaign_id) GROUP BY c.campaign_id, month",
        "description": "Campaign spend and clicks by month.",
        "columns": [
            ("campaign_id", "STRING", "Campaign."),
            ("month", "DATE", "Month the spend was recorded in."),
            ("spend", "NUMERIC", "Total spent that month."),
            ("clicks", "INT64", "Total clicks that month."),
        ],
        "aspect": {
            "owner": "group:marketing@example.com",
            "domain": "marketing",
            "grain": "one row per campaign per month",
            "refresh_cadence": "daily",
            "certified": True,
            "preferred_date_column": "month",
            "not_for": "Daily detail, or anything about revenue. Already summed by month, "
                       "and it carries spend, never income.",
        },
    },
    # -------------------------------------------------------------- staging
    {
        "dataset": "sales_staging",
        "name": "raw_leads",
        "description": None,
        "columns": [
            ("lead_id", "STRING", "Raw lead id from the website form."),
            ("payload", "STRING", None),
            ("loaded_at", "TIMESTAMP", None),
        ],
        "rows": [
            ("'L-1'", "'{\\\"name\\\":\\\"a\\\"}'", "TIMESTAMP '2026-12-20 03:00:00'"),
            ("'L-2'", "'{\\\"name\\\":\\\"b\\\"}'", "TIMESTAMP '2026-12-21 03:00:00'"),
        ],
    },
    {
        "dataset": "sales_staging",
        "name": "raw_web_events",
        "description": None,
        "columns": [
            ("event_id", "STRING", None),
            ("payload", "STRING", None),
            ("loaded_at", "TIMESTAMP", None),
        ],
        "rows": [("'E-1'", "'{}'", "TIMESTAMP '2026-12-21 03:05:00'")],
    },
]

# Dataset level grants, as BigQuery records them in a dataset's access list.
DATASET_ACCESS: dict[str, list[tuple[str, str]]] = {
    "sales_final": [("group:analysts@example.com", "READER"), ("group:sales@example.com", "READER")],
    "ops_final": [("group:analysts@example.com", "READER"), ("group:ops@example.com", "READER")],
    "marketing_final": [("group:analysts@example.com", "READER"), ("group:marketing@example.com", "READER")],
    "sales_staging": [("group:data-eng@example.com", "READER")],
}

# Table level IAM, which narrows the dataset grant for a few sensitive tables.
# vendor_payments and staff_shifts are readable only by their own teams, even
# though the rest of ops_final is open to analysts.
TABLE_ACCESS: dict[str, list[tuple[str, str]]] = {
    "ops_final.vendor_payments": [("group:finance@example.com", "roles/bigquery.dataViewer")],
    "ops_final.staff_shifts": [("group:ops@example.com", "roles/bigquery.dataViewer")],
}

POLICY_TAG = "projects/your-gcp-project/locations/eu/taxonomies/1/policyTags/2"
POLICY_TAG_READERS = [("group:crm-team@example.com", "fineGrainedReader")]

FINAL_DATASETS = ["sales_final", "ops_final", "marketing_final"]
