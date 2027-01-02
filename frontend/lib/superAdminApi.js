import { apiRequest } from "./api";

/**
 * @typedef {Object} Tenant
 * @property {string} id
 * @property {string} name
 * @property {string} slug
 * @property {"active"|"suspended"|"inactive"} status
 * @property {string} created_at
 * @property {string} updated_at
 */

/**
 * @typedef {Object} TenantDomain
 * @property {number} id
 * @property {string} domain
 * @property {boolean} is_primary
 * @property {boolean} is_verified
 */

/**
 * @typedef {Object} StubListResult
 * @property {boolean} pending
 * @property {string} endpoint
 * @property {number} count
 * @property {Array<Record<string, any>>} results
 * @property {string} note
 */

const asList = (res) => {
  if (Array.isArray(res)) return res;
  if (Array.isArray(res?.results)) return res.results;
  return [];
};

// -------------------- LIVE TENANT APIS --------------------

/** @returns {Promise<Tenant[]>} */
export async function listTenants() {
  const res = await apiRequest("tenants/", { method: "GET", authenticated: true });
  return asList(res);
}

/**
 * @param {{
 *   name: string,
 *   slug: string,
 *   owner_email: string,
 *   owner_first_name: string,
 *   owner_last_name?: string,
 *   owner_phone?: string,
 *   owner_password?: string,
 * }} payload
 * @returns {Promise<Tenant>}
 */
export async function createTenant(payload) {
  return apiRequest("tenants/", {
    method: "POST",
    authenticated: true,
    body: payload,
  });
}

/**
 * @param {string} tenantId
 * @param {Partial<Pick<Tenant, "name" | "slug" | "status">>} payload
 * @returns {Promise<Tenant>}
 */
export async function updateTenant(tenantId, payload) {
  return apiRequest(`tenants/${encodeURIComponent(tenantId)}/`, {
    method: "PATCH",
    authenticated: true,
    body: payload,
  });
}

/**
 * @param {string} tenantId
 * @returns {Promise<TenantDomain[]>}
 */
export async function listTenantDomains(tenantId) {
  const res = await apiRequest(
    `tenants/${encodeURIComponent(tenantId)}/domains/`,
    { method: "GET", authenticated: true }
  );
  return asList(res);
}

/**
 * @param {string} tenantId
 * @param {{ domain: string, is_primary?: boolean }} payload
 * @returns {Promise<TenantDomain>}
 */
export async function addTenantDomain(tenantId, payload) {
  return apiRequest(`tenants/${encodeURIComponent(tenantId)}/domains/`, {
    method: "POST",
    authenticated: true,
    body: payload,
  });
}

/**
 * @param {string} tenantId
 * @param {number} domainId
 * @param {{ domain?: string, is_primary?: boolean }} payload
 * @returns {Promise<TenantDomain>}
 */
export async function updateTenantDomain(tenantId, domainId, payload) {
  return apiRequest(
    `tenants/${encodeURIComponent(tenantId)}/domains/${encodeURIComponent(domainId)}/`,
    { method: "PATCH", authenticated: true, body: payload }
  );
}

/**
 * @param {string} tenantId
 * @param {number} domainId
 */
export async function deleteTenantDomain(tenantId, domainId) {
  return apiRequest(
    `tenants/${encodeURIComponent(tenantId)}/domains/${encodeURIComponent(domainId)}/`,
    { method: "DELETE", authenticated: true }
  );
}

// -------------------- PENDING BACKEND STUBS --------------------

/**
 * @param {string} endpoint
 * @param {string} note
 * @returns {Promise<StubListResult>}
 */
async function callPendingListStub(endpoint, note) {
  try {
    const res = await apiRequest(endpoint, { method: "GET", authenticated: true });
    const results = asList(res);
    return {
      pending: false,
      endpoint,
      count: typeof res?.count === "number" ? res.count : results.length,
      results,
      note: "",
    };
  } catch (err) {
    if (err?.status === 404 || err?.status === 405 || err?.status === 501) {
      return { pending: true, endpoint, count: 0, results: [], note };
    }
    throw err;
  }
}

/** @returns {Promise<StubListResult>} */
export function fetchPlansStub() {
  return callPendingListStub(
    "platform/plans/",
    "Backend SaaS Plans API (/api/v1/platform/plans/) is not yet implemented."
  );
}

/** @returns {Promise<StubListResult>} */
export function fetchSubscriptionsStub() {
  return callPendingListStub(
    "platform/subscriptions/",
    "Backend SaaS Subscriptions API (/api/v1/platform/subscriptions/) is not yet implemented."
  );
}

/**
 * @param {{ search?: string, action?: string }} [filters]
 * @returns {Promise<StubListResult>}
 */
export function fetchAuditEventsStub(filters = {}) {
  const qs = new URLSearchParams();
  if (filters.search) qs.set("search", filters.search);
  if (filters.action) qs.set("action", filters.action);
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return callPendingListStub(
    `platform/audit-events/${query}`,
    "Backend Platform Audit Log API (/api/v1/platform/audit-events/) is not yet implemented."
  );
}

/**
 * @param {{ status?: string, severity?: string }} [filters]
 * @returns {Promise<StubListResult>}
 */
export function fetchIncidentsStub(filters = {}) {
  const qs = new URLSearchParams();
  if (filters.status) qs.set("status", filters.status);
  if (filters.severity) qs.set("severity", filters.severity);
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return callPendingListStub(
    `platform/incidents/${query}`,
    "Backend Platform Incidents API (/api/v1/platform/incidents/) is not yet implemented."
  );
}

/**
 * DNS / SSL verification endpoint is pending on the backend.
 * @param {string} tenantId
 * @param {number} domainId
 */
export async function verifyDomainSslStub(tenantId, domainId) {
  return apiRequest(
    `tenants/${encodeURIComponent(tenantId)}/domains/${encodeURIComponent(domainId)}/verify/`,
    { method: "POST", authenticated: true, body: {} }
  );
}
