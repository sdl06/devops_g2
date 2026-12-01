# Data model

Each service owns its own database. The two databases are never joined; the Split Service
refers to bills and bill items only by their IDs and reads them from the Bill Service over HTTP.

## Bill Service (`billdb`)

Defined in [the Bill Service models](../services/bill_service/app/models.py) and
created by [migration `85e7db8acbe9`](../services/bill_service/migrations/versions/85e7db8acbe9_create_bill_tables.py).

```mermaid
erDiagram
    DINING_TABLES ||..o{ BILLS : "has"
    BILLS ||..o{ BILL_ITEMS : "contains"
    DISHES |o..o{ BILL_ITEMS : "ordered as"
    DISHES ||--o{ DISH_INGREDIENTS : "recipe"
    INGREDIENTS ||--o{ DISH_INGREDIENTS : "used in"

    DINING_TABLES {
        int id PK
        string name UK "max 50"
    }
    BILLS {
        int id PK
        int table_id FK
        string status "draft | open | closed"
        int version "starts at 1, +1 on every change"
        datetime created_at
        datetime updated_at
    }
    BILL_ITEMS {
        int id PK
        int bill_id FK "ON DELETE CASCADE"
        int dish_id FK "nullable, ON DELETE SET NULL"
        string name "copied from dish"
        int quantity "> 0"
        int price_cents "one unit, copied from dish, >= 0"
    }
    DISHES {
        int id PK
        string name UK "max 100"
        int price_cents ">= 0"
    }
    INGREDIENTS {
        int id PK
        string name UK "max 100"
        string unit "g, ml, pcs..."
        int stock
        int surplus_level
    }
    DISH_INGREDIENTS {
        int dish_id PK,FK "ON DELETE CASCADE"
        int ingredient_id PK,FK
        int amount "> 0, per serving"
    }
```

| Table | Purpose | Notes |
|---|---|---|
| `dining_tables` | Restaurant tables (QR code target) | Called `dining_tables` because `Table` is reserved in SQLAlchemy; the API still uses `/tables`. A table with bills cannot be deleted. |
| `bills` | One check per table visit | The migration constrains the allowed statuses. The application checks that a table has no other open bill before opening one. `version` lets the Split Service detect edits. |
| `bill_items` | Lines on a bill | `name` and `price_cents` are copied when the item is added, so later menu changes do not alter existing bills. `total_cents` (= `price_cents × quantity`) is calculated, not stored. |
| `dishes` | Menu | Deleting a dish keeps old bill items (their `dish_id` becomes empty). |
| `ingredients` | Stock | Cannot be deleted while a recipe uses it. |
| `dish_ingredients` | Recipes | Composite primary key, so an ingredient appears at most once per recipe. |

All money is stored as **integer cents** to avoid floating-point rounding errors.

## Split Service

Defined in [the Split Service models](../services/split_service/split_app/models.py)
and created by [migration `7cc97515584c`](../services/split_service/migrations/versions/7cc97515584c_initial_split_service_schema.py).

```mermaid
erDiagram
    SPLIT_SESSION ||..o{ PARTICIPANT : "has"
    PARTICIPANT ||..o{ ALLOCATION : "claims"
    PARTICIPANT ||--o| TIP : "sets"
    PARTICIPANT ||--o| SETTLEMENT : "confirms"

    SPLIT_SESSION {
        string id PK "UUID string, max 36"
        string bill_id UK "Bill Service ID, max 100"
        string bill_version "max 100"
        bigint split_version ">= 0"
        datetime created_at
        datetime updated_at
    }
    PARTICIPANT {
        string id PK "UUID string, max 36"
        string session_id FK
        string display_name "max 100"
        string resume_token UK "UUID string, max 36"
        datetime joined_at
    }
    ALLOCATION {
        string id PK "UUID string, max 36"
        string participant_id FK "unique together with item_id"
        string item_id "Bill Service item ID, max 100"
        decimal quantity "precision 15, scale 6, > 0"
        boolean needs_review
        datetime created_at
        datetime updated_at
    }
    TIP {
        string participant_id PK,FK
        string kind "fixed or percent, max 7"
        int value "cents or basis points"
        datetime updated_at
    }
    SETTLEMENT {
        string participant_id PK,FK
        bigint amount_cents ">= 0"
        string bill_version "max 100"
        bigint split_version ">= 0"
        datetime settled_at
        boolean needs_review
    }
```

| Table | Purpose | Constraints and relationships |
|---|---|---|
| `split_session` | Shared workspace for guests splitting a bill | Unique `bill_id` permits one session per bill. `bill_version` tracks the Bill Service version, and `split_version` tracks changes to the split. |
| `participant` | One guest in a split session | Every participant belongs to exactly one session. A unique resume token allows the browser to resume that participant. |
| `allocation` | A participant's claim on a bill item | Each claim has a positive quantity. The unique pair `(participant_id, item_id)` permits one accumulated claim per participant per item. Multiple participants can claim shares of the same item. |
| `tip` | An optional tip for a participant | The participant ID is both the primary key and a foreign key, so each participant can have at most one tip. Fixed tips store nonnegative cents. Percentage tips store 0–10,000 basis points (0–100%). |
| `settlement` | An optional record of a simulated settlement | The participant ID is both the primary key and a foreign key, so each participant can have at most one record. It stores the amount in cents, the confirmed bill and split versions, the time, and whether review is needed. |

All Split Service columns shown are non-nullable. A guest without a tip or
settlement has no row in the corresponding table. Only the relationships within
Split Service are database foreign keys. `split_session.bill_id` refers to
`bills.id` and `allocation.item_id` refers to `bill_items.id` across the HTTP
boundary. Split Service stores those external IDs as strings. It fetches item
prices from Bill Service and calculates guest balances from claims and tips.
