# J-AGRIC AI

Jigawa Agriculture Citizen AI Agent: farmers register, report agricultural problems (with photos), track them with a public tracking number, apply for government programmes and ask an AI assistant. Extension officers, LGA administrators and state administrators manage complaints from role-specific dashboards.

- **Frontend:** React + TypeScript + Vite (static site)
- **Backend:** FastAPI + SQLAlchemy + Alembic
- **Database:** PostgreSQL (Jigawa's 27 LGAs and 287 wards are seeded by the migrations)
- **AI:** Anthropic Claude behind a provider switch; clearly labelled demo answers until a key is set

## AI tools for farmers

| Tool | What it does |
| --- | --- |
| **AI assistant** | Chat in English or Hausa about crops, soil, irrigation and storage. |
| **Crop Doctor** (`/crop-doctor`) | Describe a crop problem and add a photo; get likely causes, what to check and safe first steps (no chemical doses), and send it to an extension officer as a complaint in one tap. |
| **Storage monitor** (`/storage`) | Register stores (silo, room, bags, cooler). Enter temperature, humidity and crop moisture by hand, or connect a low-cost sensor that posts readings by itself. Readings are judged against safe ranges for 12 crops, with colour status, a chart, in-app alerts and AI advice. |
| **Storage designer** (`/storage/design`) | Pick crops and quantities, budget, power and materials. The app calculates the storage type and sizes (from each crop's bulk density, with 20% spare space) and draws it; the AI adds advice for your materials and local risks. One tap turns a design into a monitored store. |

The safe ranges and design rules are typical post-harvest guidance, not official Jigawa figures; the app says so and tells farmers to confirm with an extension officer. Without an AI key (`GEMINI_API_KEY` or `ANTHROPIC_API_KEY`) the tools run in clearly labelled demo mode (the app's own calculations and rule-based text, no photo analysis). Each user can use the AI tools `AI_DAILY_TOOL_LIMIT` times a day (default 20).

### Connecting a sensor
Open a store → **Connect a sensor** to get a key (shown once). Any device that can send an HTTP request, such as an ESP32 with a DHT22 or SHT31 sensor or a GSM data logger, sends `POST /api/storage/ingest` (or `/storage/ingest` if the API is hosted separately) with the header `X-Device-Key: <key>` and a JSON body such as `{"temperature_c": 25.4, "humidity_pct": 48}`. Every 10 to 30 minutes is plenty. Removing the store, or creating a new key, stops the old key.

## More features

| Feature | Who | What it does |
| --- | --- | --- |
| **Hausa + read aloud** | Everyone | A **Hausa / English** button in the header switches the screens and is remembered. **Listen** buttons read advice aloud using the phone's own voice; this needs a Hausa text-to-speech voice installed on the phone, and says so if there is none. The Hausa text in `frontend/src/lib/hausa.ts` was written by an AI and **should be checked by a native speaker** before wide release. Screens not in that file show in English. |
| **Install and work offline** | Everyone | Install from the browser menu ("Add to Home screen"). The app opens with no internet. Storage readings, farm records, market prices and text-only complaints entered offline are kept on the phone and sent when it is online again (only by the same signed-in account). Anything that needs the server (viewing data, photos, AI) still needs a connection. A queued reading is time-stamped when it is sent, not when it was taken. |
| **Farm records** (`/farm`) | Farmers | Fields, costs, harvests and sales; yield per hectare, cost per kg and profit; optional AI/demo advice. |
| **Weather and planting advice** (`/weather`) | Farmers | 7-day forecast for the LGA from the free Open-Meteo service (no key), with plain advice about rain, heat and wind, and an optional weekly plan. Needs the server to reach `api.open-meteo.com` and `geocoding-api.open-meteo.com`. |
| **Market prices** (`/markets`) | Farmers | Prices reported by farmers (per kg or per 100 kg bag). Shows the median, range, number of reports and change over 30 days. They are reports, not official prices. |
| **Outbreak early warning** (`/admin/operations`) | LGA and state staff | When `OUTBREAK_MIN_FARMERS` (default 3) different farmers in one LGA report the same crop problem within `OUTBREAK_WINDOW_DAYS` (default 14), staff are notified once. Farmers report with "Tell the office other farmers may have this" in Crop Doctor (real AI answers only; demo answers are never counted) or the report endpoint. An alert is a reason to inspect, not a confirmed outbreak. |
| **Officer visits and feedback** | Staff, farmers | Schedule a visit from a complaint; the farmer is notified. Officers complete visits with a note. When a complaint is resolved the farmer can rate the service once (1 to 5). Admins see each officer's workload and average rating. |
| **Input requests** (`/inputs`) | Farmers, LGA staff | Farmers request seed or fertiliser; LGA admins approve, reject (with a reason) and mark as distributed. The app only tracks requests; it defines no subsidy scheme or entitlement. |

## Look and feel

- **Dark by default, light for bright sun.** The sun/moon button in the header switches and remembers the choice.
- **Animated farm backdrop.** Tools, seed packets, fertiliser sacks and grain drift slowly behind every page. It pauses when the tab is hidden, switches off for people who ask their phone for reduced motion, and can be turned off with "Animated background" in the footer.
- **App-style menus.** Signed-in users get a side menu on large screens and a bottom tab bar with a "More" sheet on phones.
- **Fonts** (Onest and Bricolage Grotesque, both SIL Open Font License) are bundled in `frontend/src/assets/fonts`, so nothing is fetched from another site. Hausa mode uses Onest throughout because it covers the hooked letters (ɓ, ɗ, ƙ, ƴ).
- Colours live as tokens at the top of `frontend/src/styles.css`; change them there for both themes.

**Staff sign-in:** government staff (LGA and state administrators, extension officers, the super administrator) sign in at `/admin/login`. Farmer accounts are turned away there, and signed-out visits to staff pages are sent to it.

## Identity, voice, camera and AI pictures

**Farmer identity (NIN and photo).** New farmers give their 11-digit NIN and a clear photo of their face when they register (`REQUIRE_FARMER_IDENTITY=true`). Existing farmers see a banner and add them under **Account**.
- The photo check confirms there is exactly one clear, front-facing human face (OpenCV YuNet, bundled in `backend/app/data/models`). It tells the farmer what to fix, then stores a small square crop as the profile picture. It does **not** identify anyone, and a photo of a photo can pass it.
- The NIN is stored encrypted (Fernet) and as a keyed hash, so one NIN cannot be used on two accounts. Staff see it masked; a full NIN is shown only on the review screen, and every reveal is written to the audit log.
- **Checking a NIN against the national database needs a licensed provider** (for example Dojah, Smile ID, Youverify or Prembly) with its own paid key. This build does not pretend to do that: each submission waits as "pending" and LGA or state staff open **Verification** (`/admin/verification`) to mark it verified or send it back with a reason. To add a provider later, write an adapter in `backend/app/core/identity.py` (`NinVerifier`) and set `NIN_VERIFIER`.
- Keep `SECRET_KEY` stable (or set `DATA_ENCRYPTION_KEY`). If it changes, stored NINs cannot be opened.
- NINs are personal data under the Nigeria Data Protection Act 2023. Registration asks for consent; get legal advice on retention and who may see them before wide release.

**Phone location (required for farmers).** Registration asks the phone for its location, and the form cannot be sent without it (`REQUIRE_FARMER_LOCATION=true`). Whenever a signed-in farmer opens the app, it checks that location is still switched on, shows step-by-step help if it is not, and sends the latest location at most every 15 minutes. Staff and visitors who are not signed in are never asked.
- Only the **latest** location is kept, on the farmer's profile. Staff in the farmer's area see it (with a map link) on the Verification review screen; it is not shown on cards or on any public page.
- The block screen is part of the app, so it cannot stop someone calling the API directly. It is a service rule, not a security control. A short GPS failure does not lock a farmer out if their phone shared its location in the last day.
- Browsers share location only with `https` addresses (Render gives you one). Farmers who registered before this was added are asked the next time they open the app.
- A phone location is personal data. Say in your privacy notice why you collect it, and get legal advice on how long to keep it.

**Privacy notice and consent.** The page `/privacy` (English and Hausa) says what the service keeps, who sees it, where it is sent and how long it is kept. It reads its numbers and contact details from the server, so set `PRIVACY_OPERATOR` and `PRIVACY_CONTACT` in Render. New farmers must tick "I have read the privacy notice" (`REQUIRE_PRIVACY_CONSENT`), and the time and notice version are saved. Farmers who signed up earlier see a banner until they agree. Change `PRIVACY_VERSION` when the notice changes materially, and everyone is asked again. A saved location that has not been refreshed for `LOCATION_RETENTION_DAYS` (default 90) is cleared once a day, along with the rounded points on old crop reports.
- The notice is written from what the code does. It is not legal advice: have a Nigerian data-protection lawyer read it before launch. There is no self-service "delete my account" yet, so deletion is by request to the contact you set.

**Weather and the field map.** A farmer's weather forecast now uses where their phone is (rounded to about 1 km before it is sent to the free Open-Meteo service). Choosing another area in the list still shows that LGA. Staff have a **Field map** page (`/admin/map`): crop problems reported in the last 14 days, and farmers who shared their location counted in squares about 5 km wide. It shows no names, phone numbers or exact points, and each staff member sees only their own LGA (state level can choose any). The map pictures come from OpenStreetMap (`tile.openstreetmap.org`, allowed in the page security policy); for heavy use, switch to a paid map-tile service.

**Farmer ID cards.** Under **ID cards** (`/admin/id-cards`, LGA and state staff) staff choose verified farmers and print bank-card-size cards (85.6 x 54 mm): photo, name, farmer number, LGA and community, masked NIN, and the same dark farm-tool look as the app (a "light card" option saves ink). The back has a QR code that opens a public check page (`/verify/<farmer number>`) showing only "valid", a short name (for example "Aisha G.") and the LGA. A card stops being valid when the farmer is no longer verified. Every print is written to the audit log.
- The card says it is a J-AGRIC AI platform card and **not** a government identity document. Do not add a state seal or official logo without written permission from the ministry.
- Cards print side by side on A4 (four farmers per page). On an iPhone, tap Print and pinch out on the preview to save a PDF. Switch on "Background graphics" if colours are missing.

**Voice in the AI assistant.** The microphone button turns speech into text and "voice mode" reads answers aloud, using the phone's own speech engines (nothing extra to pay for). It works best in Chrome on Android. iPhones and some browsers have no voice typing in web pages (the keyboard's microphone key still works), and most phones have no Hausa voice installed, so Hausa answers may not be read aloud.

**Photos in the AI assistant.** The camera button sends a photo with the question. It is shrunk on the phone first, checked on the server, and passed to Gemini or Claude when `AI_PROVIDER` is `gemini` or `anthropic`. In demo mode the assistant says honestly that it cannot look at photos.

**AI pictures of storage designs.** "Make a picture with AI" on a storage design asks an image service for a realistic picture. Set `IMAGE_PROVIDER` to `openai` (with `OPENAI_API_KEY`) or `gemini` (with `GEMINI_API_KEY`). Claude itself does not make images, so this needs one of those keys; without it the button says pictures are not switched on. Pictures are saved, so the same design is never paid for twice, and each farmer has a daily limit (`AI_DAILY_IMAGE_LIMIT`). The provider calls are written to each service's published API but have only been tested against simulated responses, so test with your own key before relying on them.

## Community chat and email notices

- **Community chat** (`/community`): every Local Government Area has its own room, open to the farmers, extension officers and LGA admin of that area, plus a **General** room for everyone in Jigawa. People can send text, voice notes, pictures and short videos. State staff can open every room. Messages refresh about every 4 seconds (no websockets needed).
- **Safety:** people can remove their own messages and report others; staff remove messages in their room, stop a farmer posting for 24 hours, and send announcements (`/admin/announce`). Phone numbers are never shown in the chat. Pictures are shrunk and stripped of location data. Videos are limited to 12 MB (about 15 seconds) and are not converted, so an iPhone video may not play on some Android phones. Files are deleted after 30 days (`CHAT_MEDIA_RETENTION_DAYS`).
- **Email:** the farmer form has an optional email box (`REQUIRE_FARMER_EMAIL=true` makes it compulsory). The address is confirmed by a link, every email has a stop link, and every in-app notification is also emailed once the address is confirmed. Render's free plan blocks SMTP, so the site sends through **Brevo** (recommended) or **Resend** over HTTPS.
  1. Create a free Brevo account and verify one sender email address.
  2. In Brevo, create an API key (SMTP & API).
  3. In Render, Environment: `EMAIL_PROVIDER=brevo`, `EMAIL_API_KEY=<key>`, `EMAIL_FROM=<verified sender>`.
  4. Sign in as state admin, open **Email check**, and send a test.
- The privacy notice version changed, so farmers are asked to agree again.

## Hausa text and the AI voice

- **Hausa screens.** The language button switches the whole farmer side to Hausa. Words written with `t("…")` use `frontend/src/lib/hausa.ts`, and a screen translator (`components/AutoTranslate.tsx`) also swaps any plain label, placeholder or title whose full text matches a line in that file. Names, numbers and anything a person typed are never changed. Anything without Hausa stays in English. Staff pages are still English.
- **The Hausa was written by an AI and has not been checked by a native speaker.** State staff open **Hausa review** (`/admin/hausa`), read each line, fix it or press "This is correct". Saved lines are stored in the database (`translation_overrides`), win over the built-in text and reach everyone at their next visit. Changes are written to the audit log.
- **AI voice.** "Listen" reads answers aloud. English uses the phone's own voice when it has one (free). Hausa, or English on a phone with no voice, uses Google Gemini text-to-speech through the server, because most phones have no Hausa voice. It switches on by itself whenever `GEMINI_API_KEY` is set (it does not matter which AI provider is chosen for chat). `TTS_PROVIDER=none` turns it off; `TTS_MODEL`, `TTS_FALLBACK_MODEL` and `TTS_VOICE` change the models and voice. Clips are cached in memory, and each person can make `TTS_DAILY_LIMIT` new clips a day (replays are free). If the AI voice fails the phone voice is used. State staff can test it on **AI check**. The calls follow Google's published text-to-speech documentation but have only been tested against simulated replies, so test with your own key.

## Ministry report

Staff (LGA admin, state admin, super admin) open **Ministry report** (`/admin/reports`), choose a period (this month, last 3 months, this year, all time or exact dates) and, for state staff, one area or all of Jigawa. The report shows headline figures and tables by Local Government Area: farmers, verified IDs, women farmers, extension officers, complaints and resolution rates, programmes, seed and fertiliser requests, field visits, crop problems and main crops. It prints to A4 or saves as a PDF, and downloads as a CSV that opens in a spreadsheet. It holds totals only: no names, phone numbers, NINs or complaint text. An LGA admin always gets their own area only. Viewing and downloading are written to the audit log.

## Roles

| Role | Can do |
| --- | --- |
| Farmer | Register, report problems with photos, track and follow up, apply for programmes, use the AI assistant |
| Extension officer | See assigned complaints, record field reports, mark progress |
| LGA administrator | See and manage every complaint in their LGA, assign officers, create officers for their LGA |
| State administrator | State-wide dashboard, reports and CSV export, programmes, create LGA admins and officers |
| Super administrator | Everything above, plus creating state administrators |

Staff cannot register themselves. The first super administrator is created from environment variables (see step 3 below); everyone else is created from **Staff** inside the app.

---

## Go live (about 30 minutes, all in the browser)

You need free accounts on **GitHub**, **Neon** (database), **Render** (API) and **Netlify** (website).

### 1. Put the project on GitHub
Create a new **private** repository and upload the contents of this folder (the `backend` and `frontend` folders and the files next to them). Do not upload any `.env` file.

### 2. Create the database (Neon)
1. Create a project at neon.tech. Choose a region close to Nigeria (Europe/Frankfurt is usually the fastest).
2. Copy the **connection string** (it starts with `postgresql://`). Keep it secret.

Render's own free database expires after 30 days, so use Neon or Supabase for data you want to keep.

### 3. Deploy everything on one address (Render)
The root `Dockerfile` builds the website and the API into **one service**. The website, the API and the database connection all live at a single address, so there is nothing to connect between hosts: no Netlify, no Vercel, no CORS, no API address to type in.

1. In Render choose **New → Blueprint** and select your repository. It reads `render.yaml`.
2. Fill in the variables it asks for:
   - `DATABASE_URL`: the Neon connection string.
   - `BOOTSTRAP_ADMIN_PHONE` and `BOOTSTRAP_ADMIN_PASSWORD`: the first super administrator's phone number and a strong password (at least 10 characters).
3. Deploy (the first build takes a few minutes). On every start the service applies database migrations and creates the super administrator if none exists.
4. Open `https://<your-service>.onrender.com`. That is your live website. `https://<your-service>.onrender.com/health` should show `{"status":"ok"}`.
5. Sign in once (step 5), then **delete `BOOTSTRAP_ADMIN_PASSWORD`** from Render's environment settings.

The service refuses to start in production if `SECRET_KEY` is weak or the database is SQLite. If the deploy fails, read the log: the message says which setting to fix. Page addresses such as `/login` and `/state` work when typed in or refreshed; the API is under `/api`.

### 4. Optional: host the website separately (Netlify, Vercel or one HTML file)
Only needed if you want the website on a different host from the API. Then deploy the API alone (use `backend/Dockerfile`, or keep `render.yaml` but change `dockerfilePath` to `./backend/Dockerfile` and `dockerContext` to `./backend`) and set `ALLOWED_ORIGINS` to the website's address.

**Netlify:** Add new site → Import from Git. Settings are read from `netlify.toml`.
**Vercel:** Add New → Project → import the repository. Settings are read from `vercel.json`.
Add the environment variable `VITE_API_URL` = the API address (no trailing slash), then **redeploy** (it is read at build time).

**Not working? Open `https://<your-website>/status`.** It shows the address the website is using, checks the API, the database and the location data, and tells you what to fix.

| What you see | Fix |
| --- | --- |
| Red bar "not connected to its server" | `VITE_API_URL` is missing (separate hosting only). Add it and redeploy, or type the address on `/status`. |
| "Cannot reach the server" | The API is asleep (wait a minute and refresh), the address is wrong, or `ALLOWED_ORIGINS` on the API does not exactly match the website address. |
| Render deploy fails | Read the log: the first line says which setting to fix. |

**The whole website as one HTML file:** `npm run build:single` (in `frontend/`) creates `frontend/dist-single/index.html` with everything inlined. Upload it as `index.html` to any static host. Open `index.html#/status`, type the API address and tap **Save and re-check**.

### 5. First sign-in and set-up
1. Open your website → **Staff sign in** and use the super administrator phone and password.
2. Go to **Staff** and create state administrators, LGA administrators and extension officers. Each person signs in with their own phone number and should change the password under their account.
3. Under **Local governments** (state dashboard) you can switch LGAs on or off.
4. Under **Manage programmes**, publish the real programmes. No programme data is pre-loaded, so nothing in the app is invented.

### 6. Turn on the real AI assistant (optional)
**Gemini:** create an API key in Google AI Studio, then on Render set `GEMINI_API_KEY` and `AI_PROVIDER=gemini`. `GEMINI_MODEL` (default `gemini-3.8-flash`) names the model; if that name is not open to your key is missing, overloaded (HTTP 503 "high demand"), out of allowance (429) or does not answer in time, the app tries each model in `GEMINI_FALLBACK_MODEL` in turn, and if a model has not answered after a few seconds it asks the next one at the same time and uses whichever answers first (comma separated; default `gemini-3.6-flash,gemini-3.5-flash-lite`). Gemini 3 models are asked to think briefly (`thinkingLevel: low`) so answers come back in seconds. The same key can also make storage pictures (`IMAGE_PROVIDER=gemini`). Gemini drives the chat, photo questions and every AI tool (crop doctor, storage designer, farm and weather advice). The Gemini calls follow Google's published REST API and are tested against simulated replies. To test with your real key, sign in as a state administrator or super administrator, open **AI check** (in the menu, under More on a phone) and tap **Test the AI now**. It sends one English and one Hausa question, shows what answered and how fast, and if it fails it shows Google's reason (the key itself is never shown). It gives up after 45 seconds so it never hangs. **Show models my key can use** lists the exact model names Google allows for your key (copy one into `GEMINI_MODEL` or `IMAGE_MODEL`). **Test AI picture** on the same page makes one small test picture (set `IMAGE_PROVIDER=gemini` in Render first; the same `GEMINI_API_KEY` is used) and shows it, or Google's reason if it fails. Picture models normally need billing switched on in Google AI Studio (HTTP 429 "quota exceeded" on the free plan); without `IMAGE_MODEL` the app tries `gemini-3.1-flash-image`, then `gemini-3.1-flash-lite-image`, then `gemini-2.5-flash-image`.

**Claude:** create an API key in the Anthropic Console, then set `ANTHROPIC_API_KEY` and `AI_PROVIDER=anthropic`.

Either way the key lives only on the server. Until you do this the assistant shows a "Demo mode" banner and gives simple built-in answers. `AI_DAILY_MESSAGE_LIMIT` (default 50 per user per day) controls cost.

### Things to know
- **Render's free plan sleeps** after about 15 minutes without traffic, so the first request can take up to a minute. Upgrade the API to a paid instance (Starter) for an always-on service before launching publicly.
- **Backups:** turn on backups/point-in-time restore for the database in Neon. Complaint photos are stored in the database, so they are included.
- **Custom domain:** add it in Render under Settings → Custom Domains.
- **Rate limiting** is held in the API's memory. It is correct for one API instance. If you scale to several instances, move it to a shared store such as Redis.
- Use the audit log table (`audit_logs`) to review who signed in, changed statuses, exported data or created accounts.

---

## Run on your computer

You need Python 3.12+, Node 20+ and PostgreSQL (or Docker for the database).

```bash
cp .env.example .env                 # then edit values if needed
docker compose up -d                 # starts PostgreSQL (optional if you have your own)

cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload        # API on http://127.0.0.1:8000 (docs at /docs in development)
```

In a second terminal:

```bash
cd frontend
cp .env.example .env.local           # VITE_API_URL=http://127.0.0.1:8000
npm install
npm run dev                          # http://localhost:5173
```

To create a super administrator locally: `python -m app.cli create-admin --phone 08012345678 --name "Your Name"` (from `backend/`; it asks for the password).

### Tests and checks

```bash
cd backend && pytest                                  # uses a temporary SQLite file
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/jagric_test pytest   # against PostgreSQL
cd frontend && npm run typecheck && npm run build
```

## Security summary
- Passwords hashed; JWT sign-in; sign-in failures never reveal whether a phone number exists.
- Every complaint, report and attachment endpoint checks the caller's role and jurisdiction (farmer owns it, officer is assigned, LGA admin's own LGA, state level sees all).
- Public tracking shows status only: no description, location, names or notes.
- Uploads are checked by file content (JPEG, PNG, WEBP, PDF), limited to 5 MB and 5 per complaint, and downloaded only through an authorised endpoint.
- Rate limits on sign-in, registration, tracking, AI and all writes; security headers; strict CORS; API docs disabled in production.
- CSV export neutralises spreadsheet formulas and is recorded in the audit log.
- No API keys in the frontend; secrets only in server environment variables.

## Location data
The Jigawa migration seeds 27 LGAs and 287 wards. Ward names were extracted from the Jigawa public INEC results archive at the pinned source commit recorded in `backend/app/data/jigawa_wards.json`. Please have the ministry confirm the list before launch.
