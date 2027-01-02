import { Alert, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";

type Info = { version: string; operator: string; contact: string; location_retention_days: number; outbreak_window_days: number; ai_provider: string; image_provider: string; email_provider?: string; chat_media_retention_days?: number; voice_on?: boolean };

const EMAIL_NAMES: Record<string, string> = { brevo: "Brevo", resend: "Resend" };

const AI_NAMES: Record<string, string> = { gemini: "Google Gemini", anthropic: "Anthropic Claude" };
const IMAGE_NAMES: Record<string, string> = { gemini: "Google", openai: "OpenAI" };

export default function PrivacyPage() {
  const t = useT();
  const info = useLoad(() => api.publicGet<Info>("/privacy/info"), []);
  const data = info.data;
  const ai = data ? AI_NAMES[data.ai_provider] : undefined;
  const mailer = data?.email_provider ? EMAIL_NAMES[data.email_provider] : undefined;
  const picture = data ? IMAGE_NAMES[data.image_provider] : undefined;

  return (
    <section className="dashboard-page privacy-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("Privacy")}</p>
          <h1>{t("Privacy notice")}</h1>
          <p className="muted">{t("This explains what J-AGRIC AI keeps about you, why, who can see it and how long it is kept.")}</p>
        </div>
      </div>
      <Alert kind="error">{info.error}</Alert>
      {info.loading && <Spinner />}

      <div className="table-card privacy-body">
        <h2>{t("Who runs this service")}</h2>
        <p>{data?.operator || t("The name of the organisation that runs this service has not been added yet.")}</p>

        <h2>{t("What we keep")}</h2>
        <ul>
          <li>{t("Your name, phone number and password. The password is stored scrambled, so nobody can read it.")}</li>
          <li>{t("Your farm details: Local Government Area, ward, community, type of farming and crops.")}</li>
          <li>{t("Your National Identification Number (NIN) and a photo of your face, to check that you are a real person. The NIN is stored locked (encrypted).")}</li>
          <li>{t("Your phone's location. Farmers must share it to use the app. Only your latest location is kept.")}</li>
          <li>{t("Your email address, if you add one, and whether you confirmed it.")}</li>
          <li>{t("What you write, record or send in the community chat: messages, voice notes, pictures and videos.")}</li>
          <li>{t("What you do in the app: complaints and attachments, farm records, crop and storage questions, messages to the AI assistant and input requests.")}</li>
        </ul>

        <h2>{t("Why we keep it")}</h2>
        <ul>
          <li>{t("To know who each farmer is and stop fake or double registrations.")}</li>
          <li>{t("To send your complaints and requests to the right office in your area.")}</li>
          <li>{t("To give you weather and farming advice for where you are, and to spot crop problems that are spreading.")}</li>
          <li>{t("To print your J-AGRIC AI farmer card.")}</li>
        </ul>

        <h2>{t("Who can see it")}</h2>
        <ul>
          <li>{t("Staff in your Local Government Area can see your profile, your complaints and the location you shared. State staff can see all areas.")}</li>
          <li>{t("Everything you send in the community chat can be seen by everyone in that room: farmers, extension officers and the office of your Local Government Area (or, in the General room, everyone in Jigawa). Your phone number is not shown. Staff can remove messages.")}</li>
          <li>{t("Only authorised staff can open your full NIN, and each time they do it is written to a log.")}</li>
          <li>{t("On the staff map, crop problem reports are shown at about 1 km and without names.")}</li>
          <li>{t("Anyone who scans the QR code on your farmer card sees only that it is valid, your first name with the first letter of your surname, and your Local Government Area.")}</li>
          <li>{t("J-AGRIC AI does not sell your data.")}</li>
        </ul>

        <h2>{t("Where it is sent")}</h2>
        <ul>
          <li>{ai
            ? `${t("Your questions to the AI assistant, and photos you add, are sent to")} ${ai} ${t("to get an answer.")}`
            : t("The AI assistant is not connected to an outside AI service at the moment. It gives built-in demo answers.")}</li>
          <li>{picture
            ? `${t("When you ask for an AI picture of a storage design, your description is sent to")} ${picture}.`
            : t("AI pictures of storage designs are not switched on at the moment.")}</li>
          {data?.voice_on && <li>{`${t("When you press Listen, the text being read may be sent to")} ${AI_NAMES.gemini ?? "Google"} ${t("to turn it into speech. Nothing is sent until you press Listen.")}`}</li>}
          <li>{mailer
            ? `${t("Your email address and the text of the notices we email you are sent to")} ${mailer} ${t("so that they can deliver the email.")}`
            : t("Email notices are not switched on at the moment.")}</li>
          <li>{t("For your weather forecast, your location rounded to about 1 km is sent to the Open-Meteo weather service. Your name and phone number are not.")}</li>
        </ul>

        <h2>{t("How long we keep it")}</h2>
        <ul>
          <li>{data && data.location_retention_days > 0
            ? `${t("Your saved location is cleared if it has not been updated for")} ${data.location_retention_days} ${t("days. The app asks for it again when you return.")}`
            : t("Your saved location is kept until you ask us to remove it.")}</li>
          <li>{data && (data.chat_media_retention_days ?? 0) > 0
            ? `${t("Voice notes, pictures and videos in the community chat are deleted after")} ${data.chat_media_retention_days} ${t("days. The text of messages stays.")}`
            : t("Files in the community chat are kept until staff remove them.")}</li>
          <li>{t("Everything else is kept while your account is active. You can ask us to remove it.")}</li>
        </ul>

        <h2>{t("Your rights")}</h2>
        <p>{t("Under the Nigeria Data Protection Act 2023 you may ask to see your data, correct it, have it deleted, withdraw your agreement or object to how it is used. You may also complain to the Nigeria Data Protection Commission. If you withdraw your agreement we may not be able to keep your account.")}</p>
        <p><strong>{t("To ask about your data, contact:")}</strong> {data?.contact || t("your Local Government Area agricultural office.")}</p>

        {data && <small className="muted">{t("Notice version")} {data.version}. {t("If this notice changes in an important way, you will be asked to read and agree again.")}</small>}
      </div>
    </section>
  );
}
