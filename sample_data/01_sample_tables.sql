-- Sample data for trying the catalog: a made-up events company with two final datasets and
-- one staging dataset. Some objects are left without descriptions or owners on purpose, so the
-- gap report has something to show. All rows are invented.

CREATE SCHEMA IF NOT EXISTS `${project}.sales_final`
OPTIONS (location = '${region}', description = 'Reporting-ready sales tables.', labels = [('layer', 'final')]);
CREATE SCHEMA IF NOT EXISTS `${project}.ops_final`
OPTIONS (location = '${region}', description = 'Reporting-ready operations tables.', labels = [('layer', 'final')]);
CREATE SCHEMA IF NOT EXISTS `${project}.sales_staging`
OPTIONS (location = '${region}', description = 'Raw loads before cleaning. Not for reporting.', labels = [('layer', 'staging')]);

CREATE OR REPLACE TABLE `${project}.sales_final.bookings` (
  booking_id STRING NOT NULL OPTIONS (description = 'Unique booking reference.'),
  customer_id STRING NOT NULL OPTIONS (description = 'Customer who made the booking. Joins to customers.customer_id.'),
  package STRING OPTIONS (description = 'Package sold, for example full planning or day-of coordination.'),
  venue_city STRING OPTIONS (description = 'City of the event venue.'),
  event_date DATE OPTIONS (description = 'Date of the event. Use for questions about upcoming or past events.'),
  booked_at TIMESTAMP OPTIONS (description = 'When the booking was confirmed. Use for sales questions.'),
  contract_value NUMERIC OPTIONS (description = 'Signed contract value in AED, before discounts.'),
  status STRING OPTIONS (description = 'confirmed, cancelled or completed.')
)
OPTIONS (
  description = 'One row per confirmed booking. Source of truth for sales and event counts.',
  labels = [('owner', 'sales-analytics'), ('layer', 'final')]
);

CREATE OR REPLACE TABLE `${project}.sales_final.customers` (
  customer_id STRING NOT NULL OPTIONS (description = 'Unique customer id.'),
  full_name STRING OPTIONS (description = 'Customer name as on the contract.'),
  email STRING OPTIONS (description = 'Contact email. Restricted by the contact_details policy tag.'),
  phone STRING OPTIONS (description = 'Contact phone. Restricted by the contact_details policy tag.'),
  country STRING OPTIONS (description = 'Country of residence.'),
  first_booking_date DATE OPTIONS (description = 'Date of the first confirmed booking.')
)
OPTIONS (
  description = 'One row per customer with contact details and first booking date.',
  labels = [('owner', 'sales-analytics'), ('layer', 'final')]
);

CREATE OR REPLACE TABLE `${project}.ops_final.vendor_payments` (
  payment_id STRING NOT NULL OPTIONS (description = 'Unique payment id.'),
  booking_id STRING OPTIONS (description = 'Booking the payment is for.'),
  vendor_name STRING OPTIONS (description = 'Vendor paid, for example a florist or caterer.'),
  amount NUMERIC,
  paid_on DATE OPTIONS (description = 'Date the payment left the account.')
)
OPTIONS (
  description = 'Payments to vendors per booking.',
  labels = [('layer', 'final')]
);

CREATE OR REPLACE VIEW `${project}.ops_final.v_monthly_margin` AS
SELECT
  DATE_TRUNC(b.event_date, MONTH) AS event_month,
  SUM(b.contract_value) AS revenue,
  SUM(p.amount) AS vendor_cost
FROM `${project}.sales_final.bookings` AS b
LEFT JOIN `${project}.ops_final.vendor_payments` AS p USING (booking_id)
WHERE b.status != 'cancelled'
GROUP BY event_month;

CREATE OR REPLACE TABLE `${project}.sales_staging.raw_leads` (
  payload STRING,
  loaded_at TIMESTAMP
);

INSERT INTO `${project}.sales_final.bookings` VALUES
  ('B-1001', 'C-01', 'Full planning', 'Dubai', '2027-02-14', '2026-09-03 10:15:00', 185000, 'confirmed'),
  ('B-1002', 'C-02', 'Day-of coordination', 'Abu Dhabi', '2027-01-09', '2026-10-21 16:40:00', 42000, 'confirmed'),
  ('B-1003', 'C-03', 'Full planning', 'Dubai', '2026-11-28', '2026-05-12 09:05:00', 210000, 'completed'),
  ('B-1004', 'C-04', 'Venue styling', 'Sharjah', '2027-03-20', '2026-11-30 12:00:00', 68000, 'cancelled');

INSERT INTO `${project}.sales_final.customers` VALUES
  ('C-01', 'Sample Customer One', 'one@example.com', '+971500000001', 'AE', '2026-09-03'),
  ('C-02', 'Sample Customer Two', 'two@example.com', '+971500000002', 'AE', '2026-10-21'),
  ('C-03', 'Sample Customer Three', 'three@example.com', '+971500000003', 'GB', '2026-05-12'),
  ('C-04', 'Sample Customer Four', 'four@example.com', '+971500000004', 'IN', '2026-11-30');

INSERT INTO `${project}.ops_final.vendor_payments` VALUES
  ('P-1', 'B-1001', 'Sample Florist', 22000, '2026-12-01'),
  ('P-2', 'B-1003', 'Sample Caterer', 64000, '2026-11-20'),
  ('P-3', 'B-1003', 'Sample Florist', 18000, '2026-11-22');
