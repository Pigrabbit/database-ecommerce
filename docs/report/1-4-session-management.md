# 1.4 Session management

A shopper like Sarah browses on her tablet in the evening and checks out on her laptop the next day. The design separates two things that are often stored together:

- **The session** answers "who is making this request, and from which device". It is short-lived, per device, read on every request, and cheap to lose. It lives in **Redis**.
- **The cart** answers "what does this user intend to buy". It must survive logouts, device changes, and days of inactivity, and checkout turns it into an order in one transaction. It lives in **MySQL**.

Nothing about the cart is stored in the session, not even its ID. The only link between them is `user_id`.

## Sessions in Redis

One hash per session, keyed by a random UUID v4 that the app issues at login and sends to the client as a cookie. Full spec: [`schema/redis/README.md`](../../schema/redis/README.md).

| Key | Fields | Expiry |
|---|---|---|
| `session:{session_id}` | `user_id`, `device` (`DESKTOP`, `LAPTOP`, `TABLET`, `MOBILE`), `created_at`, `last_seen_at` | 30 min idle (sliding), 7 days at most |

| Event | Redis commands |
|---|---|
| Login | `HSET session:{id} user_id … device … created_at … last_seen_at …`, `EXPIRE session:{id} 1800` |
| Each request | `HGETALL session:{id}`. Empty means logged out. Otherwise `HSET … last_seen_at`, `EXPIRE … 1800`. If `created_at` is more than 7 days ago, end the session anyway |
| Logout | `DEL session:{id}` |

Why Redis: the session is read on every request, so it needs sub-millisecond lookups by a single key, and expiry has to be automatic. Redis TTLs do both with no cleanup job. A hash, not a serialized string, lets each request update `last_seen_at` without rewriting the rest. Redis is the source of truth for sessions, and that is acceptable because losing one only means logging in again.

## Across devices

Each device logs in and gets **its own session** holding the same `user_id`. We do not keep a per-user index of sessions, because nothing in the story needs "log out everywhere". If it were needed, a set `user_sessions:{user_id}` would hold the session IDs.

On every request that needs the cart, the app reads it from MySQL by user, not by session:

```sql
SELECT cart_id FROM cart WHERE user_id = ? AND status = 'ACTIVE';
```

So a cart started on the tablet is the same cart on the laptop, with no copying or merging. Each user has at most one `ACTIVE` cart. The app enforces this, since MySQL cannot express "one `ACTIVE` row per user" as a unique key (Revision 2). When the cart changes, the app copies `session.device` into `cart.last_device`, which is what Task 7 reports.

Sarah's generated data shows the flow. Her cart 8 is `ACTIVE`: she added a vase (`VAS-3`) on her **tablet**, and a day later added cookware (`CKW-4-25`) on her **laptop**. That is one cart with `last_device = LAPTOP`, and the loader writes her latest session on each device into Redis as demo sessions.

We decided not to cache `cart_id` in the session (Revision 14). If Sarah checks out on the laptop, the cart becomes `CONVERTED` and a new `ACTIVE` cart starts with her next add-to-cart. A `cart_id` cached in the tablet's session would still point at the converted cart. Reading by `user_id` makes the next request from any device see the change.

Two devices adding the same item at the same moment cannot create two rows: `cart_item` has the primary key `(cart_id, variant_id)`, so the second add becomes a quantity update (`INSERT … ON DUPLICATE KEY UPDATE quantity = quantity + ?`).

## Across shopping sessions

| Data | Store | Keyed by | Lifetime |
|---|---|---|---|
| Session | Redis `session:*` | `session_id` | 30 min idle |
| Cart and its items | MySQL `cart`, `cart_item` | `user_id` | Until `CONVERTED` (an order references it) or `ABANDONED` |
| Recently viewed | Redis `recent:{user_id}` | `user_id` | 180 days after the last view |
| Behavior events | MongoDB `events` | `meta.user_id`, plus `session_id` per visit | Permanent |

Everything that should outlive a visit is keyed by `user_id`, so it carries over when a session expires. `session_id` is copied into each MongoDB event, so one visit's views, searches, and cart actions can be grouped later (1.9). Old carts are kept with their status rather than deleted, so Task 11 can measure how many carts never converted.

## Failure behavior

- **Redis restart or wipe:** users log in again. Carts, orders, and history are untouched. The `recent:*` lists are rebuilt from MongoDB (1.8).
- **Session hijacking risk:** the session ID is an unguessable UUID v4, and the 7-day cap bounds how long a stolen cookie works. In production the cookie would be `HttpOnly`, `Secure`, and `SameSite`, and a new ID would be issued at login.
- **Guest carts** are outside the story, and `cart.user_id` is `NOT NULL`. Supporting them would mean a session with no `user_id`, a cart keyed by `session_id` (a nullable `user_id` plus a `session_id` column), and a merge into the user's `ACTIVE` cart at login.
