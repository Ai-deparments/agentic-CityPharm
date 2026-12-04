import { Link } from "react-router";
import { Page } from "@/components/shared";
import { useT } from "@/i18n";
import { useBrand } from "@/lib/brand";
import { SUPPORT_RELATED } from "../data/content";
import { ArticleBlock, HelpArticleCard } from "../components/help-article-card";
import { HelpHeader, useHelpQuery } from "../components/help-header";
import { SupportTicketForm } from "../components/support-ticket-form";

const linkClass = "font-semibold text-brand underline underline-offset-2 transition-colors duration-150 hover:text-brand-hover";

/** Frame 135: "Customer Contact Support (i)" article with the live-chat hours, ticket email and related links, plus the ticket form. */
export function ContactSupportPage() {
  const t = useT();
  const [query, setQuery] = useHelpQuery();
  const { supportEmail } = useBrand(); // optional in the company's settings: without it, only the form below

  return (
    <Page>
      <HelpHeader crumb={t("help-center.contact.crumb")} query={query} onQueryChange={setQuery} />
      <HelpArticleCard title={t("help-center.contact.title")} info={t("help-center.contact.info")}>
        <div className="flex flex-col gap-7">
          <p className="text-sm font-medium leading-6 text-ink">{t("help-center.contact.intro")}</p>
          <ArticleBlock heading={t("help-center.contact.liveChatHeading")}>
            <p>{t("help-center.contact.liveChatBody")}</p>
          </ArticleBlock>
          <ArticleBlock heading={t("help-center.contact.ticketHeading")}>
            {supportEmail ? (
              <p>
                {t("help-center.contact.ticketBodyPrefix")}
                <a href={`mailto:${supportEmail}`} className={linkClass}>
                  {supportEmail}
                </a>
                {t("help-center.contact.ticketBodySuffix")}
              </p>
            ) : (
              <p>{t("help-center.contact.ticketBodyNoEmail")}</p>
            )}
          </ArticleBlock>
          <ArticleBlock heading={t("help-center.contact.relatedHeading")}>
            <ul className="flex flex-col gap-1.5">
              {SUPPORT_RELATED.map((link) => (
                <li key={link.label}>
                  <Link to={link.to} className={linkClass}>
                    {link.label}
                  </Link>
                </li>
              ))}
              <li>
                <Link to="/help/privacy-policy" className={linkClass}>
                  {t("help-center.privacy.title")}
                </Link>
              </li>
            </ul>
          </ArticleBlock>
        </div>
      </HelpArticleCard>
      <HelpArticleCard title={t("help-center.contact.formTitle")} info={t("help-center.contact.formInfo")}>
        <SupportTicketForm />
      </HelpArticleCard>
    </Page>
  );
}
