import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import ProtectedRoute from './components/ProtectedRoute';
import { AuthProvider } from './context/AuthContext';
import AgentMonitoring from './pages/AgentMonitoring';
import DisruptionManagement from './pages/DisruptionManagement';
import ExecutiveDashboard from './pages/ExecutiveDashboard';
import InventoryManagement from './pages/InventoryManagement';
import Login from './pages/Login';
import PredictiveAnalytics from './pages/PredictiveAnalytics';
import Recommendations from './pages/Recommendations';
import Settings from './pages/Settings';
import ShipmentManagement from './pages/ShipmentManagement';
import SupplierManagement from './pages/SupplierManagement';

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<ExecutiveDashboard />} />
            <Route path="/shipments" element={<ShipmentManagement />} />
            <Route path="/inventory" element={<InventoryManagement />} />
            <Route path="/suppliers" element={<SupplierManagement />} />
            <Route path="/agents" element={<AgentMonitoring />} />
            <Route path="/disruptions" element={<DisruptionManagement />} />
            <Route path="/recommendations" element={<Recommendations />} />
            <Route path="/analytics" element={<PredictiveAnalytics />} />
            <Route path="/settings" element={<Settings />} />
          </Route>
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
