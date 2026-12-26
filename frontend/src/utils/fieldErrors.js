import { ApiError } from "@/api/apiClient";

function normalizeFieldName(name) {
  return name.toLowerCase().replace(/[^a-z0-9]/g, "");
}

function fieldErrorMessage(error, names) {
  const errors = error?.fieldErrors ?? error;
  if (!errors || typeof errors !== "object") return "";
  const fields = Array.isArray(names) ? names : [names];
  const wanted = new Set(fields.map(normalizeFieldName));
  const entry = Object.entries(errors).find(([field]) => wanted.has(normalizeFieldName(field)));
  if (!entry) return "";
  return Array.isArray(entry[1]) ? entry[1].join(" ") : String(entry[1] ?? "");
}

function clearFieldError(error, names) {
  if (!error?.fieldErrors) return error;
  const fields = Array.isArray(names) ? names : [names];
  const wanted = new Set(fields.map(normalizeFieldName));
  const remaining = Object.fromEntries(
    Object.entries(error.fieldErrors).filter(([field]) => !wanted.has(normalizeFieldName(field))),
  );
  if (!Object.keys(remaining).length) return null;
  if (error instanceof ApiError) {
    return new ApiError(error.message, {
      status: error.status,
      kind: error.kind,
      fieldErrors: remaining,
      notificationSent: error.notificationSent,
    });
  }
  return { ...error, fieldErrors: remaining };
}

function recordInvalidField(event, setError) {
  const field = event.target;
  const name = field.name || field.id;
  if (!name) return;
  event.preventDefault();
  const labelElement = field.labels?.[0]?.cloneNode(true);
  labelElement?.querySelectorAll('[role="alert"]').forEach((error) => error.remove());
  const label = labelElement?.textContent?.replaceAll("*", "").trim();
  const message = field.validity.valueMissing
    ? `${label || "This field"} is required.`
    : field.validationMessage;
  setError((current) => ({
    fieldErrors: {
      ...(current?.fieldErrors ?? {}),
      [name]: [message],
    },
  }));
}

export { clearFieldError, fieldErrorMessage, recordInvalidField };
