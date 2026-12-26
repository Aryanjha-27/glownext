import { useState, useEffect, useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import { getService } from "@/api/serviceApi";
import { formatPrice } from "@/utils/formatPrice";
import { RatingStars } from "@/components/RatingStars";
import { ServicePhotoGallery } from "@/components/ServicePhotoGallery";
import { ReviewCard } from "@/components/ReviewCard";
import { listServiceReviews } from "@/api/reviewApi";
import { ErrorMessage } from "@/components/ErrorMessage";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { formatDuration } from "@/utils/formatDuration";
import { formatOperatingDays } from "@/utils/formatOperatingDays";

export default function ServiceDetail() {
  const { slug } = useParams();

  const [service, setService] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [reviews, setReviews] = useState([]);

  const fetchService = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await getService(slug);
      setService(data);
      const reviewData = await listServiceReviews(data.slug);
      setReviews(reviewData.results ?? []);
    } catch (err) {
      setError(err);
    } finally {
      setIsLoading(false);
    }
  }, [slug]);

  useEffect(() => {
    void fetchService();
  }, [fetchService]);

  if (isLoading) return <LoadingSpinner label="Loading service details..." />;
  if (error) return <ErrorMessage error={error} onRetry={fetchService} />;
  if (!service) return null;

  const photos = service.images?.length
    ? service.images
    : service.thumbnail
      ? [{ id: "legacy", image: service.thumbnail, is_primary: true }]
      : [];
  const vendorAddress = [
    service.vendor?.address,
    service.vendor?.user?.profile?.address,
    service.vendor?.city,
    service.vendor?.country,
  ]
    .map((part) => part?.trim())
    .filter(Boolean)
    .filter((part, index, parts) => parts.indexOf(part) === index)
    .join(", ");
  const operatingDays = Array.isArray(service.vendor?.operating_days)
    ? service.vendor.operating_days
    : [];

  return (
    <div className="gn-container py-12">
      <Link to="/services" className="text-sm font-semibold text-primary hover:underline">
        &larr; Back to all services
      </Link>

      <div className="mt-6 grid gap-10 lg:grid-cols-2">
        <ServicePhotoGallery photos={photos} title={service.title} />

        <div className="flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between gap-4">
              <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                {service.category_name ?? "Beauty Treatment"}
              </span>
              <RatingStars rating={service.average_rating} count={service.review_count} />
            </div>

            <h1 className="mt-2 font-display text-3xl sm:text-4xl text-foreground">
              {service.title}
            </h1>

            <p className="mt-2 text-sm text-muted-foreground">
              Offered by{" "}
              <Link to={`/vendors/${service.vendor_slug ?? ""}`} className="font-semibold text-primary hover:underline">
                {service.vendor_name ?? "Salon Studio"}
              </Link>
            </p>
            {vendorAddress ? (
              <p className="mt-2 flex items-start gap-2 text-sm text-muted-foreground">
                <i className="fa-solid fa-location-dot mt-0.5 text-primary" aria-hidden="true" />
                <span>{vendorAddress}</span>
              </p>
            ) : null}

            <div className="mt-6 flex items-baseline gap-3">
              <span className="font-display text-4xl text-foreground">
                {formatPrice(service.effective_price ?? service.price)}
              </span>
            </div>

            <div className="mt-6 space-y-3 rounded-2xl bg-secondary/30 p-5 text-sm border border-border">
              <div className="flex items-center gap-3">
                <i className="fa-solid fa-clock text-primary" />
                <span>Duration: {formatDuration(service.duration_minutes)}</span>
              </div>
              <div className="flex items-center gap-3">
                <i className="fa-solid fa-house-chimney text-primary" />
                <span>
                  Service Type:{" "}
                  {service.service_type === "Both"
                    ? "Home Visit or In-Store"
                    : `${service.service_type} Visit`}
                </span>
              </div>
              {service.vendor?.opening_time && service.vendor?.closing_time && operatingDays.length > 0 ? (
                <div className="flex items-center gap-3">
                    <i className="fa-solid fa-business-time text-primary" />
                    <span>
                      Salon hours: {formatOperatingDays(operatingDays)} ·{" "}
                      {service.vendor.opening_time.slice(0, 5)}–
                      {service.vendor.closing_time.slice(0, 5)}
                    </span>
                </div>
              ) : null}
            </div>

            <div className="mt-6">
              <h3 className="font-bold text-foreground">Description</h3>
              <p className="mt-2 text-sm text-muted-foreground leading-relaxed whitespace-pre-line">
                {service.description ? <span dangerouslySetInnerHTML={{ __html: sanitizeDescription(service.description) }} /> : "No description provided for this service."}
              </p>
            </div>
          </div>

          <div className="mt-8 pt-6 border-t border-border flex gap-4">
            <Link
              to={`/booking/${service.slug ?? service.sid}`}
              className="gn-btn gn-btn-primary flex-1 py-3 text-center text-base font-bold"
            >
              Book Now &rarr;
            </Link>
          </div>
        </div>
      </div>

      <section className="mt-12 border-t border-border pt-10">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="gn-eyebrow text-primary">Client feedback</p>
            <h2 className="mt-1 font-display text-3xl text-foreground">Reviews</h2>
          </div>
          <RatingStars rating={service.average_rating} count={service.review_count} />
        </div>
        {reviews.length ? (
          <div className="mt-6 grid gap-4 md:grid-cols-2">
            {reviews.map((review) => <ReviewCard key={review.id ?? review.rid} review={review} />)}
          </div>
        ) : (
          <p className="mt-6 text-sm text-muted-foreground">No written reviews yet.</p>
        )}
      </section>
    </div>
  );
}

function sanitizeDescription(html) {
  if (typeof DOMParser === "undefined") return "";
  const document = new DOMParser().parseFromString(html, "text/html");
  const allowedTags = new Set([
    "P", "BR", "B", "STRONG", "I", "EM", "U", "UL", "OL", "LI",
    "H1", "H2", "H3", "H4", "BLOCKQUOTE", "A", "SPAN", "DIV",
  ]);
  document.body.querySelectorAll("*").forEach((node) => {
    if (!allowedTags.has(node.tagName)) node.replaceWith(...node.childNodes);
  });
  document.querySelectorAll("*").forEach((node) => {
    [...node.attributes].forEach((attribute) => {
      const name = attribute.name.toLowerCase();
      if (name !== "href" && name !== "title" && name !== "target" && name !== "rel") {
        node.removeAttribute(attribute.name);
      } else if (name === "href" && !/^https?:\/\//i.test(attribute.value) && !/^mailto:/i.test(attribute.value)) {
        node.removeAttribute(attribute.name);
      }
    });
  });
  return document.body.innerHTML;
}
