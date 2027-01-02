import { apiRequest } from "./api";

export const hasAuthToken = () =>
  typeof window !== "undefined" &&
  Boolean(localStorage.getItem("styla_access_token"));

export function extractMarketplaceList(response) {
  const data = response?.data ?? response;
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.results)) return data.results;
  if (Array.isArray(data?.items)) return data.items;
  if (Array.isArray(data?.offers)) return data.offers;
  return [];
}

/**
 * Resolves the active VendorOffer ID for a master product (and optional variant)
 * using the public marketplace offers endpoint.
 */
export async function resolveProductOfferId(productId, variantId = null, currency = "INR") {
  if (!productId) {
    throw new Error("Product ID is missing.");
  }

  const query = new URLSearchParams({ currency });
  if (variantId) {
    query.set("variant_id", String(variantId));
  }

  const response = await apiRequest(
    `catalog/marketplace/products/${encodeURIComponent(productId)}/offers/?${query.toString()}`,
    { method: "GET", authenticated: false }
  );

  const offers = extractMarketplaceList(response);

  const match =
    offers.find((o) => o?.offer_id && o.is_catalog_eligible !== false && o.stock_availability?.in_stock !== false) ||
    offers.find((o) => o?.offer_id && o.is_catalog_eligible !== false) ||
    offers.find((o) => o?.offer_id);

  if (!match?.offer_id) {
    throw new Error("No active seller offer is available for this product yet.");
  }

  return match.offer_id;
}

/**
 * Returns the primary shipping address snapshot from either a marketplace
 * order (`addresses[]`) or a legacy order (`shipping_address`).
 */
export function getOrderShippingAddress(order) {
  if (!order) return {};
  if (Array.isArray(order.addresses) && order.addresses.length > 0) {
    return (
      order.addresses.find(
        (addr) => String(addr?.address_type || "").toUpperCase() === "SHIPPING"
      ) || order.addresses[0]
    );
  }
  return order.shipping_address || order.delivery_address || order.address || {};
}

/**
 * Flattens marketplace order `suborders[].items[]` (attaching vendor info)
 * while remaining compatible with legacy `order.items[]`.
 */
export function getOrderItemsWithSeller(order) {
  if (!order) return [];

  if (Array.isArray(order.suborders) && order.suborders.length > 0) {
    return order.suborders.flatMap((suborder) => {
      const items = Array.isArray(suborder?.items) ? suborder.items : [];
      return items.map((item) => ({
        ...item,
        suborder_id: suborder.id,
        suborder_number: suborder.suborder_number,
        suborder_status: suborder.status,
        vendor_id: suborder.vendor_id,
        vendor_store_name: suborder.vendor_store_name || "",
        vendor_slug: suborder.vendor_slug || "",
      }));
    });
  }

  return order.items || order.order_items || order.line_items || order.products || [];
}

/**
 * Reads the total quantity from a marketplace or legacy cart response.
 */
export function getCartTotalCount(cartResponse) {
  const cart = cartResponse?.data ?? cartResponse;
  if (!cart) return 0;
  if (cart.total_quantity != null) return Number(cart.total_quantity) || 0;
  if (cart.total_items != null) return Number(cart.total_items) || 0;
  if (cart.item_count != null) return Number(cart.item_count) || 0;
  const items = extractMarketplaceList(cart);
  return items.reduce((sum, item) => sum + Number(item?.quantity || 0), 0);
}
