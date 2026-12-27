import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { vendorBookingApi } from "@/api/bookingApi";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { ErrorMessage } from "@/components/ErrorMessage";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { formatPrice } from "@/utils/formatPrice";

export default function VendorDashboard() {
  return (
    <ProtectedRoute requireUserType="Vendor">
      <VendorDashboardContent />
    </ProtectedRoute>
  );
}

function VendorDashboardContent() {
  const [stats, setStats] = useState(null);
  const [payouts, setPayouts] = useState([]);
  const [error, setError] = useState(null);

  const loadStats = async () => {
    setError(null);
    try {
      const [dashboard, payoutData] = await Promise.all([
        vendorBookingApi.stats(),
        vendorBookingApi.payouts(),
      ]);
      setStats(dashboard);
      setPayouts(payoutData);
    } catch (requestError) {
      setError(requestError);
    }
  };

  useEffect(() => {
    loadStats();
  }, []);

  if (error) return <div className="gn-container py-12"><ErrorMessage error={error} onRetry={loadStats} /></div>;
  if (!stats) return <LoadingSpinner label="Loading vendor dashboard..." />;
  const cards = [
    ["Total Services", stats.total_services, "fa-scissors"],
    ["Published Services", stats.published_services, "fa-eye"],
    ["Pending Bookings", stats.pending_bookings, "fa-clock"],
    ["Earnings", formatPrice(stats.total_earned), "fa-wallet"],
    ["Net Earnings", formatPrice(stats.net_earnings), "fa-sack-dollar"],
  ];

  return (
    <div className="gn-container py-12">
      <p className="gn-eyebrow text-primary">Vendor Control Panel</p>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="mt-1 font-display text-4xl text-foreground">Your studio dashboard</h1>
          <p className="mt-2 text-sm text-muted-foreground">Only your services, bookings, and revenue appear here.</p>
        </div>
        <Link to="/vendor/services" className="gn-btn gn-btn-primary">+ List New Service</Link>
      </div>


      <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-secondary/20 p-4">
        <span className={`gn-badge ${stats.verification_status === "Verified" ? "bg-emerald-100 text-emerald-700" : stats.verification_status === "Rejected" ? "bg-red-100 text-red-700" : "bg-amber-100 text-amber-800"}`}>
          {stats.verification_status === "Rejected" ? "Rejected" : stats.verification_status === "Verified" ? "Verified" : "Pending Verification"}
        </span>
        {stats.verification_status === "Rejected" ? (
          <Link to="/vendor/profile" className="gn-btn gn-btn-outline text-sm">Try again</Link>
        ) : stats.verification_status !== "Verified" ? <Link to="/vendor/profile" className="gn-btn gn-btn-outline text-sm">Complete verification steps</Link> : null}
      </div>

      <div className="mt-8 grid grid-cols-2 gap-4 lg:grid-cols-4">
        {cards.map(([label, value, icon]) => (
          <div key={label} className="gn-card border border-border p-5">
            <i className={`fa-solid ${icon} text-primary text-xl`} aria-hidden="true" />
            <p className="mt-3 font-display text-3xl text-foreground">{value}</p>
            <p className="mt-1 text-xs font-bold uppercase tracking-wider text-muted-foreground">{label}</p>
          </div>
        ))}
      </div>

      <div className="mt-8 grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <section className="gn-card border border-border p-6">
          <h2 className="font-display text-2xl text-foreground">Eligible Payout Amount</h2>
          <div className="mt-5 space-y-3 text-sm text-muted-foreground">
            <p><strong className="text-foreground">Available for payout:</strong> {formatPrice(stats.pending_earnings)}</p>
            <p><strong className="text-foreground">Paid or requested payouts deducted:</strong> Yes</p>
          </div>
        </section>
        <section className="gn-card border border-border p-6">
          <h2 className="font-display text-xl text-foreground">Commission Payable</h2>
          <div className="mt-5 space-y-3 text-sm text-muted-foreground">
            <p><strong className="text-foreground">Outstanding:</strong> {formatPrice(stats.commission_outstanding)}</p>
            <p><strong className="text-foreground">Total Cash Collected:</strong> {formatPrice(stats.total_cash_collected)}</p>
          </div>
        </section>
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_1fr]">
        <section className="gn-card border border-border p-6">
          <h2 className="font-display text-xl text-foreground">Available</h2>
          <p className="mt-4 font-display text-3xl text-foreground">{formatPrice(stats.available_balance)}</p>
          <p className="mt-2 text-xs text-muted-foreground">Net earnings from completed, paid Cash and Khalti bookings. Payout eligibility is calculated separately.</p>
        </section>
        <section className="gn-card border border-border p-6">
          <h2 className="font-display text-xl text-foreground">Paid Out</h2>
          <p className="mt-3 font-display text-2xl text-foreground">{formatPrice(stats.total_paid_out)}</p>
          <p className="mt-1 text-xs text-muted-foreground">Successfully completed payouts only.</p>
          <div className="mt-5 space-y-2 text-xs text-muted-foreground">
            {payouts.slice(0, 3).map((payout) => <p key={payout.id}>Payout #{payout.id}: {formatPrice(payout.amount)} · {payout.status}</p>)}
            {!payouts.length ? <p>No payouts recorded yet.</p> : null}
          </div>
          <Link to="/vendor/bookings" className="gn-btn gn-btn-outline mt-6">Manage Bookings</Link>
        </section>
      </div>
    </div>
  );
}
