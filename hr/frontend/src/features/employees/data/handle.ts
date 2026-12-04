/** "@Dilnozakarimova" — the handle style used for line managers. */
export const handleOf = (name: string) => {
  const compact = name.replace(/\s+/g, "");
  return `@${compact.charAt(0).toUpperCase()}${compact.slice(1).toLowerCase()}`;
};
