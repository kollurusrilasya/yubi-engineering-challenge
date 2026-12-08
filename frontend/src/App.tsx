import { Route, Routes } from "react-router-dom";
import { Shell } from "./components/layout/Shell";
import { EmptyState } from "./components/ui/States";
import { Architecture } from "./pages/Architecture";
import { ClientDetailPage } from "./pages/ClientDetail";
import { Clients } from "./pages/Clients";
import { Compliance } from "./pages/Compliance";
import { Overview } from "./pages/Overview";
import { Risk } from "./pages/Risk";
import { Simulation } from "./pages/Simulation";
import { Transactions } from "./pages/Transactions";

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route path="/" element={<Overview />} />
        <Route path="/clients" element={<Clients />} />
        <Route path="/clients/:clientId" element={<ClientDetailPage />} />
        <Route path="/simulation" element={<Simulation />} />
        <Route path="/risk" element={<Risk />} />
        <Route path="/compliance" element={<Compliance />} />
        <Route path="/transactions" element={<Transactions />} />
        <Route path="/architecture" element={<Architecture />} />
        <Route path="*" element={<EmptyState title="Page not found">Use the sidebar to navigate.</EmptyState>} />
      </Route>
    </Routes>
  );
}
