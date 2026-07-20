# Example queries

These run against the `McpDemo` database from `tests/seed.sql` (`docker compose up -d`).
Each one is a single read-only `SELECT` / `WITH` statement that passes the server's AST
guard, so any of them can be pasted into `read_query` or `validate_query`.

## 1. Running total and 3-order moving average per customer

Window frame with `ROWS UNBOUNDED PRECEDING` and a sliding window.

```sql
SELECT
    o.customer_id,
    c.name AS customer_name,
    o.id AS order_id,
    CAST(o.ordered_at AS date) AS ordered_on,
    o.total,
    SUM(o.total) OVER (
        PARTITION BY o.customer_id
        ORDER BY o.ordered_at
        ROWS UNBOUNDED PRECEDING
    ) AS running_total,
    AVG(o.total) OVER (
        PARTITION BY o.customer_id
        ORDER BY o.ordered_at
        ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
    ) AS moving_avg_3_orders
FROM dbo.orders AS o
JOIN dbo.customers AS c ON c.id = o.customer_id
WHERE o.status = 'paid'
ORDER BY o.customer_id, o.ordered_at;
```

## 2. Top 2 products per category by paid revenue

Chained CTEs, `ROW_NUMBER()` per partition and percentage of category revenue.

```sql
WITH product_revenue AS (
    SELECT
        p.category,
        p.name AS product_name,
        SUM(oi.quantity * oi.unit_price) AS revenue
    FROM dbo.order_items AS oi
    JOIN dbo.orders AS o ON o.id = oi.order_id
    JOIN dbo.products AS p ON p.id = oi.product_id
    WHERE o.status = 'paid'
    GROUP BY p.category, p.name
),
ranked AS (
    SELECT
        category,
        product_name,
        revenue,
        ROW_NUMBER() OVER (PARTITION BY category ORDER BY revenue DESC) AS rn,
        SUM(revenue) OVER (PARTITION BY category) AS category_revenue
    FROM product_revenue
)
SELECT
    category,
    product_name,
    revenue,
    CAST(ROUND(100.0 * revenue / category_revenue, 1) AS DECIMAL(5, 1)) AS pct_of_category
FROM ranked
WHERE rn <= 2
ORDER BY category, rn;
```

## 3. Org chart with a recursive CTE

Recurses over the self-referencing `employees.manager_id` key and builds a path string.

```sql
WITH org AS (
    SELECT
        id,
        name,
        title,
        manager_id,
        0 AS depth,
        CAST(name AS NVARCHAR(400)) AS chain
    FROM dbo.employees
    WHERE manager_id IS NULL

    UNION ALL

    SELECT
        e.id,
        e.name,
        e.title,
        e.manager_id,
        org.depth + 1,
        CAST(org.chain + N' > ' + e.name AS NVARCHAR(400))
    FROM dbo.employees AS e
    JOIN org ON e.manager_id = org.id
)
SELECT depth, name, title, chain
FROM org
ORDER BY chain;
```

## 4. Monthly revenue pivoted by order status

`PIVOT` with `FORMAT` for the month label and `ISNULL` for missing buckets.

```sql
SELECT
    FORMAT(ordered_at, 'yyyy-MM') AS month,
    ISNULL([paid], 0) AS paid_revenue,
    ISNULL([pending], 0) AS pending_revenue,
    ISNULL([cancelled], 0) AS cancelled_revenue
FROM (
    SELECT ordered_at, status, total
    FROM dbo.orders
) AS src
PIVOT (
    SUM(total) FOR status IN ([paid], [pending], [cancelled])
) AS pvt
ORDER BY month;
```

## 5. Month-over-month revenue growth

`LAG` for the previous month, `NULLIF` to avoid dividing by zero.

```sql
WITH monthly AS (
    SELECT
        DATEFROMPARTS(YEAR(ordered_at), MONTH(ordered_at), 1) AS month,
        SUM(total) AS revenue
    FROM dbo.orders
    WHERE status = 'paid'
    GROUP BY DATEFROMPARTS(YEAR(ordered_at), MONTH(ordered_at), 1)
)
SELECT
    FORMAT(month, 'yyyy-MM') AS month,
    revenue,
    LAG(revenue) OVER (ORDER BY month) AS previous_month,
    CAST(
        ROUND(
            100.0 * (revenue - LAG(revenue) OVER (ORDER BY month))
            / NULLIF(LAG(revenue) OVER (ORDER BY month), 0),
            1
        ) AS DECIMAL(6, 1)
    ) AS mom_growth_pct
FROM monthly
ORDER BY month;
```

## 6. Customer value quartiles and share of revenue

`LEFT JOIN` with the filter in the `ON` clause, `NTILE(4)` and a windowed grand total.

```sql
WITH customer_totals AS (
    SELECT
        c.id,
        c.name,
        c.country,
        SUM(o.total) AS lifetime_value,
        COUNT(o.id) AS order_count
    FROM dbo.customers AS c
    LEFT JOIN dbo.orders AS o
      ON o.customer_id = c.id AND o.status = 'paid'
    GROUP BY c.id, c.name, c.country
),
scored AS (
    SELECT
        name,
        country,
        ISNULL(lifetime_value, 0) AS lifetime_value,
        order_count,
        NTILE(4) OVER (ORDER BY ISNULL(lifetime_value, 0) DESC) AS value_quartile,
        SUM(ISNULL(lifetime_value, 0)) OVER () AS total_revenue
    FROM customer_totals
)
SELECT
    name,
    country,
    lifetime_value,
    order_count,
    value_quartile,
    CAST(
        ROUND(100.0 * lifetime_value / NULLIF(total_revenue, 0), 1) AS DECIMAL(5, 1)
    ) AS share_pct
FROM scored
ORDER BY lifetime_value DESC;
```
