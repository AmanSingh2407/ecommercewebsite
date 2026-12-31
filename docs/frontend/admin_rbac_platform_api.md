# Admin Staff, RBAC & Platform Settings API

> **Total operations:** 37 | **Postman collection:** [`admin_rbac_platform.postman_collection.json`](admin_rbac_platform.postman_collection.json)

Internal staff CRUD, RBAC roles/permissions/assignments, store config/profile updates, and **superuser for tenant/domain management with scoped settings exception** tenant administration.

## Authentication & Error Conventions

- Header: `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- Marketplace admin routes return `{"error_code": "lower_snake", "detail": "..."}`; `vendors/` admin routes return `{"code": "UPPER_SNAKE", "detail": "..."}`.
- Marketplace admin routes explicitly **deny** `is_superuser=True` bypass and conflicted active `VendorMembership` (`403`).

## Module: `shared_staff_rbac` (17 ops)

- **App:** `accounts / authorization` | **Status:** `IMPLEMENTED`
- **Auth:** Authenticated staff/admin + dynamic RBAC
- **Permissions:** Account staff & RBAC role/permission management
- **Feature flags:** None
- **Notes:** Shared administrative foundation for managing internal staff users, roles, and assignments.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/accounts/staff/` | `v1_accounts_staff_list` | — | `—` | `array` |
| `POST` | `/api/v1/accounts/staff/` | `v1_accounts_staff_create` | — | `StaffCreate` | `StaffUser` |
| `GET` | `/api/v1/accounts/staff/{id}/` | `v1_accounts_staff_member_retrieve` | — | `—` | `StaffUser` |
| `PATCH` | `/api/v1/accounts/staff/{id}/` | `v1_accounts_staff_member_update` | — | `PatchedStaffUpdate` | `StaffUser` |
| `DELETE` | `/api/v1/accounts/staff/{id}/` | `v1_accounts_staff_member_delete` | — | `—` | `—` |
| `GET` | `/api/v1/authorization/me/permissions/` | `v1_authorization_me_permissions_retrieve` | — | `—` | `MyEffectivePermissions` |
| `GET` | `/api/v1/authorization/permissions/` | `v1_authorization_permissions_list` | — | `—` | `array` |
| `GET` | `/api/v1/authorization/roles/` | `v1_authorization_roles_list` | — | `—` | `array` |
| `POST` | `/api/v1/authorization/roles/` | `v1_authorization_roles_create` | — | `Role` | `Role` |
| `GET` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_retrieve` | — | `—` | `RoleDetail` |
| `PUT` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_update` | — | `RoleDetail` | `RoleDetail` |
| `PATCH` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_partial_update` | — | `PatchedRoleDetail` | `RoleDetail` |
| `DELETE` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_destroy` | — | `—` | `—` |
| `POST` | `/api/v1/authorization/roles/{role_id}/permissions/` | `v1_authorization_roles_permissions_create` | — | `RolePermissionAssign` | `RoleDetail` |
| `GET` | `/api/v1/authorization/users/{user_id}/roles/` | `v1_authorization_users_roles_list` | — | `—` | `array` |
| `POST` | `/api/v1/authorization/users/{user_id}/roles/assign/` | `v1_authorization_users_roles_assign_create` | — | `UserRoleAssignInput` | `UserRoleAssignment` |
| `DELETE` | `/api/v1/authorization/users/{user_id}/roles/{role_id}/` | `v1_authorization_users_roles_destroy` | — | `—` | `—` |

## Module: `admin_tenants_platform` (20 ops)

- **App:** `tenants / store` | **Status:** `IMPLEMENTED`
- **Auth:** `tenants/`: **superuser for tenant/domain management with scoped settings exception**; `store/`: `IsStoreAdmin` (`is_staff` or `is_superuser`) + `store.profile.update` / `store.config.*`
- **Permissions:** Superuser (tenants) / `store.profile.update`, `store.config.*` (store)
- **Feature flags:** None
- **Notes:** Only `tenants/` is strictly `is_superuser=True`-exclusive.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/store/config/` | `v1_store_config_retrieve` | — | `—` | `StoreConfig` |
| `PUT` | `/api/v1/store/config/` | `v1_store_config_update` | — | `StoreConfig` | `StoreConfig` |
| `PATCH` | `/api/v1/store/config/` | `v1_store_config_partial_update` | — | `PatchedStoreConfig` | `StoreConfig` |
| `GET` | `/api/v1/store/profile/` | `v1_store_profile_retrieve` | — | `—` | `StoreProfile` |
| `PUT` | `/api/v1/store/profile/` | `v1_store_profile_update` | — | `StoreProfile` | `StoreProfile` |
| `PATCH` | `/api/v1/store/profile/` | `v1_store_profile_partial_update` | — | `PatchedStoreProfile` | `StoreProfile` |
| `GET` | `/api/v1/tenants/` | `v1_tenants_list` | — | `—` | `array` |
| `POST` | `/api/v1/tenants/` | `v1_tenants_create` | — | `TenantCreate` | `TenantCreate` |
| `GET` | `/api/v1/tenants/{id}/` | `v1_tenants_retrieve` | — | `—` | `Tenant` |
| `PUT` | `/api/v1/tenants/{id}/` | `v1_tenants_update` | — | `Tenant` | `Tenant` |
| `PATCH` | `/api/v1/tenants/{id}/` | `v1_tenants_partial_update` | — | `PatchedTenant` | `Tenant` |
| `GET` | `/api/v1/tenants/{tenant_id}/domains/` | `v1_tenants_domains_list` | — | `—` | `array` |
| `POST` | `/api/v1/tenants/{tenant_id}/domains/` | `v1_tenants_domains_create` | — | `Domain` | `Domain` |
| `GET` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_retrieve` | — | `—` | `Domain` |
| `PUT` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_update` | — | `Domain` | `Domain` |
| `PATCH` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_partial_update` | — | `PatchedDomain` | `Domain` |
| `DELETE` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_destroy` | — | `—` | `—` |
| `GET` | `/api/v1/tenants/{tenant_id}/settings/` | `v1_tenants_settings_retrieve` | — | `—` | `StoreSettings` |
| `PUT` | `/api/v1/tenants/{tenant_id}/settings/` | `v1_tenants_settings_update` | — | `StoreSettings` | `StoreSettings` |
| `PATCH` | `/api/v1/tenants/{tenant_id}/settings/` | `v1_tenants_settings_partial_update` | — | `PatchedStoreSettings` | `StoreSettings` |

## Quick Axios Example

```ts
import axios from "axios";

const adminApi = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const fetchList = (params?: Record<string, unknown>) =>
  adminApi.get("/api/v1/accounts/staff/", { params }).then((r) => r.data);
```
