import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import RequireAuth from './components/RequireAuth'
import Shell from './components/Shell'
import Login from './pages/Login'
import Placeholder from './pages/Placeholder'
import Weekly from './pages/Weekly'

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<RequireAuth />}>
          <Route element={<Shell />}>
            <Route path="/" element={<Navigate to="/weekly" replace />} />
            <Route path="/weekly" element={<Weekly />} />
            <Route path="/ticker" element={<Placeholder title="Ticker" />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  )
}
