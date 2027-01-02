import { lazy, Suspense } from "react";
import { BrowserRouter, HashRouter, Link, Navigate, Route, Routes } from "react-router-dom";

// The single-file build uses #/ addresses so it works from any host, or from a file on the phone.
const Router = import.meta.env.VITE_ROUTER === "hash" ? HashRouter : BrowserRouter;
import PublicLayout from "./components/PublicLayout";
import { RequireRole } from "./lib/auth";
import { AuthProvider } from "./lib/auth";
import AutoTranslate from "./components/AutoTranslate";
import { I18nProvider } from "./lib/i18n";

const LandingPage = lazy(() => import("./pages/LandingPage"));
const AuthPage = lazy(() => import("./pages/AuthPage"));
const AdminLoginPage = lazy(() => import("./pages/AdminLoginPage"));
const VerificationPage = lazy(() => import("./pages/VerificationPage"));
const IdCardsPage = lazy(() => import("./pages/IdCardsPage"));
const VerifyCardPage = lazy(() => import("./pages/VerifyCardPage"));
const FarmerRegistrationPage = lazy(() => import("./pages/FarmerRegistrationPage"));
const FarmerDashboardPage = lazy(() => import("./pages/FarmerDashboardPage"));
const ComplaintPage = lazy(() => import("./pages/ComplaintPage"));
const TrackComplaintPage = lazy(() => import("./pages/TrackComplaintPage"));
const AiAssistantPage = lazy(() => import("./pages/AiAssistantPage"));
const OfficerPortalPage = lazy(() => import("./pages/OfficerPortalPage"));
const AdministrationPage = lazy(() => import("./pages/AdministrationPage"));
const StaffPage = lazy(() => import("./pages/StaffPage"));
const ProgrammeAdminPage = lazy(() => import("./pages/ProgrammeAdminPage"));
const ProgrammesPage = lazy(() => import("./pages/ProgrammesPage"));
const NotificationsPage = lazy(() => import("./pages/NotificationsPage"));
const AccountPage = lazy(() => import("./pages/AccountPage"));
const StatusPage = lazy(() => import("./pages/StatusPage"));
const CropDoctorPage = lazy(() => import("./pages/CropDoctorPage"));
const StoragePage = lazy(() => import("./pages/StoragePage"));
const StorageDetailPage = lazy(() => import("./pages/StorageDetailPage"));
const StorageDesignerPage = lazy(() => import("./pages/StorageDesignerPage"));
const FarmPage = lazy(() => import("./pages/FarmPage"));
const WeatherPage = lazy(() => import("./pages/WeatherPage"));
const MarketsPage = lazy(() => import("./pages/MarketsPage"));
const InputsPage = lazy(() => import("./pages/InputsPage"));
const OperationsPage = lazy(() => import("./pages/OperationsPage"));
const AiCheckPage = lazy(() => import("./pages/AiCheckPage"));
const PrivacyPage = lazy(() => import("./pages/PrivacyPage"));
const FieldMapPage = lazy(() => import("./pages/FieldMapPage"));
const CommunityPage = lazy(() => import("./pages/CommunityPage"));
const EmailLinkPage = lazy(() => import("./pages/EmailLinkPage"));
const AnnouncePage = lazy(() => import("./pages/AnnouncePage"));
const HausaReviewPage = lazy(() => import("./pages/HausaReviewPage"));
const MinistryReportPage = lazy(() => import("./pages/MinistryReportPage"));
const EmailCheckPage = lazy(() => import("./pages/EmailCheckPage"));

function NotFound() {
  return (
    <section className="notice-page">
      <div className="notice-card">
        <h1>Page not found</h1>
        <p>The page you are looking for does not exist or has moved.</p>
        <Link className="button button-primary" to="/">Go to the home page</Link>
      </div>
    </section>
  );
}

export default function App() {
  return (
    <Router>
      <I18nProvider>
        <AutoTranslate />
      <AuthProvider>
        <Suspense fallback={<div className="page-loading" role="status">Loading…</div>}>
          <Routes>
            <Route element={<PublicLayout />}>
              <Route index element={<LandingPage />} />
              <Route path="/login" element={<AuthPage />} />
              <Route path="/admin/login" element={<AdminLoginPage />} />
              <Route path="/admin" element={<Navigate to="/admin/login" replace />} />
              <Route path="/status" element={<StatusPage />} />
              <Route path="/privacy" element={<PrivacyPage />} />
              <Route path="/verify/:number" element={<VerifyCardPage />} />
              <Route path="/farmer/register" element={<FarmerRegistrationPage />} />
              <Route path="/complaints/new" element={<ComplaintPage />} />
              <Route path="/complaints/track" element={<TrackComplaintPage />} />
              <Route path="/ai-assistant" element={<AiAssistantPage />} />
              <Route path="/crop-doctor" element={<CropDoctorPage />} />
              <Route path="/storage" element={<StoragePage />} />
              <Route path="/storage/design" element={<StorageDesignerPage />} />
              <Route path="/storage/:unitId" element={<StorageDetailPage />} />
              <Route path="/farm" element={<FarmPage />} />
              <Route path="/weather" element={<WeatherPage />} />
              <Route path="/markets" element={<MarketsPage />} />
              <Route path="/inputs" element={<InputsPage />} />
              <Route path="/community" element={<RequireRole><CommunityPage /></RequireRole>} />
              <Route path="/email/verify" element={<EmailLinkPage mode="verify" />} />
              <Route path="/email/unsubscribe" element={<EmailLinkPage mode="unsubscribe" />} />
              <Route path="/admin/announce" element={<RequireRole roles={["lga_admin", "state_admin", "super_admin"]}><AnnouncePage /></RequireRole>} />
              <Route path="/admin/reports" element={<RequireRole roles={["lga_admin", "state_admin", "super_admin"]}><MinistryReportPage /></RequireRole>} />
              <Route path="/admin/email-check" element={<RequireRole roles={["state_admin", "super_admin"]}><EmailCheckPage /></RequireRole>} />
              <Route path="/admin/hausa" element={<RequireRole roles={["state_admin", "super_admin"]}><HausaReviewPage /></RequireRole>} />
              <Route path="/admin/ai-check" element={<RequireRole roles={["state_admin", "super_admin"]}><AiCheckPage /></RequireRole>} />
              <Route path="/admin/map" element={<RequireRole roles={["extension_officer", "lga_admin", "state_admin", "super_admin"]}><FieldMapPage /></RequireRole>} />
              <Route path="/admin/operations" element={<RequireRole roles={["lga_admin", "state_admin", "super_admin"]}><OperationsPage /></RequireRole>} />
              <Route path="/programmes" element={<ProgrammesPage />} />
              <Route path="/dashboard" element={<RequireRole roles={["farmer"]}><FarmerDashboardPage /></RequireRole>} />
              <Route path="/notifications" element={<RequireRole><NotificationsPage /></RequireRole>} />
              <Route path="/account" element={<RequireRole><AccountPage /></RequireRole>} />
              <Route path="/officer" element={<RequireRole roles={["extension_officer"]}><OfficerPortalPage /></RequireRole>} />
              <Route path="/lga" element={<RequireRole roles={["lga_admin"]}><AdministrationPage mode="lga" /></RequireRole>} />
              <Route path="/state" element={<RequireRole roles={["state_admin", "super_admin"]}><AdministrationPage mode="state" /></RequireRole>} />
              <Route path="/admin/verification" element={<RequireRole roles={["lga_admin", "state_admin", "super_admin"]}><VerificationPage /></RequireRole>} />
              <Route path="/admin/id-cards" element={<RequireRole roles={["lga_admin", "state_admin", "super_admin"]}><IdCardsPage /></RequireRole>} />
              <Route path="/admin/staff" element={<RequireRole roles={["lga_admin", "state_admin", "super_admin"]}><StaffPage /></RequireRole>} />
              <Route path="/admin/programmes" element={<RequireRole roles={["state_admin", "super_admin"]}><ProgrammeAdminPage /></RequireRole>} />
              <Route path="*" element={<NotFound />} />
            </Route>
          </Routes>
        </Suspense>
      </AuthProvider>
      </I18nProvider>
    </Router>
  );
}
