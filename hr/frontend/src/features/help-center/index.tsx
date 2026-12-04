import { Navigate, Route, Routes } from "react-router";
import { ContactSupportPage } from "./pages/contact-support-page";
import { FaqPage } from "./pages/faq-page";
import { HelpIndexPage } from "./pages/help-index-page";
import { KeyboardShortcutsPage } from "./pages/keyboard-shortcuts-page";
import { PrivacyPolicyPage } from "./pages/privacy-policy-page";

/** Help Center module (frames 131–135): landing, FAQ, Privacy Policy, Keyboard Shortcut and Contact Support. */
export default function HelpCenterFeature() {
  return (
    <Routes>
      <Route index element={<HelpIndexPage />} />
      <Route path="faq" element={<FaqPage />} />
      <Route path="privacy-policy" element={<PrivacyPolicyPage />} />
      <Route path="keyboard-shortcuts" element={<KeyboardShortcutsPage />} />
      <Route path="contact-support" element={<ContactSupportPage />} />
      <Route path="*" element={<Navigate to="/help" replace />} />
    </Routes>
  );
}
