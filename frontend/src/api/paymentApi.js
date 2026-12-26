import { apiClient, backendMissing, isMissingEndpointError } from "./apiClient";
async function initiateKhaltiPayment(booking) {
  try {
    return await apiClient.post("/payments/khalti/initiate/", booking);
  } catch (error) {
    if (!isMissingEndpointError(error)) throw error;
    return backendMissing("POST /api/payments/khalti/initiate/");
  }
}
export { initiateKhaltiPayment };
