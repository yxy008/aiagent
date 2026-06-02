import { Routes, Route, Navigate } from 'react-router-dom'
import MainLayout from './components/Layout'
import ChatPage from './pages/ChatPage'
import AdminPage from './pages/AdminPage'
import SettingsPage from './pages/SettingsPage'
import ObservabilityPage from './pages/ObservabilityPage'
import AuthPage from './pages/AuthPage'

export default function App() {
  return (
    <Routes>
      <Route path="/auth" element={<AuthPage />} />
      <Route element={<MainLayout />}>
        <Route path="/" element={<Navigate to="/chat" replace />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/chat/:sessionId" element={<ChatPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/observability" element={<ObservabilityPage />} />
      </Route>
    </Routes>
  )
}
