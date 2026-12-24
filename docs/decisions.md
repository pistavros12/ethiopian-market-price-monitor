# Group 44 design decisions

## Series used by every report
- Commodity: Teff (white), commodity_id 767
- Unit: 100 KG
- Price type: Retail
- Currency: ETB
- Markets: Kobo (market_id 475) and Robe (market_id 483), always selected by ID, never by name
- Price flag: priceflag = 'actual' only
- Range: 2025-01-01 to 2025-12-31
- Test rows have is_test = true and are excluded from every report

## Large-change threshold (Report 3)
- A change is "large" when the absolute price change compared with the immediately
  preceding calendar month is 8.5 percent or more.
- The value is the rounded 90th percentile (8.44 percent) of the 132 monthly changes
  in white Teff prices across 14 markets in 2025 (Rebira's analysis).
- Months are never compared across a missing month.

## Several observations in one market and month
- The monthly price is the average of the qualifying observations in that month
  (this is how the view v_monthly_price works).
- Source observation IDs are kept so every result can be traced back.

## Markets missing from the market file
- A price row whose market_id is not in the market file is rejected with the
  reason "unknown market_id" and recorded in import_reject.

## Blank or unusable prices
- A blank price is rejected with the reason "missing price".
- A price that is not a number or is negative is rejected with the reason "invalid price".
- A price of zero is stored as recorded. It is never treated as a missing price.

## Blank optional fields
- Five price rows in the course snapshot have no admin1, admin2, latitude or longitude.
  These fields are stored as NULL and the rows are loaded.

## Missing months
- A month with no qualifying observation has a missing price. It is shown as
  missing (NULL), never as zero.

## Rolling average (group rule)
- For each market, the average of the current month and the two preceding calendar months.
- Reported only when all three monthly prices exist.
- January and February 2025 never get an average, because the preceding months
  are outside the assigned range.

## Deadlines
- Schema pushed: done
- Module drafts merged: done
- Integration (clean run from an empty database): ______
- Final acceptance test: ______
- Report and README ready: ______
- Presentation rehearsal: ______
