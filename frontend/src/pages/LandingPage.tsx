import { FormEvent, KeyboardEvent, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUp,
  Bot,
  ClipboardCheck,
  CloudSun,
  Megaphone,
  NotebookPen,
  Sprout,
  Stethoscope,
  Store,
  UserRoundPlus,
  Warehouse,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import Orb from "../components/Orb";
import { useT } from "../lib/i18n";

const services = [
  {
    icon: UserRoundPlus,
    tone: "gold",
    title: "Farmer registration",
    text: "Create an agricultural profile and receive a unique Farmer Identification Number.",
  },
  {
    icon: Bot,
    tone: "leaf",
    title: "AI agricultural assistant",
    text: "Ask crop, soil, irrigation, pest, livestock, and best-practice questions in English or Hausa.",
  },
  {
    icon: ClipboardCheck,
    tone: "sky",
    title: "Complaint reporting",
    text: "Submit and track agricultural complaints with a unique tracking number.",
  },
  {
    icon: Stethoscope,
    tone: "clay",
    title: "Crop Doctor",
    text: "Describe a crop problem or send a photo and get likely causes and safe first steps from AI.",
  },
  {
    icon: Warehouse,
    tone: "gold",
    title: "Storage monitor and designer",
    text: "Track store temperature and humidity against safe ranges for each crop, and get an AI-designed storage plan with sizes and a drawing.",
  },
  {
    icon: Sprout,
    tone: "leaf",
    title: "Farm records, weather and prices",
    text: "Keep simple records of costs, harvests and sales, see a 7-day forecast with farm advice, and check market prices reported near you.",
  },
  {
    icon: Megaphone,
    tone: "sky",
    title: "Official programmes",
    text: "View authorized agricultural programmes and announcements from relevant government departments.",
  },
];

const shortcuts = [
  { to: "/crop-doctor", icon: Stethoscope, label: "Crop Doctor" },
  { to: "/storage", icon: Warehouse, label: "Storage" },
  { to: "/weather", icon: CloudSun, label: "Weather" },
  { to: "/markets", icon: Store, label: "Market prices" },
  { to: "/farm", icon: NotebookPen, label: "Farm records" },
];

const examples = [
  "Why are my maize leaves turning yellow?",
  "How do I store cowpea so weevils do not spoil it?",
  "Yaushe ya kamata in shuka gero?",
];

export const PREFILL_KEY = "jagric_prefill";

export default function LandingPage() {
  const t = useT();
  const navigate = useNavigate();
  const [question, setQuestion] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);

  function grow() {
    const node = inputRef.current;
    if (!node) return;
    node.style.height = "auto";
    node.style.height = `${Math.min(node.scrollHeight, 150)}px`;
  }

  function ask(event?: FormEvent) {
    event?.preventDefault();
    const text = question.trim();
    try {
      if (text) sessionStorage.setItem(PREFILL_KEY, text);
    } catch {
      /* private mode: the question is simply not carried over */
    }
    navigate("/ai-assistant");
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      ask();
    }
  }

  function fillExample(text: string) {
    setQuestion(text);
    window.setTimeout(() => {
      inputRef.current?.focus();
      grow();
    }, 0);
  }

  return (
    <>
      <section className="hero">
        <div className="hero-inner">
          <Orb size={64} className="hero-orb" />
          <h1>{t("What does your farm need today?")}</h1>
          <p className="hero-text">
            {t("Ask about crops, pests, storage, weather and prices in English or Hausa. Report a problem and follow it until it is resolved.")}
          </p>

          <form className="console" onSubmit={ask}>
            <div className="console-form">
              <label className="sr-only" htmlFor="home-question">{t("Ask J-AGRIC AI a farming question")}</label>
              <textarea
                id="home-question"
                ref={inputRef}
                className="console-input"
                rows={1}
                value={question}
                maxLength={4000}
                placeholder={t("Ask a farming question")}
                onChange={(event) => setQuestion(event.target.value)}
                onInput={grow}
                onKeyDown={onKey}
              />
              <button className="console-send" type="submit" aria-label={t("Ask")}>
                <ArrowUp size={22} />
              </button>
            </div>
            <div className="chip-row">
              {shortcuts.map(({ to, icon: Icon, label }) => (
                <Link className="chip" to={to} key={to}>
                  <Icon size={16} aria-hidden="true" /> {t(label)}
                </Link>
              ))}
            </div>
          </form>

          <div className="suggest-row" aria-label={t("Try asking")}>
            {examples.map((text) => (
              <button type="button" className="suggest" key={text} onClick={() => fillExample(t(text))}>
                {t(text)}
              </button>
            ))}
          </div>

          <p className="hero-links">
            <span>{t("New here?")} <Link to="/farmer/register">{t("Register as a farmer")}</Link></span>
            <span><Link to="/complaints/new">{t("Report a complaint")}</Link></span>
          </p>
        </div>
      </section>

      <section className="section" id="how-it-works">
        <div className="section-heading">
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
          <h2>{t("Support designed for farmers")}</h2>
        </div>
        <div className="service-grid">
          {services.map(({ icon: Icon, tone, title, text }) => (
            <article className={`service-card tone-${tone}`} key={title}>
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
