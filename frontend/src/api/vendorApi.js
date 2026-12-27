import { apiClient, backendMissing, isMissingEndpointError, normalizeList } from "./apiClient";

function normalizeVendor(vendor) {
  if (!vendor || typeof vendor !== "object") return vendor;
  return {
    ...vendor,
    business_name: vendor.business_name ?? vendor.store_name,
    logo: vendor.logo ?? vendor.image,
    banner_image: vendor.banner_image ?? vendor.image,
  };
}

async function listVendors() {
  try {
    const payload = await apiClient.get("/vendors/", { auth: false });
    return normalizeList(payload).results.map(normalizeVendor);
  } catch (error) {
    if (!isMissingEndpointError(error)) throw error;
    return backendMissing("GET /api/vendors/");
  }
}
async function getVendor(slug) {
  try {
    return normalizeVendor(await apiClient.get(`/vendors/${slug}/`, { auth: false }));
  } catch (error) {
    if (!isMissingEndpointError(error)) throw error;
    return backendMissing(`GET /api/vendors/${slug}/`);
  }
}
async function getMyVendorProfile() {
  try {
    return await apiClient.get("/vendor/profile/");
  } catch (error) {
    if (!isMissingEndpointError(error)) throw error;
    return backendMissing("GET /api/vendor/profile/");
  }
}
async function updateMyVendorProfile(data) {
  return await apiClient.patch("/vendor/profile/", data);
}
async function getMyVendorEarnings() {
  try {
    return await apiClient.get("/vendor/earnings/");
  } catch (error) {
    if (!isMissingEndpointError(error)) throw error;
    return backendMissing("GET /api/vendor/earnings/");
  }
}
async function requestVendorPayout(amount) {
  return await apiClient.post("/vendor/payouts/", { amount });
}
async function payVendorCommission(amount, requestId) {
  return await apiClient.post("/vendor/commission-payments/", {
    amount,
    request_id: requestId,
  });
}
export { getMyVendorEarnings, getMyVendorProfile, getVendor, listVendors, payVendorCommission, requestVendorPayout, updateMyVendorProfile };
