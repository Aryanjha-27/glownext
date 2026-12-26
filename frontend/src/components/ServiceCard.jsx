import { Link } from "react-router-dom";
import { imageUrl } from "@/utils/imageUrl";
import { formatPrice } from "@/utils/formatPrice";
import { RatingStars } from "./RatingStars";

function ServiceCard({ service }) {
  const slug = service.slug ?? service.sid;
  const thumb = imageUrl(service.thumbnail);
  const vendorAddress = service.vendor?.address
    || service.vendor?.user?.profile?.address
    || [service.vendor?.city, service.vendor?.country].filter(Boolean).join(", ");

  return (
    <article className="gn-card group flex h-full flex-col overflow-hidden transition duration-300 hover:-translate-y-1 hover:shadow-[var(--shadow-lift)]">
      <div className="relative">
        <Link to={`/services/${slug}`} className="block">
          {thumb ? (
            <img
              src={thumb}
              alt={service.title}
              loading="lazy"
              width={1024}
              height={768}
              className="block aspect-[4/3] w-full object-cover"
              style={{
                objectPosition: `${service.thumbnail_focal_x ?? 50}% ${service.thumbnail_focal_y ?? 50}%`,
              }}
            />
          ) : (
            <div className="grid aspect-[4/3] w-full place-items-center bg-secondary text-secondary-foreground/40">
              <i className="fa-regular fa-image text-3xl" aria-hidden="true" />
            </div>
          )}
        </Link>
        <div className="absolute left-3 top-3 flex flex-col items-start gap-2">
          {service.service_type ? (
            <span className="gn-badge bg-primary text-primary-foreground">
              {service.service_type === "Both" ? "Home or store" : `${service.service_type} visit`}
            </span>
          ) : null}
        </div>
      </div>

      <div className="flex flex-1 flex-col p-2.5">
        <div className="flex h-5 items-center justify-between gap-2">
          <span className="truncate text-[11px] font-bold uppercase tracking-widest text-muted-foreground">
            {service.category_name ?? "Uncategorised"}
          </span>
          <RatingStars rating={service.average_rating} count={service.review_count} />
        </div>

        <h3 className="mt-0.5 min-h-6 line-clamp-2 text-base font-bold leading-snug text-foreground">
          <Link to={`/services/${slug}`}>{service.title}</Link>
        </h3>
        <p className="mt-0.5 min-h-4 truncate text-xs text-muted-foreground">
          by {service.vendor_name ?? "Vendor"} · {service.duration_minutes ?? 60} minutes
        </p>
        {vendorAddress ? (
          <p className="mt-0.5 min-h-4 truncate text-xs text-muted-foreground">
            {vendorAddress}
          </p>
        ) : null}

        <div className="mt-auto flex items-baseline gap-2 pt-2">
          <span className="font-display text-xl text-foreground">
            {formatPrice(service.effective_price ?? service.price)}
          </span>
        </div>

        <div className="mt-2 flex gap-2">
          <Link to={`/services/${slug}`} className="gn-btn gn-btn-outline min-h-9 flex-1 px-2 py-2 text-center text-xs">
            View details
          </Link>
          <Link to={`/booking/${slug}`} className="gn-btn gn-btn-ink min-h-9 flex-1 px-2 py-2 text-center text-xs">
            Book now
          </Link>
        </div>
      </div>
    </article>
  );
}

export { ServiceCard };
