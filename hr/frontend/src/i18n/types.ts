// OWNER: Agent 01. Localization core types.
export type Locale = "uz" | "ru" | "en";
export const SUPPORTED_LOCALES: readonly Locale[] = ["uz", "ru"]; // en is added here when its dictionary exists
export const DEFAULT_LOCALE: Locale = "uz";

/** A flat dictionary: namespaced key → message with optional `{param}` placeholders. */
export type Messages = Readonly<Record<string, string>>;
