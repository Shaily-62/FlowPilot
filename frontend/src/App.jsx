import { Link, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./lib/auth";
import Shell from "./components/Shell";
import { Spinner } from "./components/ui";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Onboarding from "./pages/Onboarding";
import Upload from "./pages/Upload";
import Assistant from "./pages/Assistant";
import Wallet from "./pages/Wallet";
import MerchantHome from "./pages/MerchantHome";
import Cashflow from "./pages/Cashflow";
import Settlements from "./pages/Settlements";
import Insights from "./pages/Insights";
import GigHome from "./pages/GigHome";
import Partner from "./pages/Partner";

function Guard({ children }) {
  const { me, loading } = useAuth();
  if (loading) return <Spinner label="Signing you in" />;
  if (!me) return <Navigate to="/login" replace />;
  if (me.role !== "partner" && !me.onboarded) return <Navigate to="/onboarding" replace />;
  return children;
}

function ByRole({ merchant, gig, partner }) {
  const { me } = useAuth();
  const C = { merchant, gig, partner }[me.role];
  return C ? <C /> : <Navigate to="/app" replace />;
}

function NotFound() {
  return <div className="panel mt-6 text-center"><h1 className="text-2xl font-bold">That page does not exist</h1><p className="mt-2 text-muted">Check the address or go back to your home page.</p><Link to="/app" className="btn-primary mt-4">Go to home</Link></div>;
}

function AppIndex() {
  const { me } = useAuth();
  return <Navigate to={me.role === "partner" ? "console" : "home"} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/onboarding" element={<Onboarding />} />
      <Route path="/app" element={<Guard><Shell /></Guard>}>
        <Route index element={<AppIndex />} />
        <Route path="home" element={<ByRole merchant={MerchantHome} gig={GigHome} />} />
        <Route path="cashflow" element={<ByRole merchant={Cashflow} />} />
        <Route path="settlements" element={<ByRole merchant={Settlements} />} />
        <Route path="insights" element={<Insights />} />
        <Route path="upload" element={<Upload />} />
        <Route path="assistant" element={<Assistant />} />
        <Route path="wallet" element={<Wallet />} />
        <Route path="console" element={<ByRole partner={Partner} />} />
        <Route path="*" element={<NotFound />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
