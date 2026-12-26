import {
  ArrowRight,
  Bot,
  ClipboardCheck,
  Languages,
  MapPin,
  Megaphone,
  Sprout,
  Stethoscope,
  UserRoundPlus,
  Warehouse,
} from "lucide-react";
import { Link } from "react-router-dom";
import { useT } from "../lib/i18n";

const services = [
  {
    icon: UserRoundPlus,
    title: "Farmer registration",
    text: "Create an agricultural profile and receive a unique Farmer Identification Number.",
  },
  {
    icon: Bot,
    title: "AI agricultural assistant",
    text: "Ask crop, soil, irrigation, pest, livestock, and best-practice questions in English or Hausa.",
  },
  {
    icon: ClipboardCheck,
    title: "Complaint reporting",
    text: "Submit and track agricultural complaints with a unique tracking number.",
  },
  {
    icon: Stethoscope,
    title: "Crop Doctor",
    text: "Describe a crop problem or send a photo and get likely causes and safe first steps from AI.",
  },
  {
    icon: Warehouse,
    title: "Storage monitor and designer",
    text: "Track store temperature and humidity against safe ranges for each crop, and get an AI-designed storage plan with sizes and a drawing.",
  },
  {
    icon: Sprout,
    title: "Farm records, weather and prices",
    text: "Keep simple records of costs, harvests and sales, see a 7-day forecast with farm advice, and check market prices reported near you.",
  },
  {
    icon: Megaphone,
    title: "Official programmes",
    text: "View authorized agricultural programmes and announcements from relevant government departments.",
  },
];

export default function LandingPage() {
  const t = useT();
  return (
    <>
      <section className="hero">
        <div className="hero-inner">
          <div className="hero-copy">
            <p className="eyebrow">{t("Agricultural digital services")}</p>
            <h1>{t("Empowering farmers through AI and digital agricultural services.")}</h1>
            <p className="hero-text">
              {t("Connecting farmers across Jigawa State with verified information, government services, and faster complaint resolution.")}
            </p>
            <div className="hero-actions">
              <Link className="button button-primary" to="/farmer/register">
                {t("Register as a farmer")} <ArrowRight size={18} />
              </Link>
              <Link className="button button-secondary" to="/complaints/new">
                {t("Report a complaint")}
              </Link>
            </div>
          </div>
          <div className="hero-visual" aria-label="J-AGRIC AI service overview">
            <div className="visual-orbit orbit-one" />
            <div className="visual-orbit orbit-two" />
            <div className="visual-card visual-card-main">
              <span className="visual-icon"><Sprout size={34} /></span>
              <strong>Farm support</strong>
              <small>Information • Complaints • Updates</small>
            </div>
            <div className="visual-card visual-card-location">
              <MapPin size={18} />
              <span>Jigawa State</span>
            </div>
            <div className="visual-card visual-card-language">
              <Languages size={18} />
              <span>English / Hausa</span>
            </div>
          </div>
        </div>
      </section>

      <section className="section" id="how-it-works">
        <div className="section-heading">
          <p className="eyebrow">{t("How it works")}</p>
          <h2>{t("Simple access to agricultural support")}</h2>
        </div>
        <div className="steps">
          <article><span>1</span><h3>{t("Create a profile")}</h3><p>{t("Register basic farmer and farm information.")}</p></article>
          <article><span>2</span><h3>{t("Choose a service")}</h3><p>{t("Ask a question, report a problem, or view programmes.")}</p></article>
          <article><span>3</span><h3>{t("Track progress")}</h3><p>{t("Receive updates and follow official action from submission to resolution.")}</p></article>
        </div>
      </section>

      <section className="section section-tinted" id="services">
        <div className="section-heading">
          <p className="eyebrow">{t("Citizen services")}</p>
          <h2>{t("Support designed for farmers")}</h2>
        </div>
        <div className="service-grid">
          {services.map(({ icon: Icon, title, text }) => (
            <article className="service-card" key={title}>
              <span className="service-icon"><Icon size={24} /></span>
              <h3>{t(title)}</h3>
              <p>{t(text)}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="section" id="programmes">
        <div className="programme-banner">
          <div>
            <p className="eyebrow">Government programmes</p>
            <h2>Clear information from authorized departments</h2>
            <p>
              Programme publication is controlled through role-based access.
              Information should be identified as official only after authorization.
            </p>
          </div>
          <Link className="button button-primary" to="/programmes">
            View programmes <ArrowRight size={18} />
          </Link>
        </div>
      </section>
    </>
  );
}
