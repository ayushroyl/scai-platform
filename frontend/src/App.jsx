import { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import Loading from './components/Loading';
import PermissionGuard, { getHomePathForRole } from './components/PermissionGuard';
import ProtectedRoute from './components/ProtectedRoute';
import { AuthProvider, useAuth } from './context/AuthContext';
import Login from './pages/Login';

const AgentMonitoring = lazy(() => import('./pages/AgentMonitoring'));
const CustomerOrders = lazy(() => import('./pages/CustomerOrders'));
const CustomerPortal = lazy(() => import('./pages/CustomerPortal'));
const DisruptionManagement = lazy(() => import('./pages/DisruptionManagement'));
const DistributorPortal = lazy(() => import('./pages/DistributorPortal'));
const DriverPortal = lazy(() => import('./pages/DriverPortal'));
const ExecutiveDashboard = lazy(() => import('./pages/ExecutiveDashboard'));
const InventoryManagement = lazy(() => import('./pages/InventoryManagement'));
const Notifications = lazy(() => import('./pages/Notifications'));
const PartnerDistributors = lazy(() => import('./pages/PartnerDistributors'));
const PredictiveAnalytics = lazy(() => import('./pages/PredictiveAnalytics'));
const Recommendations = lazy(() => import('./pages/Recommendations'));
const ReplenishmentDashboard = lazy(() => import('./pages/ReplenishmentDashboard'));
const Settings = lazy(() => import('./pages/Settings'));
const ShipmentManagement = lazy(() => import('./pages/ShipmentManagement'));
const ShipmentReconciliation = lazy(() => import('./pages/ShipmentReconciliation'));
const SupplierManagement = lazy(() => import('./pages/SupplierManagement'));
const WhatIfSimulator = lazy(() => import('./pages/WhatIfSimulator'));

function RoleHomeRedirect() {
  const { user } = useAuth();
  return <Navigate to={getHomePathForRole(user?.role)} replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route element={<ProtectedRoute />}>
              <Route path="/" element={<RoleHomeRedirect />} />
              <Route
                path="/dashboard"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'viewer']}>
                    <ExecutiveDashboard />
                  </PermissionGuard>
                }
              />
              <Route
                path="/customer"
                element={
                  <PermissionGuard allowedRoles={['customer']}>
                    <CustomerPortal />
                  </PermissionGuard>
                }
              />
              <Route
                path="/distributor-portal"
                element={
                  <PermissionGuard allowedRoles={['distributor']}>
                    <DistributorPortal />
                  </PermissionGuard>
                }
              />
              <Route
                path="/driver-portal"
                element={
                  <PermissionGuard allowedRoles={['driver']}>
                    <DriverPortal />
                  </PermissionGuard>
                }
              />
              <Route
                path="/shipments"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'viewer']}>
                    <ShipmentManagement />
                  </PermissionGuard>
                }
              />
              <Route
                path="/reconciliation"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator']}>
                    <ShipmentReconciliation />
                  </PermissionGuard>
                }
              />
              <Route
                path="/orders"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator']}>
                    <CustomerOrders />
                  </PermissionGuard>
                }
              />
              <Route
                path="/distributors"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator']}>
                    <PartnerDistributors />
                  </PermissionGuard>
                }
              />
              <Route
                path="/inventory"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'viewer']}>
                    <InventoryManagement />
                  </PermissionGuard>
                }
              />
              <Route
                path="/replenishment"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator']}>
                    <ReplenishmentDashboard />
                  </PermissionGuard>
                }
              />
              <Route
                path="/suppliers"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'viewer']}>
                    <SupplierManagement />
                  </PermissionGuard>
                }
              />
              <Route
                path="/agents"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'viewer']}>
                    <AgentMonitoring />
                  </PermissionGuard>
                }
              />
              <Route
                path="/disruptions"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator']}>
                    <DisruptionManagement />
                  </PermissionGuard>
                }
              />
              <Route
                path="/recommendations"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator']}>
                    <Recommendations />
                  </PermissionGuard>
                }
              />
              <Route
                path="/analytics"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'viewer']}>
                    <PredictiveAnalytics />
                  </PermissionGuard>
                }
              />
              <Route
                path="/simulator"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'viewer']}>
                    <WhatIfSimulator />
                  </PermissionGuard>
                }
              />
              <Route path="/notifications" element={<Notifications />} />
              <Route
                path="/settings"
                element={
                  <PermissionGuard allowedRoles={['admin', 'operator', 'distributor', 'customer']}>
                    <Settings />
                  </PermissionGuard>
                }
              />
            </Route>
            <Route path="*" element={<RoleHomeRedirect />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  );
}
