# 4. Dataset Preparation and Database Design

**Word budget:** 400

## Brief asks

> Explain how the dataset was cleaned and prepared, including missing values, duplicates, date conversion, item standardisation, basket identifier creation, assumptions, and limitations. Describe the database schema, tables, fields, keys, relationships, and important SQL queries. Explain how records were inserted, retrieved, updated, and deleted.

## Points to cover

- [ ] Missing values: none found (show the check)
- [ ] Duplicates: 759 exact rows, kept as quantity, and why
- [ ] Date conversion: format DD-MM-YYYY, stored as ISO text
- [ ] Item standardisation: 167 before and after strip/lower
- [ ] Basket identifier: integer basket_id with UNIQUE(member_id, basket_date)
- [ ] Assumptions and limitations (no price, no time of day, so one basket per member per day)
- [ ] Schema, keys, relationships, indexes (full DDL goes in the appendix)
- [ ] Important SQL queries with output; parameterised queries against SQL injection
- [ ] Insert, retrieve, update, delete: how each is done

## Notes

<!-- Bullet points added as each feature is finished: decision, why, alternative rejected. -->

## Evidence

<!-- Screenshot paths, test output, SQL with results, chart paths. -->
