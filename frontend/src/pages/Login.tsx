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
    <main>
      <h1>Midas</h1>
      {message && <p role="alert">{message}</p>}
      <a href="/auth/login">Sign in with Google</a>
    </main>
  )
}
