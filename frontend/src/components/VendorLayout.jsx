import { Link, useLocation, useNavigate } from "react-router-dom";
import { NotificationMenu } from "@/components/NotificationMenu";
import { useAuth } from "@/hooks/useAuth";

const links = [
  ["/vendor/dashboard", "Dashboard", "fa-solid fa-gauge-high"],
  ["/vendor/services", "Services", "fa-solid fa-scissors"],
  ["/vendor/bookings", "Bookings", "fa-regular fa-calendar-check"],
  ["/vendor/earnings", "Earnings", "fa-solid fa-wallet"],
  ["/vendor/disputes", "Disputes", "fa-solid fa-scale-balanced"],
  ["/vendor/profile", "Profile", "fa-regular fa-user"],
];

export default function VendorLayout({ children }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { logout } = useAuth();

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  return (
    <div className="min-h-screen bg-background">
      <header className="sticky top-0 z-50 border-b border-border bg-background/95 backdrop-blur">
        <div className="gn-container flex h-16 items-center justify-between gap-3">
          <div>
            <Link to="/vendor/dashboard" className="font-display text-xl text-foreground">
              Glow<span className="text-primary">Next</span>
            </Link>
            <p className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground">Vendor Panel</p>
          </div>

          <nav className="hidden items-center gap-4 md:flex" aria-label="Vendor navigation">
            {links.map(([to, label, icon]) => {
              const active = location.pathname === to || (to === "/vendor/dashboard" && location.pathname === "/vendor");
              return (
                <Link
                  key={to}
                  to={to}
                  className={`inline-flex items-center gap-2 border-b-2 py-2 text-sm font-semibold transition-colors ${
                    active ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:border-border hover:text-foreground"
                  }`}
                >
                  <i className={icon} aria-hidden="true" />
                  {label}
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center gap-2">
            <NotificationMenu />

            <button
              type="button"
              onClick={handleLogout}
              className="gn-btn gn-btn-ghost text-red-600"
            >
              Logout
            </button>
          </div>
        </div>
      </header>

      <main className="min-w-0 flex-1">{children}</main>
    </div>
  );
}
