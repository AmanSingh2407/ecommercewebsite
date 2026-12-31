# Confirmed backend bugs

Is audit mein ab tak koi application bug confirm nahi hua. Is finding ka scope executed cases tak hai.

| Observation | Classification | Evidence and source |
| --- | --- | --- |
| Invalid credentials return HTTP 400 with `non_field_errors` | Expected validation | `CustomTokenObtainPairSerializer.validate` raises DRF `ValidationError` in [accounts/serializers.py](../../backend/accounts/serializers.py). The initial HTTP harness expected 401 and was corrected. |
| Marketplace product list returns HTTP 404 with `MARKETPLACE_DISABLED` | Feature gated | Docker flag is off. The catalog guard is in [catalog/offer_views.py](../../backend/catalog/offer_views.py). |
| Seller registration requires a configured commission policy | Configuration blocker | `VendorRegisterView.post` and `register_vendor` fail closed without a configured default. Use an approved value before retesting. [View](../../backend/vendors/views.py) · [Service](../../backend/vendors/services.py) |
| Workspace and Docker differ by 20 registered operations and six migrations | Deployment drift | Exact route differences are marked in the [matrix](api_test_case_matrix.md). See the [report](api_testing_report.md) for the deployment plan. |
| Windows sandbox denied initial local PostgreSQL startup | Infrastructure issue, recovered | `initdb` and `pg_ctl` reported restricted-token errors. Running a disposable cluster with approved process permissions worked. |

Application source changes proposed or made for confirmed defects — none. Retest the workflow blockers after the corresponding environment prerequisites are available.
