-- The unit tests use their own database, so they can never touch the app's data.
-- Each test creates its tables inside a transaction and rolls it back.
CREATE DATABASE supermarket_test;
