/* The company's brand in this client project's build (City Pharm: branding/BRAND.md). The platform's pages read only
   these names; the colours are src/styles/brand.css. Vite copies the files into the build (a small one inline, as
   data:, which the pages' CSP allows for images). */
import logoWhite from "../../brand/logo-white.svg";
import mark from "../../brand/mark.svg";

/** The company's mark at the top of the menu and on the sign-in card. */
export const LOGO: string | null = mark;
/** The full logo in white, on the sign-in page's green side. */
export const LOGO_ON_BRAND: string | null = logoWhite;
/** The name the pages show until the server has said the company's own. */
export const BRAND_NAME = "City Pharm";
