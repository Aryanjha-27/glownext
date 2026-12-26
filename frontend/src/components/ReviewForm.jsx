import { useState } from "react";
import { createReview } from "@/api/reviewApi";
import { ErrorMessage } from "./ErrorMessage";
import { FieldError } from "./FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";
function ReviewForm({ sid, bid, onDone }) {
  const [rating, setRating] = useState(5);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);
  if (done) {
    return (
      <p className="text-sm font-semibold text-foreground">
        Thanks — your review was sent for verification.
      </p>
    );
  }
  return (
    <form
      className="gn-card space-y-4 p-6"
      onInvalidCapture={(event) => recordInvalidField(event, setError)}
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          await createReview({ service: sid, booking: bid, rating, review: text });
          setDone(true);
          onDone?.();
        } catch (err) {
          setError(err);
        } finally {
          setBusy(false);
        }
      }}
    >
      <h3 className="font-display text-2xl text-foreground">Leave a review</h3>

      <div>
        <span className="gn-label">Your rating</span>
        <div
          className="mt-2 flex gap-1"
          role="group"
          aria-label="Your rating"
          aria-invalid={Boolean(error?.fieldErrors?.rating)}
          aria-describedby={error?.fieldErrors?.rating ? "review-rating-error" : undefined}
        >
          {[1, 2, 3, 4, 5].map((star) => (
            <button
              key={star}
              type="button"
              aria-label={`${star} star${star === 1 ? "" : "s"}`}
              onClick={() => {
                setRating(star);
                setError((current) => clearFieldError(current, "rating"));
              }}
              className="text-2xl text-accent"
            >
              <i className={star <= rating ? "fa-solid fa-star" : "fa-regular fa-star"} />
            </button>
          ))}
        </div>
        <FieldError error={error} name="rating" id="review-rating-error" />
      </div>

      <div>
        <label className="gn-label" htmlFor="review-text">
          How was your appointment?
        </label>
        <textarea
          id="review-text"
          name="review"
          value={text}
          required
          rows={4}
          aria-invalid={Boolean(error?.fieldErrors?.review)}
          aria-describedby={error?.fieldErrors?.review ? "review-text-error" : undefined}
          onChange={(e) => {
            setText(e.target.value);
            setError((current) => clearFieldError(current, "review"));
          }}
          className="gn-input mt-1"
          placeholder="Tell others what to expect…"
        />
        <FieldError error={error} name="review" id="review-text-error" />
      </div>

      {error ? <ErrorMessage error={error} /> : null}

      <button type="submit" className="gn-btn gn-btn-primary" disabled={busy}>
        {busy ? "Sending\u2026" : "Submit review"}
      </button>
    </form>
  );
}
export { ReviewForm };
