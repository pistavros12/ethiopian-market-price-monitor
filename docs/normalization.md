# Keys and normalization (Ribka)

## 1. The relation analysed
The original WFP price file, joined with the market and commodity information it
repeats on every row:

R(date, market_id, market, admin1, admin2, latitude, longitude,
  commodity_id, commodity, category, unit, priceflag, pricetype,
  currency, price, usdprice)

## 2. Functional dependencies
F1: market_id -> market, admin1, admin2, latitude, longitude
F2: commodity_id -> commodity, category
F3: date, market_id, commodity_id, unit, priceflag, pricetype, currency -> price, usdprice

Why they hold:
- F1: each market ID names exactly one market with one location.
- F2: each commodity ID has one name and one category.
- F3: one observation is identified by those seven attributes and records one price.

Check on the data: in the course snapshot (66,125 price rows) there are no
violations of F1, F2 or F3, and no duplicate values of the key in F3.

## 3. Attribute closure and candidate key
Let K = {date, market_id, commodity_id, unit, priceflag, pricetype, currency}.

Start:     K+ = K
Apply F1:  market_id is in K, so add market, admin1, admin2, latitude, longitude
Apply F2:  commodity_id is in K, so add commodity, category
Apply F3:  the whole left side is in K, so add price, usdprice
Result:    K+ = all 16 attributes of R, so K is a superkey.

K is minimal. The attributes date, unit, priceflag, pricetype and currency never
appear on the right side of any dependency, so every key must contain them.
market_id and commodity_id also never appear on a right side. So all seven
attributes of K are needed in every key. Without any one of them, F3 cannot be
applied and price is not reached.
Therefore K is the only candidate key of R.

## 4. Normal form of R
- Prime attributes: date, market_id, commodity_id, unit, priceflag, pricetype, currency.
- Non-prime attributes: all the others.
- R is in 1NF: all values are atomic.
- R is not in 2NF. In F1 the left side market_id is only part of the key K,
  and it determines non-prime attributes (market, admin1, admin2, latitude,
  longitude). F2 breaks 2NF in the same way. These partial dependencies cause
  repeated data (a market name is repeated on every one of its price rows) and
  update anomalies.

## 5. Decomposition
R1 = Market(market_id, market, admin1, admin2, latitude, longitude)
R2 = Commodity(commodity_id, commodity, category)
R3 = Observation(date, market_id, commodity_id, unit, priceflag, pricetype,
                 currency, price, usdprice)

These are the tables market, commodity and price_observation in our schema.

## 6. Lossless join
Step 1: split R into R1 and R' (R without the non-key attributes of R1).
The common attribute is market_id. By F1 market_id determines all of R1, so it
is a key of R1. When the common attribute is a key of one part, the join is lossless.
Step 2: split R' into R2 and R3. The common attribute is commodity_id. By F2 it
is a key of R2, so this join is lossless too.
So joining R1, R2 and R3 gives back exactly R, with no missing and no extra rows.

## 7. Dependency preservation
F1 uses only attributes of R1. F2 uses only attributes of R2. F3 uses only
attributes of R3. Every dependency can be checked inside one table, so all
dependencies are preserved.

## 8. Normal form of the result
- Market: the only dependency is F1 and market_id is the key, so it is in BCNF.
- Commodity: the only dependency is F2 and commodity_id is the key, so it is in BCNF.
- Observation: the only dependency is F3 and its left side is the key K, so it is in BCNF.
- Every BCNF relation is also in 3NF.

## 9. Note on the surrogate key
Our table price_observation also has a surrogate key, observation_id. Then
observation_id -> all attributes, and K is a second candidate key, enforced
by the UNIQUE constraint uq_observation. Both determinants are candidate keys,
so the table is still in BCNF.

## 10. Note on optional values
In the course snapshot, five price rows have no admin1, admin2, latitude or
longitude. These columns are nullable in market, so the dependency F1 still holds
and the rows are loaded without inventing values.
