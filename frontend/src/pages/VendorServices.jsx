import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { createCategory, vendorServiceApi, listCategories } from "@/api/serviceApi";
import { getMyVendorProfile } from "@/api/vendorApi";
import { imageUrl } from "@/utils/imageUrl";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { ErrorMessage } from "@/components/ErrorMessage";
import { LoadingSpinner } from "@/components/LoadingSpinner";
import { useNotifications } from "@/context/notificationContextStore";
import { FieldError } from "@/components/FieldError";
import { clearFieldError, recordInvalidField } from "@/utils/fieldErrors";

const emptyForm = { title: "", description: "", price: "", duration_minutes: 60, service_type: "Store", category_id: "", status: "Draft" };

function releasePreview(photo) {
  if (photo.preview?.startsWith("blob:")) URL.revokeObjectURL(photo.preview);
}

export default function VendorServices() {
  return <ProtectedRoute requireUserType="Vendor"><VendorServicesContent /></ProtectedRoute>;
}

function VendorServicesContent() {
  const navigate = useNavigate();
  const { confirm, notify } = useNotifications();
  const [services, setServices] = useState([]);
  const [categories, setCategories] = useState([]);
  const [form, setForm] = useState(emptyForm);
  const [photos, setPhotos] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [categoryError, setCategoryError] = useState(null);
  const [isVerified, setIsVerified] = useState(true);
  const [editingSid, setEditingSid] = useState(null);
  const [categoryTitle, setCategoryTitle] = useState("");
  const [categoryImage, setCategoryImage] = useState(null);
  const [categoryBusy, setCategoryBusy] = useState(false);
  const categoryImageInput = useRef(null);
  const nextPhotoKey = useRef(0);
  const photosRef = useRef([]);
  const normalizedCategoryTitle = categoryTitle.trim().toLowerCase();
  const existingCategoryTitle = categories.some(
    (category) => category.title.toLowerCase() === normalizedCategoryTitle,
  );
  const canSetCategoryImage = Boolean(normalizedCategoryTitle) && !existingCategoryTitle;

  useEffect(() => {
    photosRef.current = photos;
  }, [photos]);

  useEffect(() => () => photosRef.current.forEach(releasePreview), []);

  useEffect(() => {
    if (canSetCategoryImage) return;
    setCategoryImage(null);
    if (categoryImageInput.current) categoryImageInput.current.value = "";
  }, [canSetCategoryImage]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [profile, serviceData, categoryData] = await Promise.all([
        getMyVendorProfile(),
        vendorServiceApi.list(),
        listCategories(),
      ]);
      const verified = profile?.verification_status === "Verified";
      setIsVerified(verified);
      setServices(serviceData);
      setCategories(categoryData);
    } catch (requestError) {
      setError(requestError);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const update = (key, value) => {
    setForm((current) => ({ ...current, [key]: value }));
    setError((current) => clearFieldError(current, key));
  };
  const addPhotos = (files) => {
    const added = Array.from(files, (file) => ({
      key: `photo-${nextPhotoKey.current++}`,
      file,
      preview: URL.createObjectURL(file),
      focal_x: 50,
      focal_y: 50,
      is_primary: false,
    }));
    setPhotos((current) => {
      const needsPrimary = !current.some((photo) => photo.is_primary);
      return [
        ...current,
        ...added.map((photo, index) => ({
          ...photo,
          is_primary: needsPrimary && index === 0,
        })),
      ];
    });
  };
  const removePhoto = (key) => {
    const photo = photos.find((item) => item.key === key);
    if (photo) releasePreview(photo);
    const remaining = photos.filter((item) => item.key !== key);
    if (photo?.is_primary && remaining.length) {
      remaining[0] = { ...remaining[0], is_primary: true };
    }
    setPhotos(remaining);
  };
  const replacePhoto = (key, file) => {
    if (!file) return;
    const photo = photos.find((item) => item.key === key);
    if (photo) releasePreview(photo);
    setPhotos(photos.map((item) => item.key === key
      ? { ...item, file, preview: URL.createObjectURL(file) }
      : item));
  };
  const setPhotoFocus = (key, coordinate, value) => {
    setPhotos((current) => current.map((photo) => photo.key === key
      ? { ...photo, [coordinate]: Number(value) }
      : photo));
  };
  const movePhoto = (key, direction) => {
    const index = photos.findIndex((photo) => photo.key === key);
    const nextIndex = index + direction;
    if (nextIndex < 0 || nextIndex >= photos.length) return;
    const reordered = [...photos];
    [reordered[index], reordered[nextIndex]] = [reordered[nextIndex], reordered[index]];
    setPhotos(reordered);
  };
  const setPrimaryPhoto = (key) => {
    setPhotos(photos.map((photo) => ({ ...photo, is_primary: photo.key === key })));
  };
  const editService = (service) => {
    photos.forEach(releasePreview);
    setPhotos((service.images ?? []).map((photo) => ({
      ...photo,
      key: `existing-${photo.id}`,
      preview: imageUrl(photo.image),
    })));
    setEditingSid(service.sid);
    setForm({
      title: service.title ?? "",
      description: service.description ?? "",
      price: service.price ?? "",
      duration_minutes: service.duration_minutes ?? 60,
      service_type: service.service_type ?? "Store",
      category_id: service.category_name ?? "",
      status: service.status ?? "Draft",
    });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const addCategory = async (event) => {
    event.preventDefault();
    const title = categoryTitle.trim();
    if (!title) return;
    if (!/^[A-Za-z ]+$/.test(title)) {
      setCategoryError({
        fieldErrors: { title: ["Use English letters and spaces only."] },
      });
      return;
    }
    if (categories.some((category) => category.title.toLowerCase() === title.toLowerCase())) {
      setCategoryError({
        fieldErrors: { title: ["This category already exists. Select it from the list; only admins can change its photo."] },
      });
      return;
    }
    setCategoryBusy(true);
    setCategoryError(null);
    try {
      const categoryPayload = new FormData();
      categoryPayload.append("title", title);
      if (categoryImage) categoryPayload.append("image", categoryImage);
      const category = await createCategory(categoryPayload);
      setCategories((current) => [...current, category].sort((first, second) => first.title.localeCompare(second.title)));
      setForm((current) => ({ ...current, category_id: category.title }));
      setCategoryTitle("");
      setCategoryImage(null);
      if (categoryImageInput.current) categoryImageInput.current.value = "";
    } catch (requestError) {
      setCategoryError(requestError);
    } finally {
      setCategoryBusy(false);
    }
  };
  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const payload = new FormData();
      payload.append("title", form.title);
      payload.append("description", form.description);
      payload.append("price", String(Number(form.price)));
      payload.append("duration_minutes", String(Number(form.duration_minutes)));
      if (form.category_id) payload.append("category_id", form.category_id);
      payload.append("service_type", form.service_type);
      payload.append("status", form.status);
      const photoFiles = [];
      const photoManifest = photos.map((photo) => {
        let uploadIndex = null;
        if (photo.file) {
          uploadIndex = photoFiles.length;
          photoFiles.push(photo.file);
        }
        return {
          ...(photo.id ? { id: photo.id } : {}),
          upload_index: uploadIndex,
          focal_x: photo.focal_x ?? 50,
          focal_y: photo.focal_y ?? 50,
          is_primary: photo.is_primary,
        };
      });
      payload.append("photo_manifest", JSON.stringify(photoManifest));
      photoFiles.forEach((file) => payload.append("photos", file));
      if (editingSid) {
        await vendorServiceApi.update(editingSid, payload);
      } else {
        await vendorServiceApi.create(payload);
      }
      setForm(emptyForm);
      photos.forEach(releasePreview);
      setPhotos([]);
      setEditingSid(null);
      navigate("/vendor/dashboard");
    } catch (requestError) {
      setError(requestError);
      const priceError = requestError?.fieldErrors?.price;
      if (priceError) {
        notify("error", Array.isArray(priceError) ? priceError.join(" ") : priceError);
      }
    } finally {
      setBusy(false);
    }
  };

  const deleteService = async (service) => {
    const accepted = await confirm({
      title: "Delete this service?",
      message: `“${service.title}” and its photos will be removed. This cannot be undone.`,
      confirmLabel: "Delete service",
      variant: "danger",
    });
    if (!accepted) return;
    try {
      await vendorServiceApi.remove(service.sid);
      await load();
    } catch (requestError) {
      setError(requestError);
    }
  };

  if (loading) return <LoadingSpinner label="Loading your services..." />;

  return (
    <div className="gn-container py-12">
      <p className="gn-eyebrow text-primary">Vendor Services</p>
      <h1 className="mt-1 font-display text-4xl text-foreground">List and manage services</h1>
      {error ? <div className="mt-6"><ErrorMessage error={error} onRetry={load} /></div> : null}

      <div className="mt-8 grid gap-8 lg:grid-cols-[1fr_1.25fr]">
        <form
          onSubmit={submit}
          onInvalidCapture={(event) => {
            const field = event.target;
            recordInvalidField(event, setError);
            if (field.name === "price") {
              notify(
                "error",
                field.validity.valueMissing
                  ? "Service price is required."
                  : field.validationMessage || "Enter a valid service price.",
              );
            }
          }}
          className="gn-card space-y-4 border border-border p-6"
        >
          <h2 className="font-display text-2xl">{editingSid ? "Edit service" : "List a new service"}</h2>
          <div className="text-xs text-muted-foreground">{isVerified ? "Your store is verified and can publish services." : "You can save drafts now. Publishing is available after admin verification."}</div>
          <label className="gn-label">Service title<input name="title" required aria-invalid={Boolean(error?.fieldErrors?.title)} aria-describedby={error?.fieldErrors?.title ? "service-title-error" : undefined} className="gn-input mt-1.5 w-full" value={form.title} onChange={(event) => update("title", event.target.value)} /><FieldError error={error} name="title" id="service-title-error" /></label>
          <label className="gn-label">Description<textarea name="description" required aria-invalid={Boolean(error?.fieldErrors?.description)} aria-describedby={error?.fieldErrors?.description ? "service-description-error" : undefined} className="gn-input mt-1.5 w-full" rows="4" value={form.description} onChange={(event) => update("description", event.target.value)} /><FieldError error={error} name="description" id="service-description-error" /></label>
          <div className="grid gap-3 sm:grid-cols-1">
            <label className="gn-label">Price (required)<input name="price" required type="number" min="0" step="0.01" aria-invalid={Boolean(error?.fieldErrors?.price)} aria-describedby={error?.fieldErrors?.price ? "service-price-error" : undefined} className="gn-input mt-1.5 w-full" value={form.price} onChange={(event) => update("price", event.target.value)} /><FieldError error={error} name="price" id="service-price-error" /></label>
          </div>
          <label className="gn-label">Service duration (minutes)<input name="duration_minutes" required type="number" min="1" step="1" aria-invalid={Boolean(error?.fieldErrors?.duration_minutes)} aria-describedby={error?.fieldErrors?.duration_minutes ? "service-duration-error" : undefined} className="gn-input mt-1.5 w-full" value={form.duration_minutes} onChange={(event) => update("duration_minutes", event.target.value)} /><FieldError error={error} name="duration_minutes" id="service-duration-error" /></label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="gn-label">Category<select name="category_id" aria-invalid={Boolean(error?.fieldErrors?.category_id || error?.fieldErrors?.category)} aria-describedby={error?.fieldErrors?.category_id || error?.fieldErrors?.category ? "service-category-error" : undefined} className="gn-input mt-1.5 w-full" value={form.category_id} onChange={(event) => update("category_id", event.target.value)}><option value="">Choose category</option>{categories.map((category) => <option key={category.id} value={category.title}>{category.title}</option>)}</select><FieldError error={error} name={["category_id", "category"]} id="service-category-error" /></label>
            <label className="gn-label">Service type<select name="service_type" aria-invalid={Boolean(error?.fieldErrors?.service_type)} aria-describedby={error?.fieldErrors?.service_type ? "service-type-error" : undefined} className="gn-input mt-1.5 w-full" value={form.service_type} onChange={(event) => update("service_type", event.target.value)}><option value="Store">Store visit</option><option value="Home">Home visit</option><option value="Both">Home and store</option></select><FieldError error={error} name="service_type" id="service-type-error" /></label>
          </div>
          <div className="rounded-xl border border-border bg-secondary/20 p-3">
            <label className="gn-label">Create a category<input name="title" aria-invalid={Boolean(categoryError?.fieldErrors?.title)} aria-describedby={categoryError?.fieldErrors?.title ? "new-category-title-error" : undefined} className="gn-input mt-1.5 w-full" value={categoryTitle} onChange={(event) => { setCategoryTitle(event.target.value); setCategoryImage(null); if (categoryImageInput.current) categoryImageInput.current.value = ""; setCategoryError((current) => clearFieldError(current, "title")); }} placeholder="e.g. Hair Care" /><FieldError error={categoryError} name="title" id="new-category-title-error" /></label>
            <label className="gn-label mt-2">Initial category photo (optional)<input ref={categoryImageInput} name="image" type="file" accept="image/*" disabled={!canSetCategoryImage} aria-invalid={Boolean(categoryError?.fieldErrors?.image)} aria-describedby={!canSetCategoryImage ? "category-photo-permissions" : categoryError?.fieldErrors?.image ? "new-category-image-error" : undefined} className="gn-input mt-1.5 w-full" onChange={(event) => { setCategoryImage(event.target.files?.[0] ?? null); setCategoryError((current) => clearFieldError(current, "image")); }} /><FieldError error={categoryError} name="image" id="new-category-image-error" /></label>
            <p id="category-photo-permissions" className="mt-1 text-xs text-muted-foreground">
              Add a photo when creating a new category. Only administrators can change it afterward.
            </p>
            {categoryError ? <ErrorMessage error={categoryError} /> : null}
            <button type="button" onClick={addCategory} disabled={categoryBusy || !categoryTitle.trim()} className="gn-btn gn-btn-outline mt-2">{categoryBusy ? "Creating..." : "Create Category"}</button>
          </div>
          <label className="gn-label">Visibility<select name="status" aria-invalid={Boolean(error?.fieldErrors?.status)} aria-describedby={error?.fieldErrors?.status ? "service-status-error" : undefined} className="gn-input mt-1.5 w-full" value={form.status} onChange={(event) => update("status", event.target.value)}><option value="Draft">Save as draft</option><option value="Published">Publish now</option></select><FieldError error={error} name="status" id="service-status-error" /></label>

          <section className="space-y-3 rounded-xl border border-border p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-semibold text-foreground">Service photos</h3>
                <p className="text-xs text-muted-foreground">Choose a cover, arrange photos, and adjust each crop.</p>
              </div>
              <label className="gn-btn gn-btn-outline cursor-pointer px-3 py-2 text-sm">
                Add photos
                <input
                  type="file"
                  accept="image/*"
                  multiple
                  className="sr-only"
                  onChange={(event) => {
                    addPhotos(event.target.files ?? []);
                    event.target.value = "";
                  }}
                />
              </label>
            </div>

            {photos.length ? (
              <div className="grid gap-3 sm:grid-cols-2">
                {photos.map((photo, index) => (
                  <article key={photo.key} className="overflow-hidden rounded-lg border border-border bg-background">
                    <button
                      type="button"
                      className="relative block aspect-[4/3] w-full overflow-hidden bg-secondary"
                      onClick={(event) => {
                        const bounds = event.currentTarget.getBoundingClientRect();
                        setPhotoFocus(photo.key, "focal_x", Math.round(((event.clientX - bounds.left) / bounds.width) * 100));
                        setPhotoFocus(photo.key, "focal_y", Math.round(((event.clientY - bounds.top) / bounds.height) * 100));
                      }}
                      aria-label={`Click to adjust the crop for photo ${index + 1}`}
                    >
                      <img
                        src={photo.preview}
                        alt={`Service photo ${index + 1} preview`}
                        className="h-full w-full object-cover"
                        style={{ objectPosition: `${photo.focal_x ?? 50}% ${photo.focal_y ?? 50}%` }}
                      />
                      {photo.is_primary ? (
                        <span className="absolute left-2 top-2 rounded-full bg-primary px-2 py-1 text-[11px] font-bold text-primary-foreground">
                          Cover photo
                        </span>
                      ) : null}
                    </button>
                    <div className="space-y-2 p-2">
                      <div className="flex flex-wrap gap-1">
                        <button type="button" disabled={index === 0} onClick={() => movePhoto(photo.key, -1)} className="rounded border border-border px-2 py-1 text-xs disabled:opacity-40" aria-label={`Move photo ${index + 1} earlier`}>↑</button>
                        <button type="button" disabled={index === photos.length - 1} onClick={() => movePhoto(photo.key, 1)} className="rounded border border-border px-2 py-1 text-xs disabled:opacity-40" aria-label={`Move photo ${index + 1} later`}>↓</button>
                        <button type="button" disabled={photo.is_primary} onClick={() => setPrimaryPhoto(photo.key)} className="rounded border border-border px-2 py-1 text-xs disabled:opacity-50">Set cover</button>
                        <label className="cursor-pointer rounded border border-border px-2 py-1 text-xs">
                          Replace
                          <input
                            type="file"
                            accept="image/*"
                            className="sr-only"
                            onChange={(event) => {
                              replacePhoto(photo.key, event.target.files?.[0]);
                              event.target.value = "";
                            }}
                          />
                        </label>
                        <button type="button" onClick={() => removePhoto(photo.key)} className="ml-auto rounded border border-red-200 px-2 py-1 text-xs text-red-600">Remove</button>
                      </div>
                      <label className="block text-xs text-muted-foreground">
                        Horizontal crop
                        <input type="range" min="0" max="100" value={photo.focal_x ?? 50} onChange={(event) => setPhotoFocus(photo.key, "focal_x", event.target.value)} className="mt-1 block w-full accent-primary" />
                      </label>
                      <label className="block text-xs text-muted-foreground">
                        Vertical crop
                        <input type="range" min="0" max="100" value={photo.focal_y ?? 50} onChange={(event) => setPhotoFocus(photo.key, "focal_y", event.target.value)} className="mt-1 block w-full accent-primary" />
                      </label>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <p className="rounded-lg bg-secondary/30 p-4 text-center text-sm text-muted-foreground">
                No photos selected yet. You can add photos from a phone or computer.
              </p>
            )}
            <FieldError error={error} name={["photos", "images", "photo_manifest"]} />
          </section>

          <button disabled={busy} className="gn-btn gn-btn-primary w-full">{busy ? "Saving..." : editingSid ? "Update Service" : "Save Service"}</button>
        </form>

        <section>
          <h2 className="font-display text-2xl">Your services ({services.length})</h2>
          <div className="mt-4 space-y-3">
            {services.map((service) => <article key={service.sid} className="gn-card flex flex-wrap items-center justify-between gap-4 border border-border p-5"><div className="min-w-0"><h3 className="truncate font-bold">{service.title}</h3><p className="mt-1 text-sm text-muted-foreground">{service.category_name || "Uncategorised"} · {service.duration_minutes ?? 60} minutes · Rs. {service.effective_price} · {service.booking_count ?? 0} bookings</p></div><div className="flex shrink-0 items-center gap-2"><span className="gn-badge bg-secondary text-secondary-foreground">{service.status}</span><button type="button" title={`Edit ${service.title}`} aria-label={`Edit ${service.title}`} onClick={() => editService(service)} className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-primary/30 text-primary transition hover:bg-primary hover:text-primary-foreground focus:outline-none focus:ring-2 focus:ring-primary/40"><i className="fa-solid fa-pen-to-square" aria-hidden="true" /></button><button type="button" title={`Delete ${service.title}`} aria-label={`Delete ${service.title}`} onClick={() => deleteService(service)} className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-red-200 text-red-600 transition hover:bg-red-600 hover:text-white focus:outline-none focus:ring-2 focus:ring-red-300"><i className="fa-solid fa-trash-can" aria-hidden="true" /></button></div></article>)}
            {!services.length ? <div className="gn-card border border-border p-8 text-center text-muted-foreground">Create your first service to start receiving bookings.</div> : null}
          </div>
        </section>
      </div>
    </div>
  );
}
