import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, LockKeyhole, ShieldCheck } from 'lucide-react'
import { api, errorMessage } from '../../services/api.js'
import { setSession } from '../../services/session.js'
import { homeFor } from '../../services/homeRoutes.js'

function ChangePassword({ session }) {
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const navigate = useNavigate()

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    if (password !== confirmation) {
      setError('Las contraseñas no coinciden.')
      return
    }
    setIsLoading(true)
    try {
      await api.post('/auth/change-password', { new_password: password })
      setSession({ ...session, must_change_password: false })
      navigate(homeFor(session.role), { replace: true })
    } catch (changeError) {
      setError(errorMessage(changeError))
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <main className="login-page">
      <section className="login-card" aria-labelledby="change-password-title">
        <div className="login-card__content">
          <div className="login-badge">
            <ShieldCheck size={15} aria-hidden="true" />
            <span>Protegé tu cuenta</span>
          </div>
          <h1 id="change-password-title">Elegí una contraseña nueva</h1>
          <p className="login-description">
            El cambio es necesario para continuar. Usá al menos 12 caracteres,
            con una mayúscula, una minúscula y un número.
          </p>
          <form className="login-form" onSubmit={handleSubmit}>
            <div className="login-field">
              <label htmlFor="new-password">Nueva contraseña</label>
              <div className="login-input-wrap">
                <LockKeyhole className="login-input-icon" size={18} aria-hidden="true" />
                <input
                  id="new-password"
                  type="password"
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={128}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                />
              </div>
            </div>
            <div className="login-field">
              <label htmlFor="confirm-password">Confirmá la contraseña</label>
              <div className="login-input-wrap">
                <LockKeyhole className="login-input-icon" size={18} aria-hidden="true" />
                <input
                  id="confirm-password"
                  type="password"
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={128}
                  value={confirmation}
                  onChange={(event) => setConfirmation(event.target.value)}
                  required
                />
              </div>
            </div>
            {error && <p className="login-error" role="alert">{error}</p>}
            <button className="login-submit" type="submit" disabled={isLoading}>
              <span>{isLoading ? 'Guardando...' : 'Guardar contraseña'}</span>
              {!isLoading && <ArrowRight size={18} aria-hidden="true" />}
            </button>
          </form>
        </div>
      </section>
    </main>
  )
}

export default ChangePassword