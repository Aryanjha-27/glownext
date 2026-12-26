import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { getService } from "@/api/serviceApi";
import { createBooking } from "@/api/bookingApi";
import { initiateKhaltiPayment } from "@/api/paymentApi";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { formatPrice } from "@/utils/formatPrice";
import { ErrorMessage } from "@/components/ErrorMessage";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { FieldError } from "@/components/FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";

export default function BookService() {
  return (
    <ProtectedRoute requireUserType="Customer">
      <BookingForm />
    </ProtectedRoute>
  );
}

function BookingForm() {
  const { slug, sid } = useParams();
  const serviceIdentifier = slug ?? sid;
  const navigate = useNavigate();
  const draftStorageKey = `glownext.bookingDraft.${serviceIdentifier ?? "unknown"}`;

  const [service, setService] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);

  const [date, setDate] = useState("");
  const [time, setTime] = useState("10:00");
  const [serviceType, setServiceType] = useState("Home");
  const [paymentMethod, setPaymentMethod] = useState("Khalti");
  const [notes, setNotes] = useState("");
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [bookingError, setBookingError] = useState(null);

  useEffect(() => {
    if (!serviceIdentifier || typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(draftStorageKey);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (saved.date) setDate(saved.date);
      if (saved.time) setTime(saved.time);
      if (saved.serviceType) setServiceType(saved.serviceType);
      if (saved.paymentMethod) setPaymentMethod(saved.paymentMethod);
      if (saved.notes) setNotes(saved.notes);
      if (saved.address) setAddress(saved.address);
    } catch {
      window.localStorage.removeItem(draftStorageKey);
    }
  }, [draftStorageKey, serviceIdentifier]);

  useEffect(() => {
    if (!serviceIdentifier || typeof window === "undefined") return;
    const draft = { date, time, serviceType, paymentMethod, notes, address };
    window.localStorage.setItem(draftStorageKey, JSON.stringify(draft));
  }, [address, date, draftStorageKey, notes, paymentMethod, serviceIdentifier, serviceType, time]);

  const today = new Date();
  const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const currentTime = `${String(today.getHours()).padStart(2, "0")}:${String(today.getMinutes()).padStart(2, "0")}`;
  const dateMin = localDate;
  const timeMin = date === localDate ? currentTime : "00:00";

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError(null);
    getService(serviceIdentifier)
      .then((data) => {
        if (active) {
          setService(data);
          if (data.service_type === "Home" || data.service_type === "Store") {
            setServiceType(data.service_type);
          }
        }
      })
      .catch((err) => {
        if (active) setError(err);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [serviceIdentifier]);

  if (isLoading) return <LoadingSpinner label="Loading service..." />;
  if (error) return <ErrorMessage error={error} />;
  if (!service) return null;

  const availableServiceTypes = service.service_type === "Both"
    ? ["Home", "Store"]
    : [service.service_type === "Home" ? "Home" : "Store"];

  const handleSubmit = async (e) => {
    e.preventDefault();
    setBookingError(null);

    if (!date || !time) {
      const fieldErrors = {};
      if (!date) fieldErrors.scheduled_date = ["Please choose an appointment date."];
      if (!time) fieldErrors.scheduled_time = ["Please choose an appointment time."];
      setBookingError({ fieldErrors });
      return;
    }

    const selectedDateTime = new Date(`${date}T${time}:00`);
    if (selectedDateTime < new Date()) {
      setBookingError({ fieldErrors: { scheduled_date: ["Past dates and times are not allowed. Please select a future appointment."] } });
      return;
    }

    setBusy(true);

    try {
      const bookingData = {
        service_id: service.id,
        scheduled_date: date,
        scheduled_time: time,
        service_type: serviceType,
        payment_method: paymentMethod,
        notes,
        address,
      };
      if (paymentMethod === "Khalti") {
        const payment = await initiateKhaltiPayment(bookingData);
        if (!payment?.payment_url) {
          throw new Error("Khalti could not start your payment. No booking was saved. Please use cash on service for now or try again later.");
        }
        if (typeof window !== "undefined") {
          window.localStorage.removeItem(draftStorageKey);
        }
        window.location.assign(payment.payment_url);
        return;
      }

      const res = await createBooking(bookingData);
      if (typeof window !== "undefined") {
        window.localStorage.removeItem(draftStorageKey);
      }
      navigate(`/booking/success?bid=${res.bid}`);
    } catch (err) {
      if (paymentMethod === "Khalti" && err?.kind === "network") {
        setBookingError(new Error("Khalti could not start your payment. No booking was saved. Please use cash on service for now or try again later."));
      } else {
        setBookingError(err);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="gn-container py-12">
      <div className="mx-auto max-w-2xl">
        <span className="gn-eyebrow text-primary">Checkout</span>
        <h1 className="mt-1 font-display text-4xl text-foreground">Book Appointment</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Confirm date, time, and service setting for <strong className="text-foreground">{service.title}</strong>.
        </p>

        <form className="gn-card mt-8 p-8 border border-border space-y-6" onSubmit={handleSubmit} onInvalidCapture={(event) => recordInvalidField(event, setBookingError)}>
          <div className="flex items-center justify-between border-b border-border pb-4">
            <div>
              <h3 className="font-bold text-lg">{service.title}</h3>
              <p className="text-xs text-muted-foreground">by {service.vendor_name}</p>
            </div>
            <div className="text-right font-display text-2xl text-primary">
              {formatPrice(service.effective_price)}
            </div>
          </div>

          <div>
            <label className="gn-label block font-semibold mb-2">Location / Setting:</label>
            <div className={`grid gap-3 ${availableServiceTypes.length === 1 ? "grid-cols-1" : "grid-cols-2"}`} role="group" aria-label="Location / Setting" aria-invalid={Boolean(bookingError?.fieldErrors?.service_type)} aria-describedby={bookingError?.fieldErrors?.service_type ? "booking-service-type-error" : undefined}>
              {availableServiceTypes.map((type) => (
                <button
                  key={type}
                  type="button"
                  onClick={() => {
                    setServiceType(type);
                    setBookingError((current) => clearFieldError(current, "service_type"));
                  }}
                  className={`gn-btn py-3 text-sm font-bold border ${serviceType === type
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-secondary/40 text-foreground border-border hover:bg-secondary"
                    }`}
                >
                  {type === "Home" ? "🏠 Doorstep Home Visit" : "💈 Salon Studio Visit"}
                </button>
              ))}
            </div>
              <FieldError error={bookingError} name="service_type" id="booking-service-type-error" />
          </div>

          {serviceType === "Home" ? (
            <div>
              <label className="gn-label" htmlFor="address">
                Your Delivery / Home Address <span className="text-red-500">*</span>
              </label>
              <input
                id="address"
                name="address"
                type="text"
                required
                placeholder="e.g. House No. 42, Baneshwor, Kathmandu"
                value={address}
                aria-invalid={Boolean(bookingError?.fieldErrors?.address)}
                aria-describedby={bookingError?.fieldErrors?.address ? "booking-address-error" : undefined}
                onChange={(e) => {
                  setAddress(e.target.value);
                  setBookingError((current) => clearFieldError(current, "address"));
                }}
                className="gn-input mt-1.5 w-full"
              />
              <FieldError error={bookingError} name="address" id="booking-address-error" />
            </div>
          ) : null}

          <div>
            <label className="gn-label block font-semibold mb-2">Payment method:</label>
            <div className="grid grid-cols-2 gap-3" role="group" aria-label="Payment method" aria-invalid={Boolean(bookingError?.fieldErrors?.payment_method)} aria-describedby={bookingError?.fieldErrors?.payment_method ? "booking-payment-method-error" : undefined}>
              {["Khalti", "COD"].map((method) => (
                <button
                  key={method}
                  type="button"
                  onClick={() => {
                    setPaymentMethod(method);
                    setBookingError((current) => clearFieldError(current, "payment_method"));
                  }}
                  className={`gn-btn py-3 text-sm font-bold border ${paymentMethod === method
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-secondary/40 text-foreground border-border hover:bg-secondary"
                    }`}
                >
                  {method === "Khalti" ? "Pay with Khalti" : "Cash on service"}
                </button>
              ))}
            </div>
            <FieldError error={bookingError} name="payment_method" id="booking-payment-method-error" />
            <p className="mt-2 text-xs text-muted-foreground">
              {paymentMethod === "Khalti"
                ? "You will be redirected to Khalti to complete payment."
                : "Pay the specialist after your appointment is completed."}
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="gn-label" htmlFor="date">
                Scheduled Date <span className="text-red-500">*</span>
              </label>
              <input
                id="date"
                name="scheduled_date"
                type="date"
                required
                min={dateMin}
                value={date}
                aria-invalid={Boolean(bookingError?.fieldErrors?.scheduled_date || bookingError?.fieldErrors?.date)}
                aria-describedby={bookingError?.fieldErrors?.scheduled_date || bookingError?.fieldErrors?.date ? "booking-date-error" : undefined}
                onChange={(e) => {
                  setDate(e.target.value);
                  setBookingError((current) => clearFieldError(current, ["scheduled_date", "date"]));
                }}
                className="gn-input mt-1.5 w-full"
              />
              <FieldError error={bookingError} name={["scheduled_date", "date"]} id="booking-date-error" />
            </div>
            <div>
              <label className="gn-label" htmlFor="time">
                Preferred Time <span className="text-red-500">*</span>
              </label>
              <input
                id="time"
                name="scheduled_time"
                type="time"
                required
                min={timeMin}
                value={time}
                aria-invalid={Boolean(bookingError?.fieldErrors?.scheduled_time || bookingError?.fieldErrors?.time)}
                aria-describedby={bookingError?.fieldErrors?.scheduled_time || bookingError?.fieldErrors?.time ? "booking-time-error" : undefined}
                onChange={(e) => {
                  setTime(e.target.value);
                  setBookingError((current) => clearFieldError(current, ["scheduled_time", "time"]));
                }}
                className="gn-input mt-1.5 w-full"
              />
              <FieldError error={bookingError} name={["scheduled_time", "time"]} id="booking-time-error" />
            </div>
          </div>

          <div>
            <label className="gn-label" htmlFor="notes">
              Special Requests / Instructions
            </label>
            <textarea
              id="notes"
              name="notes"
              rows={3}
              placeholder="Any hair/skin preferences or special instructions for the specialist..."
              value={notes}
              aria-invalid={Boolean(bookingError?.fieldErrors?.notes)}
              aria-describedby={bookingError?.fieldErrors?.notes ? "booking-notes-error" : undefined}
              onChange={(e) => {
                setNotes(e.target.value);
                setBookingError((current) => clearFieldError(current, "notes"));
              }}
              className="gn-input mt-1.5 w-full"
            />
            <FieldError error={bookingError} name="notes" id="booking-notes-error" />
          </div>

          {bookingError ? <ErrorMessage error={bookingError} /> : null}

          <button
            type="submit"
            disabled={busy}
            className="gn-btn gn-btn-primary w-full py-3.5 text-base font-bold"
          >
            {busy ? "Confirming Booking..." : "Confirm & Book Appointment"}
          </button>
        </form>
      </div>
    </div>
  );
}
