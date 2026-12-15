import { useEffect } from 'react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import App from '../src/App.jsx'

function Navigation({ to }) {
  const navigate = useNavigate()
  useEffect(() => { if (to) navigate(to) }, [to, navigate])
  return null
}

// Expone la ruta actual para que los tests verifiquen redirecciones.
function LocationProbe() {
  const location = useLocation()
  return <output hidden data-testid="location">{location.pathname}</output>
}

export default function Harness({ initialEntries = ['/catalogo/patologias'], navigateTo }) {
  return <MemoryRouter initialEntries={initialEntries}><Navigation to={navigateTo} /><LocationProbe /><App /></MemoryRouter>
}
