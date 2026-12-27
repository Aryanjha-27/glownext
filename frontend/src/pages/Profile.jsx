import { useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { DashboardNav } from "@/components/DashboardNav";
import { updateProfile } from "@/api/authApi";
import { ErrorMessage } from "@/components/ErrorMessage";
import { FieldError } from "@/components/FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";
import { imageUrl } from "@/utils/imageUrl";

export default function Profile() {
  return (
    <ProtectedRoute>
      <ProfileContent />
    </ProtectedRoute>
  );
}

function ProfileContent() {
  const { user, refresh } = useAuth();

  const [fullName, setFullName] = useState(user?.profile?.full_name ?? user?.full_name ?? "");
  const [mobile, setMobile] = useState(user?.profile?.mobile ?? user?.mobile ?? "");
  const [address, setAddress] = useState(user?.profile?.address ?? user?.address ?? "");
  const [profileImage, setProfileImage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const profilePhoto = imageUrl(user?.profile?.image);
  const displayName = user?.profile?.full_name ?? user?.full_name ?? user?.username ?? "Your profile";
  const currentMobile = user?.profile?.mobile ?? user?.mobile ?? "";
  const currentAddress = user?.profile?.address ?? user?.address ?? "";

  const handleSubmit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);

    try {
      const payload = new FormData();
      payload.append("full_name", fullName);
      payload.append("mobile", mobile);
      payload.append("address", address);
      if (profileImage) payload.append("image", profileImage);
      await updateProfile(payload);
      setProfileImage(null);
      await refresh();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="gn-container py-12">
      <span className="gn-eyebrow text-primary">Account Settings</span>
      <h1 className="mt-1 font-display text-4xl text-foreground">My Profile</h1>

      <div className="mt-6">
        <DashboardNav />
      </div>

      <section className="gn-card mt-8 flex max-w-xl items-center gap-4 border border-border p-5">
        {profilePhoto ? (
          <img
            src={profilePhoto}
            alt={`${displayName}'s profile`}
            className="size-20 shrink-0 rounded-full object-cover"
          />
        ) : (
          <div className="grid size-20 shrink-0 place-items-center rounded-full bg-secondary text-2xl font-bold text-foreground">
            {displayName.trim().charAt(0).toUpperCase() || "U"}
          </div>
        )}
        <div className="min-w-0">
          <h2 className="font-display text-xl text-foreground">{displayName}</h2>
          <p className="mt-1 break-words text-sm text-muted-foreground">
            <span className="font-semibold text-foreground">Phone:</span>{" "}
            {currentMobile || "Not provided"}
          </p>
          <p className="mt-1 break-words text-sm text-muted-foreground">
            <span className="font-semibold text-foreground">Address:</span>{" "}
            {currentAddress || "Not provided"}
          </p>
        </div>
      </section>

      <div className="mt-8 max-w-xl">
        <form className="gn-card p-8 border border-border space-y-5" onSubmit={handleSubmit} onInvalidCapture={(event) => recordInvalidField(event, setError)}>
          <div>
            <label className="gn-label block mb-1">Username / Email</label>
            <input
              type="text"
              disabled
              value={user?.username || user?.email || ""}
              className="gn-input w-full opacity-60 cursor-not-allowed"
            />
            <p className="mt-1 text-xs text-muted-foreground">Username and email cannot be changed.</p>
          </div>

          <div>
            <label className="gn-label block mb-1" htmlFor="fullName">Full Name</label>
            <input
              id="fullName"
              name="full_name"
              type="text"
              required
              value={fullName}
              aria-invalid={Boolean(error?.fieldErrors?.full_name)}
              aria-describedby={error?.fieldErrors?.full_name ? "profile-name-error" : undefined}
              onChange={(e) => {
                setFullName(e.target.value);
                setError((current) => clearFieldError(current, "full_name"));
              }}
              className="gn-input w-full"
            />
            <FieldError error={error} name="full_name" id="profile-name-error" />
          </div>

          <div>
            <label className="gn-label block mb-1" htmlFor="mobile">Mobile Number</label>
            <input
              id="mobile"
              name="mobile"
              type="tel"
              value={mobile}
              aria-invalid={Boolean(error?.fieldErrors?.mobile)}
              aria-describedby={error?.fieldErrors?.mobile ? "profile-mobile-error" : undefined}
              onChange={(e) => {
                setMobile(e.target.value);
                setError((current) => clearFieldError(current, "mobile"));
              }}
              className="gn-input w-full"
              placeholder="+977 98XXXXXXXX"
            />
            <FieldError error={error} name="mobile" id="profile-mobile-error" />
          </div>

          <div>
            <label className="gn-label block mb-1" htmlFor="address">Default Address</label>
            <textarea
              id="address"
              name="address"
              rows={2}
              value={address}
              aria-invalid={Boolean(error?.fieldErrors?.address)}
              aria-describedby={error?.fieldErrors?.address ? "profile-address-error" : undefined}
              onChange={(e) => {
                setAddress(e.target.value);
                setError((current) => clearFieldError(current, "address"));
              }}
              className="gn-input w-full"
              placeholder="Your city, street, or landmark"
            />
            <FieldError error={error} name="address" id="profile-address-error" />
          </div>

          <div>
            <label className="gn-label block mb-1" htmlFor="profileImage">Profile Photo</label>
            <input
              id="profileImage"
              name="image"
              type="file"
              accept="image/*"
              aria-invalid={Boolean(error?.fieldErrors?.image)}
              aria-describedby={error?.fieldErrors?.image ? "profile-image-error" : undefined}
              onChange={(e) => {
                setProfileImage(e.target.files?.[0] ?? null);
                setError((current) => clearFieldError(current, "image"));
              }}
              className="gn-input w-full"
            />
            <FieldError error={error} name="image" id="profile-image-error" />
          </div>

          {error ? <ErrorMessage error={error} /> : null}

          <button
            type="submit"
            disabled={busy}
            className="gn-btn gn-btn-primary w-full py-3"
          >
            {busy ? "Saving changes..." : "Save Profile Changes"}
          </button>
        </form>
      </div>
    </div>
  );
}
