"use client";

import { useParams } from "next/navigation";

const PLACEHOLDER = "_";

/** Resolve a dynamic route id from the live URL so the APK static export can serve any record. */
export function useRouteId(): string {
  const params = useParams<{ id?: string | string[] }>();
  const raw = Array.isArray(params.id) ? params.id[0] : params.id;
  if (typeof window !== "undefined") {
    const parts = window.location.pathname.split("/").filter(Boolean);
    if ((parts[0] === "accounts" || parts[0] === "funds" || parts[0] === "pass-props") && parts[1] && parts[1] !== "new") {
      return decodeURIComponent(parts[1]);
    }
  }
  const id = String(raw || "");
  return id === PLACEHOLDER ? "" : id;
}
