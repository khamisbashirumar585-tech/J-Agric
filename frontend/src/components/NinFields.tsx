import { useT } from "../lib/i18n";

type Props = {
  nin: string;
  consent: boolean;
  onNin: (value: string) => void;
  onConsent: (value: boolean) => void;
};

/** The NIN box and the consent tick. Shown at registration and when an existing farmer adds their NIN. */
export default function NinFields({ nin, consent, onNin, onConsent }: Props) {
  const t = useT();
  return (
    <>
      <label className="full-width">
        {t("National Identification Number (NIN)")}
        <input
          value={nin}
          onChange={(event) => onNin(event.target.value.replace(/\D/g, "").slice(0, 11))}
          inputMode="numeric"
          pattern="[0-9]{11}"
          maxLength={11}
          placeholder="12345678901"
          autoComplete="off"
          aria-describedby="nin-help"
          required
        />
        <small id="nin-help" className="muted">{t("11 digits. You will find it on your NIN slip or card. If you do not have one, ask at your nearest NIMC office.")}</small>
      </label>
      <label className="check-row full-width">
        <input type="checkbox" checked={consent} onChange={(event) => onConsent(event.target.checked)} required />
        <span>{t("I agree that J-AGRIC AI may keep my NIN and photo to check my identity. My NIN is stored locked (encrypted) and only authorised staff can open it.")}</span>
      </label>
    </>
  );
}
