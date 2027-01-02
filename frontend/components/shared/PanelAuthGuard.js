"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { apiRequest, logout } from "../../lib/api";

const NON_ADMIN_ROLE_CODES = new Set([
  "customer",
  "vendor",
  "vendor_staff",
]);

function hasAdminAccess(data) {
  if (!data || typeof data !== "object") return false;
  if (data.is_superuser === true) return true;
  if (Array.isArray(data.permissions) && data.permissions.length > 0) {
    return true;
  }
  const roles = Array.isArray(data.roles) ? data.roles : [];
  return roles.some((role) => {
    const code = String(role?.code || "").toLowerCase();
    return code && !NON_ADMIN_ROLE_CODES.has(code);
  });
}

function hasSuperAdminAccess(data) {
  return Boolean(data && typeof data === "object" && data.is_superuser === true);
}

export default function PanelAuthGuard({ area, children }) {
  const router = useRouter();
  const pathname = usePathname();
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    let active = true;

    const redirectToLogin = () => {
      const fallback =
        area === "super-admin"
          ? "/super-admin"
          : area === "admin"
            ? "/admin"
            : "/seller";
      const target = pathname || fallback;
      router.replace(`/login?redirect=${encodeURIComponent(target)}`);
    };

    const token =
      typeof window !== "undefined"
        ? localStorage.getItem("styla_access_token")
        : null;

    if (!token) {
      redirectToLogin();
      return () => {
        active = false;
      };
    }

    // Allow authenticated customers to open /seller/registration before they have a vendor profile.
    const isSellerRegistration =
      area === "seller" &&
      (pathname === "/seller/registration" ||
        pathname?.startsWith("/seller/registration/"));

    const endpoint =
      area === "admin" || area === "super-admin"
        ? "authorization/me/permissions/"
        : isSellerRegistration
          ? "accounts/profile/"
          : "vendors/me/";

    apiRequest(endpoint, {
      method: "GET",
      authenticated: true,
    })
      .then((data) => {
        if (!active) return;

        if (area === "super-admin" && !hasSuperAdminAccess(data)) {
          redirectToLogin();
          return;
        }

        if (area === "admin" && !hasAdminAccess(data)) {
          redirectToLogin();
          return;
        }

        setStatus("authorized");
      })
      .catch((err) => {
        if (!active) return;
        if (err?.status === 401) {
          logout();
        }
        redirectToLogin();
      });

    return () => {
      active = false;
    };
  }, [area, pathname, router]);

  if (status !== "authorized") {
    const spinnerClass =
      area === "super-admin"
        ? "border-indigo-100 border-t-violet-600"
        : "border-pink-100 border-t-[#FF3F6C]";
    return (
      <div className="flex min-h-screen items-center justify-center bg-gray-50 px-4 text-sm text-gray-500">
        <div className="text-center">
          <div
            className={`mx-auto h-8 w-8 animate-spin rounded-full border-4 ${spinnerClass}`}
          />
          <p className="mt-3">Checking access...</p>
        </div>
      </div>
    );
  }

  return children;
}
