import { useEffect, useRef, useState } from "react";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { ErrorMessage } from "@/components/ErrorMessage";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { getMyVendorEarnings, payVendorCommission, requestVendorPayout } from "@/api/vendorApi";
import { formatPrice } from "@/utils/formatPrice";
import { FieldError } from "@/components/FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";
import "./VendorEarnings.css";

export default function VendorEarnings() {
  return <ProtectedRoute requireUserType="Vendor"><VendorEarningsContent /></ProtectedRoute>;
}

function VendorEarningsContent() {
  const [earnings, setEarnings] = useState(null);
  const [error, setError] = useState(null);
  const [payoutAmount, setPayoutAmount] = useState("");
  const [payoutError, setPayoutError] = useState(null);
  const [isRequesting, setIsRequesting] = useState(false);
  const [commissionAmount, setCommissionAmount] = useState("");
  const [commissionError, setCommissionError] = useState("");
  const [commissionNotice, setCommissionNotice] = useState("");
  const [isPayingCommission, setIsPayingCommission] = useState(false);
  const commissionRequestId = useRef(null);
  const commissionSubmissionLock = useRef(false);

  const load = () => {
    setError(null);
    getMyVendorEarnings().then(setEarnings).catch(setError);
  };

  const requestPayout = async (event) => {
    event.preventDefault();
    setPayoutError(null);
    setIsRequesting(true);
    try {
      await requestVendorPayout(payoutAmount);
      setPayoutAmount("");
      load();
    } catch (requestError) {
      setPayoutError(requestError);
    } finally {
      setIsRequesting(false);
    }
  };

  const submitCommissionPayment = async (event) => {
    event.preventDefault();
    if (commissionSubmissionLock.current) return;
    setCommissionError("");

    const outstanding = Number(earnings.commission_outstanding ?? 0);
    const amount = Number(commissionAmount);
    const amountCents = Math.round(amount * 100);
    const outstandingCents = Math.round(outstanding * 100);
    if (!Number.isFinite(amount) || amountCents <= 0) {
      setCommissionError("Enter an amount greater than Rs. 0.00.");
      return;
    }
    if (Math.abs(amount * 100 - amountCents) > 0.000001) {
      setCommissionError("Enter an amount with no more than two decimal places.");
      return;
    }
    if (amountCents > outstandingCents) {
      setCommissionError(`The amount cannot exceed the outstanding commission of ${formatPrice(outstanding)}.`);
      return;
    }

    commissionSubmissionLock.current = true;
    setIsPayingCommission(true);
    try {
      commissionRequestId.current ??= globalThis.crypto?.randomUUID?.();
      if (!commissionRequestId.current) {
        throw new Error("Secure payment request references are unavailable in this browser.");
      }
      const result = await payVendorCommission(commissionAmount, commissionRequestId.current);
      setEarnings((current) => ({
        ...current,
        commission_received: result.commission_received,
        commission_outstanding: result.commission_outstanding,
        commission_payable: result.commission_payable,
      }));
      setCommissionNotice(
        `Internal commission adjustment of ${formatPrice(amount)} recorded. Remaining balance: ${formatPrice(result.commission_outstanding)}.`,
      );
      setCommissionAmount("");
      setCommissionError("");
      commissionRequestId.current = null;
    } catch (paymentError) {
      setCommissionError(paymentError.message || "Commission adjustment could not be recorded.");
    } finally {
      commissionSubmissionLock.current = false;
      setIsPayingCommission(false);
    }
  };

  useEffect(load, []);

  if (error) return <div className="gn-container py-12"><ErrorMessage error={error} onRetry={load} /></div>;
  if (!earnings) return <LoadingSpinner label="Loading your earnings..." />;

  const financeCards = [
    {
      label: "Total Earnings",
      amount: earnings.total_earned ?? 0,
      subtitle: "Gross value of eligible completed bookings, before commission.",
      kind: "earnings",
    },
    {
      label: "Net Earnings",
      amount: earnings.net_earnings ?? 0,
      subtitle: "Completed-booking earnings after GlowNext commission.",
      kind: "net",
    },
    {
      label: "Total Khalti Payments",
      amount: earnings.total_khalti_payments ?? 0,
      subtitle: "Customer payments successfully received through Khalti.",
      kind: "khalti",
    },
    {
      label: "Eligible Payout Balance",
      amount: earnings.eligible_payout_amount ?? 0,
      subtitle: "Net Khalti earnings available to withdraw after payouts.",
      kind: "payout",
    },
    {
      label: "Outstanding Commission",
      amount: earnings.commission_outstanding ?? 0,
      subtitle: "Unsettled commission from confirmed cash bookings only.",
      kind: "commission",
    },
    {
      label: "Total Cash Collected",
      amount: earnings.total_cash_collected ?? 0,
      subtitle: "Full amount confirmed by customers for cash bookings.",
      kind: "cash",
    },
    {
      label: "Total Withdrawn",
      amount: earnings.total_paid_out ?? 0,
      subtitle: "Payouts successfully paid to you.",
      kind: "withdrawn",
    },
  ];

  return (
    <main className="gn-container vf-page">
      <header className="vf-page-header">
        <div>
          <p className="gn-eyebrow">Vendor Finance</p>
          <h1 className="vf-page-title">Your finances</h1>
          <p className="vf-page-description">A clear view of your earnings, commission, and withdrawals.</p>
        </div>
      </header>

      <section className="vf-metrics-grid" aria-label="Finance summary">
        {financeCards.map((card) => (
          <article
            key={card.label}
            className={`gn-card vf-metric-card vf-metric-card--${card.kind}`}
          >
            <p className="vf-metric-label">{card.label}</p>
            <p className="vf-metric-value">{formatPrice(card.amount)}</p>
            <p className="vf-metric-subtitle">{card.subtitle}</p>
          </article>
        ))}
      </section>

      <div className="vf-action-grid">
        <section className="gn-card vf-panel">
          <div className="vf-panel-header">
            <div>
              <p className="vf-panel-kicker">Commission</p>
              <h2 className="vf-panel-title">Commission payable</h2>
            </div>
            <span className="vf-panel-icon vf-panel-icon--commission" aria-hidden="true">%</span>
          </div>
          <p className="vf-panel-copy">
            Outstanding commission from confirmed cash bookings:{" "}
            <strong>{formatPrice(earnings.commission_outstanding ?? 0)}</strong>
          </p>
          <p className="vf-panel-supporting">
            Internal adjustments recorded: {formatPrice(earnings.commission_received ?? 0)}
          </p>
          {commissionNotice ? (
            <p className="vf-success-note" role="status">{commissionNotice}</p>
          ) : null}

          <form
            className="vf-payout-form"
            onSubmit={submitCommissionPayment}
            noValidate
          >
            <div className="vf-payout-field">
              <label className="vf-input-label" htmlFor="commission-payment-amount">Amount to settle</label>
              <input
                id="commission-payment-amount"
                name="commissionAmount"
                className="gn-input"
                type="number"
                min="0.01"
                max={earnings.commission_outstanding ?? 0}
                step="0.01"
                value={commissionAmount}
                onChange={(event) => {
                  if (event.target.value !== commissionAmount) {
                    commissionRequestId.current = null;
                  }
                  setCommissionAmount(event.target.value);
                  setCommissionError("");
                }}
                aria-invalid={Boolean(commissionError)}
                aria-describedby={commissionError ? "commission-payment-error" : undefined}
                placeholder="Enter amount"
                disabled={isPayingCommission || Number(earnings.commission_outstanding ?? 0) <= 0}
              />
              {commissionError ? (
                <p id="commission-payment-error" className="vf-form-error" role="alert">
                  {commissionError}
                </p>
              ) : null}
            </div>
            <button
              type="submit"
              className="vf-action-button vf-action-button--primary"
              disabled={isPayingCommission || Number(earnings.commission_outstanding ?? 0) <= 0}
            >
              {isPayingCommission ? "Processing..." : "Settle Commission"}
            </button>
          </form>
        </section>

        <section className="gn-card vf-panel">
          <div className="vf-panel-header">
            <div>
              <p className="vf-panel-kicker">Withdrawals</p>
              <h2 className="vf-panel-title">Withdraw earnings</h2>
            </div>
            <span className="vf-panel-icon vf-panel-icon--withdraw" aria-hidden="true">↗</span>
          </div>
          <p className="vf-panel-copy">
            Eligible Khalti balance: <strong>{formatPrice(earnings.eligible_payout_amount)}</strong>
          </p>
          <form
            className="vf-payout-form"
            onSubmit={requestPayout}
            onInvalidCapture={(event) => recordInvalidField(event, setPayoutError)}
          >
            <div className="vf-payout-field">
              <label className="vf-input-label" htmlFor="payout-amount">Amount to withdraw</label>
              <input
                id="payout-amount"
                name="amount"
                className="gn-input"
                type="number"
                min="0.01"
                step="0.01"
                max={earnings.eligible_payout_amount}
                value={payoutAmount}
                aria-invalid={Boolean(payoutError?.fieldErrors?.amount)}
                aria-describedby={payoutError?.fieldErrors?.amount ? "payout-amount-error" : undefined}
                onChange={(event) => {
                  setPayoutAmount(event.target.value);
                  setPayoutError((current) => clearFieldError(current, "amount"));
                }}
                placeholder="Enter amount"
                required
              />
              <FieldError error={payoutError} name="amount" id="payout-amount-error" />
            </div>
            <button
              className="vf-action-button vf-action-button--primary"
              type="submit"
              disabled={isRequesting || Number(earnings.eligible_payout_amount) <= 0}
            >
              {isRequesting ? "Requesting..." : "Withdraw Earnings"}
            </button>
          </form>
          {payoutError ? <div className="vf-request-error"><ErrorMessage error={payoutError} /></div> : null}
        </section>
      </div>

      <section className="gn-card vf-history-panel">
        <div className="vf-panel-header">
          <div>
            <p className="vf-panel-kicker">Activity</p>
            <h2 className="vf-panel-title">Payout history</h2>
          </div>
        </div>
        <div className="vf-history-list">
          {earnings.payouts?.map((payout) => (
            <div key={payout.id} className="vf-history-row">
              <span>
                Payout #{payout.id} {payout.booking_id ? `for booking ${payout.booking_id}` : ""}
              </span>
              <span className="vf-history-status">
                {formatPrice(payout.amount)} <span aria-hidden="true">·</span> {payout.status}
              </span>
            </div>
          ))}
          {!earnings.payouts?.length ? <p className="vf-empty-state">No payouts recorded yet.</p> : null}
        </div>
      </section>

    </main>
  );
}

