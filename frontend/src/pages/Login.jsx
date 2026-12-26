import { Link, useNavigate } from "react-router-dom";
import { useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { ErrorMessage } from "@/components/ErrorMessage";
import { API_SERVER_URL } from "@/api/apiClient";
import { FieldError } from "@/components/FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";


export default function Login() {
  const { login, logout } = useAuth();
  const navigate = useNavigate();


  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);


  const [busy, setBusy] = useState(false);
  const [apiError, setApiError] = useState(null);

 
  const handleSubmit = async (e) => {
    e.preventDefault();
    setApiError(null);

    setBusy(true);
    try {
      const userData = await login(email, password);
      if (userData?.is_staff || userData?.is_superuser) {
        await logout();
        window.location.assign(`${API_SERVER_URL || "http://127.0.0.1:8000"}/admin/`);
        return;
      }
      const nextType = userData?.profile?.user_type ?? userData?.user_type ?? "Customer";
      navigate(nextType === "Vendor" ? "/vendor/dashboard" : "/");
    } catch (err) {
      setApiError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="gn-container py-12">
      <div className="mx-auto max-w-md">
        <div className="text-center">
          <p className="gn-eyebrow text-primary">Welcome Back</p>
          <h1 className="mt-2 text-4xl font-display text-foreground">Log In to Glow Next</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            Access your appointments and account settings.
          </p>
        </div>

        <form className="gn-card mt-8 space-y-5 p-8 border border-border" onSubmit={handleSubmit} onInvalidCapture={(event) => recordInvalidField(event, setApiError)}>
          <div>
            <label className="gn-label flex items-center justify-between" htmlFor="email">
              <span>
                Email Address
              </span>
            </label>
            <input
              id="email"
              name="email"
              type="email"
              required
              placeholder="you@example.com"
              autoComplete="email"
              value={email}
              aria-invalid={Boolean(apiError?.fieldErrors?.email)}
              aria-describedby={apiError?.fieldErrors?.email ? "login-email-error" : undefined}
              onChange={(e) => {
                setEmail(e.target.value);
                setApiError((current) => clearFieldError(current, "email"));
              }}
              className="gn-input mt-1.5 w-full"
            />
            <FieldError error={apiError} name="email" id="login-email-error" />
          </div>

          <div>
            <label className="gn-label flex items-center justify-between" htmlFor="password">
              <span>
                Password
              </span>
            </label>
            <div className="relative mt-1.5">
              <input
                id="password"
                name="password"
                type={showPassword ? "text" : "password"}
                required
                placeholder="Enter your password"
                autoComplete="current-password"
                value={password}
                aria-invalid={Boolean(apiError?.fieldErrors?.password)}
                aria-describedby={apiError?.fieldErrors?.password ? "login-password-error" : undefined}
                onChange={(e) => {
                  setPassword(e.target.value);
                  setApiError((current) => clearFieldError(current, "password"));
                }}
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
            <FieldError error={apiError} name="password" id="login-password-error" />
          </div>

          {apiError ? <ErrorMessage error={apiError} /> : null}

          <button
            type="submit"
            className="gn-btn gn-btn-primary w-full py-3 text-base font-bold"
            disabled={busy}
          >
            {busy ? "Logging in..." : "Log In"}
          </button>

          <div className="flex justify-end pt-2 text-sm">
            <Link to="/register" className="font-semibold text-foreground hover:underline">
              Create an Account
            </Link>
          </div>
        </form>
      </div>
    </div>
  );
}
