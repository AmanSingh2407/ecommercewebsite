# Swagger practical testing guide

Docker Swagger is at `http://localhost:8000/api/docs/`. Read-only examples can run there. Mutation examples isolated workspace Swagger par chalayein, with disposable PostgreSQL and a local email sink. The persistent Docker database was used only for readiness and read-only HTTP checks. Swagger displays live response bodies, so credentials, OTPs, tokens, and reset links local session mein hi rakhein.

1. In Swagger, expand the operation and click **Try it out**.
2. For JWT operations, use **Authorize** and enter the access token as the dialog requests. Protected tests ke liye correct account ka token use karein.
3. Paste the payload, click **Execute**, and compare the HTTP code and response fields. For detail URLs, use the ID returned by the earlier create request.

## Authentication and RBAC

| Method and path | Authorization | Request JSON or input | Expected |
| --- | --- | --- | --- |
| POST `/api/v1/accounts/register/` | Public | `{"email":"qa-swagger@example.invalid","first_name":"QA","password":"<local-strong-password>","password2":"<same-password>"}` | 201 with email, verification state, and message. Repeat gives 400 with email validation. |
| POST `/api/v1/accounts/verify-email/` | Public | `{"email":"qa-swagger@example.invalid","otp":"<six-digit-code-from-local-mail-sink>"}` | 200 with `email_verified: true` and registration JWTs. Wrong, expired, or reused code gives 400. |
| POST `/api/v1/accounts/login/` | Public | `{"email":"qa-swagger@example.invalid","password":"<local-strong-password>"}` | 200 with access, refresh, and user. Wrong password gives 400. |
| GET `/api/v1/accounts/profile/` | Customer JWT | No body | 200 with current profile. Anonymous gives 401. |
| PATCH `/api/v1/accounts/profile/` | Customer JWT | `{"first_name":"Changed"}` | 200. Follow with GET. |
| POST `/api/v1/accounts/token/refresh/` | Refresh token in body | `{"refresh":"<current-refresh>"}` | 200 with new access. Save the replacement refresh if returned. |
| POST `/api/v1/accounts/logout/` | Customer JWT | `{"refresh":"<current-refresh>"}` | 200. Refresh with the same token gives 401. |
| POST `/api/v1/accounts/forgot-password/` | Public | `{"email":"qa-swagger@example.invalid"}` | 200 with a generic message. Check the local sink for the configured reset link. |
| POST `/api/v1/accounts/reset-password/` | Reset link credentials | `{"uid":"<link-uid>","token":"<link-token>","new_password":"<new-local-strong-password>","new_password_confirm":"<same-new-password>"}` | 200. Invalid token gives 400. Login again with the new password. |
| GET `/api/v1/authorization/me/permissions/` | Customer JWT | No body | 200 for authenticated self, 401 anonymous. |
| GET `/api/v1/authorization/roles/` and GET `/api/v1/authorization/permissions/` | Django superuser or corresponding RBAC grant | No body | 200 with required privileges, 403 for ordinary customer, 401 anonymous. |

## Categories, brands and independent checks

| Method and path | Authorization | Request JSON or input | Expected |
| --- | --- | --- | --- |
| POST `/api/v1/catalog/categories/` | Django superuser or `catalog.category.manage` | `{"name":"QA Parent","slug":"qa-parent"}`, then `{"name":"QA Child","parent":"<parent-id>"}` | 201 for each. Reusing explicit slug gives 400. |
| GET `/api/v1/catalog/categories/` | Public | Query `parent=<parent-id>` | 200 with paginated active children. |
| GET `/api/v1/catalog/categories/{id}/` | Public | Child ID | 200 with `parent` equal to the parent ID. |
| PATCH `/api/v1/catalog/categories/{id}/` | Category management | `{"name":"QA Revised Child"}` | 200. Setting a parent category's `parent` to its own child gives 400. |
| DELETE `/api/v1/catalog/categories/{id}/` | Category management | No body | Parent gives 409 while child exists. Delete the child, then parent, for 204 each. |
| POST `/api/v1/catalog/brands/` | Category management | `{"name":"QA Brand"}` | 201 with brand ID. |
| GET `/api/v1/catalog/brands/` | Public | Optional query `search=QA` | 200 with paginated results. |
| GET `/api/v1/catalog/brands/{id}/` | Public | Brand ID | 200 with brand details. |
| PATCH `/api/v1/catalog/brands/{id}/` | Category management | `{"name":"QA Revised Brand"}` | 200 with updated name. |
| DELETE `/api/v1/catalog/brands/{id}/` | Category management | No body | 204 for this unused brand. |
| GET `/api/v1/catalog/products/`, GET `/api/v1/catalog/attributes/`, GET `/api/v1/catalog/variants/` | Public | No body | 200 with pagination fields. |
| GET `/api/v1/catalog/marketplace/products/` | Public | No body | Current configuration returns 404 with `MARKETPLACE_DISABLED`. |
| GET `/api/v1/store/public/` | Public | No body | 200 with config and profile. |
| GET `/api/v1/inventory/availability/` | Public | Omit `product_id` | 400 with a `product_id` validation error. |
| GET `/api/v1/shipping/` and GET `/api/v1/promotions/` | Public | No body | 200 with module index metadata. |

## Master product CRUD

Use a Django superuser or the relevant catalog product grants for writes. Use the category ID created above, before deleting that category.

| Method and path | Request JSON or input | Expected |
| --- | --- | --- |
| POST `/api/v1/catalog/products/` | `{"name":"QA Master Product","sku":"QA-MASTER-001","category":"<category-id>","description":"Synthetic QA product."}` | 201 with product ID. Reusing the SKU with a different name gives 400. Anonymous gives 401. |
| GET `/api/v1/catalog/products/` | Public query `search=QA-MASTER-001&page=1` | 200 with the product in results. |
| GET `/api/v1/catalog/products/{id}/` | Public, product ID | 200 with the stored SKU. |
| PATCH `/api/v1/catalog/products/{id}/` | `{"name":"QA Updated Product"}` | 200 with the new name. |
| DELETE `/api/v1/catalog/products/{id}/` | No body | 204. |

## Seller policy and address checks

| Method and path | Authorization | Request JSON or input | Expected |
| --- | --- | --- | --- |
| POST `/api/v1/vendors/register/` | Verified user JWT | `{"store_name":"QA Seller","slug":"qa-seller"}` | 503 while commission policy is missing. With approved server policy and an eligible account, contract expects 201 with a pending vendor and OWNER membership. |
| POST `/api/v1/accounts/addresses/` | Customer JWT | `{"address_type":"home","full_name":"QA Customer","phone":"9990000001","address_line_1":"1 Test Street","city":"Pune","state":"Maharashtra","postal_code":"411001","country":"India"}` | 201 with address ID. Empty phone gives 400. |
| GET `/api/v1/accounts/addresses/` | Customer JWT | No body | 200. |
| GET, PATCH or DELETE `/api/v1/accounts/addresses/{id}/` | Address owner's JWT | PATCH example `{"city":"Mumbai"}` | Owner GET/PATCH 200 and DELETE 204. Another customer receives 404. |

For inventory rows without HTTP evidence, use the operation definition in Swagger as a contract reference and the matrix for deployment status. Router format-suffix aliases can appear in the registered inventory without a Swagger entry.

