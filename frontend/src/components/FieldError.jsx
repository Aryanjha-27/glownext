import { fieldErrorMessage } from "@/utils/fieldErrors";

function FieldError({ error, name, id }) {
  const message = fieldErrorMessage(error, name);
  if (!message) return null;
  return (
    <span id={id} className="mt-1 block text-xs font-medium text-red-600" role="alert">
      {message}
    </span>
  );
}

export { FieldError };
