import { Link, useNavigate } from "react-router-dom";
import { useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { ErrorMessage } from "@/components/ErrorMessage";
import { FieldError } from "@/components/FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";

export default function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const mobileRegex = /^(?:\+977[-\s]?)?9[6-8]\d{8}$/;


  const [form, setForm] = useState({
    full_name: "",
    username: "",
    email: "",
    mobile: "",
    password: "",
    password2: "",
    user_type: "Customer", // 'Customer' or 'Vendor'
  });

  const [showPassword, setShowPassword] = useState(false);
  const [showPassword2, setShowPassword2] = useState(false);

  const [busy, setBusy] = useState(false);
  const [clientError, setClientError] = useState(null);
  const [apiError, setApiError] = useState(null);

  const updateField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setClientError((current) => clearFieldError(current, key));
    setApiError((current) => clearFieldError(current, key));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setClientError(null);
    setApiError(null);

    const normalizedMobile = form.mobile.trim();

    if (!form.full_name.trim() || !form.email.trim() || !normalizedMobile) {
      const fieldErrors = {};
      if (!form.full_name.trim()) fieldErrors.full_name = ["Full name is required."];
      if (!form.email.trim()) fieldErrors.email = ["Email is required."];
      if (!normalizedMobile) fieldErrors.mobile = ["Mobile number is required."];
      setClientError({ fieldErrors });
      return;
    }

    if (!mobileRegex.test(normalizedMobile)) {
      setClientError({ fieldErrors: { mobile: ["Please enter a valid mobile number."] } });
      return;
    }

    if (form.password !== form.password2) {
      setClientError({ fieldErrors: { password2: ["Passwords do not match."] } });
      return;
    }

    setBusy(true);
    try {
      await register(form);
      navigate("/", { state: { registrationSuccess: true } });
    } catch (err) {
      setApiError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="gn-container py-12">
      <div className="mx-auto max-w-xl">
        <div className="text-center">
          <p className="gn-eyebrow text-primary">Join Glow Next</p>
          <h1 className="mt-2 text-4xl font-display text-foreground">Create Your Account</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            Sign up as a client to book appointments, or as a salon partner to list services.
          </p>
        </div>

        <form className="gn-card mt-8 space-y-5 p-8 border border-border" onSubmit={handleSubmit} onInvalidCapture={(event) => recordInvalidField(event, setClientError)}>
            <div>
              <label className="gn-label block font-semibold mb-2">
                I want to join as: <span className="text-red-500">*</span>
              </label>
              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => updateField("user_type", "Customer")}
                  className={`gn-btn py-3 text-sm font-bold border transition-all ${
                    form.user_type === "Customer"
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-secondary/40 text-foreground border-border hover:bg-secondary"
                  }`}
                >
                  <i className="fa-solid fa-user mr-2" /> Client (Book Services)
                </button>
                <button
                  type="button"
                  onClick={() => updateField("user_type", "Vendor")}
                  className={`gn-btn py-3 text-sm font-bold border transition-all ${
                    form.user_type === "Vendor"
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-secondary/40 text-foreground border-border hover:bg-secondary"
                  }`}
                >
                  <i className="fa-solid fa-store mr-2" /> Salon / Artist
                </button>
              </div>
              <FieldError error={clientError ?? apiError} name="user_type" id="user-type-error" />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="gn-label" htmlFor="full_name">
                  Full Name <span className="text-red-500">*</span>
                </label>
                <input
                  id="full_name"
                  name="full_name"
                  required
                  placeholder="e.g. Aryan Jha"
                  value={form.full_name}
                  aria-invalid={Boolean(clientError?.fieldErrors?.full_name || apiError?.fieldErrors?.full_name)}
                  aria-describedby={clientError?.fieldErrors?.full_name || apiError?.fieldErrors?.full_name ? "register-name-error" : undefined}
                  onChange={(e) => updateField("full_name", e.target.value)}
                  className="gn-input mt-1.5 w-full"
                />
                <FieldError error={clientError ?? apiError} name="full_name" id="register-name-error" />
              </div>
              <div>
                <label className="gn-label" htmlFor="username">
                  Username
                </label>
                <input
                  id="username"
                  name="username"
                  placeholder="aryan_jha"
                  value={form.username}
                  aria-invalid={Boolean(clientError?.fieldErrors?.username || apiError?.fieldErrors?.username)}
                  aria-describedby={clientError?.fieldErrors?.username || apiError?.fieldErrors?.username ? "register-username-error" : undefined}
                  onChange={(e) => updateField("username", e.target.value)}
                  className="gn-input mt-1.5 w-full"
                />
                <FieldError error={clientError ?? apiError} name="username" id="register-username-error" />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="gn-label" htmlFor="email">
                  Email Address <span className="text-red-500">*</span>
                </label>
                <input
                  id="email"
                  name="email"
                  type="email"
                  required
                  placeholder="aryan@example.com"
                  value={form.email}
                  aria-invalid={Boolean(clientError?.fieldErrors?.email || apiError?.fieldErrors?.email)}
                  aria-describedby={clientError?.fieldErrors?.email || apiError?.fieldErrors?.email ? "register-email-error" : undefined}
                  onChange={(e) => updateField("email", e.target.value)}
                  className="gn-input mt-1.5 w-full"
                />
                <FieldError error={clientError ?? apiError} name="email" id="register-email-error" />
              </div>
              <div>
                <label className="gn-label" htmlFor="mobile">
                  Mobile Number <span className="text-red-500">*</span>
                </label>
                <input
                  id="mobile"
                  name="mobile"
                  type="tel"
                  required
                  inputMode="numeric"
                  maxLength={15}
                  placeholder="9800000000"
                  value={form.mobile}
                  aria-invalid={Boolean(clientError?.fieldErrors?.mobile || apiError?.fieldErrors?.mobile)}
                  aria-describedby={clientError?.fieldErrors?.mobile || apiError?.fieldErrors?.mobile ? "register-mobile-error" : undefined}
                  onChange={(e) => updateField("mobile", e.target.value.replace(/\s+/g, ""))}
                  className="gn-input mt-1.5 w-full"
                />
                <FieldError error={clientError ?? apiError} name="mobile" id="register-mobile-error" />
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="gn-label" htmlFor="password">
                  Password <span className="text-red-500">*</span>
                </label>
                <div className="relative mt-1.5">
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    required
                    placeholder="Enter a password"
                    autoComplete="new-password"
                    value={form.password}
                    aria-invalid={Boolean(clientError?.fieldErrors?.password || apiError?.fieldErrors?.password)}
                    aria-describedby={clientError?.fieldErrors?.password || apiError?.fieldErrors?.password ? "register-password-error" : undefined}
                    onChange={(e) => updateField("password", e.target.value)}
                    className="gn-input w-full pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground text-sm"
                    title={showPassword ? "Hide password" : "Show password"}
                  >
                    <i className={showPassword ? "fa-solid fa-eye-slash" : "fa-solid fa-eye"} />
                  </button>
                </div>
                <FieldError error={clientError ?? apiError} name="password" id="register-password-error" />
              </div>

              <div>
                <label className="gn-label" htmlFor="password2">
                  Confirm Password <span className="text-red-500">*</span>
                </label>
                <div className="relative mt-1.5">
                  <input
                    id="password2"
                    name="password2"
                    type={showPassword2 ? "text" : "password"}
                    required
                    placeholder="Re-enter password"
                    autoComplete="new-password"
                    value={form.password2}
                    aria-invalid={Boolean(clientError?.fieldErrors?.password2 || apiError?.fieldErrors?.password2)}
                    aria-describedby={clientError?.fieldErrors?.password2 || apiError?.fieldErrors?.password2 ? "register-password2-error" : undefined}
                    onChange={(e) => updateField("password2", e.target.value)}
                    className="gn-input w-full pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword2((prev) => !prev)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground text-sm"
                    title={showPassword2 ? "Hide password" : "Show password"}
                  >
                    <i className={showPassword2 ? "fa-solid fa-eye-slash" : "fa-solid fa-eye"} />
                  </button>
                </div>
                <FieldError error={clientError ?? apiError} name="password2" id="register-password2-error" />
              </div>
            </div>

            {apiError ? <ErrorMessage error={apiError} /> : null}

            <button
              type="submit"
              className="gn-btn gn-btn-primary w-full py-3 text-base font-bold"
              disabled={busy}
            >
              {busy ? "Creating Account..." : "Create Account"}
            </button>

            <p className="text-center text-sm text-muted-foreground pt-2">
              Already have an account?{" "}
              <Link to="/login" className="font-semibold text-primary hover:underline">
                Log In
              </Link>
            </p>
        </form>
      </div>
    </div>
  );
}
