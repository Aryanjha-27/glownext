import { useCallback, useEffect, useRef, useState } from "react";
import { imageUrl } from "@/utils/imageUrl";

function ServicePhotoGallery({ photos, title }) {
  const primaryIndex = Math.max(photos.findIndex((photo) => photo.is_primary), 0);
  const [activeIndex, setActiveIndex] = useState(primaryIndex);
  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const touchStart = useRef(null);
  const activePhoto = photos[activeIndex];
  const showPhoto = useCallback((direction) => {
    if (!photos.length) return;
    setActiveIndex((current) => (current + direction + photos.length) % photos.length);
  }, [photos.length]);

  useEffect(() => {
    setActiveIndex(primaryIndex);
  }, [primaryIndex, photos]);

  useEffect(() => {
    if (!isPreviewOpen) return undefined;

    const previousOverflow = document.body.style.overflow;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setIsPreviewOpen(false);
      if (event.key === "ArrowLeft") showPhoto(-1);
      if (event.key === "ArrowRight") showPhoto(1);
    };
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [isPreviewOpen, showPhoto]);

  function handleTouchStart(event) {
    touchStart.current = event.changedTouches[0]?.clientX ?? null;
  }

  function handleTouchEnd(event) {
    const touchEnd = event.changedTouches[0]?.clientX;
    if (touchStart.current === null || touchEnd === undefined) return;
    const distance = touchEnd - touchStart.current;
    if (Math.abs(distance) > 45) {
      event.preventDefault();
      showPhoto(distance > 0 ? -1 : 1);
    }
    touchStart.current = null;
  }

  return (
    <>
      <div className="min-w-0">
        <div
          className="relative aspect-[4/3] overflow-hidden rounded-2xl bg-secondary"
          onTouchStart={handleTouchStart}
          onTouchEnd={handleTouchEnd}
        >
          {activePhoto ? (
            <button
              type="button"
              className="block h-full w-full cursor-zoom-in"
              onClick={() => setIsPreviewOpen(true)}
              aria-label={`View ${title} photo full screen`}
            >
              <img
                src={imageUrl(activePhoto.image)}
                alt={title}
                className="h-full w-full object-cover"
                style={{ objectPosition: `${activePhoto.focal_x ?? 50}% ${activePhoto.focal_y ?? 50}%` }}
              />
            </button>
          ) : (
            <div className="grid h-full place-items-center text-muted-foreground">
              <i className="fa-regular fa-image text-5xl" aria-hidden="true" />
            </div>
          )}

          {photos.length > 1 ? (
            <>
              <button
                type="button"
                onClick={() => showPhoto(-1)}
                className="absolute left-3 top-1/2 hidden h-10 w-10 -translate-y-1/2 items-center justify-center rounded-full bg-black/55 text-white hover:bg-black/75 sm:flex"
                aria-label="Previous photo"
              >
                <i className="fa-solid fa-chevron-left" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => showPhoto(1)}
                className="absolute right-3 top-1/2 hidden h-10 w-10 -translate-y-1/2 items-center justify-center rounded-full bg-black/55 text-white hover:bg-black/75 sm:flex"
                aria-label="Next photo"
              >
                <i className="fa-solid fa-chevron-right" aria-hidden="true" />
              </button>
              <span className="absolute bottom-3 right-3 rounded-full bg-black/60 px-3 py-1 text-xs font-semibold text-white">
                {activeIndex + 1} / {photos.length}
              </span>
            </>
          ) : null}
        </div>

        {photos.length > 1 ? (
          <div className="mt-3 flex gap-2 overflow-x-auto pb-1" aria-label="Service photos">
            {photos.map((photo, index) => (
              <button
                key={photo.id ?? photo.image}
                type="button"
                onClick={() => setActiveIndex(index)}
                className={`h-16 w-20 shrink-0 overflow-hidden rounded-lg border-2 ${
                  index === activeIndex ? "border-primary" : "border-transparent"
                }`}
                aria-label={`Show photo ${index + 1}`}
                aria-current={index === activeIndex}
              >
                <img
                  src={imageUrl(photo.image)}
                  alt=""
                  className="h-full w-full object-cover"
                  style={{ objectPosition: `${photo.focal_x ?? 50}% ${photo.focal_y ?? 50}%` }}
                />
              </button>
            ))}
          </div>
        ) : null}
      </div>

      {isPreviewOpen && activePhoto ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`${title} photo preview`}
          className="fixed inset-0 z-[100] flex items-center justify-center bg-black/95 p-4"
          onClick={(event) => {
            if (event.target === event.currentTarget) setIsPreviewOpen(false);
          }}
          onTouchStart={handleTouchStart}
          onTouchEnd={handleTouchEnd}
        >
          <button
            type="button"
            onClick={() => setIsPreviewOpen(false)}
            className="absolute right-4 top-4 z-10 flex h-11 w-11 items-center justify-center rounded-full bg-white/15 text-2xl text-white hover:bg-white/25"
            aria-label="Close photo preview"
          >
            &times;
          </button>
          {photos.length > 1 ? (
            <>
              <button
                type="button"
                onClick={() => showPhoto(-1)}
                className="absolute left-3 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-full bg-white/15 text-white hover:bg-white/25 sm:left-6"
                aria-label="Previous photo"
              >
                <i className="fa-solid fa-chevron-left" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => showPhoto(1)}
                className="absolute right-3 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-full bg-white/15 text-white hover:bg-white/25 sm:right-6"
                aria-label="Next photo"
              >
                <i className="fa-solid fa-chevron-right" aria-hidden="true" />
              </button>
            </>
          ) : null}
          <img
            src={imageUrl(activePhoto.image)}
            alt={title}
            className="max-h-full max-w-full object-contain"
          />
          {photos.length > 1 ? (
            <span className="absolute bottom-4 rounded-full bg-white/15 px-3 py-1 text-sm text-white">
              {activeIndex + 1} / {photos.length}
            </span>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

export { ServicePhotoGallery };
