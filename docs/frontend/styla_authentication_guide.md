# Account setup for Next.js

Local origin http://localhost:8000 via nginx. API prefix /api/v1/. Swagger /api/docs/ and OpenAPI /api/schema/ on the same origin. Preserve trailing slashes. Use TLS outside local development. Never embed credentials in frontend configuration.

POST /api/v1/accounts/register/ uses the registration schema. Complete any required verification. POST /api/v1/accounts/login/ takes email and password. The standard successful result contains access, refresh and user. Handle additional verification before considering the session signed in. Send Authorization: Bearer <access> on protected requests. Default lifetimes are 15 minutes and seven days. POST /api/v1/accounts/token/refresh/ with refresh, replace both tokens after rotation and discard the old blacklisted refresh. Serialize concurrent refresh attempts. Retry a safe read once after 401. Never replay a write without its idempotency guarantees. POST /api/v1/accounts/logout/ with bearer and refresh, then clear the session. Store refresh credentials server-side where possible.

## Axios and local routing


```js
import axios from 'axios'
const publicApi = axios.create({ baseURL: '/' })
const api = axios.create({ baseURL: '/' })
api.interceptors.request.use(config => {
  config.headers.Authorization = 'Bearer ' + session.access
  return config
})
// session is the current user's private session
const login = await publicApi.post('/api/v1/accounts/login/', { email, password })
const renewed = await publicApi.post('/api/v1/accounts/token/refresh/', { refresh: session.refresh })
await api.post('/api/v1/accounts/logout/', { refresh: session.refresh })
```

These calls illustrate separate lifecycle events. Save each result before the next event. Send JSON by default. For uploads use FormData and let Axios set the boundary. Never log response credentials or private blobs.

Next.js configuration example for local development

```js
module.exports = {
  async rewrites() {
    return [{ source: '/api/v1/:path*', destination: 'http://localhost:8000/api/v1/:path*' }]
  }
}
```

Use a same-origin proxy that forwards Authorization, query strings and multipart bodies. Direct cross-origin calls require an explicitly allowed frontend origin, OPTIONS preflight, methods and headers including Authorization and Content-Type. No cross-origin allowance was verified.

## Access checks

- Active vendor OWNER operates on their own seller records. STAFF can only use designated member reads. Account registration is distinct from vendor registration and activation.
- Marketplace means an active, unaffiliated non-superuser with the exact listed grants. A custom admin label or staff bit alone is insufficient. Check GET /api/v1/authorization/me/permissions/. Vendor history and members require vendors.view_history and vendors.view_members respectively, absent from workspace seeds and current runtime definitions.
- Staff routes check staff or superuser eligibility plus action grants. Legacy order operations additionally check active account eligibility. RBAC routes enforce their individual actions. Public store profile reads have separate scope.
- Tenant and domain management require a Django superuser. Tenant settings also check the matching active tenant and owner membership where supported, with staff fallback when the membership model is unavailable. Never assume tenant scope from a client-selected ID.
- Catalog, inventory and shipping configuration use action permissions outside the marketplace admin namespace. Creating an active shipping record also requires its activate grant.

400 means validate fields, 401 indicates authentication, 403 indicates access restrictions, 404 may reflect scope, disabled gates or an older image. Check the deployment inventory before changing URLs. Refresh on 409, respect 429 backoff and treat 503 as unavailable. Use the returned error envelope for each module.

[Account contracts](styla_seller_api_endpoints.md#settings) / [Auth collection](../../backend/MindManthan_Auth_Postman_Collection.json) / [Complete collection](../../backend/MindManthan_Full_API_Postman_Collection.json)
