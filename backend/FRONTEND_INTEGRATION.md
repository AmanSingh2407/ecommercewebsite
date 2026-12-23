# MindManthan backend integration checkpoint

This is a development API snapshot. Online payment, refunds and COD collection APIs are unavailable. Use COD only. Placeholder module indexes, admin pages, the documentation UI and router roots are outside the generated business API inventory.

## Start a local backend

Use Python 3.12+ compatible with the pinned dependencies and a dedicated PostgreSQL development database. On Windows, from the repository root:

```powershell
Set-Location backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

Set SECRET_KEY to a fresh random signing secret, configure DB_NAME, DB_USER, DB_PASSWORD, DB_HOST and DB_PORT privately and check ALLOWED_HOSTS. Use a database role allowed to create the required schema and PostgreSQL extensions. Configure email delivery for account verification or obtain a verified development account. Google login needs the correct GOOGLE_CLIENT_ID. SMS-dependent flows require a real adapter outside explicitly enabled local development. Never share .env files.

Only on a dedicated development database approved for setup, inspect the migration plan before applying it:

```powershell
.\venv\Scripts\python.exe manage.py migrate --plan
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Apply the complete migration graph, including cart.0002_guest_cart and orders.0001_initial. No Payments migration belongs to this checkpoint. Admin flows need separately approved RBAC provisioning and explicit assignments. For a working checkout, prepare active catalog items, store-currency prices, available inventory, an owned address and matching active shipping zone, rule, COD method and rate.

Docker is optional. Supply DOCKER_SECRET_KEY and DOCKER_DB_PASSWORD privately using the Docker template and Compose --env-file .env.docker. The startup script migrates by default. Set RUN_MIGRATIONS=false when migrations are not authorized. Reuse the database password already configured for any existing volume. Never point a local frontend at production.

## Connect the frontend

- Backend origin is http://localhost:8000 with no trailing slash. API prefix is /api/v1/. Keep trailing slashes on routes.
- Swagger UI is /api/docs/, ReDoc is /api/redoc/ and OpenAPI is /api/schema/. The checked-in export is schema.yml.
- Prefer a same-origin dev proxy for /api/ and /media/. This backend has no configured cross-origin browser middleware. Preserve Authorization and X-Cart-Token through the proxy, including the response header. A cross-origin deployment needs a reviewed origin allowlist, preflight handling and exposure of X-Cart-Token.
- Import MindManthan_Full_API_Postman_Collection.json and MindManthan_Local.postman_environment.example.json. The smaller Auth collection is optional. Duplicate the example as a private local environment. Keep values local, do not sync secrets or export them into source control. Use the ignored *.postman_environment.json suffix for local exports.
- Set email and password privately. Populate resource IDs and required form values before sending. Requests are editable examples. Select files for uploads and supply category-specific variant attributes. Send requests individually. Running entire folders can change or delete data.

## Customer workflow

1. Start a guest cart via POST /api/v1/cart/items/ without JWT or guest token. Retain the returned X-Cart-Token as a credential. Use it for subsequent guest requests.
2. POST /api/v1/accounts/login/ with verified email and password. Send Authorization: Bearer <access_token>. POST /api/v1/accounts/token/refresh/ with refresh and replace both tokens on rotation. Logout accepts refresh with the current bearer token.
3. POST /api/v1/cart/merge/ with both JWT and guest header. Review the merge result and discard the old guest token on success. JWT alone selects the customer cart. The collection has dedicated guest requests and captures the token on first add.
4. GET /api/v1/checkout/ for preliminary eligibility and saved addresses. Use POST /api/v1/shipping/available-methods/ with address_id and is_cod=true. Choose an eligible shipping_method_id. Optional POST /api/v1/shipping/quote/ accepts the same inputs plus shipping_method_id.
5. POST /api/v1/checkout/preview/ with shipping_address_id, optional billing_address_id, shipping_method_id and payment_method set to COD. Display the returned decimal strings and currency. No stock is reserved. Never submit calculated totals.
6. POST /api/v1/orders/ with the same selections and a unique idempotency_key in the JSON body. Reuse the key and identical payload only for retries. Expect 201 for creation and 200 for replay. A successful order clears the cart. Placement rechecks live inventory and prices. The preview is not price-locked and there is no signed reconfirmation yet. Refresh the preview after changes and display the actual returned order totals.
7. GET /api/v1/orders/ or /api/v1/orders/{id}/ for status. Delivery and payment status are separate. Customer cancellation is limited to eligible pending orders. Staff operations use /api/v1/orders/admin/ with dynamic permissions.

Handle validation errors, expired tokens, 403 permissions, 404 unavailable records, 409 conflicts, 429 throttling and 503 configuration or service failures. Do not automatically resubmit with a new order key on a timeout.
