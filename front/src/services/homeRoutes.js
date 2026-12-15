// Pantalla de inicio de cada rol: la usan el login, el cambio de clave, el logo del menú y las rutas desconocidas.
const HOME_BY_ROLE = {
  patient: '/estudios',
  treating_physician: '/medico/pacientes',
  lab_administrator: '/estudios',
  bioinformatician: '/bioinformatica/dashboard',
  medical_manager: '/catalogo/patologias',
  super_admin: '/super-admin/usuarios',
  transporter: '/transporte',
}

export function homeFor(role) {
  return HOME_BY_ROLE[role] ?? '/'
}
