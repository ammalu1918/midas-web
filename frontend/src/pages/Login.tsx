import { useSearchParams } from 'react-router-dom'

const MESSAGES: Record<string, string> = {
  not_allowed: 'This Google account is not allowed.',
  login_failed: 'Sign-in failed. Please try again.',
}

export default function Login() {
  const [params] = useSearchParams()
  const error = params.get('error')
  const message = error ? MESSAGES[error] : undefined
  return (
    <main className="login">
      <div className="card">
        <h1>Midas</h1>
        <p className="muted">Stock research from your own agent.</p>
        {message && <p role="alert">{message}</p>}
        <a className="button" href="/auth/login">
          Sign in with Google
        </a>
      </div>
    </main>
  )
}
