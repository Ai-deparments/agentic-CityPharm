import { HomePage } from "./pages/HomePage";

/** Feature root for "/" (Agent 05). Home has a single index page, so it renders the page directly
 *  instead of a descendant <Routes> (the shell mounts "/" without a splat, which would warn). */
export default function HomeFeature() {
  return <HomePage />;
}
