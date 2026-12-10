import { Navigate, Route, Routes } from "react-router-dom";
import { RequireAuth, homeFor, useAuth, type Role } from "./auth/AuthContext";
import { AdminLayout, PortalLayout } from "./components/Layout";
import { CycleProvider } from "./cycle/CycleContext";
import { NotificationProvider } from "./components/NotificationContext";
import { AdminLogin, Login } from "./pages/Login";
import { Dashboard } from "./features/workflow/Dashboard";
import { RegistrationPage } from "./features/registration/RegistrationPage";
import { ReviewPage } from "./features/review/ReviewPage";
import { RulesPage } from "./features/rules/RulesPage";
import { TimetablePage } from "./features/timetable/TimetablePage";
import { RoomsPage } from "./features/rooms/RoomsPage";
import { SeatingPage } from "./features/seating/SeatingPage";
import { DutyPage } from "./features/duty/DutyPage";
import { ReportsPage } from "./features/reports/ReportsPage";
import { ExchangesPage } from "./features/exchange/ExchangesPage";
import { NotificationsPage } from "./features/notifications/NotificationsPage";
import { OrdersPage } from "./features/orders/OrdersPage";
import { CycleHistoryPage } from "./features/cycles/CycleHistoryPage";
import { SetupDataPage } from "./features/setup/SetupDataPage";
import { StudentPortal } from "./features/portals/StudentPortal";
import { FacultyPortal } from "./features/portals/FacultyPortal";
import { HodPortal } from "./features/portals/HodPortal";
import { StaffPortal } from "./features/portals/StaffPortal";

function Root() {
  const { user, loading } = useAuth();
  if (loading) return null;
  return <Navigate to={user ? homeFor(user.role) : "/login"} replace />;
}

/** Guard: redirect principals to dashboard if they try to access operational routes. */
function RequireNonPrincipalAdmin({ children }: { children: JSX.Element }) {
  const { user } = useAuth();
  if (user?.role === "ADMIN" && user.is_principal) {
    return <Navigate to="/admin" replace />;
  }
  return children;
}

/** Signed-in area for some roles, with the selected exam cycle available to every screen. */
const Area = ({ roles, children }: { roles: Role[]; children: JSX.Element }) => (
  <RequireAuth roles={roles}>
    <NotificationProvider>
      <CycleProvider>{children}</CycleProvider>
    </NotificationProvider>
  </RequireAuth>
);

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/admin-login" element={<AdminLogin />} />
      <Route element={<Area roles={["ADMIN"]}><AdminLayout /></Area>}>
        <Route path="/admin" element={<Dashboard />} />
        <Route path="/admin/registration" element={<RequireNonPrincipalAdmin><RegistrationPage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/review" element={<RequireNonPrincipalAdmin><ReviewPage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/rules" element={<RequireNonPrincipalAdmin><RulesPage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/timetable" element={<RequireNonPrincipalAdmin><TimetablePage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/rooms" element={<RequireNonPrincipalAdmin><RoomsPage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/seating" element={<RequireNonPrincipalAdmin><SeatingPage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/duty" element={<RequireNonPrincipalAdmin><DutyPage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/reports" element={<ReportsPage />} />
        <Route path="/admin/exchanges" element={<ExchangesPage />} />
        <Route path="/admin/orders" element={<RequireNonPrincipalAdmin><OrdersPage /></RequireNonPrincipalAdmin>} />
        <Route path="/admin/cycles" element={<CycleHistoryPage />} />
        <Route path="/admin/notifications" element={<NotificationsPage />} />
        <Route path="/admin/setup" element={<RequireNonPrincipalAdmin><SetupDataPage /></RequireNonPrincipalAdmin>} />
      </Route>
      <Route element={<Area roles={["FACULTY", "STUDENT", "STAFF"]}><PortalLayout /></Area>}>
        <Route path="/faculty" element={<RequireAuth roles={["FACULTY"]}><FacultyPortal /></RequireAuth>} />
        <Route path="/faculty/registration" element={<Navigate to="/hod" replace />} />
        <Route path="/hod" element={<RequireAuth roles={["FACULTY"]}><HodPortal /></RequireAuth>} />
        <Route path="/student" element={<RequireAuth roles={["STUDENT"]}><StudentPortal /></RequireAuth>} />
        <Route path="/staff" element={<RequireAuth roles={["STAFF"]}><StaffPortal /></RequireAuth>} />
      </Route>
      <Route path="*" element={<Root />} />
    </Routes>
  );
}
