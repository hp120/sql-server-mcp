-- Seeds the McpDemo database used by the integration tests and the README demo.
IF DB_ID(N'McpDemo') IS NULL
BEGIN
    CREATE DATABASE McpDemo;
END;
GO

USE McpDemo;
GO

-- Drop in dependency order so the script can be re-run safely.
DROP TABLE IF EXISTS dbo.order_items;
DROP TABLE IF EXISTS dbo.orders;
DROP TABLE IF EXISTS dbo.products;
DROP TABLE IF EXISTS dbo.customers;
DROP TABLE IF EXISTS dbo.employees;
DROP TABLE IF EXISTS dbo.departments;
GO

CREATE TABLE dbo.departments (
    id INT NOT NULL PRIMARY KEY,
    name NVARCHAR(80) NOT NULL,
    location NVARCHAR(80) NOT NULL
);

CREATE TABLE dbo.employees (
    id INT NOT NULL PRIMARY KEY,
    name NVARCHAR(120) NOT NULL,
    title NVARCHAR(80) NOT NULL,
    manager_id INT NULL REFERENCES dbo.employees (id),
    department_id INT NOT NULL REFERENCES dbo.departments (id),
    salary DECIMAL(10, 2) NOT NULL,
    hire_date DATE NOT NULL
);

CREATE TABLE dbo.customers (
    id INT NOT NULL PRIMARY KEY,
    name NVARCHAR(120) NOT NULL,
    email NVARCHAR(200) NOT NULL,
    country NVARCHAR(60) NOT NULL,
    created_at DATETIME2 NOT NULL
);

CREATE TABLE dbo.products (
    id INT NOT NULL PRIMARY KEY,
    name NVARCHAR(120) NOT NULL,
    category NVARCHAR(60) NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL
);

CREATE TABLE dbo.orders (
    id INT NOT NULL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES dbo.customers (id),
    ordered_at DATETIME2 NOT NULL,
    status NVARCHAR(20) NOT NULL,
    total DECIMAL(12, 2) NOT NULL
);
CREATE INDEX IX_orders_customer_id ON dbo.orders (customer_id);
CREATE INDEX IX_orders_ordered_at ON dbo.orders (ordered_at);

CREATE TABLE dbo.order_items (
    order_id INT NOT NULL REFERENCES dbo.orders (id),
    product_id INT NOT NULL REFERENCES dbo.products (id),
    quantity INT NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    CONSTRAINT PK_order_items PRIMARY KEY (order_id, product_id)
);
GO

EXEC sys.sp_addextendedproperty
    @name = N'MS_Description', @value = N'Customer orders with status and total amount',
    @level0type = N'SCHEMA', @level0name = N'dbo',
    @level1type = N'TABLE', @level1name = N'orders';

EXEC sys.sp_addextendedproperty
    @name = N'MS_Description', @value = N'Line items for each order',
    @level0type = N'SCHEMA', @level0name = N'dbo',
    @level1type = N'TABLE', @level1name = N'order_items';
GO

INSERT INTO dbo.departments (id, name, location) VALUES
    (1, N'Executive', N'Ahmedabad'),
    (2, N'Sales', N'Mumbai'),
    (3, N'Engineering', N'Bengaluru'),
    (4, N'Support', N'Pune');

INSERT INTO dbo.employees (id, name, title, manager_id, department_id, salary, hire_date) VALUES
    (1, N'Meera Shah', N'CEO', NULL, 1, 320000.00, '2018-01-15'),
    (2, N'Arjun Mehta', N'VP Sales', 1, 2, 210000.00, '2019-03-01'),
    (3, N'Priya Nair', N'VP Engineering', 1, 3, 225000.00, '2019-05-20'),
    (4, N'Rohan Desai', N'Head of Support', 1, 4, 160000.00, '2020-02-10'),
    (5, N'Kavya Iyer', N'Sales Manager', 2, 2, 120000.00, '2021-04-12'),
    (6, N'Vikram Singh', N'Account Executive', 5, 2, 78000.00, '2022-07-01'),
    (7, N'Ananya Rao', N'Account Executive', 5, 2, 74000.00, '2023-01-09'),
    (8, N'Siddharth Joshi', N'Engineering Manager', 3, 3, 145000.00, '2021-08-16'),
    (9, N'Neha Kulkarni', N'Senior Software Engineer', 8, 3, 110000.00, '2022-11-21'),
    (10, N'Karan Patel', N'Software Engineer', 8, 3, 82000.00, '2024-02-05'),
    (11, N'Divya Menon', N'Support Lead', 4, 4, 86000.00, '2022-03-14'),
    (12, N'Aditya Verma', N'Support Engineer', 11, 4, 54000.00, '2024-06-03');

INSERT INTO dbo.customers (id, name, email, country, created_at) VALUES
    (1, N'Acme Retail', N'ops@acme.example', N'India', '2022-01-10T09:00:00'),
    (2, N'Globex Trading', N'buying@globex.example', N'India', '2022-02-14T10:30:00'),
    (3, N'Initech Software', N'orders@initech.example', N'United States', '2022-05-03T14:15:00'),
    (4, N'Umbrella Health', N'procurement@umbrella.example', N'United Kingdom', '2022-08-19T08:45:00'),
    (5, N'Soylent Foods', N'purchasing@soylent.example', N'United States', '2023-01-25T12:00:00'),
    (6, N'Stark Industries', N'accounts@stark.example', N'United States', '2023-03-30T16:20:00'),
    (7, N'Wayne Enterprises', N'vendor@wayne.example', N'United Kingdom', '2023-07-07T11:10:00'),
    (8, N'Chai Point Cafe', N'hello@chaipoint.example', N'India', '2024-01-12T09:30:00'),
    (9, N'Nordic Design Co', N'orders@nordic.example', N'Sweden', '2024-04-18T15:00:00'),
    (10, N'Kaveri Textiles', N'sales@kaveri.example', N'India', '2024-09-02T10:00:00');

INSERT INTO dbo.products (id, name, category, unit_price) VALUES
    (1, N'Analytics Starter', N'Software', 4999.00),
    (2, N'Analytics Pro', N'Software', 12999.00),
    (3, N'Data Connector Pack', N'Software', 2499.00),
    (4, N'Onboarding Workshop', N'Services', 7999.00),
    (5, N'Priority Support Plan', N'Services', 5999.00),
    (6, N'Extra Training Day', N'Services', 3499.00),
    (7, N'Starter Hardware Kit', N'Hardware', 8999.00),
    (8, N'Sensor Pack (10x)', N'Hardware', 2999.00),
    (9, N'Edge Gateway', N'Hardware', 14999.00),
    (10, N'Premium Dashboard Add-on', N'Software', 3999.00);
GO

-- 60 deterministic orders (3 line items each) spread across customers and products.
DECLARE @i INT = 1;
DECLARE @customer_id INT;
DECLARE @ordered_at DATETIME2;
DECLARE @status NVARCHAR(20);

WHILE @i <= 60
BEGIN
    SET @customer_id = ((@i - 1) % 10) + 1;
    SET @ordered_at = DATEADD(DAY, @i * 11, CAST('2024-01-05T10:00:00' AS DATETIME2));
    SET @status = CASE
        WHEN @i % 10 = 0 THEN N'cancelled'
        WHEN @i % 3 = 0 THEN N'pending'
        ELSE N'paid'
    END;

    INSERT INTO dbo.orders (id, customer_id, ordered_at, status, total)
    VALUES (@i, @customer_id, @ordered_at, @status, 0);

    INSERT INTO dbo.order_items (order_id, product_id, quantity, unit_price)
    SELECT @i, p.id, ((@i + p.id) % 3) + 1, p.unit_price
    FROM dbo.products AS p
    WHERE p.id IN (((@i - 1) % 10) + 1, ((@i + 2) % 10) + 1, ((@i + 4) % 10) + 1);

    UPDATE dbo.orders
    SET total = (
        SELECT SUM(oi.quantity * oi.unit_price)
        FROM dbo.order_items AS oi
        WHERE oi.order_id = @i
    )
    WHERE id = @i;

    SET @i = @i + 1;
END;
GO
