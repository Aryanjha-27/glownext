import { Link, useNavigate, useLocation } from "react-router-dom";
import { useState } from "react";
import { useAuth } from "@/hooks/useAuth";
import { NotificationMenu } from "@/components/NotificationMenu";

const navLinks = [
  { to: "/", label: "Home" },
  { to: "/services", label: "Services" },
  { to: "/vendors", label: "Salons" },
  { to: "/about", label: "About Us" },
];

function Navbar() {
  const { isAuthenticated, user, userType, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const notifications = Array.isArray(user?.notifications) ? user.notifications : [];

  const handleLogout = async () => {
    await logout();
    navigate("/");
  };

  return (
    <header className="sticky top-0 z-50 border-b border-border bg-background">
      <div className="gn-container flex h-16 items-center justify-between gap-4">
        <Link to="/" className="font-display text-2xl tracking-wide text-foreground">
          Glow<span className="text-primary">Next</span>
        </Link>

        <nav className="hidden items-center gap-6 lg:flex" aria-label="Main Navigation">
          {navLinks.map((link) => {
            const isActive = location.pathname === link.to;
            return (
              <Link
                key={link.to}
                to={link.to}
                className={`border-b-2 py-1 text-sm font-semibold transition-colors ${isActive ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:border-border hover:text-foreground"}`}
              >
                {link.label}
              </Link>
            );
          })}
        </nav>

        <div className="hidden items-center gap-3 lg:flex">
          {isAuthenticated ? (
            <>
              <NotificationMenu />

              {userType === "Vendor" ? (
                <Link to="/vendor" className="gn-btn gn-btn-outline">
                  Vendor Panel
                </Link>
              ) : null}
              <Link to="/dashboard" className="gn-btn gn-btn-ink">
                {user?.profile?.full_name?.split(" ")[0] ?? user?.username ?? "Profile"}
              </Link>
              <button type="button" onClick={handleLogout} className="gn-btn gn-btn-ghost text-red-500 hover:text-red-600">
                Log out
              </button>
            </>
          ) : (
            <>
              <Link to="/login" className="gn-btn gn-btn-ghost">
                Log in
              </Link>
              <Link to="/register" className="gn-btn gn-btn-primary">
                Get Started
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          aria-label="Toggle navigation menu"
          onClick={() => setIsMobileMenuOpen((prev) => !prev)}
          className="gn-btn gn-btn-outline px-3 lg:hidden"
        >
          <i className={isMobileMenuOpen ? "fa-solid fa-xmark" : "fa-solid fa-bars"} aria-hidden="true" />
        </button>
      </div>


      {isMobileMenuOpen ? (
        <div className="border-t border-border bg-background lg:hidden">
          <div className="gn-container flex flex-col gap-2 py-4">
            {navLinks.map((link) => (
              <Link
                key={link.to}
                to={link.to}
                onClick={() => setIsMobileMenuOpen(false)}
                className="rounded-xl px-3 py-2 text-sm font-semibold text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                {link.label}
              </Link>
            ))}

            <hr className="my-2 border-border" />

            {isAuthenticated ? (
              <>
                {notifications.length > 0 ? (
                  <div className="rounded-xl border border-border bg-amber-50 p-3">
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-amber-900">Notifications</p>
                    {notifications.slice(0, 3).map((item) => (
                      <p key={item.id} className="text-sm text-amber-900">• {item.message}</p>
                    ))}
                  </div>
                ) : null}

                {userType === "Vendor" ? (
                  <Link
                    to="/vendor"
                    onClick={() => setIsMobileMenuOpen(false)}
                    className="rounded-xl px-3 py-2 text-sm font-semibold text-primary"
                  >
                    Vendor Panel
                  </Link>
                ) : null}
                <Link
                  to="/bookings"
                  onClick={() => setIsMobileMenuOpen(false)}
                  className="rounded-xl px-3 py-2 text-sm font-semibold text-muted-foreground"
                >
                  My Bookings
                </Link>
                <Link
                  to="/dashboard"
                  onClick={() => setIsMobileMenuOpen(false)}
                  className="rounded-xl px-3 py-2 text-sm font-semibold text-muted-foreground"
                >
                  Profile
                </Link>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded-xl px-3 py-2 text-left text-sm font-semibold text-red-500"
                >
                  Log out
                </button>
              </>
            ) : (
              <div className="mt-2 flex gap-3">
                <Link to="/login" onClick={() => setIsMobileMenuOpen(false)} className="gn-btn gn-btn-outline flex-1 text-center">
                  Log in
                </Link>
                <Link
                  to="/register"
                  onClick={() => setIsMobileMenuOpen(false)}
                  className="gn-btn gn-btn-primary flex-1 text-center"
                >
                  Get Started
                </Link>
              </div>
            )}
          </div>
        </div>
      ) : null}
    </header>
  );
}

export { Navbar };
export default Navbar;
