import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getMyVendorProfile, updateMyVendorProfile } from "@/api/vendorApi";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { ErrorMessage } from "@/components/ErrorMessage";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { FieldError } from "@/components/FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";
import { imageUrl } from "@/utils/imageUrl";

const weekdays = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

const emptyForm = {
  store_name: "",
  description: "",
  email: "",
  country: "",
  city: "",
  address: "",
  opening_time: "",
  closing_time: "",
  operating_days: [],
};

export default function VendorProfile() {
  return <ProtectedRoute requireUserType="Vendor"><VendorProfileContent /></ProtectedRoute>;
}

function VendorProfileContent() {
  const navigate = useNavigate();
  const [form, setForm] = useState(emptyForm);
  const [profileImage, setProfileImage] = useState(null);
  const [verificationDocument, setVerificationDocument] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    getMyVendorProfile()
      .then((profile) => setForm((current) => ({
        ...current,
        ...profile,
        address: profile.address ?? profile.user?.profile?.address ?? "",
        opening_time: profile.opening_time?.slice(0, 5) ?? "",
        closing_time: profile.closing_time?.slice(0, 5) ?? "",
        operating_days: Array.isArray(profile.operating_days) ? profile.operating_days : [],
      })))
      .catch(setError)
      .finally(() => setLoading(false));
  }, []);

  const update = (key, value) => {
    setForm((current) => ({ ...current, [key]: value }));
    setError((current) => clearFieldError(current, key));
  };

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const payload = new FormData();
      Object.entries(form).forEach(([key, value]) => {
        if (value !== null && value !== undefined) {
          payload.append(key, key === "operating_days" ? JSON.stringify(value) : value);
        }
      });
      if (profileImage) payload.append("image", profileImage);
      if (verificationDocument) payload.append("document", verificationDocument);
      await updateMyVendorProfile(payload);
      setProfileImage(null);
      setVerificationDocument(null);
      navigate("/vendor/dashboard");
    } catch (requestError) {
      setError(requestError);
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingSpinner label="Loading your store profile..." />;

  const storePhoto = imageUrl(form.image);
  const storeAddress = form.address || [form.city, form.country].filter(Boolean).join(", ");
  const phone = form.user?.profile?.mobile ?? "";

  return (
    <div className="gn-container py-12">
      <p className="gn-eyebrow text-primary">Vendor Profile</p>
      <h1 className="mt-1 font-display text-4xl">Store profile</h1>
      <section className="gn-card mt-6 flex max-w-2xl items-center gap-4 border border-border p-5">
        {storePhoto ? (
          <img
            src={storePhoto}
            alt={`${form.store_name || "Store"} photo`}
            className="size-20 shrink-0 rounded-2xl object-cover"
          />
        ) : (
          <div className="grid size-20 shrink-0 place-items-center rounded-2xl bg-secondary text-2xl font-bold text-foreground">
            {form.store_name?.trim().charAt(0).toUpperCase() || "S"}
          </div>
        )}
        <div className="min-w-0">
          <h2 className="font-display text-xl text-foreground">{form.store_name || "Your store"}</h2>
          <p className="mt-1 break-words text-sm text-muted-foreground">
            <span className="font-semibold text-foreground">Address:</span>{" "}
            {storeAddress || "Not provided"}
          </p>
          <p className="mt-1 break-words text-sm text-muted-foreground">
            <span className="font-semibold text-foreground">Phone:</span>{" "}
            {phone || "Not provided"}
          </p>
          <p className="mt-1 break-words text-sm text-muted-foreground">
            <span className="font-semibold text-foreground">Email:</span>{" "}
            {form.email || "Not provided"}
          </p>
        </div>
      </section>
      <form onSubmit={submit} onInvalidCapture={(event) => recordInvalidField(event, setError)} className="gn-card mt-8 max-w-2xl space-y-4 border border-border p-6">
        {form.verification_status === "Rejected" ? (
          <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-900">
            <h2 className="font-bold">Verification rejected</h2>
            <p className="mt-1">Your documents or details were rejected. Please update the required information below and submit again for review.</p>
          </div>
        ) : form.verification_status !== "Verified" ? (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
            <h2 className="font-bold">Complete verification</h2>
            <p className="mt-1">Upload your company register certificate, business address, and payout bank details. An admin will review these details before your services can be published.</p>
          </div>
        ) : null}
        {error ? <ErrorMessage error={error} /> : null}
        <label className="gn-label">Store name<input name="store_name" required aria-invalid={Boolean(error?.fieldErrors?.store_name)} aria-describedby={error?.fieldErrors?.store_name ? "vendor-store-name-error" : undefined} className="gn-input mt-1.5 w-full" value={form.store_name} onChange={(event) => update("store_name", event.target.value)} /><FieldError error={error} name="store_name" id="vendor-store-name-error" /></label>
        <label className="gn-label">Description<textarea name="description" aria-invalid={Boolean(error?.fieldErrors?.description)} aria-describedby={error?.fieldErrors?.description ? "vendor-description-error" : undefined} className="gn-input mt-1.5 w-full" rows="4" value={form.description || ""} onChange={(event) => update("description", event.target.value)} /><FieldError error={error} name="description" id="vendor-description-error" /></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="gn-label">Email<input name="email" type="email" aria-invalid={Boolean(error?.fieldErrors?.email)} aria-describedby={error?.fieldErrors?.email ? "vendor-email-error" : undefined} className="gn-input mt-1.5 w-full" value={form.email || ""} onChange={(event) => update("email", event.target.value)} /><FieldError error={error} name="email" id="vendor-email-error" /></label>
          <label className="gn-label">City<input name="city" aria-invalid={Boolean(error?.fieldErrors?.city)} aria-describedby={error?.fieldErrors?.city ? "vendor-city-error" : undefined} className="gn-input mt-1.5 w-full" value={form.city || ""} onChange={(event) => update("city", event.target.value)} /><FieldError error={error} name="city" id="vendor-city-error" /></label>
        </div>
        <label className="gn-label">Address<input name="address" aria-invalid={Boolean(error?.fieldErrors?.address)} aria-describedby={error?.fieldErrors?.address ? "vendor-address-error" : undefined} className="gn-input mt-1.5 w-full" value={form.address || ""} onChange={(event) => update("address", event.target.value)} /><FieldError error={error} name="address" id="vendor-address-error" /></label>
        <label className="gn-label">Country<input name="country" aria-invalid={Boolean(error?.fieldErrors?.country)} aria-describedby={error?.fieldErrors?.country ? "vendor-country-error" : undefined} className="gn-input mt-1.5 w-full" value={form.country || ""} onChange={(event) => update("country", event.target.value)} /><FieldError error={error} name="country" id="vendor-country-error" /></label>
        <fieldset className="space-y-3 rounded-xl border border-border p-4">
          <legend className="px-1 font-bold text-foreground">Opening hours</legend>
          <p className="text-sm text-muted-foreground">
            Set the same hours for your open days, for example 8:00 AM–8:00 PM, Sunday–Friday.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="gn-label">
              Opening time
              <input
                name="opening_time"
                type="time"
                aria-invalid={Boolean(error?.fieldErrors?.opening_time)}
                aria-describedby={error?.fieldErrors?.opening_time ? "vendor-opening-time-error" : undefined}
                className="gn-input mt-1.5 w-full"
                value={form.opening_time}
                onChange={(event) => update("opening_time", event.target.value)}
              />
              <FieldError error={error} name="opening_time" id="vendor-opening-time-error" />
            </label>
            <label className="gn-label">
              Closing time
              <input
                name="closing_time"
                type="time"
                aria-invalid={Boolean(error?.fieldErrors?.closing_time)}
                aria-describedby={error?.fieldErrors?.closing_time ? "vendor-closing-time-error" : undefined}
                className="gn-input mt-1.5 w-full"
                value={form.closing_time}
                onChange={(event) => update("closing_time", event.target.value)}
              />
              <FieldError error={error} name="closing_time" id="vendor-closing-time-error" />
            </label>
          </div>
          <fieldset>
            <legend className="gn-label">Days open</legend>
            <div className="grid grid-cols-4 gap-2 sm:grid-cols-7">
              {weekdays.map((day) => (
                <label key={day} className="flex items-center gap-2 text-sm text-foreground">
                  <input
                    type="checkbox"
                    aria-label={`Open on ${day}`}
                    checked={form.operating_days.includes(day)}
                    onChange={(event) => {
                      const days = event.target.checked
                        ? [...form.operating_days, day]
                        : form.operating_days.filter((selectedDay) => selectedDay !== day);
                      update("operating_days", days);
                    }}
                    className="accent-primary"
                  />
                  <span>{day.slice(0, 3)}</span>
                </label>
              ))}
            </div>
            <FieldError error={error} name="operating_days" id="vendor-operating-days-error" />
          </fieldset>
        </fieldset>
        <label className="gn-label">Company register certificate<input name="document" type="file" accept="image/*,application/pdf,.pdf" required={form.verification_status !== "Verified"} aria-invalid={Boolean(error?.fieldErrors?.document)} aria-describedby={error?.fieldErrors?.document ? "vendor-document-error" : undefined} className="gn-input mt-1.5 w-full" onChange={(event) => { setVerificationDocument(event.target.files?.[0] ?? null); setError((current) => clearFieldError(current, "document")); }} /><FieldError error={error} name="document" id="vendor-document-error" /></label>
        <label className="gn-label">Store photo<input name="image" type="file" accept="image/*" aria-invalid={Boolean(error?.fieldErrors?.image)} aria-describedby={error?.fieldErrors?.image ? "vendor-image-error" : undefined} className="gn-input mt-1.5 w-full" onChange={(event) => { setProfileImage(event.target.files?.[0] ?? null); setError((current) => clearFieldError(current, "image")); }} /><FieldError error={error} name="image" id="vendor-image-error" /></label>
        <button disabled={busy} className="gn-btn gn-btn-primary">{busy ? "Sending..." : "Send Verification Request"}</button>
      </form>
    </div>
  );
}
