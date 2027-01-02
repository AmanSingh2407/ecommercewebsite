"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiRequest, logout } from "../lib/api";
import { getCartTotalCount, extractMarketplaceList } from "../lib/marketplace";
import Navbar from "./Navbar";
import Footer from "./Footer";

const THEME_KEY = "styla_dark";

const emptyProfile = {
  first_name: "",
  last_name: "",
  email: "",
  phone: "",
};

const emptyAddress = {
  id: "",
  address_type: "SHIPPING",
  full_name: "",
  phone: "",
  postal_code: "",
  city: "",
  state: "",
  address_line_1: "",
  address_line_2: "",
  landmark: "",
  country: "India",
  is_default: false,
};

const fullNameOf = (profile) =>
  [profile?.first_name, profile?.last_name].filter(Boolean).join(" ").trim();

export default function ProfilePage() {
  const router = useRouter();

  const [profile, setProfile] = useState(emptyProfile);
  const [addresses, setAddresses] = useState([]);
  const [wish, setWish] = useState([]);
  const [bagCount, setBagCount] = useState(0);
  const [isDark, setIsDark] = useState(false);
  const [ready, setReady] = useState(false);
  const [saving, setSaving] = useState(false);

  const [editingProfile, setEditingProfile] = useState(false);
  const [profileForm, setProfileForm] = useState(emptyProfile);

  const [showAddressForm, setShowAddressForm] = useState(false);
  const [addressForm, setAddressForm] = useState(emptyAddress);
  const [editingAddressId, setEditingAddressId] = useState(null);
  const [message, setMessage] = useState("");

  const loadAccountData = useCallback(async () => {
    const token =
      typeof window !== "undefined"
        ? localStorage.getItem("styla_access_token")
        : null;

    if (!token) {
      router.replace("/login?redirect=/profile");
      return;
    }

    try {
      const [profileData, addressData] = await Promise.all([
        apiRequest("accounts/profile/", { method: "GET", authenticated: true }),
        apiRequest("accounts/addresses/", { method: "GET", authenticated: true }),
      ]);

      const nextProfile = {
        first_name: profileData?.first_name || "",
        last_name: profileData?.last_name || "",
        email: profileData?.email || "",
        phone: profileData?.phone || "",
      };

      setProfile(nextProfile);
      setProfileForm(nextProfile);

      const addressList = extractMarketplaceList(addressData);
      setAddresses(addressList);
    } catch (error) {
      if (error?.status === 401) {
        logout();
        router.replace("/login?redirect=/profile");
        return;
      }
      console.error("Unable to load profile data:", error);
      setMessage(error?.message || "Unable to load your profile.");
    }

    // Fetch navbar counts without blocking profile display
    Promise.allSettled([
      apiRequest("wishlist/", { method: "GET", authenticated: true }),
      apiRequest("cart/marketplace/", { method: "GET", authenticated: true }),
    ]).then(([wishRes, cartRes]) => {
      if (wishRes.status === "fulfilled") {
        setWish(extractMarketplaceList(wishRes.value));
      }
      if (cartRes.status === "fulfilled") {
        setBagCount(getCartTotalCount(cartRes.value));
      }
    });

    setReady(true);
  }, [router]);

  useEffect(() => {
    try {
      setIsDark(localStorage.getItem(THEME_KEY) === "true");
    } catch {
      setIsDark(false);
    }

    loadAccountData();
  }, [loadAccountData]);

  // Theme toggle
  const toggleTheme = () => {
    setIsDark((previous) => {
      const next = !previous;
      localStorage.setItem(THEME_KEY, String(next));
      return next;
    });
  };

  // Profile form
  const handleProfileChange = (event) => {
    const { name, value } = event.target;

    setProfileForm((previous) => ({
      ...previous,
      [name]:
        name === "phone"
          ? value.replace(/[^\d+]/g, "").slice(0, 15)
          : value,
    }));
  };

  const saveProfile = async (event) => {
    event.preventDefault();
    setMessage("");

    if (!profileForm.first_name.trim()) {
      setMessage("Please enter your first name.");
      return;
    }

    try {
      setSaving(true);
      const updated = await apiRequest("accounts/profile/", {
        method: "PATCH",
        authenticated: true,
        body: {
          first_name: profileForm.first_name.trim(),
          last_name: profileForm.last_name.trim(),
          phone: profileForm.phone.trim(),
        },
      });

      const nextProfile = {
        first_name: updated?.first_name ?? profileForm.first_name.trim(),
        last_name: updated?.last_name ?? profileForm.last_name.trim(),
        email: updated?.email ?? profile.email,
        phone: updated?.phone ?? profileForm.phone.trim(),
      };

      setProfile(nextProfile);
      setProfileForm(nextProfile);
      setEditingProfile(false);
      setMessage("Profile details saved successfully.");
    } catch (error) {
      if (error?.status === 401) {
        logout();
        router.replace("/login?redirect=/profile");
        return;
      }
      setMessage(error?.message || "Unable to save profile details.");
    } finally {
      setSaving(false);
    }
  };

  // Address form
  const handleAddressChange = (event) => {
    const { name, value } = event.target;

    setAddressForm((previous) => ({
      ...previous,
      [name]:
        name === "phone" || name === "postal_code"
          ? value.replace(/\D/g, "").slice(
              0,
              name === "phone" ? 10 : 6
            )
          : value,
    }));
  };

  const openAddAddress = () => {
    setEditingAddressId(null);
    setAddressForm(emptyAddress);
    setShowAddressForm(true);
    setMessage("");
  };

  const openEditAddress = (address) => {
    setEditingAddressId(address.id);
    setAddressForm({
      id: address.id,
      address_type: address.address_type || "SHIPPING",
      full_name: address.full_name || "",
      phone: address.phone || "",
      postal_code: address.postal_code || "",
      city: address.city || "",
      state: address.state || "",
      address_line_1: address.address_line_1 || "",
      address_line_2: address.address_line_2 || "",
      landmark: address.landmark || "",
      country: address.country || "India",
      is_default: Boolean(address.is_default),
    });
    setShowAddressForm(true);
    setMessage("");
  };

  const refreshAddresses = async () => {
    const addressData = await apiRequest("accounts/addresses/", {
      method: "GET",
      authenticated: true,
    });
    setAddresses(extractMarketplaceList(addressData));
  };

  const saveAddress = async (event) => {
    event.preventDefault();
    setMessage("");

    if (!/^[6-9]\d{9}$/.test(addressForm.phone)) {
      setMessage("Enter a valid 10-digit mobile number.");
      return;
    }

    if (!/^\d{6}$/.test(addressForm.postal_code)) {
      setMessage("Enter a valid 6-digit PIN code.");
      return;
    }

    const required = [
      addressForm.full_name,
      addressForm.city,
      addressForm.state,
      addressForm.address_line_1,
    ];

    if (required.some((value) => !value.trim())) {
      setMessage("Please fill in all required address fields.");
      return;
    }

    const payload = {
      address_type: addressForm.address_type || "SHIPPING",
      full_name: addressForm.full_name.trim(),
      phone: addressForm.phone.trim(),
      postal_code: addressForm.postal_code.trim(),
      city: addressForm.city.trim(),
      state: addressForm.state.trim(),
      address_line_1: addressForm.address_line_1.trim(),
      address_line_2: addressForm.address_line_2.trim(),
      landmark: addressForm.landmark.trim(),
      country: addressForm.country.trim() || "India",
      is_default: addressForm.is_default || addresses.length === 0,
    };

    try {
      setSaving(true);
      if (editingAddressId) {
        await apiRequest(
          `accounts/addresses/${encodeURIComponent(editingAddressId)}/`,
          { method: "PATCH", authenticated: true, body: payload }
        );
      } else {
        await apiRequest("accounts/addresses/", {
          method: "POST",
          authenticated: true,
          body: payload,
        });
      }

      await refreshAddresses();
      setShowAddressForm(false);
      setAddressForm(emptyAddress);
      setEditingAddressId(null);
      setMessage("Address saved successfully.");
    } catch (error) {
      if (error?.status === 401) {
        logout();
        router.replace("/login?redirect=/profile");
        return;
      }
      setMessage(error?.message || "Unable to save address.");
    } finally {
      setSaving(false);
    }
  };

  // Delete address
  const deleteAddress = async (id) => {
    setMessage("");
    try {
      setSaving(true);
      await apiRequest(`accounts/addresses/${encodeURIComponent(id)}/`, {
        method: "DELETE",
        authenticated: true,
      });
      await refreshAddresses();
      setMessage("Address deleted.");
    } catch (error) {
      setMessage(error?.message || "Unable to delete address.");
    } finally {
      setSaving(false);
    }
  };

  // Set default address
  const makeDefault = async (id) => {
    setMessage("");
    try {
      setSaving(true);
      await apiRequest(`accounts/addresses/${encodeURIComponent(id)}/`, {
        method: "PATCH",
        authenticated: true,
        body: { is_default: true },
      });
      await refreshAddresses();
      setMessage("Default address updated.");
    } catch (error) {
      setMessage(error?.message || "Unable to update default address.");
    } finally {
      setSaving(false);
    }
  };

  if (!ready) {
    return (
      <main className="min-h-screen flex items-center justify-center bg-[#F5F5F6] dark:bg-[#030712] text-gray-500">
        Loading your profile...
      </main>
    );
  }

  const displayName = fullNameOf(profile);

  return (
    <div className={isDark ? "dark" : ""}>
      <div className="min-h-screen bg-[#F5F5F6] text-[#282C3F] transition-colors dark:bg-[#030712] dark:text-white">

        <Navbar
          cat="All"
          setCat={() => router.push("/products")}
          q=""
          setQ={() => {}}
          wishCount={wish.length}
          bagCount={bagCount}
          onBagClick={() => router.push("/cart")}
          onThemeToggle={toggleTheme}
          isDark={isDark}
        />

        <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6">

          {/* Page Heading */}
          <div className="mb-8">
            <p className="text-xs font-bold uppercase tracking-[0.2em] text-[#FF3F6C]">
              Your account
            </p>

            <h1 className="mt-2 text-2xl font-bold sm:text-3xl">
              My Profile
            </h1>

            <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
              Manage your personal information and delivery addresses.
            </p>
          </div>

          {/* Success and error messages */}
          {message && (
            <div
              role="status"
              className="mb-5 rounded-lg bg-pink-50 px-4 py-3 text-sm text-[#FF3F6C] dark:bg-pink-950/30"
            >
              {message}
            </div>
          )}

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-[280px_1fr]">

            {/* Sidebar */}
            <aside className="h-fit rounded-xl border border-transparent bg-white p-6 shadow-sm dark:border-gray-800 dark:bg-[#111827]">

              <div className="flex h-16 w-16 items-center justify-center rounded-full bg-pink-100 text-2xl font-bold text-[#FF3F6C]">
                {displayName?.charAt(0)?.toUpperCase() || "S"}
              </div>

              <h2 className="mt-4 text-lg font-bold">
                {displayName || "Welcome to Styla"}
              </h2>

              <p className="mt-1 break-all text-xs text-gray-500 dark:text-gray-400">
                {profile.email || "Add your email address"}
              </p>

              <div className="mt-6 space-y-4 border-t border-gray-100 pt-5 dark:border-gray-800">

                <Link
                  href="/orders"
                  className="flex items-center gap-3 text-sm transition hover:text-[#FF3F6C]"
                >
                  <span>📦</span>
                  My Orders
                </Link>

                <Link
                  href="/wishlist"
                  className="flex items-center gap-3 text-sm transition hover:text-[#FF3F6C]"
                >
                  <span>♡</span>
                  My Wishlist
                </Link>

                <Link
                  href="/cart"
                  className="flex items-center gap-3 text-sm transition hover:text-[#FF3F6C]"
                >
                  <span>🛍️</span>
                  My Bag
                </Link>

              </div>
            </aside>

            <div className="space-y-6">

              {/* Personal Information */}
              <section className="rounded-xl border border-transparent bg-white p-5 shadow-sm dark:border-gray-800 dark:bg-[#111827] sm:p-7">

                <div className="mb-6 flex items-center justify-between gap-3">

                  <div>
                    <h2 className="text-lg font-bold">
                      Personal Information
                    </h2>

                    <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                      Your basic account details
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      setProfileForm(profile);
                      setEditingProfile((value) => !value);
                      setMessage("");
                    }}
                    className="text-sm font-bold text-[#FF3F6C]"
                  >
                    {editingProfile ? "CANCEL" : "EDIT"}
                  </button>

                </div>

                {editingProfile ? (
                  <form
                    onSubmit={saveProfile}
                    className="space-y-4"
                  >

                    <div className="grid gap-4 sm:grid-cols-2">
                      <div>
                        <label className="profile-label">
                          First Name
                        </label>

                        <input
                          name="first_name"
                          value={profileForm.first_name}
                          onChange={handleProfileChange}
                          required
                          className="profile-input"
                          placeholder="Enter your first name"
                        />
                      </div>

                      <div>
                        <label className="profile-label">
                          Last Name
                        </label>

                        <input
                          name="last_name"
                          value={profileForm.last_name}
                          onChange={handleProfileChange}
                          className="profile-input"
                          placeholder="Enter your last name"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="profile-label">
                        Email Address
                      </label>

                      <input
                        name="email"
                        type="email"
                        value={profileForm.email}
                        disabled
                        className="profile-input opacity-70"
                        placeholder="Email address"
                      />
                    </div>

                    <div>
                      <label className="profile-label">
                        Mobile Number
                      </label>

                      <input
                        name="phone"
                        value={profileForm.phone}
                        onChange={handleProfileChange}
                        inputMode="tel"
                        className="profile-input"
                        placeholder="Mobile number"
                      />
                    </div>

                    <button
                      type="submit"
                      disabled={saving}
                      className="rounded-lg bg-[#FF3F6C] px-6 py-3 text-sm font-bold text-white transition hover:bg-[#e8325e] disabled:opacity-50"
                    >
                      {saving ? "SAVING..." : "SAVE CHANGES"}
                    </button>

                  </form>
                ) : (
                  <div className="grid gap-6 sm:grid-cols-2">

                    <div>
                      <p className="profile-label">
                        Full Name
                      </p>

                      <p className="text-sm font-semibold">
                        {displayName || "Not added"}
                      </p>
                    </div>

                    <div>
                      <p className="profile-label">
                        Email Address
                      </p>

                      <p className="break-all text-sm font-semibold">
                        {profile.email || "Not added"}
                      </p>
                    </div>

                    <div>
                      <p className="profile-label">
                        Mobile Number
                      </p>

                      <p className="text-sm font-semibold">
                        {profile.phone || "Not added"}
                      </p>
                    </div>

                  </div>
                )}

              </section>

              {/* Saved Addresses */}
              <section className="rounded-xl border border-transparent bg-white p-5 shadow-sm dark:border-gray-800 dark:bg-[#111827] sm:p-7">

                <div className="mb-6 flex flex-wrap items-center justify-between gap-3">

                  <div>
                    <h2 className="text-lg font-bold">
                      Saved Addresses
                    </h2>

                    <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                      {addresses.length} saved address(es)
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={openAddAddress}
                    className="rounded-lg border border-[#FF3F6C] px-4 py-2.5 text-xs font-bold text-[#FF3F6C] transition hover:bg-pink-50 dark:hover:bg-pink-950/20"
                  >
                    + ADD NEW ADDRESS
                  </button>

                </div>

                {addresses.length === 0 && !showAddressForm ? (
                  <div className="rounded-lg bg-[#F8F8F8] py-8 text-center dark:bg-[#0B1220]">

                    <div className="mb-3 text-4xl">
                      📍
                    </div>

                    <p className="text-sm font-semibold">
                      No saved addresses
                    </p>

                    <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                      Add an address for faster checkout.
                    </p>

                  </div>
                ) : (
                  <div className="space-y-4">

                    {addresses.map((address) => (
                      <article
                        key={address.id}
                        className="rounded-lg border border-gray-200 p-4 dark:border-gray-800"
                      >

                        <div className="flex flex-wrap justify-between gap-3">

                          <div className="flex items-center gap-2">

                            <h3 className="text-sm font-bold">
                              {address.full_name}
                            </h3>

                            {address.is_default && (
                              <span className="rounded bg-green-50 px-2 py-1 text-[10px] font-bold text-green-700 dark:bg-green-900/30 dark:text-green-300">
                                DEFAULT
                              </span>
                            )}

                          </div>

                          <div className="flex gap-3 text-xs font-bold">

                            <button
                              type="button"
                              disabled={saving}
                              onClick={() => openEditAddress(address)}
                              className="text-[#FF3F6C] disabled:opacity-50"
                            >
                              EDIT
                            </button>

                            <button
                              type="button"
                              disabled={saving}
                              onClick={() => deleteAddress(address.id)}
                              className="text-red-500 disabled:opacity-50"
                            >
                              DELETE
                            </button>

                          </div>

                        </div>

                        <p className="mt-3 text-xs leading-6 text-gray-500 dark:text-gray-400">
                          {[
                            address.address_line_1,
                            address.address_line_2,
                            address.landmark,
                            address.city,
                            address.state,
                          ]
                            .filter(Boolean)
                            .join(", ")}
                          {address.postal_code ? ` - ${address.postal_code}` : ""}
                        </p>

                        <p className="mt-2 text-xs">
                          Mobile: {address.phone}
                        </p>

                        {!address.is_default && (
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() => makeDefault(address.id)}
                            className="mt-3 text-xs font-bold text-[#FF3F6C] disabled:opacity-50"
                          >
                            SET AS DEFAULT
                          </button>
                        )}

                      </article>
                    ))}

                  </div>
                )}

                {/* Add/Edit Address Form */}
                {showAddressForm && (
                  <form
                    onSubmit={saveAddress}
                    className="mt-6 space-y-4 border-t border-gray-100 pt-6 dark:border-gray-800"
                  >

                    <h3 className="font-bold">
                      {editingAddressId
                        ? "Edit Address"
                        : "Add New Address"}
                    </h3>

                    <div className="grid gap-4 sm:grid-cols-2">

                      <div>
                        <label className="profile-label">
                          Full Name
                        </label>

                        <input
                          required
                          name="full_name"
                          value={addressForm.full_name}
                          onChange={handleAddressChange}
                          className="profile-input"
                          placeholder="Full name"
                        />
                      </div>

                      <div>
                        <label className="profile-label">
                          Mobile Number
                        </label>

                        <input
                          required
                          name="phone"
                          value={addressForm.phone}
                          onChange={handleAddressChange}
                          inputMode="numeric"
                          maxLength={10}
                          className="profile-input"
                          placeholder="10-digit mobile number"
                        />
                      </div>

                      <div>
                        <label className="profile-label">
                          PIN Code
                        </label>

                        <input
                          required
                          name="postal_code"
                          value={addressForm.postal_code}
                          onChange={handleAddressChange}
                          inputMode="numeric"
                          maxLength={6}
                          className="profile-input"
                          placeholder="6-digit PIN code"
                        />
                      </div>

                      <div>
                        <label className="profile-label">
                          City
                        </label>

                        <input
                          required
                          name="city"
                          value={addressForm.city}
                          onChange={handleAddressChange}
                          className="profile-input"
                          placeholder="City"
                        />
                      </div>

                      <div>
                        <label className="profile-label">
                          State
                        </label>

                        <input
                          required
                          name="state"
                          value={addressForm.state}
                          onChange={handleAddressChange}
                          className="profile-input"
                          placeholder="State"
                        />
                      </div>

                      <div>
                        <label className="profile-label">
                          House / Flat
                        </label>

                        <input
                          required
                          name="address_line_1"
                          value={addressForm.address_line_1}
                          onChange={handleAddressChange}
                          className="profile-input"
                          placeholder="House / Flat / Building"
                        />
                      </div>

                    </div>

                    <div>
                      <label className="profile-label">
                        Area / Street / Landmark
                      </label>

                      <textarea
                        name="address_line_2"
                        value={addressForm.address_line_2}
                        onChange={handleAddressChange}
                        rows={3}
                        className="profile-input resize-none"
                        placeholder="Enter complete address"
                      />
                    </div>

                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={addressForm.is_default}
                        onChange={(event) =>
                          setAddressForm((previous) => ({
                            ...previous,
                            is_default: event.target.checked,
                          }))
                        }
                        className="accent-[#FF3F6C]"
                      />

                      Set as default address
                    </label>

                    <div className="flex flex-wrap gap-3">

                      <button
                        type="submit"
                        disabled={saving}
                        className="rounded-lg bg-[#FF3F6C] px-6 py-3 text-sm font-bold text-white transition hover:bg-[#e8325e] disabled:opacity-50"
                      >
                        {saving ? "SAVING..." : "SAVE ADDRESS"}
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setShowAddressForm(false);
                          setAddressForm(emptyAddress);
                          setEditingAddressId(null);
                        }}
                        className="rounded-lg border border-gray-200 px-6 py-3 text-sm font-semibold dark:border-gray-700"
                      >
                        CANCEL
                      </button>

                    </div>

                  </form>
                )}

              </section>

            </div>
          </div>

        </main>

        <Footer />

      </div>

      {/* Shared input styles */}
      <style jsx global>{`
        .profile-label {
          display: block;
          margin-bottom: 8px;
          font-size: 12px;
          font-weight: 600;
          color: #858585;
        }

        .profile-input {
          width: 100%;
          border: 1px solid #e5e7eb;
          border-radius: 8px;
          padding: 11px 12px;
          font-size: 13px;
          background: transparent;
          color: inherit;
          outline: none;
          transition: border-color 0.2s ease;
        }

        .profile-input:focus {
          border-color: #ff3f6c;
        }

        .dark .profile-input {
          border-color: #374151;
          background: #0B1220;
          color: #F9FAFB;
        }

        .dark .profile-input::placeholder {
          color: #6B7280;
        }

        .dark .profile-label {
          color: #9CA3AF;
        }
      `}</style>

    </div>
  );
}
