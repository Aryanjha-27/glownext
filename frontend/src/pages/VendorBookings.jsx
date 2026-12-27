import { useCallback, useEffect, useState } from "react";
import { vendorBookingApi } from "@/api/bookingApi";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { ErrorMessage } from "@/components/ErrorMessage";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { formatDate } from "@/utils/formatDate";
import { formatPrice } from "@/utils/formatPrice";

export default function VendorBookings() {
  return <ProtectedRoute requireUserType="Vendor"><VendorBookingsContent /></ProtectedRoute>;
}

function VendorBookingsContent() {
  const [filter, setFilter] = useState("All");
  const [bookings, setBookings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState(null);
  const [declineTarget, setDeclineTarget] = useState(null);
  const [declineReason, setDeclineReason] = useState("No staff available");
  const [customDeclineReason, setCustomDeclineReason] = useState("");
  const [expandedBooking, setExpandedBooking] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await vendorBookingApi.list(filter);
      setBookings(data.results ?? []);
    } catch (requestError) {
      setError(requestError);
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = async (booking, action) => {
    if (action === "decline") {
      setDeclineTarget(booking);
      setDeclineReason("No staff available");
      setCustomDeclineReason("");
      return;
    }

    setBusy(`${booking.bid}:${action}`);
    setError(null);
    try {
      await vendorBookingApi[action](booking.bid, undefined);
      await load();
    } catch (requestError) {
      setError(requestError);
    } finally {
      setBusy("");
    }
  };

  const handleDeclineSubmit = async () => {
    if (!declineTarget) return;

    const finalReason = declineReason === "Other"
      ? (customDeclineReason.trim() || "Other")
      : declineReason;

    setBusy(`${declineTarget.bid}:decline`);
    setError(null);
    try {
      await vendorBookingApi.decline(declineTarget.bid, finalReason);
      setDeclineTarget(null);
      setDeclineReason("No staff available");
      setCustomDeclineReason("");
      await load();
    } catch (requestError) {
      setError(requestError);
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="gn-container py-12">
      <p className="gn-eyebrow text-primary">Vendor Bookings</p>
      <h1 className="mt-1 font-display text-4xl text-foreground">Appointments for your studio</h1>
      <div className="mt-6 flex flex-wrap gap-2">
        {["All", "Pending", "Confirmed", "Completed", "Declined", "Cancelled"].map((status) => (
          <button
            key={status}
            onClick={() => setFilter(status)}
            className={`gn-chip ${filter === status ? "bg-primary text-primary-foreground font-bold" : ""}`}
          >
            {status}
          </button>
        ))}
      </div>

      {error ? (
        <div className="mt-6">
          <ErrorMessage error={error} onRetry={load} />
        </div>
      ) : null}

      {loading ? (
        <div className="mt-8">
          <LoadingSpinner label="Loading your bookings..." />
        </div>
      ) : (
        <div className="mt-8 space-y-4">
          {bookings.map((booking) => {
            const service = booking.service;
            const customer = booking.customer;
            const customerProfile = customer?.profile;
            const actionKey = (action) => `${booking.bid}:${action}`;
            const detailsId = `booking-details-${booking.bid}`;
            const isExpanded = expandedBooking === booking.bid;

            return (
              <article key={booking.bid} className="gn-card border border-border p-6">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <h2 className="text-lg font-bold">{service?.title || "Service booking"}</h2>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {booking.customer?.profile?.full_name ||
                        booking.customer?.username ||
                        booking.customer?.email}{" "}
                      · {formatDate(booking.scheduled_date)} · {booking.scheduled_time}
                    </p>
                    <button
                      type="button"
                      aria-expanded={isExpanded}
                      aria-controls={detailsId}
                      onClick={() => setExpandedBooking(isExpanded ? null : booking.bid)}
                      className="mt-2 text-sm font-semibold text-primary hover:underline"
                    >
                      {isExpanded ? "Hide customer details" : "View customer details"}
                    </button>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {booking.service_type} visit · {formatPrice(booking.total)}
                    </p>
                  </div>
                  <span className="gn-badge bg-secondary text-secondary-foreground">
                    {booking.booking_status}
                  </span>
                </div>

                {isExpanded ? (
                  <section
                    id={detailsId}
                    aria-label="Customer booking details"
                    className="mt-5 rounded-xl border border-border bg-muted/40 p-4"
                  >
                    <h3 className="font-semibold text-foreground">Customer details</h3>
                    <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
                      <div>
                        <dt className="text-muted-foreground">Name</dt>
                        <dd className="font-medium text-foreground">
                          {customerProfile?.full_name || customer?.username || "Not provided"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Email</dt>
                        <dd className="font-medium text-foreground">
                          {customer?.email || "Not provided"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Phone</dt>
                        <dd className="font-medium text-foreground">
                          {customerProfile?.mobile || "Not provided"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-muted-foreground">Service address</dt>
                        <dd className="font-medium text-foreground">
                          {booking.address ||
                            (booking.service_type === "Store"
                              ? "At the studio"
                              : "Not provided")}
                        </dd>
                      </div>
                      {customerProfile?.address &&
                      customerProfile.address !== booking.address ? (
                        <div>
                          <dt className="text-muted-foreground">Profile address</dt>
                          <dd className="font-medium text-foreground">
                            {customerProfile.address}
                          </dd>
                        </div>
                      ) : null}
                    </dl>
                    {booking.note ? (
                      <p className="mt-3 border-t border-border pt-3 text-sm">
                        <span className="text-muted-foreground">Customer note: </span>
                        <span className="text-foreground">{booking.note}</span>
                      </p>
                    ) : null}
                  </section>
                ) : null}

                {declineTarget?.bid === booking.bid ? (
                  <div className="mt-5 space-y-3 rounded-xl border border-orange-200 bg-orange-50 p-4">
                    <p className="font-semibold text-orange-900">Why decline this booking?</p>
                    <select
                      value={declineReason}
                      onChange={(event) => setDeclineReason(event.target.value)}
                      className="gn-input w-full"
                    >
                      <option value="No staff available">No staff available</option>
                      <option value="Other">Other</option>
                    </select>
                    {declineReason === "Other" ? (
                      <textarea
                        value={customDeclineReason}
                        onChange={(event) => setCustomDeclineReason(event.target.value)}
                        placeholder="Enter the reason for declining this booking"
                        className="gn-input w-full min-h-[88px]"
                      />
                    ) : null}
                    <div className="flex flex-wrap gap-2">
                      <button
                        disabled={busy === actionKey("decline")}
                        onClick={handleDeclineSubmit}
                        className="gn-btn gn-btn-primary"
                      >
                        Confirm decline
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeclineTarget(null)}
                        className="gn-btn gn-btn-outline"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : null}

                {booking.booking_status === "Pending" ? (
                  <div className="mt-5 flex flex-wrap gap-2">
                    <button
                      disabled={busy === actionKey("confirm")}
                      onClick={() => act(booking, "confirm")}
                      className="gn-btn gn-btn-primary"
                    >
                      Confirm
                    </button>
                    <button
                      disabled={busy === actionKey("decline")}
                      onClick={() => act(booking, "decline")}
                      className="gn-btn gn-btn-outline"
                    >
                      Decline
                    </button>
                  </div>
                ) : null}

                {booking.booking_status === "Confirmed" ? (
                  <button
                    disabled={busy === actionKey("complete")}
                    onClick={() => act(booking, "complete")}
                    className="gn-btn gn-btn-primary mt-5"
                  >
                    Mark completed
                  </button>
                ) : null}
              </article>
            );
          })}
          {!bookings.length ? (
            <div className="gn-card border border-border p-8 text-center text-muted-foreground">
              No bookings match this filter.
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
