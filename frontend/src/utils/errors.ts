import { ApiError, NetworkError } from "@/services/api";
import type { ErrorBody } from "@/types/api";

/**
 * Normalise anything thrown by the client into the backend's error shape, so
 * one component can render an engine diagnostic, a transport failure and a
 * programming slip identically.
 */
export function toErrorBody(error: unknown): ErrorBody {
  if (error instanceof ApiError) {
    if (error.isAuthFailure) {
      // The backend's own 401 hint names an environment variable, which is
      // the right advice for whoever deployed it and no use at all to the
      // operator looking at the screen. Point them at the field instead.
      return {
        code: error.code,
        title: "This deployment needs an access token",
        message:
          "The API rejected the request because it requires a bearer token. " +
          "Paste the token for this deployment on the Settings page.",
        hint: "Ask whoever set up the server for its KU_AUTH_SECRET.",
        context: error.context,
      };
    }
    return {
      code: error.code,
      title: error.title,
      message: error.message,
      hint: error.hint,
      context: error.context,
    };
  }
  if (error instanceof NetworkError) {
    return {
      code: "network_error",
      title: "Cannot reach the API",
      message: error.message,
      hint: "The UI calls the backend for everything; nothing is computed locally.",
    };
  }
  if (error instanceof Error) {
    return {
      code: "client_error",
      title: "Something went wrong",
      message: error.message,
    };
  }
  return {
    code: "client_error",
    title: "Something went wrong",
    message: String(error),
  };
}

/** True for the engine's blocking diagnostics (E001-E006). */
export function isDiagnosticCode(code: string): boolean {
  return /^E\d{3}$/.test(code);
}
