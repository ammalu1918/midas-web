import { Navigate, Route, Routes, useParams } from 'react-router-dom'
import { AuthProvider } from './auth/AuthContext'
import RequireAdmin from './components/RequireAdmin'
import RequireAuth from './components/RequireAuth'
import Shell from './components/Shell'
import Admin from './pages/account/Admin'
import DayPlan from './pages/picks/DayPlan'
import History from './pages/performance/History'
import Login from './pages/account/Login'
import Market from './pages/research/Market'
import MyPlan from './pages/performance/MyPlan'
import MyTrades from './pages/performance/MyTrades'
import Review from './pages/picks/Review'
import Stock from './pages/research/Stock'
import Costs from './pages/account/Costs'
import TrackRecord from './pages/performance/TrackRecord'
import Watchlist from './pages/research/Watchlist'
import WeekAhead from './pages/research/WeekAhead'
import Weekly from './pages/picks/Weekly'

function StockRoute() {
  const { symbol = '' } = useParams()
  return <Stock key={symbol} symbol={symbol} />
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<RequireAuth />}>
          <Route element={<Shell />}>
            <Route path="/" element={<Navigate to="/weekly" replace />} />
            <Route path="/weekly" element={<Weekly />} />
            <Route path="/market" element={<Market />} />
            <Route path="/review" element={<Review />} />
            <Route path="/day-plan" element={<DayPlan />} />
            <Route path="/week-ahead" element={<WeekAhead />} />
            <Route path="/stocks/:symbol" element={<StockRoute />} />
            <Route path="/watchlist" element={<Watchlist />} />
            <Route path="/history" element={<History />} />
            <Route path="/track-record" element={<TrackRecord />} />
            <Route path="/plan" element={<MyPlan />} />
            <Route path="/portfolio" element={<MyTrades />} />
            <Route path="/portfolio/mine" element={<Navigate to="/portfolio" replace />} />
            <Route path="/costs" element={<Costs />} />
            <Route element={<RequireAdmin />}>
              <Route path="/admin" element={<Navigate to="/admin/users" replace />} />
              <Route path="/admin/users" element={<Admin key="users" view="users" />} />
              <Route path="/admin/audit" element={<Admin key="audit" view="audit" />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  )
}
