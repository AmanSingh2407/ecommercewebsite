# API test case matrix

One row per registered DRF method and path under `/api/v1/`. Resolver placeholders reflect the URL configuration. Automatic HEAD and OPTIONS, Django Admin HTML and schema or documentation endpoints are outside this denominator. The inventory includes router format-suffix aliases and schema-excluded handlers. A route appearing here means Django registered it.

HTTP coverage **40/544 (7.35%)**. Evidence comes from HTTP to the deployed development server or to a loopback Django server backed by disposable PostgreSQL. Browser and schema readiness checks and in-process tests are tracked separately.

PASS means the executed cases matched the checked contract. EXPECTED_DENIAL means only access denial was exercised. A row with successful and negative cases may be PASS. FEATURE_GATED and POLICY_BLOCKED mean the guard was reached. NOT_DEPLOYED is the resolver comparison result. NOT_TESTED means there is no HTTP evidence for that method and path.

Declared permissions are class defaults. Method-specific overrides, vendor membership and RBAC grants may add checks or allow public reads. Use the handler and Swagger guide for case-specific authorization.

Allowed statuses with no matching evidence in this run may include MISSING_TEST_DATA, PERMISSION_BLOCKED, INFRASTRUCTURE_BLOCKED and NOT_IMPLEMENTED. These describe prerequisites where appropriate in the report and do not serve as substitutes for an executed result.

| Method | Path | Status | Docker registered | Evidence (expected ? actual, response keys) | Declared permission classes | Handler |
| --- | --- | --- | --- | --- | --- | --- |
| GET | `/api/v1/accounts/addresses/` | PASS | Yes | Isolated 200 → 200 | IsAuthenticated | `accounts.views.AddressListCreateView.get` |
| POST | `/api/v1/accounts/addresses/` | PASS | Yes | Isolated 400 → 400 (phone); Isolated 201 → 201 (address_line_1, address_line_2, address_type, city, country, created_at, full_name, id, is_default, landmark, phone, postal_code, state, updated_at) | IsAuthenticated | `accounts.views.AddressListCreateView.post` |
| DELETE | `/api/v1/accounts/addresses/{pk}/` | PASS | Yes | Isolated 404 → 404 (detail); Isolated 204 → 204 | IsAuthenticated | `accounts.views.AddressDetailView.delete` |
| GET | `/api/v1/accounts/addresses/{pk}/` | PASS | Yes | Isolated 404 → 404 (detail); Isolated 200 → 200 (address_line_1, address_line_2, address_type, city, country, created_at, full_name, id, is_default, landmark, phone, postal_code, state, updated_at) | IsAuthenticated | `accounts.views.AddressDetailView.get` |
| PATCH | `/api/v1/accounts/addresses/{pk}/` | PASS | Yes | Isolated 404 → 404 (detail); Isolated 200 → 200 (address_line_1, address_line_2, address_type, city, country, created_at, full_name, id, is_default, landmark, phone, postal_code, state, updated_at) | IsAuthenticated | `accounts.views.AddressDetailView.patch` |
| PUT | `/api/v1/accounts/addresses/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `accounts.views.AddressDetailView.put` |
| POST | `/api/v1/accounts/change-password/` | NOT_TESTED | Yes | — | IsAuthenticated | `accounts.views.ChangePasswordView.post` |
| POST | `/api/v1/accounts/forgot-password/` | PASS | Yes | Isolated 200 → 200 (message) ×2 | AllowAny | `accounts.views.ForgotPasswordView.post` |
| POST | `/api/v1/accounts/google/` | NOT_TESTED | Yes | — | AllowAny | `accounts.views.GoogleLoginView.post` |
| POST | `/api/v1/accounts/login/` | PASS | Yes | Isolated 200 → 200 (access, refresh, user) ×6; Isolated 400 → 400 (non_field_errors) ×2 | AllowAny | `accounts.views.LoginView.post` |
| POST | `/api/v1/accounts/login/otp/` | NOT_TESTED | Yes | — | AllowAny | `accounts.views.LoginOTPChallengeView.post` |
| POST | `/api/v1/accounts/login/otp/resend/` | NOT_TESTED | Yes | — | AllowAny | `accounts.views.LoginOTPResendView.post` |
| POST | `/api/v1/accounts/login/otp/verify/` | NOT_TESTED | Yes | — | AllowAny | `accounts.views.LoginOTPVerifyView.post` |
| POST | `/api/v1/accounts/logout/` | PASS | Yes | Isolated 200 → 200 (message) | IsAuthenticated | `accounts.views.LogoutView.post` |
| POST | `/api/v1/accounts/otp/send/` | NOT_TESTED | Yes | — | IsAuthenticated | `accounts.views.SendPhoneOTPView.post` |
| POST | `/api/v1/accounts/otp/verify/` | NOT_TESTED | Yes | — | IsAuthenticated | `accounts.views.VerifyPhoneOTPView.post` |
| DELETE | `/api/v1/accounts/profile-picture/` | NOT_DEPLOYED | No | — | IsAuthenticated | `accounts.views.AccountProfilePictureView.delete` |
| GET | `/api/v1/accounts/profile-picture/` | NOT_DEPLOYED | No | — | IsAuthenticated | `accounts.views.AccountProfilePictureView.get` |
| POST | `/api/v1/accounts/profile-picture/` | NOT_DEPLOYED | No | — | IsAuthenticated | `accounts.views.AccountProfilePictureView.post` |
| GET | `/api/v1/accounts/profile-picture/content/` | NOT_DEPLOYED | No | — | IsAuthenticated | `accounts.views.AccountProfilePictureContentView.get` |
| GET | `/api/v1/accounts/profile/` | PASS | Yes | Docker 401 → 401 (detail); Isolated 401 → 401 (detail); Isolated 200 → 200 (created_at, email, email_verified, first_name, id, last_login, last_name, phone, phone_verified, profile_picture, roles, status, updated_at) | IsAuthenticated | `accounts.views.ProfileView.get` |
| PATCH | `/api/v1/accounts/profile/` | PASS | Yes | Isolated 200 → 200 (created_at, email, email_verified, first_name, id, last_login, last_name, phone, phone_verified, profile_picture, roles, status, updated_at) | IsAuthenticated | `accounts.views.ProfileView.patch` |
| PUT | `/api/v1/accounts/profile/` | NOT_TESTED | Yes | — | IsAuthenticated | `accounts.views.ProfileView.put` |
| POST | `/api/v1/accounts/register/` | PASS | Yes | Isolated 201 → 201 (email, email_verified, message); Isolated 400 → 400 (email) | AllowAny | `accounts.views.RegisterView.post` |
| POST | `/api/v1/accounts/resend-verification/` | NOT_TESTED | Yes | — | AllowAny | `accounts.views.ResendEmailVerificationView.post` |
| POST | `/api/v1/accounts/reset-password/` | PASS | Yes | Isolated 400 → 400 (new_password_confirm); Isolated 200 → 200 (message); Isolated 400 → 400 (detail) | AllowAny | `accounts.views.ResetPasswordView.post` |
| GET | `/api/v1/accounts/staff/` | NOT_TESTED | Yes | — | IsAuthenticated, StaffAccess | `accounts.views.StaffListCreateView.get` |
| POST | `/api/v1/accounts/staff/` | NOT_TESTED | Yes | — | IsAuthenticated, StaffAccess | `accounts.views.StaffListCreateView.post` |
| DELETE | `/api/v1/accounts/staff/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, StaffAccess | `accounts.views.StaffDetailView.delete` |
| GET | `/api/v1/accounts/staff/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, StaffAccess | `accounts.views.StaffDetailView.get` |
| PATCH | `/api/v1/accounts/staff/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, StaffAccess | `accounts.views.StaffDetailView.patch` |
| POST | `/api/v1/accounts/token/refresh/` | PASS | Yes | Isolated 200 → 200 (access, refresh); Isolated 401 → 401 (code, detail) | AllowAny | `accounts.views.TokenRefreshView.post` |
| GET | `/api/v1/accounts/verify-email/` | NOT_TESTED | Yes | — | AllowAny | `accounts.views.VerifyEmailView.get` |
| POST | `/api/v1/accounts/verify-email/` | PASS | Yes | Isolated 400 → 400 ×3; Isolated 200 → 200 (access, email_verified, message, refresh, user) | AllowAny | `accounts.views.VerifyEmailView.post` |
| GET | `/api/v1/admin/inventory/` | NOT_TESTED | Yes | — | OfferInventoryAdminPermission | `inventory.offer_views.AdminInventoryListView.get` |
| GET | `/api/v1/admin/inventory/{inventory_id}/` | NOT_TESTED | Yes | — | OfferInventoryAdminPermission | `inventory.offer_views.AdminInventoryDetailView.get` |
| PATCH | `/api/v1/admin/inventory/{inventory_id}/` | NOT_TESTED | Yes | — | OfferInventoryAdminPermission | `inventory.offer_views.AdminInventoryDetailView.patch` |
| POST | `/api/v1/admin/inventory/{inventory_id}/adjust/` | NOT_TESTED | Yes | — | OfferInventoryAdminPermission | `inventory.offer_views.AdminInventoryAdjustView.post` |
| GET | `/api/v1/admin/inventory/{inventory_id}/movements/` | NOT_TESTED | Yes | — | OfferInventoryAdminPermission | `inventory.offer_views.AdminInventoryMovementsView.get` |
| GET | `/api/v1/admin/inventory/{inventory_id}/reservations/` | NOT_TESTED | Yes | — | OfferInventoryAdminPermission | `inventory.offer_views.AdminInventoryReservationsView.get` |
| GET | `/api/v1/admin/invoices/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.list` |
| POST | `/api/v1/admin/invoices/prepare/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.prepare` |
| GET | `/api/v1/admin/invoices/{invoice_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.retrieve` |
| GET | `/api/v1/admin/invoices/{invoice_id}/download/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.download` |
| GET | `/api/v1/admin/invoices/{invoice_id}/items/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.items` |
| GET | `/api/v1/admin/offers/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminOfferListView.get` |
| GET | `/api/v1/admin/offers/pending/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminPendingOfferQueueView.get` |
| GET | `/api/v1/admin/offers/{offer_id}/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminOfferDetailView.get` |
| POST | `/api/v1/admin/offers/{offer_id}/approve/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminOfferApproveView.post` |
| GET | `/api/v1/admin/offers/{offer_id}/history/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminOfferHistoryView.get` |
| POST | `/api/v1/admin/offers/{offer_id}/reject/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminOfferRejectView.post` |
| POST | `/api/v1/admin/offers/{offer_id}/suspend/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminOfferSuspendView.post` |
| POST | `/api/v1/admin/offers/{offer_id}/unsuspend/` | NOT_TESTED | Yes | — | OfferAdminPermission | `catalog.offer_views.AdminOfferUnsuspendView.post` |
| GET | `/api/v1/admin/orders/marketplace/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminMarketplaceOrderListView.get` |
| GET | `/api/v1/admin/orders/marketplace/suborders/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminSubOrderListView.get` |
| GET | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminSubOrderDetailView.get` |
| POST | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminSubOrderCancelView.post` |
| GET | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminSubOrderHistoryView.get` |
| POST | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/transition/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminSubOrderTransitionView.post` |
| GET | `/api/v1/admin/orders/marketplace/{order_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminMarketplaceOrderDetailView.get` |
| POST | `/api/v1/admin/orders/marketplace/{order_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.marketplace_views.AdminMarketplaceOrderCancelView.post` |
| GET | `/api/v1/admin/payments/marketplace/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePaymentAdminPermission | `payments.marketplace_views.AdminMarketplacePaymentListView.get` |
| GET | `/api/v1/admin/payments/marketplace/{payment_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePaymentAdminPermission | `payments.marketplace_views.AdminMarketplacePaymentDetailView.get` |
| GET | `/api/v1/admin/payments/marketplace/{payment_id}/attempts/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePaymentAdminPermission | `payments.marketplace_views.AdminMarketplacePaymentAttemptsView.get` |
| POST | `/api/v1/admin/payments/marketplace/{payment_id}/reconcile/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePaymentAdminPermission | `payments.marketplace_views.AdminMarketplacePaymentReconcileView.post` |
| GET | `/api/v1/admin/promotions/marketplace/coupons/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePromotionAdminPermission | `promotions.marketplace_views.AdminCouponListCreateView.get` |
| POST | `/api/v1/admin/promotions/marketplace/coupons/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePromotionAdminPermission | `promotions.marketplace_views.AdminCouponListCreateView.post` |
| GET | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePromotionAdminPermission | `promotions.marketplace_views.AdminCouponDetailUpdateView.get` |
| PATCH | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePromotionAdminPermission | `promotions.marketplace_views.AdminCouponDetailUpdateView.patch` |
| POST | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/activate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePromotionAdminPermission | `promotions.marketplace_views.AdminCouponActivateView.post` |
| POST | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/deactivate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePromotionAdminPermission | `promotions.marketplace_views.AdminCouponDeactivateView.post` |
| GET | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/redemptions/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplacePromotionAdminPermission | `promotions.marketplace_views.AdminCouponRedemptionListView.get` |
| GET | `/api/v1/admin/returns/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminListReturnView.get` |
| GET | `/api/v1/admin/returns/pending/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPendingReturnView.get` |
| GET | `/api/v1/admin/returns/{return_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminDetailReturnView.get` |
| POST | `/api/v1/admin/returns/{return_id}/approve/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminApproveReturnView.post` |
| GET | `/api/v1/admin/returns/{return_id}/evidence/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminEvidenceReturnView.get` |
| POST | `/api/v1/admin/returns/{return_id}/evidence/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminEvidenceReturnView.post` |
| GET | `/api/v1/admin/returns/{return_id}/evidence/{evidence_id}/download/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminDownloadEvidenceReturnView.get` |
| GET | `/api/v1/admin/returns/{return_id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminHistoryReturnView.get` |
| GET | `/api/v1/admin/returns/{return_id}/inspection/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminInspectionSummaryReturnView.get` |
| POST | `/api/v1/admin/returns/{return_id}/inspection/finalize/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminInspectionFinalizeReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/inspection/items/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminInspectionItemsReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/inspection/start/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminInspectionStartReturnView.post` |
| GET | `/api/v1/admin/returns/{return_id}/items/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminItemsReturnView.get` |
| GET | `/api/v1/admin/returns/{return_id}/pickups/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupHistoryReturnView.get` |
| POST | `/api/v1/admin/returns/{return_id}/pickups/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupHistoryReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/pickups/retry/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminRetryReturnView.post` |
| GET | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupDetailReturnView.get` |
| POST | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupCancelReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/failure/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupFailureReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/in-transit/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupInTransitReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/picked-up/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupPickedUpReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/receive/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminPickupReceiveReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/reject/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminRejectReturnView.post` |
| POST | `/api/v1/admin/returns/{return_id}/start-review/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminStartReviewReturnView.post` |
| GET | `/api/v1/admin/returns/{return_id}/warehouses/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.AdminWarehousesReturnView.get` |
| GET | `/api/v1/admin/reviews/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.review_views.Queue.get` |
| GET | `/api/v1/admin/reviews/{review_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.review_views.Detail.get` |
| POST | `/api/v1/admin/reviews/{review_id}/approve/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.review_views.Decision.post` |
| POST | `/api/v1/admin/reviews/{review_id}/hide/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.review_views.Decision.post` |
| POST | `/api/v1/admin/reviews/{review_id}/reject/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.review_views.Decision.post` |
| POST | `/api/v1/admin/reviews/{review_id}/restore/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceOrderAdminPermission | `orders.review_views.Decision.post` |
| GET | `/api/v1/admin/shipments/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentListCreateView.get` |
| POST | `/api/v1/admin/shipments/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentListCreateView.post` |
| GET | `/api/v1/admin/shipments/{shipment_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentDetailView.get` |
| POST | `/api/v1/admin/shipments/{shipment_id}/assign-tracking/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentAssignTrackingView.post` |
| POST | `/api/v1/admin/shipments/{shipment_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentCancelView.post` |
| POST | `/api/v1/admin/shipments/{shipment_id}/ready/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentReadyView.post` |
| GET | `/api/v1/admin/shipments/{shipment_id}/tracking/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentTrackingView.get` |
| POST | `/api/v1/admin/shipments/{shipment_id}/transition/` | NOT_TESTED | Yes | — | IsAuthenticated, HasMarketplaceShipmentAdminPermission | `shipping.fulfillment_views.AdminShipmentTransitionView.post` |
| GET | `/api/v1/admin/vendors/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.directory` |
| GET | `/api/v1/admin/vendors/{vendor_id}/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.profile` |
| POST | `/api/v1/admin/vendors/{vendor_id}/activate/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.activate` |
| GET | `/api/v1/admin/vendors/{vendor_id}/bank-account/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.bank` |
| POST | `/api/v1/admin/vendors/{vendor_id}/bank-account/reject/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.reject_bank` |
| GET | `/api/v1/admin/vendors/{vendor_id}/bank-account/status/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.bank_status` |
| GET | `/api/v1/admin/vendors/{vendor_id}/documents/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.documents` |
| GET | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.document` |
| POST | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/reject/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.reject_document` |
| POST | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/verify/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.verify_document` |
| GET | `/api/v1/admin/vendors/{vendor_id}/eligibility/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.eligibility` |
| GET | `/api/v1/admin/vendors/{vendor_id}/history/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.history` |
| GET | `/api/v1/admin/vendors/{vendor_id}/kyc/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.current_kyc` |
| GET | `/api/v1/admin/vendors/{vendor_id}/kyc/history/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.kyc_history` |
| POST | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/approve/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.approve_kyc` |
| POST | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/reject/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.reject_kyc` |
| POST | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/request-changes/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.request_changes` |
| POST | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/start-review/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.start_review` |
| GET | `/api/v1/admin/vendors/{vendor_id}/members/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.members` |
| GET | `/api/v1/admin/vendors/{vendor_id}/onboarding-progress/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.progress` |
| POST | `/api/v1/admin/vendors/{vendor_id}/reactivate/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.reactivate` |
| POST | `/api/v1/admin/vendors/{vendor_id}/suspend/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.suspend` |
| GET | `/api/v1/admin/vendors/{vendor_id}/warehouses/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.warehouses` |
| GET | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.warehouse` |
| POST | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/activate/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.activate_site` |
| POST | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/deactivate/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.deactivate_site` |
| POST | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/reject/` | NOT_TESTED | Yes | — | VendorAdminPermission | `vendors.admin_views.AdminVendorViewSet.reject_site` |
| GET | `/api/v1/authorization/me/permissions/` | PASS | Yes | Docker 401 → 401 (detail); Isolated 200 → 200 (is_superuser, permissions, roles) | IsAuthenticated | `authorization.views.MyPermissionsView.get` |
| GET | `/api/v1/authorization/permissions/` | PASS | Yes | Docker 401 → 401 (detail); Isolated 200 → 200; Isolated 403 → 403 (detail) | IsAuthenticated | `authorization.views.PermissionListView.get` |
| GET | `/api/v1/authorization/roles/` | PASS | Yes | Docker 401 → 401 (detail); Isolated 200 → 200; Isolated 403 → 403 (detail) | IsAuthenticated | `authorization.views.RoleListCreateView.get` |
| POST | `/api/v1/authorization/roles/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.RoleListCreateView.post` |
| DELETE | `/api/v1/authorization/roles/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.RoleDetailView.delete` |
| GET | `/api/v1/authorization/roles/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.RoleDetailView.get` |
| PATCH | `/api/v1/authorization/roles/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.RoleDetailView.patch` |
| PUT | `/api/v1/authorization/roles/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.RoleDetailView.put` |
| POST | `/api/v1/authorization/roles/{role_id}/permissions/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.RolePermissionAssignView.post` |
| GET | `/api/v1/authorization/users/{user_id}/roles/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.UserRoleListView.get` |
| POST | `/api/v1/authorization/users/{user_id}/roles/assign/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.UserRoleAssignView.post` |
| DELETE | `/api/v1/authorization/users/{user_id}/roles/{role_id}/` | NOT_TESTED | Yes | — | IsAuthenticated | `authorization.views.UserRoleRemoveView.delete` |
| GET | `/api/v1/cart/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.CartView.get` |
| DELETE | `/api/v1/cart/clear/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.CartClearView.delete` |
| POST | `/api/v1/cart/clear/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.CartClearView.post` |
| POST | `/api/v1/cart/items/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.CartItemsView.post` |
| DELETE | `/api/v1/cart/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.CartItemDetailView.delete` |
| PATCH | `/api/v1/cart/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.CartItemDetailView.patch` |
| GET | `/api/v1/cart/marketplace/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceCartSummaryView.get` |
| DELETE | `/api/v1/cart/marketplace/clear/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceCartClearView.delete` |
| POST | `/api/v1/cart/marketplace/items/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceCartItemsAddView.post` |
| DELETE | `/api/v1/cart/marketplace/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceCartItemDetailView.delete` |
| PATCH | `/api/v1/cart/marketplace/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceCartItemDetailView.patch` |
| POST | `/api/v1/cart/marketplace/merge/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceCartMergeView.post` |
| POST | `/api/v1/cart/marketplace/validate/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceCartValidateView.post` |
| POST | `/api/v1/cart/merge/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.CartMergeView.post` |
| GET | `/api/v1/cart/wishlist/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.urls.WishlistAlias.get` |
| POST | `/api/v1/cart/wishlist/items/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.urls.WishlistAddAlias.post` |
| DELETE | `/api/v1/cart/wishlist/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.urls.WishlistDeleteAlias.delete` |
| POST | `/api/v1/cart/wishlist/items/{item_id}/move-to-cart/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.urls.WishlistMoveAlias.post` |
| GET | `/api/v1/catalog/attribute-options/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeOptionViewSet.list` |
| POST | `/api/v1/catalog/attribute-options/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeOptionViewSet.create` |
| DELETE | `/api/v1/catalog/attribute-options/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeOptionViewSet.destroy` |
| GET | `/api/v1/catalog/attribute-options/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeOptionViewSet.retrieve` |
| PATCH | `/api/v1/catalog/attribute-options/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeOptionViewSet.partial_update` |
| PUT | `/api/v1/catalog/attribute-options/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeOptionViewSet.update` |
| GET | `/api/v1/catalog/attributes/` | PASS | Yes | Docker 200 → 200 (count, next, previous, results) | HasAttributeManagePermission | `catalog.views.AttributeDefinitionViewSet.list` |
| POST | `/api/v1/catalog/attributes/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeDefinitionViewSet.create` |
| DELETE | `/api/v1/catalog/attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeDefinitionViewSet.destroy` |
| GET | `/api/v1/catalog/attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeDefinitionViewSet.retrieve` |
| PATCH | `/api/v1/catalog/attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeDefinitionViewSet.partial_update` |
| PUT | `/api/v1/catalog/attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.AttributeDefinitionViewSet.update` |
| GET | `/api/v1/catalog/brands/` | PASS | Yes | Docker 200 → 200 (count, next, previous, results); Isolated 200 → 200 (count, next, previous, results) | IsAuthenticated | `catalog.views.BrandViewSet.list` |
| POST | `/api/v1/catalog/brands/` | PASS | Yes | Isolated 401 → 401 (detail); Isolated 201 → 201 (created_at, description, id, is_active, logo, name, products_count, slug, updated_at) | IsAuthenticated | `catalog.views.BrandViewSet.create` |
| DELETE | `/api/v1/catalog/brands/{pk}/` | PASS | Yes | Isolated 204 → 204 | IsAuthenticated | `catalog.views.BrandViewSet.destroy` |
| GET | `/api/v1/catalog/brands/{pk}/` | PASS | Yes | Isolated 200 → 200 (created_at, description, id, is_active, logo, name, products_count, slug, updated_at) | IsAuthenticated | `catalog.views.BrandViewSet.retrieve` |
| PATCH | `/api/v1/catalog/brands/{pk}/` | PASS | Yes | Isolated 200 → 200 (created_at, description, id, is_active, logo, name, products_count, slug, updated_at) | IsAuthenticated | `catalog.views.BrandViewSet.partial_update` |
| PUT | `/api/v1/catalog/brands/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.BrandViewSet.update` |
| GET | `/api/v1/catalog/categories/` | PASS | Yes | Docker 200 → 200 (count, next, previous, results); Isolated 200 → 200 (count, next, previous, results) | IsAuthenticated | `catalog.views.CategoryViewSet.list` |
| POST | `/api/v1/catalog/categories/` | PASS | Yes | Isolated 401 → 401 (detail); Isolated 201 → 201 (ancestors, created_at, description, display_order, id, image, is_active, name, parent, parent_name, parent_slug, slug, updated_at) ×3; Isolated 400 → 400 (slug) | IsAuthenticated | `catalog.views.CategoryViewSet.create` |
| DELETE | `/api/v1/catalog/categories/{pk}/` | PASS | Yes | Isolated 409 → 409 (error, message); Isolated 204 → 204 ×2 | IsAuthenticated | `catalog.views.CategoryViewSet.destroy` |
| GET | `/api/v1/catalog/categories/{pk}/` | PASS | Yes | Isolated 200 → 200 (ancestors, created_at, description, display_order, id, image, is_active, name, parent, parent_name, parent_slug, slug, updated_at) | IsAuthenticated | `catalog.views.CategoryViewSet.retrieve` |
| PATCH | `/api/v1/catalog/categories/{pk}/` | PASS | Yes | Isolated 400 → 400 (parent); Isolated 200 → 200 (ancestors, created_at, description, display_order, id, image, is_active, name, parent, parent_name, parent_slug, slug, updated_at) | IsAuthenticated | `catalog.views.CategoryViewSet.partial_update` |
| PUT | `/api/v1/catalog/categories/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.CategoryViewSet.update` |
| GET | `/api/v1/catalog/categories/{pk}/configuration/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.CategoryViewSet.configuration` |
| GET | `/api/v1/catalog/category-attributes/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.CategoryAttributeViewSet.list` |
| POST | `/api/v1/catalog/category-attributes/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.CategoryAttributeViewSet.create` |
| DELETE | `/api/v1/catalog/category-attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.CategoryAttributeViewSet.destroy` |
| GET | `/api/v1/catalog/category-attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.CategoryAttributeViewSet.retrieve` |
| PATCH | `/api/v1/catalog/category-attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.CategoryAttributeViewSet.partial_update` |
| PUT | `/api/v1/catalog/category-attributes/{pk}/` | NOT_TESTED | Yes | — | HasAttributeManagePermission | `catalog.views.CategoryAttributeViewSet.update` |
| GET | `/api/v1/catalog/marketplace/my-reviews/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.MyReviews.get` |
| GET | `/api/v1/catalog/marketplace/my-reviews/{review_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.MyReview.get` |
| GET | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/` | NOT_DEPLOYED | No | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.MyReviewImagesView.get` |
| POST | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/` | NOT_DEPLOYED | No | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.MyReviewImagesView.post` |
| DELETE | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/` | NOT_DEPLOYED | No | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.MyReviewImageDetailView.delete` |
| GET | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/content/` | NOT_DEPLOYED | No | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.MyReviewImageContentView.get` |
| POST | `/api/v1/catalog/marketplace/offers/select/` | NOT_TESTED | Yes | — | AllowAny | `catalog.offer_views.MarketplaceOfferSelectView.post` |
| GET | `/api/v1/catalog/marketplace/products/` | FEATURE_GATED | Yes | Docker 404 → 404 (code, detail) | AllowAny | `catalog.offer_views.MarketplaceProductListView.get` |
| GET | `/api/v1/catalog/marketplace/products/{product_id}/` | NOT_TESTED | Yes | — | AllowAny | `catalog.offer_views.MarketplaceProductDetailView.get` |
| GET | `/api/v1/catalog/marketplace/products/{product_id}/offers/` | NOT_TESTED | Yes | — | AllowAny | `catalog.offer_views.MarketplaceProductOffersView.get` |
| GET | `/api/v1/catalog/marketplace/products/{product_id}/rating-summary/` | NOT_TESTED | Yes | — | AllowAny | `orders.review_views.PublicSummary.get` |
| GET | `/api/v1/catalog/marketplace/products/{product_id}/reviews/` | NOT_TESTED | Yes | — | AllowAny | `orders.review_views.PublicList.get` |
| GET | `/api/v1/catalog/marketplace/products/{product_id}/reviews/{review_id}/images/{image_id}/content/` | NOT_DEPLOYED | No | — | AllowAny | `orders.review_views.PublicReviewImageContentView.get` |
| POST | `/api/v1/catalog/marketplace/reviews/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.Submit.post` |
| GET | `/api/v1/catalog/marketplace/stores/{slug}/` | NOT_TESTED | Yes | — | AllowAny | `vendors.store_profile_views.PublicVendorStoreProfileView.get` |
| GET | `/api/v1/catalog/marketplace/stores/{slug}/banner/` | NOT_DEPLOYED | No | — | AllowAny | `vendors.store_profile_views.PublicStoreBannerContentView.get` |
| GET | `/api/v1/catalog/marketplace/stores/{slug}/logo/` | NOT_DEPLOYED | No | — | AllowAny | `vendors.store_profile_views.PublicStoreLogoContentView.get` |
| GET | `/api/v1/catalog/products/` | PASS | Yes | Docker 200 → 200 (count, next, previous, results); Isolated 200 → 200 (count, next, previous, results) | IsAuthenticated | `catalog.views.ProductViewSet.list` |
| POST | `/api/v1/catalog/products/` | PASS | Yes | Isolated 401 → 401 (detail); Isolated 201 → 201 (attributes, brand, brand_name, category, category_name, created_at, description, id, images, is_active, is_featured, is_purchasable, name, price_range, pricing, primary_image, short_description, sku, slug, updated_at, variants); Isolated 400 → 400 (sku) | IsAuthenticated | `catalog.views.ProductViewSet.create` |
| DELETE | `/api/v1/catalog/products/{pk}/` | PASS | Yes | Isolated 204 → 204 | IsAuthenticated | `catalog.views.ProductViewSet.destroy` |
| GET | `/api/v1/catalog/products/{pk}/` | PASS | Yes | Isolated 200 → 200 (attributes, brand, brand_name, category, category_name, created_at, description, id, images, is_active, is_featured, is_purchasable, name, price_range, pricing, primary_image, short_description, sku, slug, updated_at, variants) | IsAuthenticated | `catalog.views.ProductViewSet.retrieve` |
| PATCH | `/api/v1/catalog/products/{pk}/` | PASS | Yes | Isolated 200 → 200 (attributes, brand, category, category_name, created_at, description, id, images, is_active, is_featured, is_purchasable, name, price_range, pricing, primary_image, short_description, sku, slug, updated_at, variants) | IsAuthenticated | `catalog.views.ProductViewSet.partial_update` |
| PUT | `/api/v1/catalog/products/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.update` |
| GET | `/api/v1/catalog/products/{pk}/images/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.images` |
| POST | `/api/v1/catalog/products/{pk}/images/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.images` |
| DELETE | `/api/v1/catalog/products/{pk}/images/{image_id}/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.image_detail` |
| PATCH | `/api/v1/catalog/products/{pk}/images/{image_id}/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.image_detail` |
| POST | `/api/v1/catalog/products/{pk}/images/{image_id}/set-primary/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.set_primary_image` |
| GET | `/api/v1/catalog/products/{pk}/pricing/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.pricing` |
| PATCH | `/api/v1/catalog/products/{pk}/pricing/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.pricing` |
| PUT | `/api/v1/catalog/products/{pk}/pricing/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.pricing` |
| GET | `/api/v1/catalog/products/{pk}/variants/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.variants` |
| POST | `/api/v1/catalog/products/{pk}/variants/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.variants` |
| GET | `/api/v1/catalog/products/{pk}/variants/{variant_id}/pricing/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.variant_pricing` |
| PATCH | `/api/v1/catalog/products/{pk}/variants/{variant_id}/pricing/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.variant_pricing` |
| PUT | `/api/v1/catalog/products/{pk}/variants/{variant_id}/pricing/` | NOT_TESTED | Yes | — | IsAuthenticated | `catalog.views.ProductViewSet.variant_pricing` |
| GET | `/api/v1/catalog/tax-rates/` | NOT_TESTED | Yes | — | HasTaxRatePermission | `catalog.views.TaxRateViewSet.list` |
| POST | `/api/v1/catalog/tax-rates/` | NOT_TESTED | Yes | — | HasTaxRatePermission | `catalog.views.TaxRateViewSet.create` |
| DELETE | `/api/v1/catalog/tax-rates/{pk}/` | NOT_TESTED | Yes | — | HasTaxRatePermission | `catalog.views.TaxRateViewSet.destroy` |
| GET | `/api/v1/catalog/tax-rates/{pk}/` | NOT_TESTED | Yes | — | HasTaxRatePermission | `catalog.views.TaxRateViewSet.retrieve` |
| PATCH | `/api/v1/catalog/tax-rates/{pk}/` | NOT_TESTED | Yes | — | HasTaxRatePermission | `catalog.views.TaxRateViewSet.partial_update` |
| PUT | `/api/v1/catalog/tax-rates/{pk}/` | NOT_TESTED | Yes | — | HasTaxRatePermission | `catalog.views.TaxRateViewSet.update` |
| POST | `/api/v1/catalog/tax-rates/{pk}/deactivate/` | NOT_TESTED | Yes | — | HasTaxRatePermission | `catalog.views.TaxRateViewSet.deactivate` |
| GET | `/api/v1/catalog/variants/` | PASS | Yes | Docker 200 → 200 (count, next, previous, results) | HasProductPermission | `catalog.views.ProductVariantViewSet.list` |
| POST | `/api/v1/catalog/variants/` | NOT_TESTED | Yes | — | HasProductPermission | `catalog.views.ProductVariantViewSet.create` |
| DELETE | `/api/v1/catalog/variants/{pk}/` | NOT_TESTED | Yes | — | HasProductPermission | `catalog.views.ProductVariantViewSet.destroy` |
| GET | `/api/v1/catalog/variants/{pk}/` | NOT_TESTED | Yes | — | HasProductPermission | `catalog.views.ProductVariantViewSet.retrieve` |
| PATCH | `/api/v1/catalog/variants/{pk}/` | NOT_TESTED | Yes | — | HasProductPermission | `catalog.views.ProductVariantViewSet.partial_update` |
| PUT | `/api/v1/catalog/variants/{pk}/` | NOT_TESTED | Yes | — | HasProductPermission | `catalog.views.ProductVariantViewSet.update` |
| GET | `/api/v1/checkout/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.views.CheckoutIndexView.get` |
| GET | `/api/v1/checkout/marketplace/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.marketplace_views.MarketplaceCheckoutInitView.get` |
| POST | `/api/v1/checkout/marketplace/preview/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.marketplace_views.MarketplaceCheckoutPreviewView.post` |
| POST | `/api/v1/checkout/marketplace/reserve/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.marketplace_views.MarketplaceCheckoutReserveView.post` |
| GET | `/api/v1/checkout/marketplace/sessions/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.marketplace_views.MarketplaceCheckoutSessionListView.get` |
| GET | `/api/v1/checkout/marketplace/sessions/{session_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.marketplace_views.MarketplaceCheckoutSessionDetailView.get` |
| POST | `/api/v1/checkout/marketplace/sessions/{session_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.marketplace_views.MarketplaceCheckoutSessionCancelView.post` |
| POST | `/api/v1/checkout/preview/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `checkout.views.CheckoutPreviewView.post` |
| GET | `/api/v1/content/` | NOT_TESTED | Yes | — | AllowAny | `content.views.ContentIndexView.get` |
| GET | `/api/v1/customers/` | NOT_TESTED | Yes | — | AllowAny | `customers.views.CustomersIndexView.get` |
| GET | `/api/v1/integrations/` | NOT_TESTED | Yes | — | AllowAny | `integrations.views.IntegrationsIndexView.get` |
| GET | `/api/v1/inventory/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.list` |
| POST | `/api/v1/inventory/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.create` |
| GET | `/api/v1/inventory/availability/` | PASS | Yes | Docker 400 → 400 (product_id) | AllowAny | `inventory.views.PublicAvailabilityView.get` |
| GET | `/api/v1/inventory/low-stock/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.low_stock` |
| GET | `/api/v1/inventory/out-of-stock/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.out_of_stock` |
| GET | `/api/v1/inventory/{pk}/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.retrieve` |
| PATCH | `/api/v1/inventory/{pk}/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.partial_update` |
| PUT | `/api/v1/inventory/{pk}/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.update` |
| POST | `/api/v1/inventory/{pk}/adjust-stock/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.adjust_stock` |
| POST | `/api/v1/inventory/{pk}/deactivate/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.deactivate` |
| GET | `/api/v1/inventory/{pk}/movements/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.movements` |
| GET | `/api/v1/inventory/{pk}/reservations/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.reservations` |
| POST | `/api/v1/inventory/{pk}/stock-in/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.stock_in` |
| POST | `/api/v1/inventory/{pk}/stock-out/` | NOT_TESTED | Yes | — | HasInventoryPermission | `inventory.views.InventoryViewSet.stock_out` |
| GET | `/api/v1/notifications/` | NOT_TESTED | Yes | — | AllowAny | `notifications.views.NotificationsIndexView.get` |
| GET | `/api/v1/orders/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.views.CustomerOrdersView.get` |
| POST | `/api/v1/orders/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.views.CustomerOrdersView.post` |
| GET | `/api/v1/orders/admin/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.AdminOrderList.get` |
| GET | `/api/v1/orders/admin/{id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.AdminOrderDetail.get` |
| POST | `/api/v1/orders/admin/{id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.CancelOrder.post` |
| POST | `/api/v1/orders/admin/{id}/confirm/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.ConfirmOrder.post` |
| POST | `/api/v1/orders/admin/{id}/deliver/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.DeliverOrder.post` |
| GET | `/api/v1/orders/admin/{id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.AdminOrderHistory.get` |
| POST | `/api/v1/orders/admin/{id}/pack/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.PackOrder.post` |
| POST | `/api/v1/orders/admin/{id}/process/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.ProcessOrder.post` |
| POST | `/api/v1/orders/admin/{id}/ship/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer, HasDynamicPermission | `orders.admin_views.ShipOrder.post` |
| GET | `/api/v1/orders/marketplace/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.marketplace_views.CustomerMarketplaceOrderListCreateView.get` |
| POST | `/api/v1/orders/marketplace/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.marketplace_views.CustomerMarketplaceOrderListCreateView.post` |
| GET | `/api/v1/orders/marketplace/invoices/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.list` |
| GET | `/api/v1/orders/marketplace/invoices/{invoice_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.retrieve` |
| GET | `/api/v1/orders/marketplace/invoices/{invoice_id}/download/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.download` |
| GET | `/api/v1/orders/marketplace/invoices/{invoice_id}/items/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.items` |
| GET | `/api/v1/orders/marketplace/returns/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerListReturnView.get` |
| POST | `/api/v1/orders/marketplace/returns/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerListReturnView.post` |
| GET | `/api/v1/orders/marketplace/returns/eligibility/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerEligibilityReturnView.get` |
| GET | `/api/v1/orders/marketplace/returns/reasons/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerReasonsReturnView.get` |
| GET | `/api/v1/orders/marketplace/returns/returnable-items/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerReturnableItemsReturnView.get` |
| GET | `/api/v1/orders/marketplace/returns/{return_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerDetailReturnView.get` |
| POST | `/api/v1/orders/marketplace/returns/{return_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerCancelReturnView.post` |
| GET | `/api/v1/orders/marketplace/returns/{return_id}/evidence/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerEvidenceReturnView.get` |
| POST | `/api/v1/orders/marketplace/returns/{return_id}/evidence/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerEvidenceReturnView.post` |
| GET | `/api/v1/orders/marketplace/returns/{return_id}/evidence/{evidence_id}/download/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerDownloadEvidenceReturnView.get` |
| GET | `/api/v1/orders/marketplace/returns/{return_id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerHistoryReturnView.get` |
| GET | `/api/v1/orders/marketplace/returns/{return_id}/tracking/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.CustomerTrackingReturnView.get` |
| GET | `/api/v1/orders/marketplace/reviewable-items/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.review_views.Reviewable.get` |
| GET | `/api/v1/orders/marketplace/{order_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.marketplace_views.CustomerMarketplaceOrderDetailView.get` |
| POST | `/api/v1/orders/marketplace/{order_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.marketplace_views.CustomerMarketplaceOrderCancelView.post` |
| GET | `/api/v1/orders/marketplace/{order_id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.marketplace_views.CustomerMarketplaceOrderHistoryView.get` |
| GET | `/api/v1/orders/marketplace/{order_id}/suborders/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.marketplace_views.CustomerMarketplaceOrderSubOrdersView.get` |
| GET | `/api/v1/orders/{id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.views.CustomerOrderView.get` |
| POST | `/api/v1/orders/{id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.views.CustomerCancelView.post` |
| GET | `/api/v1/orders/{id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `orders.views.CustomerHistoryView.get` |
| GET | `/api/v1/payments/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Customer.list` |
| GET | `/api/v1/payments/admin/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.list` |
| GET | `/api/v1/payments/admin/refunds/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.list` |
| POST | `/api/v1/payments/admin/refunds/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.create` |
| GET | `/api/v1/payments/admin/refunds/{id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.retrieve` |
| POST | `/api/v1/payments/admin/refunds/{id}/approve/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.approve` |
| POST | `/api/v1/payments/admin/refunds/{id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.cancel` |
| POST | `/api/v1/payments/admin/refunds/{id}/execute/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.execute` |
| POST | `/api/v1/payments/admin/refunds/{id}/reconcile/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.reconcile` |
| POST | `/api/v1/payments/admin/refunds/{id}/reject/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.AdminRefunds.reject` |
| GET | `/api/v1/payments/admin/webhooks/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Events.list` |
| GET | `/api/v1/payments/admin/webhooks/{id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Events.retrieve` |
| POST | `/api/v1/payments/admin/webhooks/{id}/retry/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Events.retry` |
| GET | `/api/v1/payments/admin/{id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.retrieve` |
| GET | `/api/v1/payments/admin/{id}/cod/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.cod` |
| POST | `/api/v1/payments/admin/{id}/cod/dispute/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.dispute` |
| POST | `/api/v1/payments/admin/{id}/cod/reconcile/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.remit` |
| POST | `/api/v1/payments/admin/{id}/cod/record/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.record` |
| POST | `/api/v1/payments/admin/{id}/cod/reject/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.reject` |
| POST | `/api/v1/payments/admin/{id}/cod/verify/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.verify` |
| POST | `/api/v1/payments/admin/{id}/reconcile/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.reconcile` |
| POST | `/api/v1/payments/admin/{id}/recover/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Admin.recover` |
| POST | `/api/v1/payments/initiate/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Customer.initiate` |
| POST | `/api/v1/payments/marketplace/initiate/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.marketplace_views.CustomerMarketplacePaymentInitiateView.post` |
| GET | `/api/v1/payments/marketplace/{order_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.marketplace_views.CustomerMarketplacePaymentDetailView.get` |
| POST | `/api/v1/payments/marketplace/{order_id}/cod-authorize/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.marketplace_views.CustomerMarketplaceCODAuthorizeView.post` |
| POST | `/api/v1/payments/marketplace/{order_id}/verify/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.marketplace_views.CustomerMarketplacePaymentVerifyView.post` |
| GET | `/api/v1/payments/refunds/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.CustomerRefunds.list` |
| GET | `/api/v1/payments/refunds/{id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.refund_api.CustomerRefunds.retrieve` |
| POST | `/api/v1/payments/webhooks/razorpay/` | NOT_TESTED | Yes | — | AllowAny | `payments.views.RazorpayWebhookView.post` |
| GET | `/api/v1/payments/{id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Customer.retrieve` |
| POST | `/api/v1/payments/{id}/retry/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Customer.retry` |
| POST | `/api/v1/payments/{id}/verify/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `payments.api.Customer.verify` |
| GET | `/api/v1/promotions/` | PASS | Yes | Docker 200 → 200 (module, name, status) | AllowAny | `promotions.views.PromotionsIndexView.get` |
| POST | `/api/v1/promotions/marketplace/preview/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `promotions.marketplace_views.CustomerCouponPreviewView.post` |
| GET | `/api/v1/reports/` | NOT_TESTED | Yes | — | AllowAny | `reports.views.ReportsIndexView.get` |
| GET | `/api/v1/shipping/` | PASS | Yes | Docker 200 → 200 (module, name, status) | AllowAny | `shipping.views.ShippingIndexView.get` |
| POST | `/api/v1/shipping/available-methods/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `shipping.views.ShippingAvailableMethodsView.post` |
| GET | `/api/v1/shipping/marketplace/shipments/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `shipping.fulfillment_views.CustomerShipmentListView.get` |
| GET | `/api/v1/shipping/marketplace/shipments/{shipment_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `shipping.fulfillment_views.CustomerShipmentDetailView.get` |
| GET | `/api/v1/shipping/marketplace/shipments/{shipment_id}/tracking/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `shipping.fulfillment_views.CustomerShipmentTrackingView.get` |
| GET | `/api/v1/shipping/methods/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingMethodViewSet.list` |
| POST | `/api/v1/shipping/methods/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingMethodViewSet.create` |
| GET | `/api/v1/shipping/methods/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingMethodViewSet.retrieve` |
| PATCH | `/api/v1/shipping/methods/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingMethodViewSet.partial_update` |
| PUT | `/api/v1/shipping/methods/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingMethodViewSet.update` |
| POST | `/api/v1/shipping/methods/{pk}/activate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingMethodViewSet.activate` |
| POST | `/api/v1/shipping/methods/{pk}/deactivate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingMethodViewSet.deactivate` |
| POST | `/api/v1/shipping/quote/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `shipping.views.ShippingQuoteView.post` |
| GET | `/api/v1/shipping/rates/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingRateViewSet.list` |
| POST | `/api/v1/shipping/rates/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingRateViewSet.create` |
| GET | `/api/v1/shipping/rates/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingRateViewSet.retrieve` |
| PATCH | `/api/v1/shipping/rates/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingRateViewSet.partial_update` |
| PUT | `/api/v1/shipping/rates/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingRateViewSet.update` |
| POST | `/api/v1/shipping/rates/{pk}/activate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingRateViewSet.activate` |
| POST | `/api/v1/shipping/rates/{pk}/deactivate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingRateViewSet.deactivate` |
| POST | `/api/v1/shipping/serviceability/` | NOT_TESTED | Yes | — | AllowAny | `shipping.views.ShippingServiceabilityView.post` |
| GET | `/api/v1/shipping/zone-rules/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneRuleViewSet.list` |
| POST | `/api/v1/shipping/zone-rules/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneRuleViewSet.create` |
| GET | `/api/v1/shipping/zone-rules/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneRuleViewSet.retrieve` |
| PATCH | `/api/v1/shipping/zone-rules/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneRuleViewSet.partial_update` |
| PUT | `/api/v1/shipping/zone-rules/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneRuleViewSet.update` |
| POST | `/api/v1/shipping/zone-rules/{pk}/activate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneRuleViewSet.activate` |
| POST | `/api/v1/shipping/zone-rules/{pk}/deactivate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneRuleViewSet.deactivate` |
| GET | `/api/v1/shipping/zones/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneViewSet.list` |
| POST | `/api/v1/shipping/zones/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneViewSet.create` |
| GET | `/api/v1/shipping/zones/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneViewSet.retrieve` |
| PATCH | `/api/v1/shipping/zones/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneViewSet.partial_update` |
| PUT | `/api/v1/shipping/zones/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneViewSet.update` |
| POST | `/api/v1/shipping/zones/{pk}/activate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneViewSet.activate` |
| POST | `/api/v1/shipping/zones/{pk}/deactivate/` | NOT_TESTED | Yes | — | IsAuthenticated, HasShippingPermission | `shipping.views.ShippingZoneViewSet.deactivate` |
| GET | `/api/v1/store/config/` | NOT_TESTED | Yes | — | IsAuthenticated | `store.views.StoreConfigView.get` |
| PATCH | `/api/v1/store/config/` | NOT_TESTED | Yes | — | IsAuthenticated | `store.views.StoreConfigView.patch` |
| PUT | `/api/v1/store/config/` | NOT_TESTED | Yes | — | IsAuthenticated | `store.views.StoreConfigView.put` |
| GET | `/api/v1/store/profile/` | NOT_TESTED | Yes | — | IsAuthenticated | `store.views.StoreProfileView.get` |
| PATCH | `/api/v1/store/profile/` | NOT_TESTED | Yes | — | IsAuthenticated | `store.views.StoreProfileView.patch` |
| PUT | `/api/v1/store/profile/` | NOT_TESTED | Yes | — | IsAuthenticated | `store.views.StoreProfileView.put` |
| GET | `/api/v1/store/public/` | PASS | Yes | Docker 200 → 200 (config, profile) | AllowAny | `store.views.StorePublicView.get` |
| GET | `/api/v1/tenants/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.TenantListCreateView.get` |
| POST | `/api/v1/tenants/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.TenantListCreateView.post` |
| GET | `/api/v1/tenants/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.TenantDetailView.get` |
| PATCH | `/api/v1/tenants/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.TenantDetailView.patch` |
| PUT | `/api/v1/tenants/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.TenantDetailView.put` |
| GET | `/api/v1/tenants/{tenant_id}/domains/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.DomainListCreateView.get` |
| POST | `/api/v1/tenants/{tenant_id}/domains/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.DomainListCreateView.post` |
| DELETE | `/api/v1/tenants/{tenant_id}/domains/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.DomainDetailView.delete` |
| GET | `/api/v1/tenants/{tenant_id}/domains/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.DomainDetailView.get` |
| PATCH | `/api/v1/tenants/{tenant_id}/domains/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.DomainDetailView.patch` |
| PUT | `/api/v1/tenants/{tenant_id}/domains/{pk}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsPlatformSuperAdmin | `tenants.views.DomainDetailView.put` |
| GET | `/api/v1/tenants/{tenant_id}/settings/` | NOT_TESTED | Yes | — | IsAuthenticated | `tenants.views.StoreSettingsDetailView.get` |
| PATCH | `/api/v1/tenants/{tenant_id}/settings/` | NOT_TESTED | Yes | — | IsAuthenticated | `tenants.views.StoreSettingsDetailView.patch` |
| PUT | `/api/v1/tenants/{tenant_id}/settings/` | NOT_TESTED | Yes | — | IsAuthenticated | `tenants.views.StoreSettingsDetailView.put` |
| GET | `/api/v1/vendor/analytics/customers/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `reports.vendor_analytics_views.Customers.get` |
| GET | `/api/v1/vendor/analytics/inventory/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `reports.vendor_analytics_views.Inventory.get` |
| GET | `/api/v1/vendor/analytics/orders/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `reports.vendor_analytics_views.Orders.get` |
| GET | `/api/v1/vendor/analytics/returns/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `reports.vendor_analytics_views.Returns.get` |
| GET | `/api/v1/vendor/analytics/sales/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `reports.vendor_analytics_views.Sales.get` |
| GET | `/api/v1/vendor/analytics/summary/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `reports.vendor_analytics_views.Summary.get` |
| GET | `/api/v1/vendor/analytics/top-products/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `reports.vendor_analytics_views.Products.get` |
| GET | `/api/v1/vendor/coupons/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorCouponOwner | `promotions.marketplace_views.VendorCouponListCreateView.get` |
| POST | `/api/v1/vendor/coupons/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorCouponOwner | `promotions.marketplace_views.VendorCouponListCreateView.post` |
| GET | `/api/v1/vendor/coupons/summary/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorCouponOwner | `promotions.marketplace_views.VendorCouponSummaryView.get` |
| GET | `/api/v1/vendor/coupons/{coupon_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorCouponOwner | `promotions.marketplace_views.VendorCouponDetailUpdateView.get` |
| PATCH | `/api/v1/vendor/coupons/{coupon_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorCouponOwner | `promotions.marketplace_views.VendorCouponDetailUpdateView.patch` |
| POST | `/api/v1/vendor/coupons/{coupon_id}/activate/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorCouponOwner | `promotions.marketplace_views.VendorCouponActivateView.post` |
| POST | `/api/v1/vendor/coupons/{coupon_id}/deactivate/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorCouponOwner | `promotions.marketplace_views.VendorCouponDeactivateView.post` |
| GET | `/api/v1/vendor/customers/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.vendor_customer_views.CustomerList.get` |
| GET | `/api/v1/vendor/customers/{customer_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.vendor_customer_views.CustomerDetail.get` |
| GET | `/api/v1/vendor/customers/{customer_id}/orders/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.vendor_customer_views.CustomerHistory.get` |
| GET | `/api/v1/vendor/inventory/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryListCreateView.get` |
| POST | `/api/v1/vendor/inventory/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryListCreateView.post` |
| GET | `/api/v1/vendor/inventory/offers/{offer_id}/availability/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorOfferAvailabilityView.get` |
| GET | `/api/v1/vendor/inventory/{inventory_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryDetailView.get` |
| PATCH | `/api/v1/vendor/inventory/{inventory_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryDetailView.patch` |
| POST | `/api/v1/vendor/inventory/{inventory_id}/adjust/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryAdjustView.post` |
| POST | `/api/v1/vendor/inventory/{inventory_id}/damage/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryDamageView.post` |
| GET | `/api/v1/vendor/inventory/{inventory_id}/movements/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryMovementsView.get` |
| GET | `/api/v1/vendor/inventory/{inventory_id}/reservations/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryReservationsView.get` |
| POST | `/api/v1/vendor/inventory/{inventory_id}/stock-in/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryStockInView.post` |
| POST | `/api/v1/vendor/inventory/{inventory_id}/stock-out/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForInventory | `inventory.offer_views.VendorInventoryStockOutView.post` |
| GET | `/api/v1/vendor/invoices/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.list` |
| GET | `/api/v1/vendor/invoices/{invoice_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.retrieve` |
| GET | `/api/v1/vendor/invoices/{invoice_id}/download/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.download` |
| GET | `/api/v1/vendor/invoices/{invoice_id}/items/` | NOT_TESTED | Yes | — | IsAuthenticated, InvoiceAccess | `orders.invoice_views.ScopedInvoices.items` |
| GET | `/api/v1/vendor/notification-preferences/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.notification_preference_views.VendorNotificationPreferencesView.get` |
| PATCH | `/api/v1/vendor/notification-preferences/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.notification_preference_views.VendorNotificationPreferencesView.patch` |
| GET | `/api/v1/vendor/offers/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferListCreateView.get` |
| POST | `/api/v1/vendor/offers/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferListCreateView.post` |
| GET | `/api/v1/vendor/offers/masters/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorMasterSearchView.get` |
| GET | `/api/v1/vendor/offers/masters/{product_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorMasterDetailView.get` |
| GET | `/api/v1/vendor/offers/masters/{product_id}/variants/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorMasterVariantsView.get` |
| GET | `/api/v1/vendor/offers/{offer_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferDetailView.get` |
| PATCH | `/api/v1/vendor/offers/{offer_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferDetailView.patch` |
| POST | `/api/v1/vendor/offers/{offer_id}/deactivate/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferDeactivateView.post` |
| GET | `/api/v1/vendor/offers/{offer_id}/history/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferHistoryView.get` |
| GET | `/api/v1/vendor/offers/{offer_id}/price-history/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferPriceHistoryView.get` |
| GET | `/api/v1/vendor/offers/{offer_id}/prices/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferPriceListCreateView.get` |
| POST | `/api/v1/vendor/offers/{offer_id}/prices/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferPriceListCreateView.post` |
| GET | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferPriceDetailView.get` |
| PATCH | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferPriceDetailView.patch` |
| POST | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/activate/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferPriceActivateView.post` |
| GET | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/bulk-tiers/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferBulkTiersView.get` |
| PUT | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/bulk-tiers/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferBulkTiersView.put` |
| POST | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/deactivate/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferPriceDeactivateView.post` |
| POST | `/api/v1/vendor/offers/{offer_id}/reactivate/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferReactivateView.post` |
| POST | `/api/v1/vendor/offers/{offer_id}/resubmit/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferResubmitView.post` |
| POST | `/api/v1/vendor/offers/{offer_id}/submit/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferSubmitView.post` |
| POST | `/api/v1/vendor/offers/{offer_id}/withdraw/` | NOT_TESTED | Yes | — | IsActiveVendorOwnerForOffers | `catalog.offer_views.VendorOfferWithdrawView.post` |
| GET | `/api/v1/vendor/orders/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.marketplace_views.VendorSubOrderListView.get` |
| GET | `/api/v1/vendor/orders/{suborder_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.marketplace_views.VendorSubOrderDetailView.get` |
| POST | `/api/v1/vendor/orders/{suborder_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.marketplace_views.VendorSubOrderCancelView.post` |
| GET | `/api/v1/vendor/orders/{suborder_id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.marketplace_views.VendorSubOrderHistoryView.get` |
| GET | `/api/v1/vendor/orders/{suborder_id}/items/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.marketplace_views.VendorSubOrderItemsView.get` |
| POST | `/api/v1/vendor/orders/{suborder_id}/transition/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.marketplace_views.VendorSubOrderTransitionView.post` |
| GET | `/api/v1/vendor/profile-picture/` | NOT_TESTED | Yes | — | IsActiveVendorMember | `vendors.profile_picture_views.VendorProfilePictureView.get` |
| GET | `/api/v1/vendor/returns/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.VendorListReturnView.get` |
| GET | `/api/v1/vendor/returns/{return_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.VendorDetailReturnView.get` |
| GET | `/api/v1/vendor/returns/{return_id}/history/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.VendorHistoryReturnView.get` |
| GET | `/api/v1/vendor/returns/{return_id}/items/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.VendorItemsReturnView.get` |
| GET | `/api/v1/vendor/returns/{return_id}/tracking/` | NOT_TESTED | Yes | — | IsAuthenticated, ReturnAccess | `orders.return_views.VendorTrackingReturnView.get` |
| GET | `/api/v1/vendor/reviews/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.review_views.SellerList.get` |
| GET | `/api/v1/vendor/reviews/summary/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.review_views.SellerSummary.get` |
| GET | `/api/v1/vendor/reviews/{review_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.review_views.SellerDetail.get` |
| PATCH | `/api/v1/vendor/reviews/{review_id}/reply/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.review_views.SellerReply.patch` |
| POST | `/api/v1/vendor/reviews/{review_id}/reply/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorOrderOwner | `orders.review_views.SellerReply.post` |
| GET | `/api/v1/vendor/shipments/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentListCreateView.get` |
| POST | `/api/v1/vendor/shipments/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentListCreateView.post` |
| GET | `/api/v1/vendor/shipments/{shipment_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentDetailView.get` |
| POST | `/api/v1/vendor/shipments/{shipment_id}/assign-tracking/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentAssignTrackingView.post` |
| POST | `/api/v1/vendor/shipments/{shipment_id}/cancel/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentCancelView.post` |
| POST | `/api/v1/vendor/shipments/{shipment_id}/ready/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentReadyView.post` |
| GET | `/api/v1/vendor/shipments/{shipment_id}/tracking/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentTrackingView.get` |
| POST | `/api/v1/vendor/shipments/{shipment_id}/transition/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveVendorShipmentOwner | `shipping.fulfillment_views.VendorShipmentTransitionView.post` |
| GET | `/api/v1/vendor/store-profile/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreProfileView.get` |
| PATCH | `/api/v1/vendor/store-profile/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreProfileView.patch` |
| DELETE | `/api/v1/vendor/store-profile/banner/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreBannerView.delete` |
| GET | `/api/v1/vendor/store-profile/banner/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreBannerView.get` |
| POST | `/api/v1/vendor/store-profile/banner/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreBannerView.post` |
| GET | `/api/v1/vendor/store-profile/banner/content/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreBannerContentView.get` |
| DELETE | `/api/v1/vendor/store-profile/logo/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreLogoView.delete` |
| GET | `/api/v1/vendor/store-profile/logo/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreLogoView.get` |
| POST | `/api/v1/vendor/store-profile/logo/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreLogoView.post` |
| GET | `/api/v1/vendor/store-profile/logo/content/` | NOT_DEPLOYED | No | — | IsActiveVendorOwner | `vendors.store_profile_views.VendorStoreLogoContentView.get` |
| GET | `/api/v1/vendors/` | NOT_TESTED | Yes | — | AllowAny | `vendors.views.VendorsIndexView.get` |
| POST | `/api/v1/vendors/agreements/accept/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.AcceptSellerAgreementView.post` |
| GET | `/api/v1/vendors/agreements/current/` | NOT_TESTED | Yes | — | IsEligibleAuthenticatedUser | `vendors.views.CurrentSellerAgreementView.get` |
| GET | `/api/v1/vendors/agreements/status/` | NOT_TESTED | Yes | — | IsActiveVendorMember | `vendors.views.SellerAgreementStatusView.get` |
| GET | `/api/v1/vendors/eligibility/` | NOT_TESTED | Yes | — | IsActiveVendorMember | `vendors.views.VendorEligibilityView.get` |
| GET | `/api/v1/vendors/kyc/bank-account/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.BankAccountView.get` |
| PATCH | `/api/v1/vendors/kyc/bank-account/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.BankAccountView.patch` |
| POST | `/api/v1/vendors/kyc/bank-account/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.BankAccountView.post` |
| GET | `/api/v1/vendors/kyc/bank-account/status/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.BankStatusView.get` |
| POST | `/api/v1/vendors/kyc/bank-account/submit-verification/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.BankVerificationView.post` |
| GET | `/api/v1/vendors/kyc/current/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCCurrentView.get` |
| GET | `/api/v1/vendors/kyc/documents/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCDocumentsView.get` |
| POST | `/api/v1/vendors/kyc/documents/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCDocumentsView.post` |
| GET | `/api/v1/vendors/kyc/documents/{document_id}/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCDocumentView.get` |
| POST | `/api/v1/vendors/kyc/documents/{document_id}/replace/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCReplaceView.post` |
| PATCH | `/api/v1/vendors/kyc/draft/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCDraftView.patch` |
| POST | `/api/v1/vendors/kyc/draft/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCDraftView.post` |
| GET | `/api/v1/vendors/kyc/history/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCHistoryView.get` |
| POST | `/api/v1/vendors/kyc/resubmit/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCResubmitView.post` |
| GET | `/api/v1/vendors/kyc/status/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCStatusView.get` |
| POST | `/api/v1/vendors/kyc/submit/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCSubmitView.post` |
| POST | `/api/v1/vendors/kyc/withdraw/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.KYCWithdrawView.post` |
| GET | `/api/v1/vendors/me/` | NOT_TESTED | Yes | — | IsAuthenticated | `vendors.views.VendorProfileView.get` |
| PATCH | `/api/v1/vendors/me/` | NOT_TESTED | Yes | — | IsAuthenticated | `vendors.views.VendorProfileView.patch` |
| GET | `/api/v1/vendors/members/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.VendorMemberListCreateView.get` |
| POST | `/api/v1/vendors/members/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.VendorMemberListCreateView.post` |
| POST | `/api/v1/vendors/members/{membership_id}/revoke/` | NOT_TESTED | Yes | — | IsActiveVendorOwner | `vendors.views.VendorMemberRevokeView.post` |
| GET | `/api/v1/vendors/onboarding-progress/` | NOT_TESTED | Yes | — | IsActiveVendorMember | `vendors.views.VendorOnboardingProgressView.get` |
| POST | `/api/v1/vendors/register/` | POLICY_BLOCKED | Yes | Isolated 401 → 401 (detail); Isolated 400 → 400 (unexpected_fields); Isolated 503 → 503 (code, detail) | IsEligibleAuthenticatedUser | `vendors.views.VendorRegisterView.post` |
| GET | `/api/v1/vendors/warehouses/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.WarehouseCollectionView.get` |
| POST | `/api/v1/vendors/warehouses/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.WarehouseCollectionView.post` |
| GET | `/api/v1/vendors/warehouses/default-pickup/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.DefaultPickupView.get` |
| GET | `/api/v1/vendors/warehouses/default-return/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.DefaultReturnView.get` |
| GET | `/api/v1/vendors/warehouses/{warehouse_id}/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.WarehouseDetailView.get` |
| PATCH | `/api/v1/vendors/warehouses/{warehouse_id}/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.WarehouseDetailView.patch` |
| POST | `/api/v1/vendors/warehouses/{warehouse_id}/deactivate/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.WarehouseDeactivateView.post` |
| GET | `/api/v1/vendors/warehouses/{warehouse_id}/documents/` | NOT_DEPLOYED | No | — | ? | `warehouses.views.WarehouseDocumentsCapabilityView.get` |
| POST | `/api/v1/vendors/warehouses/{warehouse_id}/replace/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.WarehouseReplaceView.post` |
| POST | `/api/v1/vendors/warehouses/{warehouse_id}/set-default-pickup/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.SetDefaultPickupView.post` |
| POST | `/api/v1/vendors/warehouses/{warehouse_id}/set-default-return/` | NOT_TESTED | Yes | — | WarehousePermission | `warehouses.views.SetDefaultReturnView.post` |
| GET | `/api/v1/warehouses/` | NOT_TESTED | Yes | — | AllowAny | `warehouses.views.WarehousesIndexView.get` |
| GET | `/api/v1/wishlist/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.WishlistView.get` |
| POST | `/api/v1/wishlist/items/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.WishlistItemsView.post` |
| DELETE | `/api/v1/wishlist/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.WishlistItemDetailView.delete` |
| POST | `/api/v1/wishlist/items/{item_id}/move-to-cart/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.views.WishlistMoveToCartView.post` |
| GET | `/api/v1/wishlist/marketplace/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceWishlistView.get` |
| POST | `/api/v1/wishlist/marketplace/items/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceWishlistItemsAddView.post` |
| DELETE | `/api/v1/wishlist/marketplace/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceWishlistItemDetailView.delete` |
| PATCH | `/api/v1/wishlist/marketplace/items/{item_id}/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceWishlistItemDetailView.patch` |
| POST | `/api/v1/wishlist/marketplace/items/{item_id}/move-to-cart/` | NOT_TESTED | Yes | — | IsAuthenticated, IsActiveCustomer | `cart.marketplace_views.MarketplaceWishlistMoveToCartView.post` |
