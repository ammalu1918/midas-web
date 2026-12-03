import { Link, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

export default function Shell() {
  const { state, signOut } = useAuth()
  return (
    <div>
      <header>
        <nav>
          <Link to="/weekly">Weekly top 10</Link> <Link to="/ticker">Ticker</Link>
        </nav>
        <span>{state.status === 'signedIn' ? state.email : ''}</span>{' '}
        <button type="button" onClick={() => void signOut()}>
          Sign out
        </button>
      </header>
      <Outlet />
    </div>
  )
}
