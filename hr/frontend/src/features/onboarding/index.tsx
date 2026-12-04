// Onboarding (auth agent). The mock "create your workspace" wizard is retired: a company is set up on the platform
// (its setup page), never from the HR pages, so there is nothing to create here. /onboarding/* stays as an address
// and opens the HR home page; a signed-out visitor is sent to the platform's /login by the shell from there.
import { Navigate } from "react-router";

export default function OnboardingFeature() {
  return <Navigate to="/" replace />;
}
